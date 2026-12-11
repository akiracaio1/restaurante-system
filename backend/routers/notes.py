"""Notas recebidas e propostas de compra.

O assistente (chave de acesso) envia a foto, lê e preenche a proposta. Só o Master, logado,
aprova: é a aprovação que cria a compra, mexe no custo e soma no estoque.
"""
import base64
import binascii
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from auth import get_current_user
from database import get_db
from routers.assistant import AssistantContext, get_assistant_context
from routers.purchases import allocate_extra, convert_to_base, create_purchase_record, newer_purchase_date
from routers.recipes import _eager_options, build_response
import models
import schemas

assistant = APIRouter()
master = APIRouter()

MAX_BYTES = 3 * 1024 * 1024
OPEN = ("nova", "proposta")
STATUSES = ("nova", "proposta", "sem_compra", "aprovada", "recusada")
_MAGIC = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
    "application/pdf": (b"%PDF-",),
}
_SAME_FAMILY = ({"kg", "g"}, {"L", "ml"})


def _digits(value: Optional[str]) -> str:
    return "".join(c for c in (value or "") if c.isdigit())


async def _find_supplier(db: AsyncSession, account_id: int, name: str, cnpj: Optional[str]):
    rows = (await db.execute(select(models.Supplier).where(models.Supplier.user_id == account_id))).scalars().all()
    wanted_cnpj, wanted_name = _digits(cnpj), name.strip().lower()
    for s in rows:
        if wanted_cnpj and _digits(s.cnpj) == wanted_cnpj:
            return s
    return next((s for s in rows if s.name.strip().lower() == wanted_name), None)


async def _responses(db: AsyncSession, account_id: int, notes) -> List[schemas.NoteResponse]:
    out = []
    for n in notes:
        proposal = schemas.Proposal.model_validate(n.proposal) if n.proposal else None
        posted = False
        if proposal and (proposal.document or "").strip() and n.status in OPEN:
            supplier = await _find_supplier(db, account_id, proposal.supplier_name, proposal.supplier_cnpj)
            if supplier:
                posted = (await db.execute(
                    select(models.Purchase.id).where(
                        models.Purchase.user_id == account_id,
                        models.Purchase.supplier_id == supplier.id,
                        models.Purchase.document == proposal.document.strip(),
                    ).limit(1)
                )).scalar_one_or_none() is not None
        out.append(schemas.NoteResponse(
            id=n.id, source_id=n.source_id, status=n.status, received_at=n.received_at, sender=n.sender,
            caption=n.caption, content_type=n.content_type, proposal=proposal, reason=n.reason,
            purchase_id=n.purchase_id, already_posted=posted,
        ))
    return out


async def _note(db: AsyncSession, account_id: int, note_id: int, lock: bool = False) -> models.PurchaseNote:
    query = select(models.PurchaseNote).where(
        models.PurchaseNote.id == note_id, models.PurchaseNote.user_id == account_id
    )
    if lock:
        query = query.with_for_update()
    note = (await db.execute(query)).scalar_one_or_none()
    if not note:
        raise HTTPException(404, "Nota não encontrada")
    return note


async def _fresh(db: AsyncSession, account_id: int, note_id: int) -> schemas.NoteResponse:
    return (await _responses(db, account_id, [await _note(db, account_id, note_id)]))[0]


def _require_open(note: models.PurchaseNote) -> None:
    if note.status not in OPEN:
        raise HTTPException(409, f"Esta nota já está como '{note.status}'")


async def _list(db: AsyncSession, account_id: int, status: Optional[str], limit: int):
    query = select(models.PurchaseNote).where(models.PurchaseNote.user_id == account_id)
    if status:
        wanted = status.split(",")
        if any(s not in STATUSES for s in wanted):
            raise HTTPException(422, "Situação desconhecida")
        query = query.where(models.PurchaseNote.status.in_(wanted))
    query = query.order_by(models.PurchaseNote.received_at.desc(), models.PurchaseNote.id.desc())
    notes = (await db.execute(query.limit(max(1, min(limit, 200))))).scalars().all()
    return await _responses(db, account_id, notes)


async def _file(db: AsyncSession, account_id: int, note_id: int) -> Response:
    row = (await db.execute(
        select(models.PurchaseNote.content, models.PurchaseNote.content_type).where(
            models.PurchaseNote.id == note_id, models.PurchaseNote.user_id == account_id
        )
    )).first()
    if not row:
        raise HTTPException(404, "Nota não encontrada")
    return Response(content=row[0], media_type=row[1], headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
    })


# ── Assistente (chave de acesso) ─────────────────────────────────────────────

@assistant.post("", response_model=schemas.NoteResponse)
async def receive_note(data: schemas.NoteInput, ctx: AssistantContext = Depends(get_assistant_context)):
    """Guarda a foto de uma nota. Repetir o mesmo source_id devolve a já guardada."""
    db, account = ctx.db, ctx.account_id
    same = select(models.PurchaseNote).where(
        models.PurchaseNote.user_id == account, models.PurchaseNote.source_id == data.source_id
    )
    note = (await db.execute(same)).scalar_one_or_none()
    if not note:
        try:
            content = base64.b64decode(data.content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "Arquivo em base64 inválido")
        if not content or len(content) > MAX_BYTES:
            raise HTTPException(413, "Arquivo vazio ou maior que 3 MB")
        if not content.startswith(_MAGIC[data.content_type]):
            raise HTTPException(422, "O arquivo não é do tipo informado")
        received = data.received_at or datetime.utcnow()
        if received.tzinfo:
            received = received.astimezone(timezone.utc).replace(tzinfo=None)
        note = models.PurchaseNote(
            user_id=account, source_id=data.source_id, content=content, content_type=data.content_type,
            received_at=received, sender=data.sender, caption=data.caption,
        )
        db.add(note)
        try:
            await db.commit()
        except IntegrityError:  # chegou duas vezes ao mesmo tempo
            await db.rollback()
        note = (await db.execute(same)).scalar_one()
    return (await _responses(db, account, [note]))[0]


@assistant.get("", response_model=List[schemas.NoteResponse])
async def list_notes_for_assistant(
    status: Optional[str] = None, limit: int = 50, ctx: AssistantContext = Depends(get_assistant_context)
):
    return await _list(ctx.db, ctx.account_id, status, limit)


@assistant.get("/{note_id}/arquivo")
async def note_file_for_assistant(note_id: int, ctx: AssistantContext = Depends(get_assistant_context)):
    return await _file(ctx.db, ctx.account_id, note_id)


@assistant.put("/{note_id}/proposta", response_model=schemas.NoteResponse)
async def save_proposal(
    note_id: int, data: schemas.Proposal, ctx: AssistantContext = Depends(get_assistant_context)
):
    db, account = ctx.db, ctx.account_id
    note = await _note(db, account, note_id, lock=True)
    _require_open(note)
    wanted = {i.ingredient_id for i in data.items if i.ingredient_id is not None}
    if wanted:
        found = (await db.execute(
            select(func.count(models.Ingredient.id)).where(
                models.Ingredient.user_id == account, models.Ingredient.id.in_(wanted)
            )
        )).scalar_one()
        if found != len(wanted):
            raise HTTPException(404, "Ingrediente não encontrado")
    note.proposal, note.status, note.reason = data.model_dump(mode="json"), "proposta", None
    await db.commit()
    return await _fresh(db, account, note_id)


@assistant.put("/{note_id}/sem-compra", response_model=schemas.NoteResponse)
async def mark_not_a_purchase(
    note_id: int, data: schemas.ReasonInput, ctx: AssistantContext = Depends(get_assistant_context)
):
    """Conversa, comprovante de pagamento, conta de consumo, foto repetida. O Master pode reabrir."""
    db, account = ctx.db, ctx.account_id
    note = await _note(db, account, note_id, lock=True)
    _require_open(note)
    note.status, note.reason, note.proposal = "sem_compra", data.reason, None
    await db.commit()
    return await _fresh(db, account, note_id)


# ── Master (login) ───────────────────────────────────────────────────────────

@master.get("", response_model=List[schemas.NoteResponse])
async def list_notes(
    status: Optional[str] = None, limit: int = 100,
    db: AsyncSession = Depends(get_db), user: models.User = Depends(get_current_user),
):
    return await _list(db, user.account_id, status, limit)


@master.get("/{note_id}/arquivo")
async def note_file(
    note_id: int, db: AsyncSession = Depends(get_db), user: models.User = Depends(get_current_user)
):
    return await _file(db, user.account_id, note_id)


@master.post("/previa", response_model=schemas.PreviewResponse)
async def preview(
    data: schemas.PreviewInput,
    db: AsyncSession = Depends(get_db), user: models.User = Depends(get_current_user),
):
    """O que a aprovação faria com os preços e com o custo das receitas. Não grava nada."""
    account = user.account_id
    ingredients = (await db.execute(
        select(models.Ingredient).where(models.Ingredient.user_id == account)
    )).scalars().all()
    by_id = {i.id: i for i in ingredients}
    by_name = {i.name.lower(): i for i in ingredients}

    extras = allocate_extra([i.total_price for i in data.items], data.tax + data.freight) if data.items else []
    lines, new_costs = [], {}
    for item, extra in zip(data.items, extras):
        name = " ".join((item.new_name or "").split()).lower()
        ingredient = by_id.get(item.ingredient_id) if item.ingredient_id is not None else by_name.get(name)
        if item.ingredient_id is not None and not ingredient:
            raise HTTPException(404, "Ingrediente não encontrado")
        unit = ingredient.unit if ingredient else item.unit
        if ingredient and item.unit != unit and {item.unit, unit} not in _SAME_FAMILY:
            lines.append(schemas.PreviewLine(key=item.key, unit=unit, problem=f"É medido em {unit}, não em {item.unit}"))
            continue
        new_cost = (item.total_price + extra) / convert_to_base(item.quantity, item.unit, unit)
        line = schemas.PreviewLine(key=item.key, unit=unit, new_unit_cost=new_cost)
        if ingredient:
            if ingredient.unit_cost > 0:
                line.previous_unit_cost = ingredient.unit_cost
                line.change_percent = round((new_cost / ingredient.unit_cost - 1) * 100, 1)
            line.newer_purchase_date = await newer_purchase_date(db, account, ingredient.id, data.date)
            if line.newer_purchase_date is None:
                new_costs[ingredient.id] = new_cost  # repetido na nota: vale o último, como na aprovação
        lines.append(line)

    return schemas.PreviewResponse(items=lines, recipes=await _recipe_impact(db, account, by_id, new_costs))


async def _recipe_impact(db: AsyncSession, account_id: int, ingredients, new_costs) -> List[schemas.PreviewRecipe]:
    if not new_costs:
        return []
    recipes = (await db.execute(
        select(models.Recipe).where(models.Recipe.user_id == account_id).options(*_eager_options())
    )).scalars().unique().all()
    before = {r.id: build_response(r) for r in recipes}
    for ingredient_id, cost in new_costs.items():
        # troca o valor só na memória, sem marcar como alterado: nada disso é gravado
        set_committed_value(ingredients[ingredient_id], "unit_cost", cost)
    out = []
    for recipe in recipes:
        old, new = before[recipe.id], build_response(recipe)
        portions = recipe.yield_portions if recipe.yield_portions > 0 else 1
        cost_before, cost_after = old.total_cost / portions, new.total_cost / portions
        if abs(cost_after - cost_before) < 0.005:
            continue
        out.append(schemas.PreviewRecipe(
            id=recipe.id, name=recipe.name,
            cost_before=cost_before, cost_after=cost_after,
            cmv_before=old.cmv_percent if old.sale_price > 0 else None,
            cmv_after=new.cmv_percent if new.sale_price > 0 else None,
        ))
    return sorted(out, key=lambda r: abs(r.cost_after - r.cost_before), reverse=True)


@master.post("/{note_id}/aprovar", response_model=schemas.NoteResponse)
async def approve(
    note_id: int, data: schemas.Proposal,
    db: AsyncSession = Depends(get_db), user: models.User = Depends(get_current_user),
):
    """Lança exatamente o que o Master está vendo (já com as correções dele)."""
    account, user_id = user.account_id, user.id
    note = await _note(db, account, note_id, lock=True)  # dois cliques não lançam duas vezes
    _require_open(note)

    # Nada é confirmado até a compra ser gravada: se algo falhar, fornecedor e ingredientes novos não ficam.
    supplier = await _find_supplier(db, account, data.supplier_name, data.supplier_cnpj)
    if not supplier:
        supplier = models.Supplier(
            user_id=account, name=data.supplier_name.strip(), cnpj=(data.supplier_cnpj or "").strip() or None
        )
        db.add(supplier)
        await db.flush()

    items = []
    for item in data.items:
        if item.ingredient_id is not None:
            ingredient = (await db.execute(
                select(models.Ingredient).where(
                    models.Ingredient.id == item.ingredient_id, models.Ingredient.user_id == account
                )
            )).scalar_one_or_none()
            if not ingredient:
                raise HTTPException(404, f"Ingrediente de '{item.note_text}' não encontrado")
        else:
            name = " ".join((item.new_name or "").split())
            if not name:
                raise HTTPException(400, f"Escolha o ingrediente de '{item.note_text}'")
            ingredient = (await db.execute(
                select(models.Ingredient).where(
                    models.Ingredient.user_id == account, func.lower(models.Ingredient.name) == name.lower()
                )
            )).scalar_one_or_none()
            if not ingredient:
                ingredient = models.Ingredient(user_id=account, name=name, unit=item.unit, unit_cost=0.0, min_stock=0.0)
                db.add(ingredient)
                await db.flush()
        if item.unit != ingredient.unit and {item.unit, ingredient.unit} not in _SAME_FAMILY:
            raise HTTPException(400, f"'{ingredient.name}' é medido em {ingredient.unit}, não em {item.unit}")
        item.ingredient_id, item.new_name = ingredient.id, None
        items.append((item, ingredient))

    # Guarda como cada item aparece na nota deste fornecedor, para as próximas.
    for item, ingredient in items:
        if not item.note_quantity:
            continue
        quantity = item.quantity
        if item.unit != ingredient.unit:
            quantity *= 1000.0 if ingredient.unit in ("g", "ml") else 0.001
        text = " ".join(item.note_text.upper().split())
        alias = (await db.execute(
            select(models.PurchaseAlias).where(
                models.PurchaseAlias.user_id == account, models.PurchaseAlias.supplier_id == supplier.id,
                models.PurchaseAlias.note_text == text,
            )
        )).scalar_one_or_none()
        if not alias:
            alias = models.PurchaseAlias(user_id=account, supplier_id=supplier.id, note_text=text)
            db.add(alias)
        alias.ingredient_id, alias.factor = ingredient.id, quantity / item.note_quantity
        alias.note_unit, alias.updated_at = item.note_unit, datetime.utcnow()
        await db.flush()

    note.status, note.proposal = "aprovada", data.model_dump(mode="json")
    note.decided_by, note.decided_at = user_id, datetime.utcnow()
    purchase_id = await create_purchase_record(db, account, schemas.PurchaseCreate(
        date=data.date, supplier_id=supplier.id, document=data.document, freight=data.freight, tax=data.tax,
        notes=f"Nota #{note_id}",
        items=[
            schemas.PurchaseItemInput(
                ingredient_id=i.ingredient_id, quantity=i.quantity, unit=i.unit,
                total_price=i.total_price, notes=i.note_text,
            )
            for i, _ in items
        ],
    ))
    note = await _note(db, account, note_id)
    note.purchase_id = purchase_id
    await db.commit()
    return await _fresh(db, account, note_id)


@master.post("/{note_id}/recusar", response_model=schemas.NoteResponse)
async def reject(
    note_id: int, data: schemas.ReasonInput,
    db: AsyncSession = Depends(get_db), user: models.User = Depends(get_current_user),
):
    account, user_id = user.account_id, user.id
    note = await _note(db, account, note_id, lock=True)
    _require_open(note)
    note.status, note.reason = "recusada", data.reason
    note.decided_by, note.decided_at = user_id, datetime.utcnow()
    await db.commit()
    return await _fresh(db, account, note_id)


@master.post("/{note_id}/reabrir", response_model=schemas.NoteResponse)
async def reopen(
    note_id: int, db: AsyncSession = Depends(get_db), user: models.User = Depends(get_current_user)
):
    account = user.account_id
    note = await _note(db, account, note_id, lock=True)
    if note.status not in ("recusada", "sem_compra"):
        raise HTTPException(409, "Só dá para reabrir uma nota recusada ou marcada como sem compra")
    note.status = "proposta" if note.proposal else "nova"
    note.reason, note.decided_by, note.decided_at = None, None, None
    await db.commit()
    return await _fresh(db, account, note_id)

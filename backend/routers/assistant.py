"""Superfície restrita do assistente de lançamento de compras.

Só aceita a chave de acesso (cabeçalho X-API-Key), nunca o login. Faz apenas o que o
lançamento de uma nota precisa: ler ingredientes, cadastrar ingrediente novo, achar/criar fornecedor, lançar a compra
e guardar/consultar a memória de vínculos. Não existe nenhuma rota de exclusão de dados
do restaurante, de usuários ou de configurações.
"""
import re
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import get_db
from routers.api_keys import hash_key
from routers.purchases import create_purchase_record, _to_response as purchase_to_response
import models
import schemas

router = APIRouter()


@dataclass
class AssistantContext:
    db: AsyncSession
    account_id: int
    key: models.ApiKey


async def _authenticate(x_api_key: Optional[str], db: AsyncSession) -> AssistantContext:
    """Confere a chave e registra o uso. Não olha a permissão: quem chama decide."""
    invalid = HTTPException(401, "Chave de acesso inválida ou revogada")
    if not x_api_key or not x_api_key.startswith("rp_"):
        raise invalid
    row = (await db.execute(
        select(models.ApiKey, models.User)
        .join(models.User, models.User.id == models.ApiKey.created_by)
        .where(models.ApiKey.key_hash == hash_key(x_api_key), models.ApiKey.revoked_at.is_(None))
    )).first()
    if not row:
        raise invalid
    key, creator = row
    # a chave deixa de valer se quem a criou for desativado ou deixar de ser Master
    if not creator.is_active or creator.role != models.ROLE_MASTER:
        raise invalid
    key.last_used_at = datetime.utcnow()
    await db.commit()
    return AssistantContext(db=db, account_id=key.user_id, key=key)


async def get_assistant_context(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    db: AsyncSession = Depends(get_db),
) -> AssistantContext:
    ctx = await _authenticate(x_api_key, db)
    # a chave de consulta de custos é só de leitura: não entra nas rotas de compras e notas
    if ctx.key.scope == "custos":
        raise HTTPException(403, "Esta chave só consulta custos")
    return ctx


async def get_cost_context(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    db: AsyncSession = Depends(get_db),
) -> AssistantContext:
    """Consulta de custos: só a chave 'custos', em transação que o banco recusa gravar."""
    ctx = await _authenticate(x_api_key, db)
    if ctx.key.scope != "custos":
        raise HTTPException(403, "Use uma chave do tipo 'só consulta de custos'")
    await db.execute(text("SET TRANSACTION READ ONLY"))
    return ctx


async def get_full_context(ctx: AssistantContext = Depends(get_assistant_context)) -> AssistantContext:
    """Rotas que gravam no restaurante: a chave 'só propostas' não passa daqui."""
    if ctx.key.scope != "total":
        raise HTTPException(403, "Esta chave só envia notas e propostas; quem lança é o Master")
    return ctx


def _norm_text(text: str) -> str:
    return " ".join(text.upper().split())


def _digits(text: Optional[str]) -> str:
    return re.sub(r"\D", "", text or "")


@router.get("/ingredientes", response_model=List[schemas.AssistantIngredient])
async def list_ingredients(ctx: AssistantContext = Depends(get_assistant_context)):
    rows = await ctx.db.execute(
        select(models.Ingredient).where(models.Ingredient.user_id == ctx.account_id).order_by(models.Ingredient.name)
    )
    return [
        schemas.AssistantIngredient(
            id=i.id, name=i.name, unit=i.unit, unit_cost=i.unit_cost,
            yield_percentage=i.yield_percentage if i.yield_percentage is not None else 100.0,
        )
        for i in rows.scalars().all()
    ]


@router.post("/ingredientes", response_model=schemas.AssistantIngredientResult)
async def find_or_create_ingredient(
    data: schemas.AssistantIngredientInput, ctx: AssistantContext = Depends(get_full_context)
):
    """Devolve o ingrediente de mesmo nome (sem diferenciar maiúsculas) ou cadastra um novo."""
    name = " ".join(data.name.split())
    ingredient = (await ctx.db.execute(
        select(models.Ingredient).where(
            models.Ingredient.user_id == ctx.account_id, func.lower(models.Ingredient.name) == name.lower()
        )
    )).scalar_one_or_none()
    created = ingredient is None
    if created:
        ingredient = models.Ingredient(
            user_id=ctx.account_id, name=name, unit=data.unit, unit_cost=data.unit_cost, min_stock=data.min_stock,
        )
        ctx.db.add(ingredient)
        await ctx.db.commit()
        await ctx.db.refresh(ingredient)
    return schemas.AssistantIngredientResult(
        id=ingredient.id, name=ingredient.name, unit=ingredient.unit, unit_cost=ingredient.unit_cost,
        yield_percentage=ingredient.yield_percentage if ingredient.yield_percentage is not None else 100.0,
        created=created,
    )


@router.get("/fornecedores", response_model=List[schemas.AssistantSupplier])
async def list_suppliers(ctx: AssistantContext = Depends(get_assistant_context)):
    rows = await ctx.db.execute(
        select(models.Supplier).where(models.Supplier.user_id == ctx.account_id).order_by(models.Supplier.name)
    )
    return [schemas.AssistantSupplier(id=s.id, name=s.name, cnpj=s.cnpj) for s in rows.scalars().all()]


@router.post("/fornecedores", response_model=schemas.AssistantSupplier)
async def find_or_create_supplier(
    data: schemas.AssistantSupplierInput, ctx: AssistantContext = Depends(get_full_context)
):
    """Devolve o fornecedor existente (mesmo CNPJ ou mesmo nome) ou cria um novo."""
    existing = (await ctx.db.execute(
        select(models.Supplier).where(models.Supplier.user_id == ctx.account_id)
    )).scalars().all()
    wanted_cnpj, wanted_name = _digits(data.cnpj), data.name.strip().lower()
    for s in existing:
        if (wanted_cnpj and _digits(s.cnpj) == wanted_cnpj) or s.name.strip().lower() == wanted_name:
            return schemas.AssistantSupplier(id=s.id, name=s.name, cnpj=s.cnpj, created=False)
    supplier = models.Supplier(user_id=ctx.account_id, name=data.name.strip(), cnpj=(data.cnpj or "").strip() or None)
    ctx.db.add(supplier)
    await ctx.db.commit()
    await ctx.db.refresh(supplier)
    return schemas.AssistantSupplier(id=supplier.id, name=supplier.name, cnpj=supplier.cnpj, created=True)


@router.get("/compras", response_model=List[schemas.AssistantPurchaseSummary])
async def recent_purchases(limit: int = 50, ctx: AssistantContext = Depends(get_assistant_context)):
    rows = await ctx.db.execute(
        select(models.Purchase)
        .where(models.Purchase.user_id == ctx.account_id)
        .options(selectinload(models.Purchase.items))
        .order_by(models.Purchase.date.desc(), models.Purchase.id.desc())
        .limit(max(1, min(limit, 200)))
    )
    return [
        schemas.AssistantPurchaseSummary(
            id=p.id, date=p.date, supplier=p.supplier, document=p.document,
            total=sum(i.total_price for i in p.items) + (p.tax or 0.0) + (p.freight or 0.0),
        )
        for p in rows.scalars().all()
    ]


@router.post("/compras", response_model=schemas.PurchaseResponse, status_code=201)
async def create_purchase(data: schemas.PurchaseCreate, ctx: AssistantContext = Depends(get_full_context)):
    purchase_id = await create_purchase_record(ctx.db, ctx.account_id, data)
    result = await ctx.db.execute(
        select(models.Purchase)
        .where(models.Purchase.id == purchase_id)
        .options(
            selectinload(models.Purchase.items).selectinload(models.PurchaseItem.ingredient),
            selectinload(models.Purchase.supplier_entity),
        )
    )
    return purchase_to_response(result.scalar_one())


def _alias_response(a: models.PurchaseAlias) -> schemas.AliasResponse:
    return schemas.AliasResponse(
        id=a.id, supplier_id=a.supplier_id, note_text=a.note_text, ingredient_id=a.ingredient_id,
        ingredient_name=a.ingredient.name, ingredient_unit=a.ingredient.unit, factor=a.factor,
        note_unit=a.note_unit, comment=a.comment,
    )


@router.get("/vinculos", response_model=List[schemas.AliasResponse])
async def list_aliases(supplier_id: Optional[int] = None, ctx: AssistantContext = Depends(get_assistant_context)):
    query = (
        select(models.PurchaseAlias)
        .where(models.PurchaseAlias.user_id == ctx.account_id)
        .options(selectinload(models.PurchaseAlias.ingredient))
        .order_by(models.PurchaseAlias.supplier_id, models.PurchaseAlias.note_text)
    )
    if supplier_id is not None:
        query = query.where(models.PurchaseAlias.supplier_id == supplier_id)
    return [_alias_response(a) for a in (await ctx.db.execute(query)).scalars().all()]


@router.put("/vinculos", response_model=schemas.AliasResponse)
async def upsert_alias(data: schemas.AliasInput, ctx: AssistantContext = Depends(get_full_context)):
    db = ctx.db
    supplier = (await db.execute(
        select(models.Supplier).where(models.Supplier.id == data.supplier_id, models.Supplier.user_id == ctx.account_id)
    )).scalar_one_or_none()
    ingredient = (await db.execute(
        select(models.Ingredient).where(
            models.Ingredient.id == data.ingredient_id, models.Ingredient.user_id == ctx.account_id
        )
    )).scalar_one_or_none()
    if not supplier or not ingredient:
        raise HTTPException(404, "Fornecedor ou ingrediente não encontrado")

    note_text = _norm_text(data.note_text)
    alias = (await db.execute(
        select(models.PurchaseAlias).where(
            models.PurchaseAlias.user_id == ctx.account_id,
            models.PurchaseAlias.supplier_id == supplier.id,
            models.PurchaseAlias.note_text == note_text,
        )
    )).scalar_one_or_none()
    now = datetime.utcnow()
    if alias:
        alias.ingredient_id, alias.factor, alias.note_unit, alias.comment, alias.updated_at = (
            ingredient.id, data.factor, data.note_unit, data.comment, now,
        )
    else:
        alias = models.PurchaseAlias(
            user_id=ctx.account_id, supplier_id=supplier.id, note_text=note_text, ingredient_id=ingredient.id,
            factor=data.factor, note_unit=data.note_unit, comment=data.comment, created_at=now, updated_at=now,
        )
        db.add(alias)
    await db.commit()
    alias = (await db.execute(
        select(models.PurchaseAlias).where(models.PurchaseAlias.id == alias.id)
        .options(selectinload(models.PurchaseAlias.ingredient))
    )).scalar_one()
    return _alias_response(alias)


@router.delete("/vinculos/{alias_id}", status_code=204)
async def delete_alias(alias_id: int, ctx: AssistantContext = Depends(get_full_context)):
    alias = (await ctx.db.execute(
        select(models.PurchaseAlias).where(
            models.PurchaseAlias.id == alias_id, models.PurchaseAlias.user_id == ctx.account_id
        )
    )).scalar_one_or_none()
    if not alias:
        raise HTTPException(404, "Vínculo não encontrado")
    await ctx.db.delete(alias)
    await ctx.db.commit()

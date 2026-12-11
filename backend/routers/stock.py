from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List
from datetime import date, datetime, timedelta, timezone

from database import get_db
from auth import get_current_user
from routers.purchases import convert_to_base
from routers.recipes import _eager_options, build_response
import models
import schemas

router = APIRouter()


def _to_response(stock: models.Stock) -> schemas.StockResponse:
    return schemas.StockResponse(
        id=stock.id,
        ingredient_id=stock.ingredient_id,
        ingredient_name=stock.ingredient.name if stock.ingredient else '',
        unit=stock.ingredient.unit if stock.ingredient else '',
        quantity=stock.quantity,
        min_stock=stock.ingredient.min_stock if stock.ingredient else 0.0,
        updated_at=stock.updated_at,
    )


@router.get("/", response_model=List[schemas.StockResponse])
async def list_stock(
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    ing_result = await db.execute(
        select(models.Ingredient)
        .where(models.Ingredient.user_id == current_user.account_id)
        .order_by(models.Ingredient.name)
    )
    ingredients = ing_result.scalars().all()

    stock_result = await db.execute(
        select(models.Stock)
        .where(models.Stock.user_id == current_user.account_id)
    )
    stock_by_ing = {s.ingredient_id: s for s in stock_result.scalars().all()}

    return [
        schemas.StockResponse(
            id=stock_by_ing[ing.id].id if ing.id in stock_by_ing else None,
            ingredient_id=ing.id,
            ingredient_name=ing.name,
            unit=ing.unit,
            quantity=stock_by_ing[ing.id].quantity if ing.id in stock_by_ing else 0.0,
            min_stock=ing.min_stock or 0.0,
            updated_at=stock_by_ing[ing.id].updated_at if ing.id in stock_by_ing else None,
        )
        for ing in ingredients
    ]


def _today() -> date:
    return datetime.now(timezone(timedelta(hours=-4))).date()  # Manaus, sem horário de verão


async def _purchase_lots(db: AsyncSession, account: int, ingredients: dict) -> dict:
    """Compras de cada ingrediente, da mais nova para a mais antiga: (data, quantidade na unidade do item, custo)."""
    if not ingredients:
        return {}
    P, I = models.Purchase, models.PurchaseItem
    rows = await db.execute(
        select(P.date, I.ingredient_id, I.quantity, I.unit, I.total_price, I.allocated_extra)
        .join(P, I.purchase_id == P.id)
        .where(P.user_id == account, I.ingredient_id.in_(list(ingredients)))
        .order_by(P.date.desc(), P.id.desc(), I.id.desc())
    )
    lots: dict = {}
    for when, ingredient_id, quantity, unit, price, extra in rows.all():
        base = convert_to_base(quantity, unit, ingredients[ingredient_id].unit)
        if base > 0:
            lots.setdefault(ingredient_id, []).append((when, base, (price + (extra or 0.0)) / base))
    return lots


@router.get("/valor", response_model=schemas.StockValueResponse)
async def stock_value(
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Valor do estoque pelo método PEPS: o que sobrou é das compras mais novas."""
    account = current_user.account_id
    ing_rows = await db.execute(
        select(models.Stock.quantity, models.Ingredient)
        .join(models.Ingredient, models.Stock.ingredient_id == models.Ingredient.id)
        .where(models.Stock.user_id == account, models.Stock.quantity > 0)
    )
    quantities, ingredients = {}, {}
    for quantity, ingredient in ing_rows.all():
        quantities[ingredient.id], ingredients[ingredient.id] = quantity, ingredient
    lots = await _purchase_lots(db, account, ingredients)

    C, CI = models.InventoryCount, models.InventoryCountItem
    counted = await db.execute(
        select(CI.ingredient_id, CI.recipe_id, func.max(C.count_date))
        .join(C, CI.count_id == C.id).where(C.user_id == account)
        .group_by(CI.ingredient_id, CI.recipe_id)
    )
    counted_ing, counted_rec = {}, {}
    for ingredient_id, recipe_id, when in counted.all():
        if ingredient_id is not None:
            counted_ing[ingredient_id] = when
        else:
            counted_rec[recipe_id] = when

    items: list[schemas.StockValueItem] = []
    for ingredient_id, ingredient in ingredients.items():
        quantity = quantities[ingredient_id]
        remaining, value, oldest = quantity, 0.0, None
        own = lots.get(ingredient_id, [])
        for when, lot_quantity, cost in own:
            if remaining <= 1e-9:
                break
            take = min(remaining, lot_quantity)
            value, remaining, oldest = value + take * cost, remaining - take, when
        estimated = max(remaining, 0.0) if remaining > 1e-9 else 0.0
        if estimated:  # sem compra que cubra: preço mais antigo conhecido, ou o custo do cadastro
            value += estimated * (own[-1][2] if own else ingredient.unit_cost)
        items.append(schemas.StockValueItem(
            type="ingrediente", id=ingredient_id, name=ingredient.name, unit=ingredient.unit,
            quantity=quantity, value=round(value, 2), unit_value=value / quantity,
            oldest_date=oldest, estimated_quantity=estimated, last_count_date=counted_ing.get(ingredient_id),
        ))

    # Produção própria em estoque: pelo custo da ficha técnica, por unidade de rendimento
    rec_stock = dict((await db.execute(
        select(models.RecipeStock.recipe_id, models.RecipeStock.quantity)
        .where(models.RecipeStock.user_id == account, models.RecipeStock.quantity > 0)
    )).all())
    if rec_stock:
        recipes = await db.execute(
            select(models.Recipe)
            .where(models.Recipe.id.in_(list(rec_stock)), models.Recipe.user_id == account)
            .options(*_eager_options())
        )
        for recipe in recipes.scalars().all():
            quantity = rec_stock[recipe.id]
            total = build_response(recipe).total_cost
            cost = total / recipe.yield_portions if recipe.yield_portions > 0 else 0.0
            items.append(schemas.StockValueItem(
                type="receita", id=recipe.id, name=recipe.name, unit=recipe.stock_unit or "porção",
                quantity=quantity, value=round(quantity * cost, 2), unit_value=cost,
                last_count_date=counted_rec.get(recipe.id),
            ))

    items.sort(key=lambda i: (-i.value, i.name))
    ingredients_total = round(sum(i.value for i in items if i.type == "ingrediente"), 2)
    recipes_total = round(sum(i.value for i in items if i.type == "receita"), 2)
    dates = [*counted_ing.values(), *counted_rec.values()]
    return schemas.StockValueResponse(
        total=round(ingredients_total + recipes_total, 2),
        ingredients_total=ingredients_total,
        recipes_total=recipes_total,
        last_count_date=max(dates) if dates else None,
        never_counted=sum(1 for i in items if i.last_count_date is None),
        items=items,
    )


# /movimentacoes/ must be before /{ingredient_id} to avoid routing conflicts
@router.get("/movimentacoes/{ingredient_id}", response_model=List[schemas.StockMovementResponse])
async def list_movements(
    ingredient_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    result = await db.execute(
        select(models.StockMovement)
        .where(
            models.StockMovement.user_id == current_user.account_id,
            models.StockMovement.ingredient_id == ingredient_id,
        )
        .options(selectinload(models.StockMovement.ingredient))
        .order_by(models.StockMovement.created_at.desc())
    )
    movements = result.scalars().all()
    return [
        schemas.StockMovementResponse(
            id=m.id,
            type=m.type,
            quantity=m.quantity,
            reason=m.reason,
            notes=m.notes,
            created_at=m.created_at,
            ingredient_name=m.ingredient.name if m.ingredient else '',
        )
        for m in movements
    ]


@router.put("/{ingredient_id}", response_model=schemas.StockResponse)
async def adjust_stock(
    ingredient_id: int,
    data: schemas.StockAdjustInput,
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    stock_result = await db.execute(
        select(models.Stock)
        .where(
            models.Stock.user_id == current_user.account_id,
            models.Stock.ingredient_id == ingredient_id,
        )
    )
    stock = stock_result.scalar_one_or_none()

    if not stock:
        ing_result = await db.execute(
            select(models.Ingredient).where(
                models.Ingredient.id == ingredient_id,
                models.Ingredient.user_id == current_user.account_id,
            )
        )
        if not ing_result.scalar_one_or_none():
            raise HTTPException(404, "Ingrediente não encontrado")
        stock = models.Stock(
            user_id=current_user.account_id,
            ingredient_id=ingredient_id,
            quantity=data.quantity,
            updated_at=datetime.utcnow(),
        )
        db.add(stock)
    else:
        stock.quantity = data.quantity
        stock.updated_at = datetime.utcnow()

    movement = models.StockMovement(
        user_id=current_user.account_id,
        ingredient_id=ingredient_id,
        type='ajuste',
        quantity=data.quantity,
        reason='ajuste_manual',
        notes=data.notes,
    )
    db.add(movement)
    await db.commit()

    result = await db.execute(
        select(models.Stock)
        .where(
            models.Stock.user_id == current_user.account_id,
            models.Stock.ingredient_id == ingredient_id,
        )
        .options(selectinload(models.Stock.ingredient))
    )
    return _to_response(result.scalar_one())


def _fmt_qty(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".").replace(".", ",") or "0"


@router.post("/inventario", response_model=schemas.InventoryResponse)
async def save_inventory(
    data: schemas.InventoryInput,
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Contagem física: define a quantidade de vários itens de uma vez, tudo ou nada.

    A contagem vale para o começo do dia informado: compras com essa data ou
    posterior ainda não estavam contadas e somam ao número digitado.
    """
    keys = [(i.type, i.id) for i in data.items]
    if len(set(keys)) != len(keys):
        raise HTTPException(400, "Há itens repetidos no inventário")

    ing_ids = [i.id for i in data.items if i.type == "ingrediente"]
    rec_ids = [i.id for i in data.items if i.type == "receita"]
    account = current_user.account_id

    ingredients, stocks, recipes, recipe_stocks = {}, {}, {}, {}
    if ing_ids:
        rows = await db.execute(
            select(models.Ingredient).where(models.Ingredient.id.in_(ing_ids), models.Ingredient.user_id == account)
        )
        ingredients = {r.id: r for r in rows.scalars().all()}
        rows = await db.execute(
            select(models.Stock).where(models.Stock.user_id == account, models.Stock.ingredient_id.in_(ing_ids))
        )
        stocks = {r.ingredient_id: r for r in rows.scalars().all()}
    if rec_ids:
        rows = await db.execute(
            select(models.Recipe).where(models.Recipe.id.in_(rec_ids), models.Recipe.user_id == account)
        )
        recipes = {r.id: r for r in rows.scalars().all()}
        rows = await db.execute(
            select(models.RecipeStock).where(models.RecipeStock.user_id == account, models.RecipeStock.recipe_id.in_(rec_ids))
        )
        recipe_stocks = {r.recipe_id: r for r in rows.scalars().all()}

    for i in ing_ids:
        if i not in ingredients:
            raise HTTPException(404, f"Ingrediente ID {i} não encontrado")
    for i in rec_ids:
        if i not in recipes:
            raise HTTPException(404, f"Receita ID {i} não encontrada")

    count_date = data.count_date or _today()
    if count_date > _today():
        raise HTTPException(400, "A data da contagem não pode ser no futuro")

    C, CI = models.InventoryCount, models.InventoryCountItem
    for column, ids, names in ((CI.ingredient_id, ing_ids, ingredients), (CI.recipe_id, rec_ids, recipes)):
        if not ids:
            continue
        later = (await db.execute(
            select(column, C.count_date).join(C, CI.count_id == C.id)
            .where(C.user_id == account, column.in_(ids), C.count_date > count_date).limit(1)
        )).first()
        if later:
            raise HTTPException(409, f"{names[later[0]].name} já tem contagem mais recente, de {later[1]:%d/%m/%Y}")

    # Um registro por dia: contar em partes completa a mesma contagem
    count = (await db.execute(
        select(C).where(C.user_id == account, C.count_date == count_date)
    )).scalar_one_or_none()
    if not count:
        count = C(user_id=account, count_date=count_date, notes=data.notes)
        db.add(count)
        await db.flush()
    saved = {
        (row.ingredient_id, row.recipe_id): row
        for row in (await db.execute(select(CI).where(CI.count_id == count.id))).scalars().all()
    }

    bought: dict = {}
    if ing_ids:
        P, PI = models.Purchase, models.PurchaseItem
        rows = await db.execute(
            select(PI.ingredient_id, PI.quantity, PI.unit).join(P, PI.purchase_id == P.id)
            .where(P.user_id == account, PI.ingredient_id.in_(ing_ids), P.date >= count_date)
        )
        for ingredient_id, quantity, unit in rows.all():
            base = convert_to_base(quantity, unit, ingredients[ingredient_id].unit)
            bought[ingredient_id] = bought.get(ingredient_id, 0.0) + base

    now = datetime.utcnow()
    changes: list[schemas.InventoryChange] = []
    unchanged = 0
    for item in data.items:
        is_ing = item.type == "ingrediente"
        current = (stocks if is_ing else recipe_stocks).get(item.id)
        before = current.quantity if current else 0.0

        key = (item.id, None) if is_ing else (None, item.id)
        if key in saved:
            saved[key].quantity = item.quantity
        else:
            db.add(CI(count_id=count.id, ingredient_id=key[0], recipe_id=key[1], quantity=item.quantity))

        after_count = bought.get(item.id, 0.0) if is_ing else 0.0
        target = item.quantity + after_count
        if round(target, 6) == round(before, 6):
            unchanged += 1
            continue

        note = f"Inventário: {_fmt_qty(before)} → {_fmt_qty(item.quantity)}"
        if after_count:
            note += f" (+ {_fmt_qty(after_count)} comprado desde {count_date:%d/%m})"
        if data.notes:
            note += f" · {data.notes}"
        if is_ing:
            if current:
                current.quantity, current.updated_at = target, now
            else:
                db.add(models.Stock(user_id=account, ingredient_id=item.id, quantity=target, updated_at=now))
            db.add(models.StockMovement(
                user_id=account, ingredient_id=item.id, type="ajuste",
                quantity=target, reason="inventario", notes=note,
            ))
            obj, unit = ingredients[item.id], ingredients[item.id].unit
        else:
            if current:
                current.quantity, current.updated_at = target, now
            else:
                db.add(models.RecipeStock(user_id=account, recipe_id=item.id, quantity=target, updated_at=now))
            db.add(models.RecipeStockMovement(
                user_id=account, recipe_id=item.id, type="ajuste",
                quantity=target, reason="inventario", notes=note,
            ))
            obj, unit = recipes[item.id], recipes[item.id].stock_unit or "porção"
        changes.append(schemas.InventoryChange(
            type=item.type, id=item.id, name=obj.name, unit=unit, before=before, after=item.quantity, purchased_after=after_count,
        ))

    await db.commit()
    return schemas.InventoryResponse(
        updated=len(changes), unchanged=unchanged, count_date=count_date, changes=changes,
    )


def _to_recipe_response(stock: models.RecipeStock) -> schemas.RecipeStockResponse:
    return schemas.RecipeStockResponse(
        id=stock.id,
        recipe_id=stock.recipe_id,
        recipe_name=stock.recipe.name if stock.recipe else '',
        unit=stock.recipe.stock_unit if stock.recipe else 'porção',
        quantity=stock.quantity,
        min_stock=(stock.recipe.min_stock or 0.0) if stock.recipe else 0.0,
        updated_at=stock.updated_at,
    )


@router.get("/receitas/", response_model=List[schemas.RecipeStockResponse])
async def list_recipe_stock(
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    recipe_result = await db.execute(
        select(models.Recipe)
        .where(models.Recipe.user_id == current_user.account_id)
        .order_by(models.Recipe.name)
    )
    recipes = recipe_result.scalars().all()

    stock_result = await db.execute(
        select(models.RecipeStock)
        .where(models.RecipeStock.user_id == current_user.account_id)
    )
    stock_by_recipe = {s.recipe_id: s for s in stock_result.scalars().all()}

    return [
        schemas.RecipeStockResponse(
            id=stock_by_recipe[r.id].id if r.id in stock_by_recipe else None,
            recipe_id=r.id,
            recipe_name=r.name,
            unit=r.stock_unit or 'porção',
            quantity=stock_by_recipe[r.id].quantity if r.id in stock_by_recipe else 0.0,
            min_stock=r.min_stock or 0.0,
            updated_at=stock_by_recipe[r.id].updated_at if r.id in stock_by_recipe else None,
        )
        for r in recipes
    ]


# /receitas/movimentacoes/ must be before /receitas/{recipe_id} to avoid routing conflicts
@router.get("/receitas/movimentacoes/{recipe_id}", response_model=List[schemas.RecipeStockMovementResponse])
async def list_recipe_movements(
    recipe_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    result = await db.execute(
        select(models.RecipeStockMovement)
        .where(
            models.RecipeStockMovement.user_id == current_user.account_id,
            models.RecipeStockMovement.recipe_id == recipe_id,
        )
        .options(selectinload(models.RecipeStockMovement.recipe))
        .order_by(models.RecipeStockMovement.created_at.desc())
    )
    movements = result.scalars().all()
    return [
        schemas.RecipeStockMovementResponse(
            id=m.id,
            type=m.type,
            quantity=m.quantity,
            reason=m.reason,
            notes=m.notes,
            created_at=m.created_at,
            recipe_name=m.recipe.name if m.recipe else '',
        )
        for m in movements
    ]


@router.put("/receitas/{recipe_id}", response_model=schemas.RecipeStockResponse)
async def adjust_recipe_stock(
    recipe_id: int,
    data: schemas.StockAdjustInput,
    db: AsyncSession = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    stock_result = await db.execute(
        select(models.RecipeStock)
        .where(
            models.RecipeStock.user_id == current_user.account_id,
            models.RecipeStock.recipe_id == recipe_id,
        )
    )
    stock = stock_result.scalar_one_or_none()

    if not stock:
        recipe_result = await db.execute(
            select(models.Recipe).where(
                models.Recipe.id == recipe_id,
                models.Recipe.user_id == current_user.account_id,
            )
        )
        if not recipe_result.scalar_one_or_none():
            raise HTTPException(404, "Receita não encontrada")
        stock = models.RecipeStock(
            user_id=current_user.account_id,
            recipe_id=recipe_id,
            quantity=data.quantity,
            updated_at=datetime.utcnow(),
        )
        db.add(stock)
    else:
        stock.quantity = data.quantity
        stock.updated_at = datetime.utcnow()

    movement = models.RecipeStockMovement(
        user_id=current_user.account_id,
        recipe_id=recipe_id,
        type='ajuste',
        quantity=data.quantity,
        reason='ajuste_manual',
        notes=data.notes,
    )
    db.add(movement)
    await db.commit()

    result = await db.execute(
        select(models.RecipeStock)
        .where(
            models.RecipeStock.user_id == current_user.account_id,
            models.RecipeStock.recipe_id == recipe_id,
        )
        .options(selectinload(models.RecipeStock.recipe))
    )
    return _to_recipe_response(result.scalar_one())

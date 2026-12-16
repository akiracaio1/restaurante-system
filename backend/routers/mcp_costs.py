"""Conector MCP (HTTP, sem sessão) para consultar custos, fichas técnicas e CMV.

Somente leitura: só aceita a chave 'só consulta de custos' (cabeçalho X-API-Key) e cada
requisição roda numa transação READ ONLY. Não expõe fornecedores, compras, notas nem usuários.
Os valores saem do mesmo cálculo das telas (Ingredient.real_unit_cost e build_response).
"""
import unicodedata
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from routers.assistant import AssistantContext, get_cost_context
from routers.mcp import PROTOCOLS, _object, _text
from routers.recipes import _eager_options, build_response
import models

router = APIRouter()

CMV_BAIXO = 10.0
CMV_ALTO = 45.0

_READ_ONLY = {"readOnlyHint": True}
_BUSCA = {"busca": {"type": "string", "description": "Parte do nome, sem diferenciar acentos"}}
_CATEGORIA = {"categoria": {"type": "string", "description": "Categoria exata, como em listar_produtos"}}

TOOLS = [
    {
        "name": "listar_ingredientes",
        "description": "Ingredientes com unidade de estoque, custo de compra por unidade, rendimento (%), "
                       "custo real por unidade (com rendimento e processamento) e em quantas fichas entram.",
        "inputSchema": _object({**_BUSCA, "somente_sem_custo": {"type": "boolean"}}, []),
        "annotations": _READ_ONLY,
    },
    {
        "name": "listar_produtos",
        "description": "Produtos (receitas) com categoria, preço de venda, rendimento e uso como sub-receita; "
                       "traz também as categorias e os canais de venda.",
        "inputSchema": _object({**_BUSCA, **_CATEGORIA}, []),
        "annotations": _READ_ONLY,
    },
    {
        "name": "ver_ficha_tecnica",
        "description": "Ficha técnica de um produto: ingredientes, quantidades, custos, sub-receitas abertas, "
                       "custo total, custo por porção e CMV.",
        "inputSchema": _object(
            {"produto_id": {"type": "integer", "description": "id em listar_produtos"}}, ["produto_id"]
        ),
        "annotations": _READ_ONLY,
    },
    {
        "name": "consultar_cmv",
        "description": "Custo por porção, preço, CMV (%) e margem por produto, do maior CMV para o menor. "
                       "Produto com cadastro incompleto vem sem CMV e com o motivo.",
        "inputSchema": _object(
            {**_CATEGORIA, "cmv_acima_de": {"type": "number", "description": "Só produtos com CMV maior que este"}},
            [],
        ),
        "annotations": _READ_ONLY,
    },
    {
        "name": "diagnosticar_fichas",
        "description": "Fichas incompletas (com o motivo), ingredientes sem custo e CMV suspeito "
                       f"(padrão: abaixo de {CMV_BAIXO:g}% ou acima de {CMV_ALTO:g}%).",
        "inputSchema": _object({"cmv_minimo": {"type": "number"}, "cmv_maximo": {"type": "number"}}, []),
        "annotations": _READ_ONLY,
    },
]


def _plain(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value.lower()) if unicodedata.category(c) != "Mn")


def _matches(name: str, term: Optional[str]) -> bool:
    return not term or _plain(term) in _plain(name)


async def _ingredients(ctx: AssistantContext) -> list:
    rows = await ctx.db.execute(
        select(models.Ingredient).where(models.Ingredient.user_id == ctx.account_id).order_by(models.Ingredient.name)
    )
    return list(rows.scalars().all())


async def _recipes(ctx: AssistantContext) -> list:
    rows = await ctx.db.execute(
        select(models.Recipe)
        .where(models.Recipe.user_id == ctx.account_id)
        .options(
            *_eager_options(),
            # só para detectar sub-receita dentro de sub-receita, que o cálculo não soma
            selectinload(models.Recipe.sub_recipes)
            .selectinload(models.RecipeSubRecipe.sub_recipe)
            .selectinload(models.Recipe.sub_recipes),
        )
        .order_by(models.Recipe.name)
    )
    return list(rows.scalars().all())


def _usage(recipes: list) -> dict:
    """ingredient_id -> ids das receitas que o usam (na ficha ou em extras de canal)."""
    used: dict = {}
    for r in recipes:
        items = list(r.recipe_ingredients)
        items += [e for cp in r.channel_prices for e in cp.extra_ingredients]
        for item in items:
            used.setdefault(item.ingredient_id, set()).add(r.id)
    return used


def _line_problems(lines, where: str = "") -> list:
    found = []
    for line in lines:
        i = line.ingredient
        if i.unit_cost is None or i.unit_cost <= 0:
            found.append(f"ingrediente sem custo{where}: {i.name}")
        if i.yield_total <= 0:
            found.append(f"ingrediente com rendimento zerado{where}: {i.name}")
        if line.quantity is None or line.quantity <= 0:
            found.append(f"quantidade zerada{where}: {i.name}")
    return found


def _problems(recipe: models.Recipe) -> list:
    """Motivos pelos quais o custo ou o CMV do produto não é confiável."""
    found = []
    if not recipe.recipe_ingredients and not recipe.sub_recipes:
        found.append("ficha sem itens")
    if recipe.sale_price is None or recipe.sale_price <= 0:
        found.append("sem preço de venda")
    if recipe.yield_portions is None or recipe.yield_portions <= 0:
        found.append("rendimento da receita zerado")
    found += _line_problems(recipe.recipe_ingredients)
    for entry in recipe.sub_recipes:
        sub = entry.sub_recipe
        where = f" na sub-receita {sub.name}"
        if not sub.recipe_ingredients and not sub.sub_recipes:
            found.append(f"sub-receita sem itens: {sub.name}")
        if sub.yield_portions is None or sub.yield_portions <= 0:
            found.append(f"rendimento zerado{where}")
        if sub.sub_recipes:
            found.append(f"sub-receita dentro de sub-receita (custo não somado): {sub.name}")
        if entry.portions is None or entry.portions <= 0:
            found.append(f"porções zeradas da sub-receita: {sub.name}")
        found += _line_problems(sub.recipe_ingredients, where)
    return found


def _figures(recipe: models.Recipe) -> dict:
    data = build_response(recipe)
    problems = _problems(recipe)
    portions = recipe.yield_portions or 0
    cost = round(data.total_cost / portions, 4) if portions > 0 else None
    ok = not problems
    channels = []
    for cp, shown in zip(recipe.channel_prices, data.channel_prices):
        channel_problems = _line_problems(cp.extra_ingredients, " nos extras do canal")
        if shown.sale_price <= 0:
            channel_problems.append("sem preço neste canal")
        channels.append({
            "canal": shown.channel_name,
            "preco_venda": shown.sale_price,
            "taxa_percentual": shown.fee_percent,
            "custo_fixo": shown.fixed_cost,
            "custo_total": shown.total_cost,
            "cmv_percentual": shown.cmv_percent if ok and not channel_problems else None,
            **({"motivos": channel_problems} if channel_problems else {}),
        })
    return {
        "produto_id": data.id,
        "nome": data.name,
        "categoria": data.category,
        "preco_venda": data.sale_price,
        "custo_total_da_receita": data.total_cost,
        "rendimento_porcoes": portions,
        "custo_por_porcao": cost,
        "cmv_percentual": data.cmv_percent if ok else None,
        "margem_por_porcao": round(data.sale_price - cost, 4) if ok else None,
        "motivos": problems,
        "canais": channels,
    }


def _number(args: dict, name: str, default: Optional[float] = None) -> Optional[float]:
    value = args.get(name)
    return default if value is None else float(value)


async def _run(name: str, args: dict, ctx: AssistantContext) -> Any:
    if name == "listar_ingredientes":
        used = _usage(await _recipes(ctx))
        rows = []
        for i in await _ingredients(ctx):
            no_cost = i.unit_cost is None or i.unit_cost <= 0
            if not _matches(i.name, args.get("busca")) or (args.get("somente_sem_custo") and not no_cost):
                continue
            rows.append({
                "id": i.id,
                "nome": i.name,
                "unidade": i.unit,
                "estado_na_ficha": i.prep_state,
                "custo_por_unidade": i.unit_cost,
                "rendimento_percentual": round(i.yield_total, 2),
                "custo_real_por_unidade": round(i.real_unit_cost, 6),
                "sem_custo": no_cost,
                "usado_em_fichas": len(used.get(i.id, ())),
            })
        return {"total": len(rows), "ingredientes": rows}

    if name == "listar_produtos":
        recipes = await _recipes(ctx)
        as_component: dict = {}
        for r in recipes:
            for entry in r.sub_recipes:
                as_component.setdefault(entry.sub_recipe_id, set()).add(r.id)
        rows = [
            {
                "id": r.id,
                "nome": r.name,
                "categoria": r.category,
                "preco_venda": r.sale_price,
                "rendimento_porcoes": r.yield_portions,
                "unidade": r.stock_unit or "porção",
                "usado_como_sub_receita_em": len(as_component.get(r.id, ())),
            }
            for r in recipes
            if _matches(r.name, args.get("busca")) and args.get("categoria") in (None, "", r.category)
        ]
        channels = (await ctx.db.execute(
            select(models.SalesChannel)
            .where(models.SalesChannel.user_id == ctx.account_id)
            .order_by(models.SalesChannel.name)
        )).scalars().all()
        return {
            "total": len(rows),
            "categorias": sorted({r.category for r in recipes}),
            "canais_de_venda": [
                {"nome": c.name, "taxa_percentual": c.fee_percent, "custo_fixo": c.fixed_cost} for c in channels
            ],
            "produtos": rows,
        }

    if name == "ver_ficha_tecnica":
        wanted = int(args["produto_id"])
        recipe = next((r for r in await _recipes(ctx) if r.id == wanted), None)
        if not recipe:
            raise HTTPException(404, "Produto não encontrado")
        data = build_response(recipe)

        def line(ingredient_name, unit, quantity, unit_cost, subtotal, state):
            return {"ingrediente": ingredient_name, "unidade": unit, "quantidade": quantity, "estado": state,
                    "custo_real_por_unidade": round(unit_cost, 6), "subtotal": subtotal}

        subs = []
        for entry, shown in zip(recipe.sub_recipes, data.sub_recipes):
            sub = entry.sub_recipe
            subs.append({
                "produto_id": sub.id,
                "nome": sub.name,
                "porcoes_usadas": shown.portions,
                "custo_por_porcao": shown.cost_per_portion,
                "subtotal": shown.subtotal,
                "rendimento_da_sub_receita": sub.yield_portions,
                "ingredientes_da_sub_receita": [
                    line(ri.ingredient.name, ri.ingredient.unit, ri.quantity, ri.ingredient.real_unit_cost,
                         round(ri.ingredient.real_unit_cost * ri.quantity, 4), ri.ingredient.prep_state)
                    for ri in sub.recipe_ingredients
                ],
            })
        return {
            **_figures(recipe),
            "descricao": data.description,
            "unidade": data.stock_unit,
            "ingrediente_base_da_proporcao": data.proportion_base_ingredient_name if data.is_proportional else None,
            "ingredientes": [
                line(i.ingredient_name, i.ingredient_unit, i.quantity, i.ingredient_unit_cost, i.subtotal, i.prep_state)
                for i in data.ingredients
            ],
            "sub_receitas": subs,
        }

    if name == "consultar_cmv":
        floor = _number(args, "cmv_acima_de")
        rows = [
            _figures(r) for r in await _recipes(ctx)
            if args.get("categoria") in (None, "", r.category)
        ]
        with_cmv = sorted(
            (r for r in rows if r["cmv_percentual"] is not None and (floor is None or r["cmv_percentual"] > floor)),
            key=lambda r: -r["cmv_percentual"],
        )
        return {
            "total": len(with_cmv),
            "produtos": with_cmv,
            "sem_cmv": [
                {"produto_id": r["produto_id"], "nome": r["nome"], "motivos": r["motivos"]}
                for r in rows if r["cmv_percentual"] is None
            ],
        }

    if name == "diagnosticar_fichas":
        low, high = _number(args, "cmv_minimo", CMV_BAIXO), _number(args, "cmv_maximo", CMV_ALTO)
        recipes = await _recipes(ctx)
        used = _usage(recipes)
        figures = [_figures(r) for r in recipes]
        incomplete = [
            {"produto_id": f["produto_id"], "nome": f["nome"], "motivos": f["motivos"]}
            for f in figures if f["motivos"]
        ]
        no_cost = [
            {"id": i.id, "nome": i.name, "unidade": i.unit, "usado_em_fichas": len(used.get(i.id, ()))}
            for i in await _ingredients(ctx) if i.unit_cost is None or i.unit_cost <= 0
        ]
        suspicious = [
            {"produto_id": f["produto_id"], "nome": f["nome"], "cmv_percentual": f["cmv_percentual"],
             "preco_venda": f["preco_venda"], "faixa": "baixo" if f["cmv_percentual"] < low else "alto"}
            for f in figures
            if f["cmv_percentual"] is not None and not low <= f["cmv_percentual"] <= high
        ]
        return {
            "resumo": {
                "produtos": len(figures),
                "fichas_incompletas": len(incomplete),
                "ingredientes_sem_custo": len(no_cost),
                "cmv_suspeito": len(suspicious),
                "faixa_considerada_normal": [low, high],
            },
            "fichas_incompletas": incomplete,
            "ingredientes_sem_custo": no_cost,
            "cmv_suspeito": sorted(suspicious, key=lambda r: -r["cmv_percentual"]),
        }

    raise HTTPException(404, f"Ferramenta desconhecida: {name}")


async def _call_tool(params: dict, ctx: AssistantContext) -> dict:
    try:
        result = await _run(params.get("name"), params.get("arguments") or {}, ctx)
        return {"content": [_text(result)], "isError": False}
    except HTTPException as e:
        message = str(e.detail)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        message = f"Argumento faltando ou inválido: {e}"
    return {"content": [_text(message)], "isError": True}


@router.post("")
async def mcp_costs(request: Request, ctx: AssistantContext = Depends(get_cost_context)):
    try:
        message = await request.json()
        method = message.get("method")
    except (ValueError, AttributeError):
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON inválido"}}, status_code=400
        )
    if "id" not in message or method is None:  # notificação ou resposta do cliente
        return Response(status_code=202)

    params = message.get("params") or {}
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    if method == "initialize":
        asked = params.get("protocolVersion")
        reply["result"] = {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "restaurantepro-custos", "version": "1.0.0"},
        }
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": TOOLS}
    elif method == "tools/call":
        reply["result"] = await _call_tool(params, ctx)
    else:
        reply["error"] = {"code": -32601, "message": f"Método não suportado: {method}"}
    return JSONResponse(reply)

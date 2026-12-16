"""Conector MCP de custos e CMV: somente leitura, com chave própria. Dados fictícios."""
import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

TOOL_NAMES = [
    "listar_ingredientes", "listar_produtos", "ver_ficha_tecnica", "consultar_cmv", "diagnosticar_fichas",
]


async def _new_key(world, scope, who="owner"):
    c, auth = world.client, world.auth(who)
    for k in (await c.get("/api/chaves/", headers=auth)).json():
        if k["active"] and k["name"].startswith("custos-teste"):
            await c.delete(f"/api/chaves/{k['id']}", headers=auth)
    r = await c.post("/api/chaves/", json={"name": f"custos-teste-{scope}", "scope": scope}, headers=auth)
    assert r.status_code == 201, r.text
    return {"X-API-Key": r.json()["key"]}


async def _revoke_all(world, who="owner"):
    c, auth = world.client, world.auth(who)
    for k in (await c.get("/api/chaves/", headers=auth)).json():
        if k["active"]:
            await c.delete(f"/api/chaves/{k['id']}", headers=auth)


async def _rpc(client, key, method, params=None, path="/api/mcp/custos"):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return await client.post(path, json=body, headers=key)


async def _tool(client, key, name, **args):
    r = await _rpc(client, key, "tools/call", {"name": name, "arguments": args})
    assert r.status_code == 200, r.text
    return r.json()["result"]


async def _data(client, key, name, **args):
    result = await _tool(client, key, name, **args)
    assert not result["isError"], result
    return json.loads(result["content"][0]["text"])


async def _post(world, path, body, who="owner"):
    r = await world.client.post(path, json=body, headers=world.auth(who))
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
async def kitchen(world):
    """Cria uma vez: ingredientes, sub-receita, produtos completos e incompletos e um canal."""
    if "kitchen" not in world.ids:
        await _revoke_all(world)
        ing = lambda name, cost, **kw: _post(
            world, "/api/ingredientes/", {"name": name, "unit": "g", "unit_cost": cost, **kw})
        flour = await ing("MCPC Farinha", 0.01, yield_percentage=50)  # custo real 0,02/g
        free = await ing("MCPC Adesivo", 0.0)

        def recipe(name, price, portions, items, category="MCPC"):
            return _post(world, "/api/receitas/", {
                "name": name, "category": category, "sale_price": price, "yield_portions": portions,
                "ingredients": [{"ingredient_id": i["id"], "quantity": q} for i, q in items],
            })

        dough = await recipe("MCPC Massa", 3.0, 4, [(flour, 100)])            # 2,00 / 4 = 0,50
        pastry = await recipe("MCPC Pastel", 10.0, 2, [(flour, 50)])          # 1,00 + 2 x 0,50 = 2,00
        await _post(world, f"/api/receitas/{pastry['id']}/sub-receitas", {"sub_recipe_id": dough["id"], "portions": 2})
        sticker = await recipe("MCPC Com adesivo", 8.0, 1, [(flour, 10), (free, 1)])
        unpriced = await recipe("MCPC Sem preco", 0.0, 1, [(flour, 10)])
        empty = await recipe("MCPC Vazia", 5.0, 1, [])
        combo = await recipe("MCPC Combo", 20.0, 1, [])
        await _post(world, f"/api/receitas/{combo['id']}/sub-receitas", {"sub_recipe_id": pastry["id"], "portions": 1})

        channel = await _post(world, "/api/canais/", {"name": "MCPC App", "fee_percent": 20, "fixed_cost": 0})
        r = await world.client.put(
            f"/api/receitas/{pastry['id']}/canais/{channel['id']}",
            json={"sale_price": 12.0, "extra_ingredients": []}, headers=world.auth("owner"),
        )
        assert r.status_code == 200, r.text
        world.ids["kitchen"] = {
            "flour": flour["id"], "free": free["id"], "dough": dough["id"], "pastry": pastry["id"],
            "sticker": sticker["id"], "unpriced": unpriced["id"], "empty": empty["id"], "combo": combo["id"],
        }
    return world.ids["kitchen"]


async def test_only_the_cost_key_enters_and_it_enters_nowhere_else(world):
    client = world.client
    await _revoke_all(world)
    assert (await _rpc(client, {}, "tools/list")).status_code == 401
    assert (await _rpc(client, world.auth("owner"), "tools/list")).status_code == 401  # login não vale
    for scope in ("propostas", "total"):
        other = await _new_key(world, scope)
        assert (await _rpc(client, other, "tools/list")).status_code == 403, scope

    key = await _new_key(world, "custos")
    init = (await _rpc(client, key, "initialize", {"protocolVersion": "2025-03-26"})).json()["result"]
    assert init["serverInfo"]["name"] == "restaurantepro-custos"
    tools = (await _rpc(client, key, "tools/list")).json()["result"]["tools"]
    assert [t["name"] for t in tools] == TOOL_NAMES
    assert all(t["annotations"]["readOnlyHint"] for t in tools)

    # em toda rota que aceita chave de acesso, a de custos é recusada
    paths = (await client.get("/openapi.json")).json()["paths"]
    checked = 0
    for path, methods in paths.items():
        if not (path.startswith("/api/assistente/") or path == "/api/mcp"):
            continue
        for method in methods:
            r = await client.request(method.upper(), path.replace("{", "").replace("}", "")
                                     .replace("note_id", "1").replace("alias_id", "1"), headers=key, json={})
            assert r.status_code == 403, f"{method.upper()} {path} -> {r.status_code}: {r.text[:120]}"
            checked += 1
    assert checked >= 12, checked

    await _revoke_all(world)
    assert (await _rpc(client, key, "tools/list")).status_code == 401  # revogada


async def test_costs_and_cmv_match_the_master_screens(world, kitchen):
    client, key = world.client, await _new_key(world, "custos")
    screen = {r["id"]: r for r in (await client.get("/api/receitas/", headers=world.auth("owner"))).json()}
    report = await _data(client, key, "consultar_cmv")
    compared = 0
    for row in report["produtos"]:
        master = screen[row["produto_id"]]
        assert row["cmv_percentual"] == master["cmv_percent"], row["nome"]
        assert row["custo_total_da_receita"] == master["total_cost"], row["nome"]
        compared += 1
    assert compared + len(report["sem_cmv"]) == len(screen)

    pastry = next(r for r in report["produtos"] if r["produto_id"] == kitchen["pastry"])
    assert (pastry["custo_por_porcao"], pastry["cmv_percentual"], pastry["margem_por_porcao"]) == (1.0, 10.0, 9.0)
    channel = pastry["canais"][0]
    assert channel["cmv_percentual"] == screen[kitchen["pastry"]]["channel_prices"][0]["cmv_percent"]
    assert [r["cmv_percentual"] for r in report["produtos"]] == sorted(
        (r["cmv_percentual"] for r in report["produtos"]), reverse=True)

    filtered = await _data(client, key, "consultar_cmv", categoria="MCPC", cmv_acima_de=9.99)
    assert kitchen["pastry"] in [r["produto_id"] for r in filtered["produtos"]]
    assert all(r["cmv_percentual"] > 9.99 and r["categoria"] == "MCPC" for r in filtered["produtos"])


async def test_lists_and_recipe_card(world, kitchen):
    client, key = world.client, await _new_key(world, "custos")
    listed = await _data(client, key, "listar_ingredientes", busca="mcpc fari")
    assert listed["total"] == 1
    flour = listed["ingredientes"][0]
    assert (flour["rendimento_percentual"], flour["custo_real_por_unidade"]) == (50.0, 0.02)
    assert flour["usado_em_fichas"] == 4 and flour["sem_custo"] is False
    free = await _data(client, key, "listar_ingredientes", somente_sem_custo=True, busca="MCPC")
    assert [i["id"] for i in free["ingredientes"]] == [kitchen["free"]]

    products = await _data(client, key, "listar_produtos", categoria="MCPC")
    dough = next(p for p in products["produtos"] if p["id"] == kitchen["dough"])
    assert dough["usado_como_sub_receita_em"] == 1 and "MCPC" in products["categorias"]
    assert "MCPC App" in [c["nome"] for c in products["canais_de_venda"]]

    card = await _data(client, key, "ver_ficha_tecnica", produto_id=kitchen["pastry"])
    assert card["ingredientes"][0]["subtotal"] == 1.0
    sub = card["sub_receitas"][0]
    assert (sub["porcoes_usadas"], sub["custo_por_porcao"], sub["subtotal"]) == (2.0, 0.5, 1.0)
    assert sub["ingredientes_da_sub_receita"][0]["quantidade"] == 100


async def test_incomplete_cards_never_show_a_cmv(world, kitchen):
    client, key = world.client, await _new_key(world, "custos")
    found = await _data(client, key, "diagnosticar_fichas")
    why = {f["produto_id"]: " | ".join(f["motivos"]) for f in found["fichas_incompletas"]}
    assert "sem custo" in why[kitchen["sticker"]]
    assert "sem preço de venda" in why[kitchen["unpriced"]]
    assert "ficha sem itens" in why[kitchen["empty"]]
    assert "sub-receita dentro de sub-receita" in why[kitchen["combo"]]
    assert kitchen["pastry"] not in why
    assert kitchen["free"] in [i["id"] for i in found["ingredientes_sem_custo"]]
    assert not set(why) & {r["produto_id"] for r in found["cmv_suspeito"]}

    report = await _data(client, key, "consultar_cmv")
    assert set(why) == {r["produto_id"] for r in report["sem_cmv"]}
    card = await _data(client, key, "ver_ficha_tecnica", produto_id=kitchen["unpriced"])
    assert card["cmv_percentual"] is None and card["margem_por_porcao"] is None

    wide = await _data(client, key, "diagnosticar_fichas", cmv_minimo=0, cmv_maximo=100000)
    assert wide["cmv_suspeito"] == []


async def test_other_account_is_invisible_and_bad_input_is_an_error(world, kitchen):
    client = world.client
    theirs = await _post(world, "/api/receitas/", {
        "name": "MCPC Outra conta", "category": "MCPC-OUTRA", "sale_price": 9, "yield_portions": 1,
        "ingredients": [],
    }, who="other") if "theirs" not in world.ids else {"id": world.ids["theirs"]}
    world.ids["theirs"] = theirs["id"]
    key = await _new_key(world, "custos")
    products = await _data(client, key, "listar_produtos")
    assert theirs["id"] not in [p["id"] for p in products["produtos"]]
    assert "MCPC-OUTRA" not in products["categorias"]
    for bad in ({"produto_id": theirs["id"]}, {"produto_id": "abc"}, {}):
        assert (await _tool(client, key, "ver_ficha_tecnica", **bad))["isError"], bad
    assert (await _tool(client, key, "apagar_receita"))["isError"]


async def test_reading_changes_nothing_and_the_database_refuses_writes(world, kitchen):
    client, key = world.client, await _new_key(world, "custos")

    async def snapshot():
        h = world.auth("owner")
        return [(await client.get(p, headers=h)).json() for p in ("/api/ingredientes/", "/api/receitas/")]

    before = await snapshot()
    for name in TOOL_NAMES:
        args = {"produto_id": kitchen["pastry"]} if name == "ver_ficha_tecnica" else {}
        await _data(client, key, name, **args)
    assert await snapshot() == before

    # a mesma dependência que a rota usa entrega uma transação em que o banco recusa gravar
    from database import AsyncSessionLocal
    from routers.assistant import get_cost_context

    async with AsyncSessionLocal() as session:
        ctx = await get_cost_context(x_api_key=key["X-API-Key"], db=session)
        with pytest.raises(DBAPIError, match="read-only"):
            await ctx.db.execute(text("UPDATE ingredients SET unit_cost = 1 WHERE user_id = :u"),
                                 {"u": ctx.account_id})
    await _revoke_all(world)

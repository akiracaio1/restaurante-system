"""Chave de acesso do assistente: lançamento de compras com a menor permissão possível."""
import hashlib
import uuid

import asyncpg
import pytest
import pytest_asyncio

from conftest import asyncpg_dsn


def akey(k):
    return {"X-API-Key": k["key"]}


async def new_key(world, who="owner", name="Assistente de compras"):
    r = await world.client.post("/api/chaves/", headers=world.auth(who), json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


@pytest_asyncio.fixture(scope="module")
async def key(world):
    return await new_key(world)


@pytest_asyncio.fixture(scope="module")
async def supplier(world, key):
    r = await world.client.post("/api/assistente/fornecedores", headers=akey(key),
                                json={"name": "Emporio Oriental", "cnpj": "37.744.097/0001-57"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest_asyncio.fixture(scope="module")
async def ingredients(world):
    c, h = world.client, world.auth("owner")
    out = {}
    for name, unit, cost in (("Salmão limpo", "g", 0.12), ("Cream Cheese g", "g", 0.0486)):
        r = await c.post("/api/ingredientes/", headers=h, json={"name": name, "unit": unit, "unit_cost": cost})
        assert r.status_code == 201, r.text
        out[name] = r.json()["id"]
    return out


# ── A chave ──────────────────────────────────────────────────────────────────

async def test_key_is_shown_once_and_only_its_hash_is_stored(world, key):
    assert key["key"].startswith("rp_") and len(key["key"]) > 30 and key["active"] is True
    listing = await world.client.get("/api/chaves/", headers=world.auth("owner"))
    assert listing.status_code == 200
    assert key["key"] not in listing.text                      # a lista nunca devolve a chave inteira
    assert [k["key_prefix"] for k in listing.json() if k["id"] == key["id"]] == [key["key"][:11]]
    conn = await asyncpg.connect(asyncpg_dsn())
    try:
        row = await conn.fetchrow("SELECT key_prefix, key_hash FROM api_keys WHERE id = $1", key["id"])
        assert row["key_hash"] == hashlib.sha256(key["key"].encode()).hexdigest() and row["key_hash"] != key["key"]
        assert await conn.fetchval("SELECT count(*) FROM api_keys WHERE key_hash = $1 OR key_prefix = $1", key["key"]) == 0
    finally:
        await conn.close()


async def test_only_masters_manage_keys(world, key):
    c = world.client
    for method, path in (("GET", "/api/chaves/"), ("POST", "/api/chaves/"), ("DELETE", f"/api/chaves/{key['id']}")):
        kwargs = {"json": {"name": "x"}} if method == "POST" else {}
        assert (await c.request(method, path, headers=world.auth("operacao"), **kwargs)).status_code == 403
        assert (await c.request(method, path, **kwargs)).status_code == 401
        assert (await c.request(method, path, headers=akey(key), **kwargs)).status_code == 401  # a chave não gerencia chaves
    assert (await c.get("/api/chaves/", headers=world.auth("partner"))).status_code == 200


async def test_active_keys_are_limited_and_revoked_ones_do_not_count(world):
    created = []
    for i in range(5):
        r = await world.client.post("/api/chaves/", headers=world.auth("partner"), json={"name": f"extra {i}"})
        if r.status_code == 201:
            created.append(r.json())
    too_many = await world.client.post("/api/chaves/", headers=world.auth("partner"), json={"name": "sobra"})
    assert too_many.status_code == 400
    for k in created:
        assert (await world.client.delete(f"/api/chaves/{k['id']}", headers=world.auth("owner"))).status_code == 204
    assert (await world.client.post("/api/chaves/", headers=world.auth("owner"), json={"name": "de novo"})).status_code == 201


async def test_key_works_only_on_assistant_routes(world, key):
    c = world.client
    ok = await c.get("/api/assistente/ingredientes", headers=akey(key))
    assert ok.status_code == 200
    assert any(i["name"] == "Sal" and i["unit"] == "kg" for i in ok.json())
    assert set(ok.json()[0]) == {"id", "name", "unit", "unit_cost", "yield_percentage"}

    # login (qualquer perfil) não abre as rotas do assistente
    for who in ("owner", "operacao"):
        assert (await c.get("/api/assistente/ingredientes", headers=world.auth(who))).status_code == 401
    assert (await c.get("/api/assistente/ingredientes", headers={"X-API-Key": "rp_errada"})).status_code == 401
    assert (await c.get("/api/assistente/ingredientes")).status_code == 401
    # e a chave não abre nada do resto do sistema, nem como cabeçalho de login
    for path in ("/api/ingredientes/", "/api/receitas/", "/api/compras/", "/api/usuarios/", "/api/estoque/", "/api/fornecedores/"):
        assert (await c.get(path, headers=akey(key))).status_code == 401, path
        assert (await c.get(path, headers={"Authorization": f"Bearer {key['key']}"})).status_code == 401, path


async def test_assistant_surface_is_exactly_what_a_purchase_needs(world):
    spec = (await world.client.get("/openapi.json")).json()
    surface = {(m.upper(), p) for p, methods in spec["paths"].items() if p.startswith("/api/assistente/") for m in methods}
    assert surface == {
        ("GET", "/api/assistente/ingredientes"), ("POST", "/api/assistente/ingredientes"),
        ("GET", "/api/assistente/fornecedores"), ("POST", "/api/assistente/fornecedores"),
        ("GET", "/api/assistente/compras"), ("POST", "/api/assistente/compras"),
        ("GET", "/api/assistente/vinculos"), ("PUT", "/api/assistente/vinculos"),
        ("DELETE", "/api/assistente/vinculos/{alias_id}"),
        ("GET", "/api/assistente/notas"), ("POST", "/api/assistente/notas"),
        ("GET", "/api/assistente/notas/{note_id}/arquivo"),
        ("PUT", "/api/assistente/notas/{note_id}/proposta"), ("PUT", "/api/assistente/notas/{note_id}/sem-compra"),
    }  # nenhuma rota para apagar compras, ingredientes, receitas, usuários ou chaves


async def test_revoking_a_key_or_deactivating_its_creator_stops_it(world):
    c = world.client
    k = await new_key(world, name="descartável")
    assert (await c.get("/api/assistente/ingredientes", headers=akey(k))).status_code == 200
    assert (await c.delete(f"/api/chaves/{k['id']}", headers=world.auth("owner"))).status_code == 204
    assert (await c.get("/api/assistente/ingredientes", headers=akey(k))).status_code == 401
    assert (await c.delete(f"/api/chaves/{k['id']}", headers=world.auth("owner"))).status_code == 204  # repetir não quebra
    assert (await c.delete("/api/chaves/999999", headers=world.auth("owner"))).status_code == 404

    email = f"tmp-{uuid.uuid4().hex[:8]}@restaurante-a.com"
    created = await c.post("/api/usuarios/", headers=world.auth("owner"), json={"email": email, "password": "senha-temp-1", "role": "master"})
    token = (await c.post("/api/auth/login", json={"email": email, "password": "senha-temp-1"})).json()["access_token"]
    mk = (await c.post("/api/chaves/", headers={"Authorization": f"Bearer {token}"}, json={"name": "do sócio"})).json()
    assert (await c.get("/api/assistente/ingredientes", headers=akey(mk))).status_code == 200
    await c.put(f"/api/usuarios/{created.json()['id']}", headers=world.auth("owner"), json={"is_active": False})
    assert (await c.get("/api/assistente/ingredientes", headers=akey(mk))).status_code == 401
    # outro restaurante não consegue revogar a chave deste
    assert (await c.delete(f"/api/chaves/{mk['id']}", headers=world.auth("other"))).status_code == 404


# ── Ingredientes novos ───────────────────────────────────────────────────────

async def test_assistant_registers_new_ingredients_without_duplicating(world, key):
    c = world.client
    body = {"name": "Embalagem Porta GO-905 Sushi", "unit": "unidade", "unit_cost": 0}
    made = await c.post("/api/assistente/ingredientes", headers=akey(key), json=body)
    assert made.status_code == 200, made.text
    new = made.json()
    assert new["created"] is True and new["unit"] == "unidade" and new["yield_percentage"] == 100.0

    again = await c.post("/api/assistente/ingredientes", headers=akey(key),
                         json={**body, "name": "  embalagem  porta go-905 sushi "})        # mesmo nome, escrito diferente
    assert again.json()["id"] == new["id"] and again.json()["created"] is False
    # o Master vê o cadastro normalmente, na unidade pedida
    listed = {i["name"]: i for i in (await c.get("/api/ingredientes/", headers=world.auth("owner"))).json()}
    assert listed["Embalagem Porta GO-905 Sushi"]["unit"] == "unidade" and listed["Embalagem Porta GO-905 Sushi"]["min_stock"] == 0

    for bad in ({**body, "name": "Outro", "unit": "caixa"}, {**body, "name": "Outro", "unit_cost": -1}, {**body, "name": ""}):
        assert (await c.post("/api/assistente/ingredientes", headers=akey(key), json=bad)).status_code == 422
    assert (await c.post("/api/assistente/ingredientes", json=body)).status_code == 401
    assert (await c.post("/api/assistente/ingredientes", headers=world.auth("owner"), json=body)).status_code == 401


async def test_package_unit_works_in_purchases_and_stock(world, key, supplier):
    c, h = world.client, world.auth("owner")
    pack = (await c.post("/api/assistente/ingredientes", headers=akey(key),
                         json={"name": "Sacola de teste (pacote)", "unit": "pacote"})).json()
    r = await c.post("/api/assistente/compras", headers=akey(key), json={
        "date": "2026-11-21", "supplier_id": supplier["id"], "document": "pacote-1",
        "items": [{"ingredient_id": pack["id"], "quantity": 2, "unit": "pacote", "total_price": 21.0}]})
    assert r.status_code == 201, r.text
    stock = {x["ingredient_id"]: x for x in (await c.get("/api/estoque/", headers=h)).json()}
    assert stock[pack["id"]]["quantity"] == 2 and stock[pack["id"]]["unit"] == "pacote"
    assert abs((await c.get(f"/api/ingredientes/{pack['id']}", headers=h)).json()["unit_cost"] - 10.5) < 1e-9


# ── Fornecedores ─────────────────────────────────────────────────────────────

async def test_supplier_is_found_by_cnpj_or_name_before_creating(world, key, supplier):
    c = world.client
    assert supplier["created"] is True and supplier["name"] == "Emporio Oriental"
    for body in (
        {"name": "EMPORIO ORIENTAL LTDA", "cnpj": "37744097000157"},   # mesmo CNPJ, escrito diferente
        {"name": "emporio oriental"},                                   # mesmo nome, sem CNPJ
    ):
        again = await c.post("/api/assistente/fornecedores", headers=akey(key), json=body)
        assert again.status_code == 200 and again.json()["id"] == supplier["id"] and again.json()["created"] is False
    other = await c.post("/api/assistente/fornecedores", headers=akey(key),
                         json={"name": "Vitta Norte da Amazonia Ltda", "cnpj": "30.969.460/0001-93"})
    assert other.json()["created"] is True and other.json()["id"] != supplier["id"]
    names = {s["name"] for s in (await c.get("/api/assistente/fornecedores", headers=akey(key))).json()}
    assert {"Emporio Oriental", "Vitta Norte da Amazonia Ltda"} <= names
    # o fornecedor criado aparece normalmente para o Master
    master_view = {s["name"] for s in (await c.get("/api/fornecedores/", headers=world.auth("owner"))).json()}
    assert "Emporio Oriental" in master_view


# ── Compras ──────────────────────────────────────────────────────────────────

def purchase_body(supplier, ingredients, document="037620"):
    return {
        "date": "2026-11-23", "supplier_id": supplier["id"], "document": document, "freight": 15.0,
        "notes": "Pedido de venda 037620",
        "items": [
            {"ingredient_id": ingredients["Salmão limpo"], "quantity": 6150, "unit": "g", "total_price": 832.87},
            {"ingredient_id": ingredients["Cream Cheese g"], "quantity": 1200, "unit": "g", "total_price": 52.90},
        ],
    }


async def test_assistant_purchase_updates_cost_and_stock_like_a_manual_one(world, key, supplier, ingredients):
    c = world.client
    r = await c.post("/api/assistente/compras", headers=akey(key), json=purchase_body(supplier, ingredients))
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["document"] == "037620" and p["supplier"] == "Emporio Oriental" and p["freight"] == 15.0
    assert round(p["subtotal"], 2) == 885.77 and round(p["total"], 2) == 900.77  # bate com o total da nota
    salmao = next(i for i in p["items"] if i["ingredient_name"] == "Salmão limpo")
    assert round(salmao["allocated_extra"], 4) == round(832.87 / 885.77 * 15, 4)   # frete rateado por valor
    expected_cost = (832.87 + 832.87 / 885.77 * 15) / 6150
    assert abs(salmao["unit_cost"] - expected_cost) < 1e-9

    h = world.auth("owner")
    ing = (await c.get(f"/api/ingredientes/{ingredients['Salmão limpo']}", headers=h)).json()
    assert abs(ing["unit_cost"] - expected_cost) < 1e-9                      # custo do ingrediente atualizado
    stock = {r["ingredient_id"]: r["quantity"] for r in (await c.get("/api/estoque/", headers=h)).json()}
    assert stock[ingredients["Salmão limpo"]] == 6150 and stock[ingredients["Cream Cheese g"]] == 1200
    moves = (await c.get(f"/api/estoque/movimentacoes/{ingredients['Salmão limpo']}", headers=h)).json()
    assert any(m["reason"] == "compra" and m["quantity"] == 6150 for m in moves)

    seen = [x for x in (await c.get("/api/compras/", headers=h)).json() if x["document"] == "037620"]
    assert len(seen) == 1 and seen[0]["supplier"] == "Emporio Oriental"        # o Master vê a compra normalmente


async def test_same_note_cannot_be_posted_twice(world, key, supplier, ingredients):
    c, h = world.client, world.auth("owner")
    before = {r["ingredient_id"]: r["quantity"] for r in (await c.get("/api/estoque/", headers=h)).json()}
    dup = await c.post("/api/assistente/compras", headers=akey(key), json=purchase_body(supplier, ingredients))
    assert dup.status_code == 409 and "já foi lançada" in dup.json()["detail"]
    manual = await c.post("/api/compras/", headers=h, json=purchase_body(supplier, ingredients))   # também pelo caminho do Master
    assert manual.status_code == 409
    after = {r["ingredient_id"]: r["quantity"] for r in (await c.get("/api/estoque/", headers=h)).json()}
    assert after == before                                                                           # nada foi somado ao estoque

    assert (await c.post("/api/assistente/compras", headers=akey(key), json=purchase_body(supplier, ingredients, "037999"))).status_code == 201
    other = (await c.post("/api/assistente/fornecedores", headers=akey(key), json={"name": "Outro Fornecedor"})).json()
    assert (await c.post("/api/assistente/compras", headers=akey(key), json=purchase_body(other, ingredients, "037620"))).status_code == 201
    # sem número de nota não há trava (compra manual de sempre)
    no_doc = {**purchase_body(supplier, ingredients), "document": None}
    assert (await c.post("/api/assistente/compras", headers=akey(key), json=no_doc)).status_code == 201
    assert (await c.post("/api/assistente/compras", headers=akey(key), json=no_doc)).status_code == 201


async def test_cost_history_points_to_its_purchase_and_has_a_stable_order(world, key, supplier, ingredients):
    c, h = world.client, world.auth("owner")
    hist = (await c.get(f"/api/compras/historico/{ingredients['Salmão limpo']}", headers=h)).json()
    assert len(hist) >= 3                                       # várias compras no mesmo dia (23/11)
    purchases = {p["id"]: p for p in (await c.get("/api/compras/", headers=h)).json()}
    for row in hist:
        p = purchases[row["purchase_id"]]                       # cada linha diz de qual compra veio
        assert any(i["id"] == row["id"] for i in p["items"]) and str(p["date"]) == row["purchase_date"]
    keys = [(r["purchase_date"], r["purchase_id"], r["id"]) for r in hist]
    assert keys == sorted(keys)                                 # mesma data: ordem de lançamento, sempre a mesma


async def test_recent_purchases_help_detect_notes_already_posted(world, key):
    rows = (await world.client.get("/api/assistente/compras?limit=50", headers=akey(key))).json()
    assert {"id", "date", "supplier", "document", "total"} == set(rows[0])
    assert any(r["document"] == "037620" and r["supplier"] == "Emporio Oriental" and round(r["total"], 2) == 900.77 for r in rows)
    assert (await world.client.get("/api/assistente/compras?limit=1", headers=akey(key))).status_code == 200


async def test_assistant_cannot_reach_another_restaurant(world, key, supplier):
    c = world.client
    names = {i["name"] for i in (await c.get("/api/assistente/ingredientes", headers=akey(key))).json()}
    assert "Camarão" not in names
    before = len((await c.get("/api/assistente/compras", headers=akey(key))).json())
    bad = {"date": "2026-11-23", "supplier_id": supplier["id"], "document": "x1",
           "items": [{"ingredient_id": 4, "quantity": 1, "unit": "kg", "total_price": 10}]}   # Camarão: do outro restaurante
    assert (await c.post("/api/assistente/compras", headers=akey(key), json=bad)).status_code == 404
    assert len((await c.get("/api/assistente/compras", headers=akey(key))).json()) == before
    other_supplier = {**bad, "supplier_id": 999999, "items": [{"ingredient_id": 1, "quantity": 1, "unit": "kg", "total_price": 10}]}
    assert (await c.post("/api/assistente/compras", headers=akey(key), json=other_supplier)).status_code == 404


# ── Memória de vínculos ──────────────────────────────────────────────────────

async def test_aliases_remember_how_items_appear_on_each_suppliers_notes(world, key, supplier, ingredients):
    c = world.client
    base = {"supplier_id": supplier["id"], "ingredient_id": ingredients["Cream Cheese g"], "factor": 1200,
            "note_unit": "UND", "comment": "1 UND = 1,2 kg"}
    made = await c.put("/api/assistente/vinculos", headers=akey(key), json={**base, "note_text": "cream chesse   catupiri 1,2 kg"})
    assert made.status_code == 200, made.text
    a = made.json()
    assert a["note_text"] == "CREAM CHESSE CATUPIRI 1,2 KG"          # normalizado: maiúsculas e espaços únicos
    assert (a["ingredient_name"], a["ingredient_unit"], a["factor"]) == ("Cream Cheese g", "g", 1200)

    # o mesmo texto (escrito diferente) atualiza em vez de duplicar
    again = await c.put("/api/assistente/vinculos", headers=akey(key),
                        json={**base, "note_text": "CREAM CHESSE CATUPIRI 1,2 KG", "factor": 1250})
    assert again.json()["id"] == a["id"] and again.json()["factor"] == 1250
    listing = (await c.get(f"/api/assistente/vinculos?supplier_id={supplier['id']}", headers=akey(key))).json()
    assert [x["factor"] for x in listing if x["note_text"] == "CREAM CHESSE CATUPIRI 1,2 KG"] == [1250]

    # o mesmo texto em outro fornecedor é outro vínculo
    other = (await c.post("/api/assistente/fornecedores", headers=akey(key), json={"name": "Fornecedor dos vínculos"})).json()
    third = await c.put("/api/assistente/vinculos", headers=akey(key),
                        json={**base, "supplier_id": other["id"], "note_text": "CREAM CHESSE CATUPIRI 1,2 KG"})
    assert third.json()["id"] != a["id"]

    assert (await c.delete(f"/api/assistente/vinculos/{third.json()['id']}", headers=akey(key))).status_code == 204
    assert (await c.delete(f"/api/assistente/vinculos/{third.json()['id']}", headers=akey(key))).status_code == 404


async def test_alias_validation_and_isolation(world, key, supplier, ingredients):
    c = world.client
    ok = {"supplier_id": supplier["id"], "ingredient_id": ingredients["Salmão limpo"], "note_text": "SALMAO R$", "factor": 500}
    assert (await c.put("/api/assistente/vinculos", headers=akey(key), json={**ok, "factor": 0})).status_code == 422
    assert (await c.put("/api/assistente/vinculos", headers=akey(key), json={**ok, "factor": -1})).status_code == 422
    assert (await c.put("/api/assistente/vinculos", headers=akey(key), json={**ok, "note_text": ""})).status_code == 422
    assert (await c.put("/api/assistente/vinculos", headers=akey(key), json={**ok, "ingredient_id": 4})).status_code == 404   # de outro restaurante
    assert (await c.put("/api/assistente/vinculos", headers=akey(key), json={**ok, "supplier_id": 999999})).status_code == 404
    assert (await c.put("/api/assistente/vinculos", headers=akey(key), json=ok)).status_code == 200


async def test_deleting_an_ingredient_also_removes_its_aliases(world, key, supplier):
    c, h = world.client, world.auth("owner")
    temp = (await c.post("/api/ingredientes/", headers=h, json={"name": "Ingrediente temporário", "unit": "g", "unit_cost": 1})).json()
    made = await c.put("/api/assistente/vinculos", headers=akey(key), json={
        "supplier_id": supplier["id"], "ingredient_id": temp["id"], "note_text": "ITEM TEMPORARIO", "factor": 1})
    assert made.status_code == 200
    assert (await c.delete(f"/api/ingredientes/{temp['id']}", headers=h)).status_code == 204
    left = (await c.get("/api/assistente/vinculos", headers=akey(key))).json()
    assert "ITEM TEMPORARIO" not in [x["note_text"] for x in left]


# ── Migração e banco ─────────────────────────────────────────────────────────

async def test_legacy_database_gets_the_new_column_and_the_duplicate_guard(world):
    conn = await asyncpg.connect(asyncpg_dsn())
    try:
        assert await conn.fetchval(
            "SELECT 1 FROM information_schema.columns WHERE table_name = 'purchases' AND column_name = 'document'") == 1
        assert await conn.fetchval("SELECT 1 FROM pg_indexes WHERE indexname = 'uq_purchase_document'") == 1
        # RLS também nas tabelas novas, e a Operação não tem nenhuma permissão nelas
        for table in ("api_keys", "purchase_aliases", "purchase_notes"):
            assert await conn.fetchval("SELECT relrowsecurity FROM pg_class WHERE relname = $1", table) is True
            assert await conn.fetchval("SELECT has_table_privilege('operacao_ro', $1, 'SELECT')", table) is False
    finally:
        await conn.close()

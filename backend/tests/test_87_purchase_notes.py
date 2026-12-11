"""Notas e propostas: o assistente propõe, só o Master lança."""
import base64

import pytest_asyncio

JPEG = base64.b64encode(b"\xff\xd8\xff" + b"foto de teste").decode()


@pytest_asyncio.fixture(scope="module")
async def agent(world):
    r = await world.client.post("/api/chaves/", headers=world.auth("owner"),
                                json={"name": "agente de notas", "scope": "propostas"})
    assert r.status_code == 201, r.text
    assert r.json()["scope"] == "propostas"
    yield {"X-API-Key": r.json()["key"]}
    await world.client.delete(f"/api/chaves/{r.json()['id']}", headers=world.auth("owner"))


@pytest_asyncio.fixture(scope="module")
async def salmon(world):
    r = await world.client.post("/api/ingredientes/", headers=world.auth("owner"),
                                json={"name": "Salmão das notas", "unit": "g", "unit_cost": 0.1})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def send(world, agent, source):
    r = await world.client.post("/api/assistente/notas", headers=agent,
                                json={"source_id": source, "content_type": "image/jpeg", "content_base64": JPEG})
    assert r.status_code == 200, r.text
    return r.json()


def proposal(salmon, document="N-1", **extra):
    return {
        "date": "2026-12-09", "supplier_name": "Fornecedor das notas", "supplier_cnpj": "11.222.333/0001-44",
        "document": document, "freight": 10.0, "note_total": 110.0,
        "items": [{"note_text": "salmao  da nota", "ingredient_id": salmon, "quantity": 717.6, "unit": "g",
                   "total_price": 100.0, "note_quantity": 1, "note_unit": "KG"}],
        **extra,
    }


async def stock_of(world, ingredient_id):
    rows = (await world.client.get("/api/estoque/", headers=world.auth("owner"))).json()
    return next((r["quantity"] for r in rows if r["ingredient_id"] == ingredient_id), 0)


async def test_proposal_key_cannot_write_to_the_restaurant(world, agent, salmon):
    c = world.client
    assert (await c.get("/api/assistente/ingredientes", headers=agent)).status_code == 200
    for method, path, body in (
        ("POST", "/api/assistente/ingredientes", {"name": "x", "unit": "g"}),
        ("POST", "/api/assistente/fornecedores", {"name": "x"}),
        ("POST", "/api/assistente/compras", {"date": "2026-12-09", "items": [
            {"ingredient_id": salmon, "quantity": 1, "unit": "g", "total_price": 1}]}),
        ("PUT", "/api/assistente/vinculos", {"supplier_id": 1, "ingredient_id": salmon, "note_text": "x", "factor": 1}),
        ("DELETE", "/api/assistente/vinculos/1", None),
    ):
        r = await c.request(method, path, headers=agent, **({"json": body} if body else {}))
        assert r.status_code == 403, (path, r.text)
    # e não abre a tela de aprovação
    assert (await c.get("/api/notas", headers=agent)).status_code == 401
    assert (await c.get("/api/notas", headers=world.auth("operacao"))).status_code == 403


async def test_photo_is_stored_once_and_validated(world, agent):
    c = world.client
    first = await send(world, agent, "msg-1")
    again = await send(world, agent, "msg-1")
    assert first["id"] == again["id"] and first["status"] == "nova"
    file = await c.get(f"/api/notas/{first['id']}/arquivo", headers=world.auth("owner"))
    assert file.status_code == 200 and file.content.startswith(b"\xff\xd8\xff")
    assert file.headers["content-type"] == "image/jpeg"
    assert (await c.get(f"/api/notas/{first['id']}/arquivo", headers=world.auth("other"))).status_code == 404
    bad = {"source_id": "msg-ruim", "content_type": "image/png", "content_base64": JPEG}
    assert (await c.post("/api/assistente/notas", headers=agent, json=bad)).status_code == 422


async def test_nothing_enters_stock_until_the_master_approves(world, agent, salmon):
    c, h = world.client, world.auth("owner")
    note = await send(world, agent, "msg-2")
    r = await c.put(f"/api/assistente/notas/{note['id']}/proposta", headers=agent,
                    json=proposal(salmon, doubts="confirmar peso"))
    assert r.status_code == 200 and r.json()["status"] == "proposta", r.text
    assert await stock_of(world, salmon) == 0
    suppliers = (await c.get("/api/fornecedores/", headers=h)).json()
    assert "Fornecedor das notas" not in [s["name"] for s in suppliers]  # propor não cadastra nada

    done = await c.post(f"/api/notas/{note['id']}/aprovar", headers=h, json=proposal(salmon))
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "aprovada" and done.json()["purchase_id"]
    assert await stock_of(world, salmon) == 717.6
    aliases = (await c.get("/api/assistente/vinculos", headers=agent)).json()
    assert [a["factor"] for a in aliases if a["note_text"] == "SALMAO DA NOTA"] == [717.6]

    # segunda aprovação e nova proposta são recusadas, sem mexer no estoque
    assert (await c.post(f"/api/notas/{note['id']}/aprovar", headers=h, json=proposal(salmon))).status_code == 409
    assert (await c.put(f"/api/assistente/notas/{note['id']}/proposta", headers=agent,
                        json=proposal(salmon))).status_code == 409
    assert await stock_of(world, salmon) == 717.6


async def test_repeated_invoice_is_flagged_and_blocked_without_leftovers(world, agent, salmon):
    c, h = world.client, world.auth("owner")
    note = await send(world, agent, "msg-3")
    seen = await c.put(f"/api/assistente/notas/{note['id']}/proposta", headers=agent, json=proposal(salmon))
    assert seen.json()["already_posted"] is True
    body = proposal(salmon)
    body["items"].append({"note_text": "ITEM NOVO", "new_name": "Ingrediente da nota repetida",
                          "quantity": 1, "unit": "unidade", "total_price": 5})
    before = await stock_of(world, salmon)
    assert (await c.post(f"/api/notas/{note['id']}/aprovar", headers=h, json=body)).status_code == 409
    assert await stock_of(world, salmon) == before
    names = [i["name"] for i in (await c.get("/api/ingredientes/", headers=h)).json()]
    assert "Ingrediente da nota repetida" not in names
    assert [n for n in (await c.get("/api/notas?status=proposta", headers=h)).json() if n["id"] == note["id"]]


async def test_wrong_unit_not_a_purchase_reject_and_reopen(world, agent, salmon):
    c, h = world.client, world.auth("owner")
    note = await send(world, agent, "msg-4")
    body = proposal(salmon, document="N-9")
    body["items"][0]["unit"] = "unidade"
    assert (await c.post(f"/api/notas/{note['id']}/aprovar", headers=h, json=body)).status_code == 400

    skipped = await c.put(f"/api/assistente/notas/{note['id']}/sem-compra", headers=agent,
                          json={"reason": "conta de energia"})
    assert skipped.json()["status"] == "sem_compra"
    assert (await c.post(f"/api/notas/{note['id']}/reabrir", headers=h)).json()["status"] == "nova"
    rejected = await c.post(f"/api/notas/{note['id']}/recusar", headers=h, json={"reason": "não é da loja"})
    assert rejected.json()["status"] == "recusada"
    assert (await c.post(f"/api/notas/{note['id']}/aprovar", headers=h, json=proposal(salmon, "N-9"))).status_code == 409

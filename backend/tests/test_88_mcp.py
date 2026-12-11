"""Conector MCP do agente de notas: lê, propõe e nunca lança. Dados fictícios."""
import base64
import json

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


async def _key(world):
    c, auth = world.client, world.auth("owner")
    for k in (await c.get("/api/chaves/", headers=auth)).json():
        if k["active"]:
            await c.delete(f"/api/chaves/{k['id']}", headers=auth)
    r = await c.post("/api/chaves/", json={"name": "mcp", "scope": "propostas"}, headers=auth)
    assert r.status_code == 201, r.text
    return {"X-API-Key": r.json()["key"]}


async def _rpc(client, key, method, params=None, ident=1):
    body = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if ident is not None:
        body["id"] = ident
    return await client.post("/api/mcp", json=body, headers=key)


async def _tool(client, key, name, **args):
    r = await _rpc(client, key, "tools/call", {"name": name, "arguments": args})
    assert r.status_code == 200, r.text
    return r.json()["result"]


async def test_handshake_and_tool_list_need_the_key(world):
    client, auth, key = world.client, world.auth("owner"), await _key(world)
    assert (await _rpc(client, {}, "tools/list")).status_code == 401
    assert (await _rpc(client, auth, "tools/list")).status_code == 401  # login não vale aqui

    init = (await _rpc(client, key, "initialize", {"protocolVersion": "2025-03-26"})).json()["result"]
    assert init["protocolVersion"] == "2025-03-26" and "tools" in init["capabilities"]
    assert (await _rpc(client, key, "notifications/initialized", ident=None)).status_code == 202

    tools = (await _rpc(client, key, "tools/list")).json()["result"]["tools"]
    assert [t["name"] for t in tools] == [
        "listar_notas", "ver_nota", "contexto_de_compras", "salvar_proposta", "marcar_sem_compra",
    ]
    assert "$ref" not in json.dumps(tools)
    assert (await _rpc(client, key, "resources/list")).json()["error"]["code"] == -32601


async def test_agent_reads_and_proposes_but_nothing_is_posted(world):
    client, auth, key = world.client, world.auth("owner"), await _key(world)
    note = (await client.post("/api/assistente/notas", headers=key, json={
        "source_id": "mcp-1", "content_type": "image/png", "content_base64": base64.b64encode(PNG).decode(),
    })).json()
    before = len((await client.get("/api/compras/", headers=auth)).json())

    listed = json.loads((await _tool(client, key, "listar_notas"))["content"][0]["text"])
    assert note["id"] in [n["nota_id"] for n in listed["notas"]]

    photo = (await _tool(client, key, "ver_nota", nota_id=note["id"]))["content"][0]
    assert photo["type"] == "image" and base64.b64decode(photo["data"]) == PNG

    context = json.loads((await _tool(client, key, "contexto_de_compras"))["content"][0]["text"])
    assert set(context) == {"ingredientes", "fornecedores", "vinculos", "compras_recentes"}

    bad = await _tool(client, key, "salvar_proposta", nota_id=note["id"], proposta={"date": "2026-12-10"})
    assert bad["isError"] and "supplier_name" in bad["content"][0]["text"]

    saved = await _tool(client, key, "salvar_proposta", nota_id=note["id"], proposta={
        "date": "2026-12-10", "supplier_name": "Fornecedor do conector",
        "items": [{"note_text": "ITEM", "new_name": "Item do conector", "quantity": 2, "unit": "kg",
                   "total_price": 10}],
    })
    assert not saved["isError"], saved
    assert json.loads(saved["content"][0]["text"])["situacao"] == "proposta"
    assert len((await client.get("/api/compras/", headers=auth)).json()) == before

    gone = await _tool(client, key, "marcar_sem_compra", nota_id=note["id"], motivo="comprovante")
    assert not gone["isError"]
    again = await _tool(client, key, "marcar_sem_compra", nota_id=note["id"], motivo="de novo")
    assert again["isError"]
    assert (await _tool(client, key, "ver_nota", nota_id=999999))["isError"]
    assert (await _tool(client, key, "lancar_compra"))["isError"]

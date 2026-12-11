"""Contagem datada, nota atrasada e valor do estoque (PEPS)."""
from datetime import datetime, timedelta, timezone

TODAY = datetime.now(timezone(timedelta(hours=-4))).date()


def day(ago: int) -> str:
    return (TODAY - timedelta(days=ago)).isoformat()


async def new_ingredient(world, name, cost=1.0, who="owner"):
    r = await world.client.post("/api/ingredientes/", headers=world.auth(who),
                                json={"name": name, "unit": "g", "unit_cost": cost})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def buy(world, ingredient_id, ago, quantity, price, freight=0):
    r = await world.client.post("/api/compras/", headers=world.auth("owner"), json={
        "date": day(ago), "freight": freight,
        "items": [{"ingredient_id": ingredient_id, "quantity": quantity, "unit": "g", "total_price": price}],
    })
    assert r.status_code == 201, r.text


async def count(world, ingredient_id, quantity, ago=0, who="owner"):
    return await world.client.post("/api/estoque/inventario", headers=world.auth(who), json={
        "count_date": day(ago), "items": [{"type": "ingrediente", "id": ingredient_id, "quantity": quantity}],
    })


async def value_of(world, ingredient_id):
    r = await world.client.get("/api/estoque/valor", headers=world.auth("owner"))
    assert r.status_code == 200, r.text
    return next((i for i in r.json()["items"] if i["type"] == "ingrediente" and i["id"] == ingredient_id), None)


async def stock_of(world, ingredient_id):
    rows = (await world.client.get("/api/estoque/", headers=world.auth("owner"))).json()
    return next(r["quantity"] for r in rows if r["ingredient_id"] == ingredient_id)


async def test_what_is_left_belongs_to_the_newest_purchases(world):
    item = await new_ingredient(world, "Item PEPS")
    await buy(world, item, 10, 10, 900)             # 90/g
    await buy(world, item, 5, 8, 780, freight=20)   # 100/g com o frete
    before = await value_of(world, item)
    assert (before["quantity"], before["value"], before["last_count_date"]) == (18, 1700, None)

    r = await count(world, item, 12)
    assert r.status_code == 200 and r.json()["count_date"] == day(0), r.text
    after = await value_of(world, item)
    assert after["value"] == 8 * 100 + 4 * 90
    assert after["oldest_date"] == day(10) and after["estimated_quantity"] == 0
    assert after["last_count_date"] == day(0)


async def test_counted_more_than_bought_uses_the_oldest_price_or_the_registered_cost(world):
    item = await new_ingredient(world, "Item sobrando")
    await buy(world, item, 6, 10, 20)
    await count(world, item, 15)
    v = await value_of(world, item)
    assert v["value"] == 30 and v["estimated_quantity"] == 5

    never_bought = await new_ingredient(world, "Item sem compra", cost=0.5)
    await count(world, never_bought, 8)
    v = await value_of(world, never_bought)
    assert v["value"] == 4 and v["oldest_date"] is None and v["estimated_quantity"] == 8


async def test_late_note_dated_before_the_count_does_not_add_stock(world):
    item = await new_ingredient(world, "Item nota atrasada")
    await count(world, item, 100, ago=3)
    await buy(world, item, 4, 50, 100)    # de antes da contagem: já estava contada
    assert await stock_of(world, item) == 100
    moves = (await world.client.get(f"/api/estoque/movimentacoes/{item}", headers=world.auth("owner"))).json()
    assert "não somou" in moves[0]["notes"]
    assert (await value_of(world, item))["oldest_date"] == day(4)  # mas serve de preço do que foi contado

    await buy(world, item, 3, 7, 14)      # no dia da contagem (contagem é antes da entrega)
    await buy(world, item, 1, 5, 10)
    assert await stock_of(world, item) == 112


async def test_counting_after_the_delivery_was_approved_keeps_the_delivery(world):
    item = await new_ingredient(world, "Item entrega do dia")
    await buy(world, item, 9, 30, 60)
    await buy(world, item, 2, 20, 40)     # entrega do dia da contagem, aprovada antes de salvar
    r = await count(world, item, 4, ago=2)
    assert r.status_code == 200, r.text
    change = r.json()["changes"][0]
    assert (change["before"], change["after"], change["purchased_after"]) == (50, 4, 20)
    assert await stock_of(world, item) == 24


async def test_counts_cannot_go_back_in_time_or_into_the_future(world):
    item = await new_ingredient(world, "Item datas")
    assert (await count(world, item, 10, ago=1)).status_code == 200
    assert (await count(world, item, 11, ago=1)).status_code == 200   # corrigir o mesmo dia pode
    assert await stock_of(world, item) == 11
    assert (await count(world, item, 5, ago=2)).status_code == 409
    assert (await count(world, item, 5, ago=-1)).status_code == 400
    assert await stock_of(world, item) == 11


async def test_value_totals_and_access(world):
    c = world.client
    body = (await c.get("/api/estoque/valor", headers=world.auth("owner"))).json()
    assert body["total"] == round(body["ingredients_total"] + body["recipes_total"], 2)
    assert body["recipes_total"] > 0 and any(i["type"] == "receita" for i in body["items"])
    assert body["last_count_date"] == day(0)
    assert (await c.get("/api/estoque/valor", headers=world.auth("operacao"))).status_code == 403
    assert (await c.get("/api/estoque/valor")).status_code == 401
    names = {i["name"] for i in (await c.get("/api/estoque/valor", headers=world.auth("other"))).json()["items"]}
    assert "Item PEPS" not in names

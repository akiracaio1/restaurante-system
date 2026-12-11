"""Nota antiga lançada depois entra no estoque, mas não troca o custo atual."""


async def buy(world, ingredient_id, date, price):
    r = await world.client.post("/api/compras/", headers=world.auth("owner"), json={
        "date": date, "items": [{"ingredient_id": ingredient_id, "quantity": 100, "unit": "g", "total_price": price}],
    })
    assert r.status_code == 201, r.text
    return r.json()["items"][0]


async def cost_and_stock(world, ingredient_id):
    h = world.auth("owner")
    ingredient = (await world.client.get(f"/api/ingredientes/{ingredient_id}", headers=h)).json()
    rows = (await world.client.get("/api/estoque/", headers=h)).json()
    stock = next((r["quantity"] for r in rows if r["ingredient_id"] == ingredient_id), 0)
    return ingredient["unit_cost"], stock


async def test_old_purchase_does_not_replace_current_cost(world):
    r = await world.client.post("/api/ingredientes/", headers=world.auth("owner"),
                                json={"name": "Item de data", "unit": "g", "unit_cost": 0.5})
    assert r.status_code == 201, r.text
    item = r.json()["id"]

    first = await buy(world, item, "2026-12-02", 20)  # 0,20/g
    assert first["previous_unit_cost"] == 0.5
    assert await cost_and_stock(world, item) == (0.2, 100)

    oldest = await buy(world, item, "2026-11-25", 10)  # anterior a tudo: não há "antes"
    assert oldest["unit_cost"] == 0.1 and oldest["previous_unit_cost"] is None
    assert await cost_and_stock(world, item) == (0.2, 200)

    middle = await buy(world, item, "2026-11-27", 15)  # "antes" é o preço de 25/11
    assert middle["previous_unit_cost"] == 0.1
    assert await cost_and_stock(world, item) == (0.2, 300)

    await buy(world, item, "2026-12-02", 30)  # mesma data: vale a última lançada
    assert await cost_and_stock(world, item) == (0.3, 400)

    newer = await buy(world, item, "2026-12-09", 40)
    assert newer["previous_unit_cost"] == 0.3
    assert await cost_and_stock(world, item) == (0.4, 500)

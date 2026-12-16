"""Estado do ingrediente na ficha (cozido, limpo...): orienta quem lê e não muda custo."""


async def _create(world, path, body):
    r = await world.client.post(path, json=body, headers=world.auth("owner"))
    assert r.status_code == 201, r.text
    return r.json()


async def test_state_is_saved_shown_and_never_changes_cost(world):
    c, owner, operacao = world.client, world.auth("owner"), world.auth("operacao")
    base = {"name": "PESO Arroz", "unit": "g", "unit_cost": 0.026, "yield_percentage": 228}
    rice = await _create(world, "/api/ingredientes/", base)
    assert rice["prep_state"] is None
    noodle = await _create(world, "/api/ingredientes/", {
        "name": "PESO Macarrão", "unit": "g", "unit_cost": 0.01, "prep_state": "cozido",
        "reduction_stages": [{"name": "cozimento", "yield_percentage": 200}, {"name": "escorrer", "yield_percentage": 150}],
    })
    recipe = await _create(world, "/api/receitas/", {
        "name": "PESO Onigiri", "category": "PESO", "sale_price": 10, "yield_portions": 30,
        "is_proportional": True, "proportion_base_ingredient_id": rice["id"],
        "ingredients": [{"ingredient_id": rice["id"], "quantity": 3450}, {"ingredient_id": noodle["id"], "quantity": 300}],
    })
    cost, cmv = recipe["total_cost"], recipe["cmv_percent"]

    r = await c.put(f"/api/ingredientes/{rice['id']}", json={**base, "prep_state": "cozido"}, headers=owner)
    assert r.status_code == 200 and r.json()["prep_state"] == "cozido", r.text
    # uma tela antiga, que não conhece o campo, salva sem apagar o que já estava marcado
    r = await c.put(f"/api/ingredientes/{rice['id']}", json=base, headers=owner)
    assert r.json()["prep_state"] == "cozido"
    bad = await c.put(f"/api/ingredientes/{rice['id']}", json={**base, "prep_state": "torrado"}, headers=owner)
    assert bad.status_code == 422

    for who in (owner, operacao):
        seen = (await c.get(f"/api/receitas/{recipe['id']}", headers=who)).json()
        lines = {i["ingredient_name"]: i for i in seen["ingredients"]}
        assert (lines["PESO Arroz"]["prep_state"], lines["PESO Arroz"]["yield_percentage"]) == ("cozido", 228.0)
        assert (lines["PESO Macarrão"]["prep_state"], lines["PESO Macarrão"]["yield_percentage"]) == ("cozido", 300.0)
        calc = (await c.post(f"/api/receitas/{recipe['id']}/calcular-proporcao",
                             json={"base_quantity": 1150}, headers=who)).json()
        first = {i["ingredient_name"]: i for i in calc["ingredients"]}["PESO Arroz"]
        assert (first["prep_state"], first["yield_percentage"], first["calculated_quantity"]) == ("cozido", 228.0, 1150)
    listed = (await c.get("/api/ingredientes/", headers=operacao)).json()
    assert next(i for i in listed if i["id"] == rice["id"])["prep_state"] == "cozido"

    after = (await c.get(f"/api/receitas/{recipe['id']}", headers=owner)).json()
    assert (after["total_cost"], after["cmv_percent"]) == (cost, cmv)

    r = await c.put(f"/api/ingredientes/{rice['id']}", json={**base, "prep_state": None}, headers=owner)
    assert r.json()["prep_state"] is None

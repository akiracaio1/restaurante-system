"""Prévia da aprovação: preço anterior, novo e impacto nas receitas, sem gravar nada."""
import pytest


async def make(world, path, body):
    r = await world.client.post(path, headers=world.auth("owner"), json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def preview(world, items, day="2026-12-09", **extra):
    r = await world.client.post("/api/notas/previa", headers=world.auth("owner"),
                                json={"date": day, "items": items, **extra})
    assert r.status_code == 200, r.text
    return r.json()


async def test_preview_compares_prices_and_recipes_without_saving(world):
    ing = await make(world, "/api/ingredientes/", {"name": "Arroz da previa", "unit": "g", "unit_cost": 0.002})
    recipe = await make(world, "/api/receitas/", {
        "name": "Prato da previa", "category": "teste", "yield_portions": 2, "sale_price": 10,
        "ingredients": [{"ingredient_id": ing, "quantity": 1000}],
    })
    # 1 kg por R$ 180 + R$ 20 de frete = R$ 0,20/g (era R$ 0,002/g)
    out = await preview(world, [{"key": 7, "ingredient_id": ing, "quantity": 1, "unit": "kg", "total_price": 180}],
                        freight=20)
    line = out["items"][0]
    assert line["key"] == 7 and line["unit"] == "g"
    assert line["previous_unit_cost"] == pytest.approx(0.002)
    assert line["new_unit_cost"] == pytest.approx(0.2)
    assert line["change_percent"] == pytest.approx(9900.0)
    mine = next(r for r in out["recipes"] if r["id"] == recipe)
    assert (mine["cost_before"], mine["cost_after"]) == (pytest.approx(1.0), pytest.approx(100.0))
    assert (mine["cmv_before"], mine["cmv_after"]) == (pytest.approx(10.0), pytest.approx(1000.0))
    stored = (await world.client.get(f"/api/ingredientes/{ing}", headers=world.auth("owner"))).json()
    assert stored["unit_cost"] == pytest.approx(0.002)


async def test_preview_new_item_wrong_unit_and_old_note(world):
    ing = await make(world, "/api/ingredientes/", {"name": "Oleo da previa", "unit": "ml", "unit_cost": 0})
    await make(world, "/api/compras/", {"date": "2026-12-08", "items": [
        {"ingredient_id": ing, "quantity": 1000, "unit": "ml", "total_price": 10}]})
    out = await preview(world, [
        {"key": 0, "new_name": "Coisa que nao existe", "quantity": 2, "unit": "unidade", "total_price": 5},
        {"key": 1, "ingredient_id": ing, "quantity": 1, "unit": "kg", "total_price": 1},
        {"key": 2, "ingredient_id": ing, "quantity": 1, "unit": "L", "total_price": 20},
    ], day="2026-12-01")
    new, wrong, old = out["items"]
    assert new["previous_unit_cost"] is None and new["new_unit_cost"] == pytest.approx(2.5)
    assert wrong["problem"] and wrong["new_unit_cost"] is None
    assert old["newer_purchase_date"] == "2026-12-08" and old["change_percent"] == pytest.approx(100.0)
    assert out["recipes"] == []


async def test_preview_is_only_for_the_master(world):
    body = {"date": "2026-12-09", "items": []}
    assert (await world.client.post("/api/notas/previa", json=body, headers=world.auth("operacao"))).status_code == 403
    assert (await world.client.post("/api/notas/previa", json=body)).status_code == 401

from datetime import timedelta

import pytest
from sqlalchemy import select

from bekalin_api import orders
from bekalin_api.models import AuditLog, Customer, Order, Plan
from tests.test_panel_subscriptions import login_as


@pytest.fixture
def owner(session):
    return login_as(session, "owner")


@pytest.fixture
def admin(session):
    return login_as(session, "admin")


@pytest.fixture
def cook(session):
    return login_as(session, "cook")


@pytest.fixture
def plan(session):
    p = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    session.add(p)
    session.commit()
    return p


def tomorrow():
    return orders.now_local().date() + timedelta(days=1)


def make_ingredient(client, name="Beras", unit="g", stock=1000, supplier="Pasar"):
    r = client.post(
        "/api/ingredients", json={"name": name, "unit": unit, "stock": stock, "supplier": supplier}
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_owner_manages_ingredients_and_recipe(owner, plan):
    rice = make_ingredient(owner)
    r = owner.put(
        f"/api/plans/{plan.id}/recipe",
        json={"lines": [{"ingredient_id": rice["id"], "quantity": 100, "waste_percent": 10}]},
    )
    assert r.status_code == 200 and r.json()[0]["name"] == "Beras"
    assert owner.get(f"/api/plans/{plan.id}/recipe").json()[0]["quantity"] == 100
    dup = owner.post("/api/ingredients", json={"name": "Beras", "unit": "g"})
    assert dup.status_code == 409
    assert owner.post("/api/ingredients", json={"name": "Gula", "unit": "kg"}).status_code == 422


def test_recipe_rejects_duplicates_and_unknown_ingredients(owner, plan):
    rice = make_ingredient(owner)
    line = {"ingredient_id": rice["id"], "quantity": 5}
    assert owner.put(f"/api/plans/{plan.id}/recipe", json={"lines": [line, line]}).status_code == 422
    unknown = {"ingredient_id": 999, "quantity": 5}
    assert owner.put(f"/api/plans/{plan.id}/recipe", json={"lines": [unknown]}).status_code == 422


def test_admin_can_read_but_not_change_recipes_or_ingredients(owner, admin, plan):
    rice = make_ingredient(owner)
    assert admin.get("/api/ingredients").status_code == 200
    assert admin.get(f"/api/plans/{plan.id}/recipe").status_code == 200
    assert admin.post("/api/ingredients", json={"name": "Gula", "unit": "g"}).status_code == 403
    assert admin.patch(f"/api/ingredients/{rice['id']}", json={"active": False}).status_code == 403
    assert admin.put(f"/api/plans/{plan.id}/recipe", json={"lines": []}).status_code == 403
    assert admin.patch(f"/api/plans/{plan.id}", json={"safety_margin_percent": 5}).status_code == 403
    assert (
        admin.put(
            f"/api/production/{tomorrow()}/{plan.id}/override", json={"portions": 5, "reason": "uji"}
        ).status_code
        == 403
    )


def test_cook_sees_sheet_and_ingredients_but_no_customer_data(owner, cook, plan, session):
    make_ingredient(owner)
    session.add(Customer(phone="6281200000099", name="Rahasia"))
    session.commit()
    body = cook.get("/api/production").text
    assert "Rahasia" not in body and "6281200000099" not in body
    assert cook.get("/api/ingredients").status_code == 200
    for path in ("/api/customers", "/api/orders", "/api/dashboard", "/api/forecast"):
        assert cook.get(path).status_code == 403, path
    assert cook.post("/api/ingredients", json={"name": "X", "unit": "g"}).status_code == 403


def test_cook_sets_stock_with_a_reason_and_it_is_audited(owner, cook, session):
    rice = make_ingredient(owner, stock=100)
    r = cook.post(f"/api/ingredients/{rice['id']}/stock", json={"stock": 450, "reason": "belanja masuk"})
    assert r.status_code == 200 and r.json()["stock"] == 450
    entry = session.scalars(select(AuditLog).where(AuditLog.action == "stock_set")).one()
    assert entry.actor == "cook" and entry.details["before"] == 100 and entry.details["after"] == 450
    assert (
        cook.post(f"/api/ingredients/{rice['id']}/stock", json={"stock": 1, "reason": "x"}).status_code == 422
    )


def test_admin_cannot_set_stock(owner, admin):
    rice = make_ingredient(owner)
    assert (
        admin.post(
            f"/api/ingredients/{rice['id']}/stock", json={"stock": 5, "reason": "coba saja"}
        ).status_code
        == 403
    )


def test_sheet_for_tomorrow_includes_needs_and_shopping(owner, plan, session):
    rice = make_ingredient(owner, stock=50)
    owner.put(
        f"/api/plans/{plan.id}/recipe", json={"lines": [{"ingredient_id": rice["id"], "quantity": 100}]}
    )
    ani = Customer(phone="6281200000001", name="Ani")
    session.add(ani)
    session.flush()
    session.add(
        Order(
            customer_id=ani.id,
            plan_id=plan.id,
            delivery_date=tomorrow(),
            quantity=3,
            unit_price=15_000,
            status="placed",
        )
    )
    session.commit()
    sheet = owner.get("/api/production").json()
    assert sheet["plans"][0]["committed"] == 3 and sheet["plans"][0]["target"] >= 3
    assert sheet["ingredients"][0]["needed"] >= 300 and sheet["shopping"][0]["supplier"] == "Pasar"
    assert "Beras" in sheet["shopping_text"]


def test_owner_overrides_forecast_and_it_is_audited(owner, plan, session):
    day = tomorrow()
    r = owner.put(
        f"/api/production/{day}/{plan.id}/override", json={"portions": 30, "reason": "pesanan kantor"}
    )
    assert r.status_code == 200 and r.json()["plans"][0]["target"] == 30
    entry = session.scalars(select(AuditLog).where(AuditLog.action == "forecast_override")).one()
    assert entry.details["portions"] == 30 and entry.details["reason"] == "pesanan kantor"
    assert (
        owner.put(
            f"/api/production/{day}/{plan.id}/override", json={"portions": 5, "reason": "x"}
        ).status_code
        == 422
    )
    cleared = owner.delete(f"/api/production/{day}/{plan.id}/override")
    assert cleared.status_code == 200 and cleared.json()["plans"][0]["override"] is None


def test_override_for_today_is_refused(owner, plan):
    today = orders.now_local().date()
    r = owner.put(f"/api/production/{today}/{plan.id}/override", json={"portions": 5, "reason": "terlambat"})
    assert r.status_code == 422


def test_cook_records_production_and_stock_drops(owner, cook, plan):
    rice = make_ingredient(owner, stock=1000)
    owner.put(
        f"/api/plans/{plan.id}/recipe", json={"lines": [{"ingredient_id": rice["id"], "quantity": 100}]}
    )
    today = orders.now_local().date()
    r = cook.post(f"/api/production/{today}/{plan.id}/produced", json={"produced": 4})
    assert r.status_code == 200 and r.json()["shortage"] == {}
    assert next(i for i in cook.get("/api/ingredients").json() if i["id"] == rice["id"])["stock"] == 600
    future = cook.post(f"/api/production/{tomorrow()}/{plan.id}/produced", json={"produced": 4})
    assert future.status_code == 422


def test_week_forecast_for_owner_and_admin(owner, admin, plan):
    rows = owner.get("/api/forecast?days=3").json()
    assert len(rows) == 3 and rows[0]["plans"][0]["code"] == "sarapan"
    assert admin.get("/api/forecast").status_code == 200


def test_owner_sets_the_safety_margin_on_a_plan(owner, plan):
    r = owner.patch(f"/api/plans/{plan.id}", json={"safety_margin_percent": 8})
    assert r.status_code == 200 and r.json()["safety_margin_percent"] == 8
    assert owner.patch(f"/api/plans/{plan.id}", json={"safety_margin_percent": 80}).status_code == 422


def test_recipes_overview_is_open_to_the_cook_without_prices(owner, cook, plan):
    rice = make_ingredient(owner)
    owner.put(
        f"/api/plans/{plan.id}/recipe", json={"lines": [{"ingredient_id": rice["id"], "quantity": 100}]}
    )
    rows = cook.get("/api/recipes").json()
    assert rows[0]["name"] == "Sarapan" and rows[0]["lines"][0]["name"] == "Beras"
    assert "daily_price" not in rows[0] and "15000" not in str(rows)

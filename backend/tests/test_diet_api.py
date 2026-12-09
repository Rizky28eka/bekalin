from datetime import timedelta

import pytest

from bekalin_api import ledger, orders
from bekalin_api.models import Customer, Order, Plan, PlanVariant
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


def test_allergen_vocabulary_for_kitchen_roles_only(owner, cook, session):
    codes = {a["code"] for a in cook.get("/api/allergens").json()}
    assert {"egg", "peanut", "shellfish"} <= codes
    assert owner.get("/api/allergens").status_code == 200
    assert login_as(session, "courier").get("/api/allergens").status_code == 403


def test_owner_tags_ingredients_and_unknown_allergens_are_rejected(owner, admin):
    ok = owner.post("/api/ingredients", json={"name": "Telur", "unit": "pcs", "allergens": ["egg", "egg"]})
    assert ok.status_code == 200 and ok.json()["allergens"] == ["egg"]
    bad = owner.post("/api/ingredients", json={"name": "X", "unit": "g", "allergens": ["debu"]})
    assert bad.status_code == 422
    patched = owner.patch(f"/api/ingredients/{ok.json()['id']}", json={"allergens": ["egg", "milk"]})
    assert patched.json()["allergens"] == ["egg", "milk"]
    assert admin.patch(f"/api/ingredients/{ok.json()['id']}", json={"allergens": []}).status_code == 403


def test_recipes_overview_shows_plan_allergens_and_variants(owner, cook, plan):
    egg = owner.post("/api/ingredients", json={"name": "Telur", "unit": "pcs", "allergens": ["egg"]}).json()
    owner.put(f"/api/plans/{plan.id}/recipe", json={"lines": [{"ingredient_id": egg["id"], "quantity": 1}]})
    assert owner.post(f"/api/plans/{plan.id}/variants", json={"name": "Tanpa pedas"}).status_code == 200
    row = cook.get("/api/recipes").json()[0]
    assert row["allergens"] == ["egg"] and row["variants"][0]["name"] == "Tanpa pedas"


def test_variant_management_is_owner_only_and_names_are_unique(owner, admin, plan):
    first = owner.post(f"/api/plans/{plan.id}/variants", json={"name": "Besar"}).json()
    assert owner.post(f"/api/plans/{plan.id}/variants", json={"name": "Besar"}).status_code == 409
    assert admin.post(f"/api/plans/{plan.id}/variants", json={"name": "Kecil"}).status_code == 403
    assert owner.patch(f"/api/variants/{first['id']}", json={"active": False}).json()["active"] is False
    assert owner.patch("/api/variants/999", json={"active": False}).status_code == 404


def test_admin_sets_customer_allergies_and_detail_shows_them(admin, session):
    ani = Customer(phone="6281200000001", name="Ani")
    session.add(ani)
    session.commit()
    assert admin.patch(
        f"/api/customers/{ani.id}/allergies", json={"allergies": ["egg", "peanut"]}
    ).json() == {"allergies": ["egg", "peanut"]}
    assert admin.get(f"/api/customers/{ani.id}").json()["allergies"] == ["egg", "peanut"]
    assert admin.patch(f"/api/customers/{ani.id}/allergies", json={"allergies": ["debu"]}).status_code == 422


def test_cook_cannot_set_customer_allergies(cook, session):
    ani = Customer(phone="6281200000001", name="Ani")
    session.add(ani)
    session.commit()
    assert cook.patch(f"/api/customers/{ani.id}/allergies", json={"allergies": []}).status_code == 403


def test_production_sheet_breaks_down_variants_and_allergy_flags_without_customer_data(
    owner, cook, plan, session
):
    egg = owner.post(
        "/api/ingredients", json={"name": "Telur", "unit": "pcs", "stock": 99, "allergens": ["egg"]}
    ).json()
    owner.put(f"/api/plans/{plan.id}/recipe", json={"lines": [{"ingredient_id": egg["id"], "quantity": 1}]})
    mild = PlanVariant(plan_id=plan.id, name="Tanpa pedas")
    session.add(mild)
    session.flush()
    people = [
        Customer(phone="6281200000001", name="RahasiaSatu", allergies=["peanut"]),
        Customer(phone="6281200000002", name="RahasiaDua", allergies=["peanut", "milk"]),
        Customer(phone="6281200000003", name="RahasiaTiga", allergies=[]),
        Customer(
            phone="6281200000004", name="RahasiaEmpat", allergies=["egg"]
        ),  # bentrok: resep berubah belakangan
    ]
    session.add_all(people)
    session.flush()
    for c, qty, variant in zip(people, (2, 3, 1, 1), (mild.id, None, mild.id, None), strict=True):
        ledger.top_up(session, c, 50_000, idempotency_key=f"s{c.id}", reason="uji")
        session.add(Order(customer_id=c.id, plan_id=plan.id, delivery_date=tomorrow(), quantity=qty,
                          unit_price=15_000, status="placed", variant_id=variant))  # fmt: skip
    session.commit()
    response = cook.get("/api/production")
    assert "Rahasia" not in response.text and "62812" not in response.text
    row = response.json()["plans"][0]
    assert row["variants"] == [{"name": "Standar", "portions": 4}, {"name": "Tanpa pedas", "portions": 3}]
    assert {f["allergen"]: f["portions"] for f in row["allergy_flags"]} == {
        "kacang tanah": 5,
        "susu": 3,
        "telur": 1,
    }
    assert row["allergy_conflicts"] == 1 and row["contains"] == ["telur"]


def test_route_sheet_shows_the_variant_for_the_box(session, plan):
    from bekalin_api import delivery

    ani = Customer(phone="6281200000001", name="Ani")
    v = PlanVariant(plan_id=plan.id, name="Porsi besar")
    session.add_all([ani, v])
    session.flush()
    day = orders.now_local().date()
    session.add(Order(customer_id=ani.id, plan_id=plan.id, delivery_date=day, quantity=1, unit_price=1,
                      status="confirmed", variant_id=v.id))  # fmt: skip
    session.commit()
    assert delivery.route_sheet(session, day)["groups"][0]["stops"][0]["variant"] == "Porsi besar"

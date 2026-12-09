import pytest

from bekalin_api.models import Customer, Plan
from tests.test_panel_subscriptions import login_as


@pytest.fixture
def seeded(session):
    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=20_000,
                weekly_discount_percent=5)  # fmt: skip
    ani = Customer(phone="6281200000001", name="Ani")
    session.add_all([plan, ani])
    session.commit()
    return plan, ani


def test_owner_sets_term_discounts_and_they_are_validated(session, seeded):
    owner, admin = login_as(session, "owner"), login_as(session, "admin")
    plan, _ = seeded
    r = owner.patch(
        f"/api/plans/{plan.id}", json={"monthly_discount_percent": 12, "weekly_discount_percent": 3}
    )
    assert r.json()["monthly_discount_percent"] == 12 and r.json()["weekly_discount_percent"] == 3
    assert owner.patch(f"/api/plans/{plan.id}", json={"monthly_discount_percent": 60}).status_code == 422
    assert admin.patch(f"/api/plans/{plan.id}", json={"monthly_discount_percent": 1}).status_code == 403


def test_panel_creates_a_term_subscription_and_toggles_auto_renew(session, seeded):
    admin = login_as(session, "admin")
    plan, ani = seeded
    body = {
        "customer_id": ani.id,
        "plan_id": plan.id,
        "weekdays": [1, 2, 3, 4, 5],
        "quantity": 2,
        "term": "weekly",
    }
    row = admin.post("/api/subscriptions", json=body).json()
    assert row["term"] == "weekly" and row["term_label"] == "mingguan" and row["discount_percent"] == 5
    assert row["unit_price"] == 19_000 and row["term_end"] and row["auto_renew"] is True
    off = admin.patch(f"/api/subscriptions/{row['id']}", json={"auto_renew": False}).json()
    assert off["auto_renew"] is False


def test_invalid_term_is_422(session, seeded):
    admin = login_as(session, "admin")
    plan, ani = seeded
    body = {"customer_id": ani.id, "plan_id": plan.id, "weekdays": [1], "quantity": 1, "term": "tahunan"}
    assert admin.post("/api/subscriptions", json=body).status_code == 422

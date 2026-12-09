from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bekalin_api import auth, ledger, orders, subscriptions
from bekalin_api.channels import get_simulator
from bekalin_api.main import app
from bekalin_api.models import AuditLog, Customer, Order, Plan, User

PASSWORD = "kata-sandi-panjang"


@pytest.fixture(autouse=True)
def clean_outbox():
    get_simulator().clear()
    yield
    get_simulator().clear()


def login_as(session, role):
    session.add(User(username=role, password_hash=auth.hash_password(PASSWORD), role=role))
    session.commit()
    client = TestClient(app, headers={auth.CSRF_HEADER: auth.CSRF_VALUE})
    assert client.post("/api/auth/login", json={"username": role, "password": PASSWORD}).status_code == 200
    return client


@pytest.fixture
def owner(session):
    return login_as(session, "owner")


@pytest.fixture
def admin(session):
    return login_as(session, "admin")


@pytest.fixture
def data(session):
    ani = Customer(phone="6281200000001", name="Ani")
    plan = Plan(code="sarapan", name="Sarapan Harian", meal_type="breakfast", daily_price=15_000)
    session.add_all([ani, plan])
    session.flush()
    session.commit()
    return ani, plan


def future_sub(session, data, qty=2):
    ani, plan = data
    sub = subscriptions.create_subscription(session, ani, plan, [1, 2, 3, 4, 5, 6, 7], qty)  # jam nyata
    session.commit()
    return sub


def test_list_subscriptions_with_names_and_labels(session, owner, data):
    sub = future_sub(session, data)
    rows = owner.get("/api/subscriptions").json()
    assert rows[0]["customer"] == "Ani" and rows[0]["plan"] == "Sarapan Harian"
    assert rows[0]["weekdays"] == [1, 2, 3, 4, 5, 6, 7] and rows[0]["weekdays_label"] == "setiap hari"
    assert rows[0]["id"] == sub.id and rows[0]["status"] == "active"
    assert owner.get("/api/subscriptions", params={"status": "paused"}).json() == []


def test_pause_resume_stop_by_admin_are_audited_and_notify_the_customer(session, admin, data):
    sub = future_sub(session, data)
    r = admin.post(f"/api/subscriptions/{sub.id}/pause", json={"until": None})
    assert r.status_code == 200 and r.json()["status"] == "paused" and r.json()["cancelled"] >= 1
    assert any("dijeda" in text for _, text in get_simulator().outbox)
    assert admin.post(f"/api/subscriptions/{sub.id}/resume").json()["status"] == "active"
    assert admin.post(f"/api/subscriptions/{sub.id}/stop").json()["status"] == "stopped"
    session.expire_all()
    actions = [a.action for a in session.scalars(select(AuditLog))]
    assert {"subscription_pause", "subscription_resume", "subscription_stop"} <= set(actions)
    assert admin.post(f"/api/subscriptions/{sub.id}/resume").status_code == 409


def test_pause_date_must_be_in_the_future(session, admin, data):
    sub = future_sub(session, data)
    r = admin.post(f"/api/subscriptions/{sub.id}/pause", json={"until": "2020-01-01"})
    assert r.status_code == 422


def test_unknown_subscription_is_404(admin):
    assert admin.post("/api/subscriptions/999/pause", json={}).status_code == 404


def test_admin_can_edit_quantity_and_days(session, admin, data):
    sub = future_sub(session, data, qty=2)
    r = admin.patch(f"/api/subscriptions/{sub.id}", json={"quantity": 4, "weekdays": [1, 3]})
    assert r.status_code == 200 and r.json()["quantity"] == 4 and r.json()["weekdays"] == [1, 3]
    session.expire_all()
    placed = session.scalars(
        select(Order).where(Order.subscription_id == sub.id, Order.status == "placed")
    ).all()
    assert (
        placed
        and {o.quantity for o in placed} == {4}
        and {o.delivery_date.isoweekday() for o in placed} <= {1, 3}
    )
    assert admin.patch(f"/api/subscriptions/{sub.id}", json={"quantity": 0}).status_code == 422


def test_admin_creates_a_subscription_for_a_customer(session, admin, data):
    ani, plan = data
    body = {"customer_id": ani.id, "plan_id": plan.id, "weekdays": [1, 2, 3, 4, 5], "quantity": 1}
    r = admin.post("/api/subscriptions", json=body)
    assert r.status_code == 200 and r.json()["status"] == "active"
    assert admin.post("/api/subscriptions", json=body).status_code == 409


def test_cook_cannot_touch_subscriptions(session, data):
    cook = login_as(session, "cook")
    assert cook.get("/api/subscriptions").status_code == 403
    assert cook.get("/api/closures").status_code == 403


# ---- hari libur dapur -----------------------------------------------------------------------------


def next_open_day():
    return subscriptions.first_orderable_date(orders.now_local()) + timedelta(days=1)


def test_owner_closes_a_day_and_customers_are_told_about_the_refund(session, owner, data):
    ani, plan = data
    day = next_open_day()
    ledger.top_up(session, ani, 50_000, idempotency_key="p1", reason="x")
    order = Order(
        customer_id=ani.id, plan_id=plan.id, delivery_date=day, quantity=2, unit_price=15_000, status="placed"
    )
    session.add(order)
    session.flush()
    ledger.charge(session, ani, 30_000, idempotency_key="chg-x", reason="x")
    order.status = "confirmed"
    session.commit()

    r = owner.post("/api/closures", json={"date": day.isoformat(), "reason": "Libur nasional"})
    assert r.status_code == 200 and r.json()["refunded_total"] == 30_000
    texts = " ".join(t for _, t in get_simulator().outbox)
    assert "Libur nasional" in texts and "Rp 30.000" in texts
    session.expire_all()
    assert ledger.customer_balance(session, ani) == 50_000
    assert [c["date"] for c in owner.get("/api/closures").json()] == [day.isoformat()]


def test_only_the_owner_closes_or_reopens_days(session, owner, admin, data):
    day = next_open_day().isoformat()
    assert admin.post("/api/closures", json={"date": day, "reason": "Libur"}).status_code == 403
    assert owner.post("/api/closures", json={"date": day, "reason": "Libur"}).status_code == 200
    assert admin.get("/api/closures").status_code == 200  # admin boleh melihat
    assert admin.delete(f"/api/closures/{day}").status_code == 403
    assert owner.delete(f"/api/closures/{day}").status_code == 200
    assert owner.delete(f"/api/closures/{day}").status_code == 404


def test_closure_validation(owner):
    assert owner.post("/api/closures", json={"date": "2020-01-01", "reason": "Libur"}).status_code == 422
    day = next_open_day().isoformat()
    assert owner.post("/api/closures", json={"date": day, "reason": "x"}).status_code == 422
    owner.post("/api/closures", json={"date": day, "reason": "Libur nasional"})
    assert owner.post("/api/closures", json={"date": day, "reason": "Libur nasional"}).status_code == 409


def test_manual_generation_endpoint_is_idempotent(session, admin, data):
    sub = future_sub(session, data)
    session.query(Order).filter(Order.subscription_id == sub.id).delete()
    session.commit()
    first = admin.post("/api/orders/generate").json()["created"]
    second = admin.post("/api/orders/generate").json()["created"]
    assert first >= 1 and second == 0


def test_dashboard_and_customer_detail_show_subscriptions(session, owner, data):
    ani, _ = data
    future_sub(session, data)
    assert owner.get("/api/dashboard").json()["subscriptions_active"] == 1
    detail = owner.get(f"/api/customers/{ani.id}").json()
    assert detail["subscriptions"][0]["plan"] == "Sarapan Harian"


# ---- penjadwal ------------------------------------------------------------------------------------


def test_scheduler_generates_orders_once_per_run(session, data):
    from bekalin_api import scheduler

    sub = future_sub(session, data)
    session.query(Order).filter(Order.subscription_id == sub.id).delete()
    session.commit()
    assert scheduler.generate_once() >= 1
    assert scheduler.generate_once() == 0


def test_app_starts_and_stops_cleanly_with_the_scheduler_on(monkeypatch, data):
    from bekalin_api.config import get_settings

    monkeypatch.setattr(get_settings(), "scheduler_enabled", True)
    monkeypatch.setattr(get_settings(), "scheduler_interval_seconds", 3600)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

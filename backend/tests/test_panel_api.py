from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bekalin_api import auth, ledger, orders
from bekalin_api.channels import get_simulator
from bekalin_api.main import app
from bekalin_api.models import AuditLog, Conversation, Customer, Plan, User

WIB = ZoneInfo("Asia/Jakarta")
PASSWORD = "kata-sandi-panjang"


@pytest.fixture(autouse=True)
def clean_outbox():
    get_simulator().clear()
    yield
    get_simulator().clear()


def login_as(session, role: str, username: str | None = None) -> TestClient:
    username = username or role
    session.add(User(username=username, password_hash=auth.hash_password(PASSWORD), role=role))
    session.commit()
    client = TestClient(app, headers={auth.CSRF_HEADER: auth.CSRF_VALUE})
    assert (
        client.post("/api/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
    )
    return client


@pytest.fixture
def owner(session):
    return login_as(session, "owner")


@pytest.fixture
def admin(session):
    return login_as(session, "admin")


@pytest.fixture
def data(session):
    ani = Customer(phone="6281200000001", name="Ani", address="Jl. Melati 1")
    budi = Customer(phone="6281200000002", name="Budi")
    plan = Plan(code="sarapan", name="Sarapan Harian", meal_type="breakfast", daily_price=15_000)
    session.add_all([ani, budi, plan])
    session.flush()
    ledger.top_up(session, ani, 60_000, idempotency_key="seed-1", reason="awal")
    session.commit()
    return ani, budi, plan


# ---- dasbor -------------------------------------------------------------------------------------


def test_dashboard_summarises_the_business(session, owner, data):
    ani, _, plan = data
    tomorrow = date.fromordinal(datetime.now(WIB).date().toordinal() + 1)
    orders.place_order(session, ani, plan, tomorrow, 3, now=datetime.now(WIB).replace(hour=1))
    session.add(Conversation(phone="62811", state="idle", handed_over=True, context={}))
    session.commit()
    body = owner.get("/api/dashboard").json()
    assert body["customers"] == 2
    assert body["total_balance"] == 60_000
    assert body["orders_tomorrow"]["placed"] == 1 and body["orders_tomorrow"]["portions"] == 3
    assert body["handed_over"] == 1
    assert len(body["portions_next_7_days"]) == 7
    assert body["portions_next_7_days"][0]["portions"] == 3
    assert "T" in body["next_cutoff"]


# ---- pelanggan ----------------------------------------------------------------------------------


def test_customer_list_has_balances_and_search(owner, data):
    rows = owner.get("/api/customers").json()
    assert {r["name"]: r["balance"] for r in rows} == {"Ani": 60_000, "Budi": 0}
    assert [r["name"] for r in owner.get("/api/customers", params={"q": "bud"}).json()] == ["Budi"]
    assert [r["name"] for r in owner.get("/api/customers", params={"q": "0001"}).json()] == ["Ani"]


def test_customer_detail_has_ledger_and_orders(session, owner, data):
    ani, _, plan = data
    orders.place_order(session, ani, plan, date(2026, 12, 20), 1, now=datetime(2026, 12, 9, 8, tzinfo=WIB))
    session.commit()
    detail = owner.get(f"/api/customers/{ani.id}").json()
    assert detail["balance"] == 60_000
    assert detail["ledger"][0]["amount"] == 60_000 and detail["ledger"][0]["kind"] == "topup"
    assert detail["orders"][0]["plan"] == "Sarapan Harian" and detail["orders"][0]["total"] == 15_000
    assert owner.get("/api/customers/99999").status_code == 404


# ---- top-up -------------------------------------------------------------------------------------


def topup(client, customer, amount=25_000, key="topup-0001", reason="transfer bank"):
    return client.post(
        f"/api/customers/{customer.id}/topups",
        json={"amount": amount, "idempotency_key": key, "reason": reason},
    )


def test_owner_topup_notifies_customer_and_is_audited(session, owner, data):
    _, budi, _ = data
    r = topup(owner, budi)
    assert r.status_code == 200 and r.json()["balance"] == 25_000
    assert any(phone == budi.phone and "Rp 25.000" in text for phone, text in get_simulator().outbox)
    session.expire_all()
    assert "topup" in [a.action for a in session.scalars(select(AuditLog))]


def test_topup_is_idempotent(session, owner, data):
    _, budi, _ = data
    first, second = topup(owner, budi), topup(owner, budi)
    assert first.json()["transaction_id"] == second.json()["transaction_id"]
    assert second.json()["balance"] == 25_000
    assert len(get_simulator().outbox) == 1  # pesan ulang tidak dikirim dua kali


def test_topup_same_key_other_amount_is_a_conflict(owner, data):
    _, budi, _ = data
    topup(owner, budi)
    assert topup(owner, budi, amount=30_000).status_code == 409


def test_admin_topup_is_limited_but_owner_is_not(admin, owner, data):
    _, budi, _ = data
    assert topup(admin, budi, amount=500_000, key="adm-limit-1").status_code == 200
    assert topup(admin, budi, amount=500_001, key="adm-limit-2").status_code == 403
    assert topup(owner, budi, amount=2_000_000, key="own-big-001").status_code == 200


@pytest.mark.parametrize(
    "payload", [{"amount": 0}, {"amount": -5}, {"reason": "x"}, {"idempotency_key": "ab"}]
)
def test_topup_validation(owner, data, payload):
    _, budi, _ = data
    body = {"amount": 1000, "idempotency_key": "topup-0001", "reason": "tes top-up", **payload}
    assert owner.post(f"/api/customers/{budi.id}/topups", json=body).status_code == 422


# ---- pesanan dan batas jam ------------------------------------------------------------------------


def test_orders_list_filters_by_date_and_status(session, owner, data):
    ani, budi, plan = data
    now = datetime(2026, 12, 9, 8, tzinfo=WIB)
    orders.place_order(session, ani, plan, date(2026, 12, 20), 2, now=now)
    skipped = orders.place_order(session, budi, plan, date(2026, 12, 20), 1, now=now)
    orders.skip_order(session, skipped, now=now)
    orders.place_order(session, ani, plan, date(2026, 12, 21), 1, now=now)
    session.commit()
    day = owner.get("/api/orders", params={"date": "2026-12-20"}).json()
    assert {o["customer"] for o in day} == {"Ani", "Budi"} and day[0]["plan"] == "Sarapan Harian"
    placed = owner.get("/api/orders", params={"date": "2026-12-20", "status": "placed"}).json()
    assert [o["customer"] for o in placed] == ["Ani"] and placed[0]["total"] == 30_000


def test_cutoff_refuses_before_time(owner):
    assert owner.post("/api/orders/cutoff/2099-01-01").status_code == 409


def test_cutoff_charges_notifies_and_is_audited(session, admin, data):
    ani, budi, plan = data
    past = date(2026, 1, 15)
    now = datetime(2026, 1, 10, 8, tzinfo=WIB)
    orders.place_order(session, ani, plan, past, 1, now=now)
    orders.place_order(session, budi, plan, past, 1, now=now)
    session.commit()
    r = admin.post(f"/api/orders/cutoff/{past}")
    assert r.status_code == 200
    assert {x["outcome"] for x in r.json()["results"]} == {"confirmed", "released"}
    texts = " ".join(t for _, t in get_simulator().outbox)
    assert "terkonfirmasi" in texts and "dilepas" in texts
    session.expire_all()
    assert "cutoff" in [a.action for a in session.scalars(select(AuditLog))]


# ---- percakapan ---------------------------------------------------------------------------------


def test_handed_over_conversations_can_be_closed(session, admin):
    conv = Conversation(phone="6281234", state="idle", handed_over=True, context={})
    session.add(conv)
    session.commit()
    listing = admin.get("/api/conversations", params={"handed_over": "true"}).json()
    assert [c["phone"] for c in listing] == ["6281234"]
    assert admin.post(f"/api/conversations/{conv.id}/close-handover").status_code == 200
    assert admin.get("/api/conversations", params={"handed_over": "true"}).json() == []
    assert admin.post("/api/conversations/99999/close-handover").status_code == 404


# ---- paket --------------------------------------------------------------------------------------


def test_plans_list_for_admin_but_only_owner_writes(owner, admin, data):
    assert admin.get("/api/plans").json()[0]["code"] == "sarapan"
    body = {"code": "bekal", "name": "Bekal Siang", "meal_type": "lunch_box", "daily_price": 20_000}
    assert admin.post("/api/plans", json=body).status_code == 403
    created = owner.post("/api/plans", json=body)
    assert created.status_code == 200 and created.json()["active"] is True
    assert owner.post("/api/plans", json=body).status_code == 409


def test_owner_can_change_price_and_deactivate_without_touching_old_orders(session, owner, data):
    ani, _, plan = data
    order = orders.place_order(
        session, ani, plan, date(2026, 12, 20), 1, now=datetime(2026, 12, 9, 8, tzinfo=WIB)
    )
    session.commit()
    r = owner.patch(f"/api/plans/{plan.id}", json={"daily_price": 18_000, "active": False})
    assert r.status_code == 200 and r.json()["daily_price"] == 18_000 and r.json()["active"] is False
    session.expire_all()
    assert session.get(type(order), order.id).unit_price == 15_000  # harga pesanan lama tetap


@pytest.mark.parametrize(
    "payload", [{"daily_price": 0}, {"meal_type": "dinner"}, {"code": "Kode Salah"}, {"name": ""}]
)
def test_plan_validation(owner, payload):
    body = {"code": "baru", "name": "Baru", "meal_type": "both", "daily_price": 10_000, **payload}
    assert owner.post("/api/plans", json=body).status_code == 422


# ---- audit dan matriks peran ----------------------------------------------------------------------


def test_audit_log_is_owner_only(owner, admin, data):
    _, budi, _ = data
    topup(owner, budi)
    entries = owner.get("/api/audit").json()
    assert entries[0]["action"] == "topup" and entries[0]["actor"] == "owner"
    assert admin.get("/api/audit").status_code == 403


@pytest.mark.parametrize(
    "path",
    ["/api/dashboard", "/api/customers", "/api/orders", "/api/plans", "/api/conversations", "/api/audit"],
)
def test_cook_and_unauthenticated_get_nothing(session, path):
    cook = login_as(session, "cook")
    assert cook.get(path).status_code == 403
    anonymous = TestClient(app, headers={auth.CSRF_HEADER: auth.CSRF_VALUE})
    assert anonymous.get(path).status_code == 401

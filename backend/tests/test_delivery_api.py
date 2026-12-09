import pytest

from bekalin_api import ledger, orders
from bekalin_api.channels import get_simulator
from bekalin_api.models import Customer, Order, Plan
from tests.test_panel_subscriptions import login_as


@pytest.fixture(autouse=True)
def clean_outbox():
    get_simulator().clear()
    yield
    get_simulator().clear()


@pytest.fixture
def stop(session):
    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    ani = Customer(phone="6281200000001", name="Ani", address="Jl. Melati 3")
    session.add_all([plan, ani])
    session.flush()
    ledger.top_up(session, ani, 50_000, idempotency_key="seed", reason="uji")
    charge = ledger.charge(session, ani, 15_000, idempotency_key="c", reason="uji")
    order = Order(customer_id=ani.id, plan_id=plan.id, delivery_date=orders.now_local().date(), quantity=1,
                  unit_price=15_000, status="confirmed", charge_txn_id=charge.id)  # fmt: skip
    session.add(order)
    session.commit()
    return ani, order


def test_zone_and_slot_management_and_placement(session, stop):
    admin = login_as(session, "admin")
    ani, _ = stop
    zone = admin.post("/api/zones", json={"name": "Selatan"}).json()
    slot = admin.post("/api/slots", json={"label": "06.00-08.00", "sort_order": 1}).json()
    assert admin.post("/api/zones", json={"name": "Selatan"}).status_code == 409
    assert admin.post("/api/slots", json={"label": "06.00-08.00"}).status_code == 409
    r = admin.patch(
        f"/api/customers/{ani.id}/delivery",
        json={"zone_id": zone["id"], "slot_id": slot["id"], "address": "Jl. Baru 9"},
    )
    assert r.status_code == 200 and r.json()["address"] == "Jl. Baru 9"
    assert admin.get(f"/api/customers/{ani.id}").json()["zone_id"] == zone["id"]
    assert admin.patch(f"/api/customers/{ani.id}/delivery", json={"zone_id": 999}).status_code == 422
    assert admin.patch(f"/api/zones/{zone['id']}", json={"active": False}).json()["active"] is False


def test_courier_sees_the_route_but_nothing_else(session, stop):
    courier = login_as(session, "courier")
    sheet = courier.get("/api/route").json()
    assert sheet["total"] == 1 and sheet["groups"][0]["stops"][0]["address"] == "Jl. Melati 3"
    for path in (
        "/api/customers",
        "/api/orders",
        "/api/dashboard",
        "/api/reports",
        "/api/zones",
        "/api/payments",
    ):
        assert courier.get(path).status_code == 403, path


def test_cook_has_no_route_access(session, stop):
    cook = login_as(session, "cook")
    assert cook.get("/api/route").status_code == 403


def test_courier_records_delivered(session, stop):
    _, order = stop
    courier = login_as(session, "courier")
    sheet = courier.post(f"/api/route/{order.id}/result", json={"status": "delivered"}).json()
    assert sheet["done"] == 1 and sheet["groups"][0]["stops"][0]["result"] == "delivered"


def test_failed_delivery_refunds_notifies_and_is_final(session, stop):
    ani, order = stop
    courier = login_as(session, "courier")
    assert courier.post(f"/api/route/{order.id}/result", json={"status": "failed"}).status_code == 409
    r = courier.post(f"/api/route/{order.id}/result", json={"status": "failed", "reason": "rumah kosong"})
    assert r.status_code == 200 and r.json()["failed"] == 0  # pesanan dibatalkan, tak lagi di rute
    session.expire_all()
    assert ledger.customer_balance(session, ani) == 50_000
    text = get_simulator().outbox[-1][1]
    assert "rumah kosong" in text and "Rp 15.000 dikembalikan" in text
    assert courier.post(f"/api/route/{order.id}/result", json={"status": "delivered"}).status_code == 409


def test_unknown_order_is_404(session, stop):
    assert (
        login_as(session, "courier").post("/api/route/9999/result", json={"status": "delivered"}).status_code
        == 404
    )

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from bekalin_api import delivery, ledger
from bekalin_api.config import Settings
from bekalin_api.models import Customer, Delivery, DeliverySlot, DeliveryZone, Order, Plan

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=ZoneInfo("Asia/Jakarta"))
DAY = NOW.date()


@pytest.fixture
def world(session):
    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    z1, z2 = DeliveryZone(name="Selatan"), DeliveryZone(name="Utara")
    early = DeliverySlot(label="06.00-08.00", sort_order=1)
    late = DeliverySlot(label="11.00-13.00", sort_order=2)
    session.add_all([plan, z1, z2, early, late])
    session.flush()
    people = [
        Customer(phone="6281200000001", name="Budi", address="Jl. A 1", zone_id=z2.id, slot_id=late.id),
        Customer(phone="6281200000002", name="Ani", address="Jl. B 2", zone_id=z1.id, slot_id=early.id),
        Customer(phone="6281200000003", name="Citra", address="Jl. C 3", zone_id=z1.id, slot_id=early.id),
        Customer(phone="6281200000004", name="Dodi"),  # belum diatur
    ]
    session.add_all(people)
    session.flush()
    made = []
    for c in people:
        ledger.top_up(session, c, 100_000, idempotency_key=f"seed-{c.id}", reason="uji")
        charge = ledger.charge(session, c, 15_000, idempotency_key=f"c-{c.id}", reason="uji")
        o = Order(customer_id=c.id, plan_id=plan.id, delivery_date=DAY, quantity=1, unit_price=15_000,
                  status="confirmed", charge_txn_id=charge.id)  # fmt: skip
        session.add(o)
        made.append(o)
    session.add(  # pesanan yang belum terkonfirmasi tidak ikut rute
        Order(
            customer_id=people[0].id,
            plan_id=plan.id,
            delivery_date=DAY,
            quantity=9,
            unit_price=15_000,
            status="released",
        )  # fmt: skip
    )
    session.commit()
    return people, made


def test_route_groups_by_slot_then_zone_and_sorts_stops(session, world):
    sheet = delivery.route_sheet(session, DAY)
    assert [(g["slot"], g["zone"]) for g in sheet["groups"]] == [
        ("06.00-08.00", "Selatan"), ("11.00-13.00", "Utara"), (delivery.NO_SLOT, delivery.NO_ZONE),
    ]  # fmt: skip
    assert [s["customer"] for s in sheet["groups"][0]["stops"]] == ["Ani", "Citra"]
    assert sheet["total"] == 4 and sheet["done"] == 0
    first = sheet["groups"][0]["stops"][0]
    assert first["address"] == "Jl. B 2" and first["plan"] == "Sarapan"


def test_delivered_and_neighbour_are_recorded_and_counted(session, world):
    _, orders_ = world
    delivery.record(session, orders_[0], "delivered", None, actor="kurir", now=NOW)
    delivery.record(session, orders_[1], "neighbour", "titip ke Bu Rah", actor="kurir", now=NOW)
    session.commit()
    sheet = delivery.route_sheet(session, DAY)
    assert sheet["done"] == 2 and sheet["failed"] == 0
    assert {s["result"] for g in sheet["groups"] for s in g["stops"]} == {"delivered", "neighbour", None}


def test_failed_needs_a_reason(session, world):
    with pytest.raises(delivery.DeliveryError):
        delivery.record(session, world[1][0], "failed", " ", actor="kurir", now=NOW)
    with pytest.raises(delivery.DeliveryError):
        delivery.record(session, world[1][0], "hilang", None, actor="kurir", now=NOW)


def test_failed_with_refund_rule_cancels_and_returns_the_money_once(session, world):
    people, orders_ = world
    refund_rule = Settings(failed_delivery_rule="refund")
    out = delivery.record(
        session, orders_[0], "failed", "rumah kosong", actor="kurir", now=NOW, settings=refund_rule
    )
    session.commit()
    assert out.refunded == 15_000 and orders_[0].status == "cancelled"
    assert ledger.customer_balance(session, people[0]) == 100_000
    with pytest.raises(delivery.DeliveryError):  # final: tidak bisa diubah, tidak bisa refund dua kali
        delivery.record(session, orders_[0], "delivered", None, actor="kurir", now=NOW, settings=refund_rule)
    assert ledger.customer_balance(session, people[0]) == 100_000


def test_failed_with_charge_rule_keeps_the_order_charged(session, world):
    people, orders_ = world
    out = delivery.record(
        session, orders_[1], "failed", "tidak bisa dihubungi", actor="kurir", now=NOW,
        settings=Settings(failed_delivery_rule="charge"),
    )  # fmt: skip
    session.commit()
    assert out.refunded == 0 and orders_[1].status == "confirmed"
    assert ledger.customer_balance(session, people[1]) == 85_000


def test_delivered_can_be_corrected_to_failed(session, world):
    _, orders_ = world
    delivery.record(session, orders_[2], "delivered", None, actor="kurir", now=NOW)
    out = delivery.record(
        session, orders_[2], "failed", "salah catat: tidak ada orang", actor="kurir", now=NOW
    )
    assert out.refunded == 15_000 and session.get(Delivery, orders_[2].id).status == "failed"


def test_cannot_deliver_the_future_or_an_unconfirmed_order(session, world):
    people, orders_ = world
    future = Order(customer_id=people[0].id, plan_id=orders_[0].plan_id, delivery_date=DAY.replace(day=20),
                   quantity=1, unit_price=1, status="confirmed")  # fmt: skip
    released = session.scalars(select(Order).where(Order.status == "released")).one()
    session.add(future)
    session.flush()
    with pytest.raises(delivery.DeliveryError):
        delivery.record(session, future, "delivered", None, actor="kurir", now=NOW)
    with pytest.raises(delivery.DeliveryError):
        delivery.record(session, released, "delivered", None, actor="kurir", now=NOW)

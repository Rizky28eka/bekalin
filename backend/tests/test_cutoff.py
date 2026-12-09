from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from bekalin_api import cutoff, ledger
from bekalin_api.channels import SimulatorChannel
from bekalin_api.models import AuditLog, Customer, Order, Plan

TZ = ZoneInfo("Asia/Jakarta")
DAY = datetime(2026, 12, 15).date()
AFTER = datetime(2026, 12, 14, 18, 5, tzinfo=TZ)  # lewat batas jam untuk 15 Des
BEFORE = datetime(2026, 12, 14, 17, 0, tzinfo=TZ)


@pytest.fixture
def world(session):
    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    rich = Customer(phone="6281200000001", name="Ani")
    poor = Customer(phone="6281200000002", name="Budi")
    quiet = Customer(phone="6281200000003", name="Cici", opted_out_reminders=True)
    session.add_all([plan, rich, poor, quiet])
    session.flush()
    for c in (rich, quiet):
        ledger.top_up(session, c, 100_000, idempotency_key=f"seed-{c.id}", reason="uji")
    for c in (rich, poor, quiet):
        session.add(
            Order(customer_id=c.id, plan_id=plan.id, delivery_date=DAY, quantity=1, unit_price=15_000)
        )
    session.commit()
    return plan, rich, poor, quiet


def statuses(session):
    return {o.customer_id: o.status for o in session.scalars(select(Order))}


def test_nothing_happens_before_the_cutoff(session, world):
    out = SimulatorChannel()
    assert cutoff.run_due(session, out, now=BEFORE) == {}
    assert set(statuses(session).values()) == {"placed"} and out.outbox == []


def test_charges_due_days_and_notifies(session, world):
    _, rich, poor, quiet = world
    out = SimulatorChannel()
    done = cutoff.run_due(session, out, now=AFTER)
    assert done == {DAY: 3}
    assert statuses(session) == {rich.id: "confirmed", poor.id: "released", quiet.id: "confirmed"}
    assert ledger.customer_balance(session, rich) == 85_000
    texts = {phone: text for phone, text in out.outbox}
    assert "terkonfirmasi" in texts[rich.phone] and "saldo kurang" in texts[poor.phone]
    assert quiet.phone not in texts  # yang berhenti pengingat tidak dikirimi konfirmasi
    entry = session.scalars(select(AuditLog).where(AuditLog.action == "cutoff")).one()
    assert entry.actor == "sistem" and entry.details["count"] == 3


def test_running_twice_never_charges_twice(session, world):
    _, rich, _, _ = world
    out = SimulatorChannel()
    cutoff.run_due(session, out, now=AFTER)
    again = cutoff.run_due(session, out, now=AFTER + timedelta(hours=1))
    assert again == {} and ledger.customer_balance(session, rich) == 85_000
    assert len(out.outbox) == 2


def test_catches_up_on_days_missed_while_down(session, world):
    plan, rich, _, _ = world
    older = DAY - timedelta(days=1)
    session.add(
        Order(customer_id=rich.id, plan_id=plan.id, delivery_date=older, quantity=1, unit_price=15_000)
    )
    session.commit()
    done = cutoff.run_due(session, SimulatorChannel(), now=AFTER)
    assert set(done) == {older, DAY}


def test_a_failing_send_does_not_undo_the_charge(session, world):
    _, rich, _, _ = world

    class Broken(SimulatorChannel):
        def send_text(self, phone, text):
            raise RuntimeError("WhatsApp mati")

    cutoff.run_due(session, Broken(), now=AFTER)
    assert ledger.customer_balance(session, rich) == 85_000
    assert statuses(session)[rich.id] == "confirmed"

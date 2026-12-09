from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from bekalin_api import ledger, messaging, reminders
from bekalin_api.channels import SimulatorChannel
from bekalin_api.config import Settings
from bekalin_api.models import Conversation, Customer, Order, Plan, ReminderSent

TZ = ZoneInfo("Asia/Jakarta")
TOMORROW = date(2026, 12, 15)
IN_WINDOW = datetime(2026, 12, 14, 16, 30, tzinfo=TZ)  # 1,5 jam sebelum 18.00
TOO_EARLY = datetime(2026, 12, 14, 12, 0, tzinfo=TZ)
TOO_LATE = datetime(2026, 12, 14, 18, 1, tzinfo=TZ)
SETTINGS = Settings(reminder_lead_hours=2, low_balance_days=3)


@pytest.fixture
def plan(session):
    p = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    session.add(p)
    session.commit()
    return p


def customer(session, plan, name, balance, days=(0,), **kw):
    c = Customer(phone=f"62812{abs(hash(name)) % 10**8:08d}", name=name, **kw)
    session.add(c)
    session.flush()
    if balance:
        ledger.top_up(session, c, balance, idempotency_key=f"seed-{c.id}", reason="uji")
    for offset in days:
        session.add(
            Order(customer_id=c.id, plan_id=plan.id, delivery_date=TOMORROW + timedelta(days=offset),
                  quantity=1, unit_price=plan.daily_price)
        )  # fmt: skip
    session.commit()
    return c


def run(session, now=IN_WINDOW):
    out = SimulatorChannel()
    return reminders.run_due(session, out, now=now, settings=SETTINGS), out


def test_only_inside_the_window_before_the_cutoff(session, plan):
    customer(session, plan, "Ani", 0)
    assert run(session, TOO_EARLY)[0] == 0
    assert run(session, TOO_LATE)[0] == 0
    assert run(session)[0] == 1


def test_urgent_when_tomorrow_is_not_covered(session, plan):
    customer(session, plan, "Ani", 5_000)
    sent, out = run(session)
    text = out.outbox[0][1]
    assert sent == 1 and "Rp 5.000" in text and "Rp 15.000" in text and "18.00" in text and "dilepas" in text


def test_low_when_tomorrow_is_covered_but_later_days_are_not(session, plan):
    customer(session, plan, "Budi", 20_000, days=(0, 1, 2))
    sent, out = run(session)
    assert sent == 1 and "hanya cukup untuk 1 dari 3 hari" in out.outbox[0][1]


def test_no_reminder_when_balance_covers_everything(session, plan):
    customer(session, plan, "Cici", 45_000, days=(0, 1, 2))
    assert run(session)[0] == 0


def test_opted_out_and_unrelated_customers_are_left_alone(session, plan):
    customer(session, plan, "Dodi", 0, opted_out_reminders=True)
    customer(session, plan, "Eko", 0, days=())
    assert run(session)[0] == 0


def test_once_per_customer_per_day(session, plan):
    customer(session, plan, "Ani", 0)
    assert run(session)[0] == 1
    assert run(session, IN_WINDOW + timedelta(minutes=10))[0] == 0
    assert session.scalar(select(func.count()).select_from(ReminderSent)) == 1


def test_failed_send_is_retried_next_round(session, plan):
    customer(session, plan, "Ani", 0)

    class Broken(SimulatorChannel):
        def send_template(self, phone, text):
            raise RuntimeError("mati")

    assert reminders.run_due(session, Broken(), now=IN_WINDOW, settings=SETTINGS) == 0
    assert session.scalar(select(func.count()).select_from(ReminderSent)) == 0
    assert run(session)[0] == 1


def test_text_inside_the_24h_window_and_template_outside_it(session, plan):
    inside = customer(session, plan, "Ani", 0)
    outside = customer(session, plan, "Budi", 0)
    session.add(
        Conversation(
            phone=inside.phone, customer_id=inside.id, last_inbound_at=IN_WINDOW - timedelta(hours=3)
        )
    )
    session.add(
        Conversation(
            phone=outside.phone, customer_id=outside.id, last_inbound_at=IN_WINDOW - timedelta(hours=30)
        )
    )
    session.commit()
    _, out = run(session)
    assert [p for p, _ in out.templates] == [outside.phone]
    assert {p for p, _ in out.outbox} == {inside.phone, outside.phone}


def test_customer_who_never_wrote_gets_a_template(session, plan):
    c = customer(session, plan, "Ani", 0)
    assert not messaging.in_window(session, c, IN_WINDOW)

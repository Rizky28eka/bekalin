from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from bekalin_api import ledger, orders, subscriptions
from bekalin_api.models import Customer, Order, Plan

WIB = ZoneInfo("Asia/Jakarta")
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=WIB)  # Rabu; batas jam untuk Kamis 10 Des belum lewat
MON_FRI = [1, 2, 3, 4, 5]


def dates_of(session, sub, *statuses):
    stmt = select(Order.delivery_date).where(Order.subscription_id == sub.id).order_by(Order.delivery_date)
    if statuses:
        stmt = stmt.where(Order.status.in_(statuses))
    return list(session.scalars(stmt))


@pytest.fixture
def setup(session):
    customer = Customer(phone="6281200000001", name="Ani")
    plan = Plan(code="sarapan", name="Sarapan Harian", meal_type="breakfast", daily_price=15_000)
    session.add_all([customer, plan])
    session.flush()
    return customer, plan


def make(session, setup, weekdays=None, qty=2, now=NOW):
    customer, plan = setup
    return subscriptions.create_subscription(
        session, customer, plan, MON_FRI if weekdays is None else weekdays, qty, now=now
    )


def test_creating_a_subscription_generates_orders_for_the_next_week(session, setup):
    sub = make(session, setup)
    assert dates_of(session, sub) == [date(2026, 12, d) for d in (10, 11, 14, 15, 16)]
    first = session.scalar(select(Order).where(Order.subscription_id == sub.id).order_by(Order.delivery_date))
    assert (first.status, first.quantity, first.unit_price) == ("placed", 2, 15_000)


def test_start_date_skips_days_whose_cutoff_has_passed(session, setup):
    late = NOW.replace(hour=19)  # batas jam untuk 10 Des (18:00 tgl 9) sudah lewat
    sub = make(session, setup, now=late)
    assert sub.start_date == date(2026, 12, 11)
    assert dates_of(session, sub)[0] == date(2026, 12, 11)


def test_generation_is_idempotent(session, setup):
    make(session, setup)
    assert subscriptions.generate_orders(session, now=NOW) == []


def test_customer_skip_is_respected_by_later_generation(session, setup):
    sub = make(session, setup)
    order = session.scalar(select(Order).where(Order.delivery_date == date(2026, 12, 11)))
    orders.skip_order(session, order, now=NOW)
    subscriptions.generate_orders(session, now=NOW)
    assert dates_of(session, sub, "skipped") == [date(2026, 12, 11)]
    assert date(2026, 12, 11) not in dates_of(session, sub, "placed")


def test_pause_until_a_date_cancels_only_earlier_days(session, setup):
    sub = make(session, setup)
    subscriptions.pause(session, sub, date(2026, 12, 14), now=NOW)
    assert sub.status == "paused"
    assert dates_of(session, sub, "cancelled") == [date(2026, 12, 10), date(2026, 12, 11)]
    assert dates_of(session, sub, "placed") == [date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)]


def test_open_ended_pause_cancels_everything_and_blocks_generation(session, setup):
    sub = make(session, setup)
    subscriptions.pause(session, sub, None, now=NOW)
    assert dates_of(session, sub, "placed") == []
    assert subscriptions.generate_orders(session, now=NOW) == []


def test_pause_date_must_be_in_the_future(session, setup):
    sub = make(session, setup)
    for bad in (date(2026, 12, 9), date(2026, 12, 1)):
        with pytest.raises(subscriptions.InvalidPause):
            subscriptions.pause(session, sub, bad, now=NOW)


def test_resume_brings_back_the_cancelled_days(session, setup):
    sub = make(session, setup)
    subscriptions.pause(session, sub, None, now=NOW)
    subscriptions.resume(session, sub, now=NOW)
    assert sub.status == "active" and sub.paused_until is None
    assert dates_of(session, sub, "placed") == [date(2026, 12, d) for d in (10, 11, 14, 15, 16)]


def test_a_pause_ends_by_itself_when_its_date_arrives(session, setup):
    sub = make(session, setup)
    subscriptions.pause(session, sub, date(2026, 12, 11), now=NOW)
    next_day = datetime(2026, 12, 11, 9, 0, tzinfo=WIB)
    subscriptions.generate_orders(session, now=next_day)
    assert sub.status == "active"


def test_orders_past_their_cutoff_are_never_touched_by_pause(session, setup):
    customer, plan = setup
    sub = make(session, setup)
    ledger.top_up(session, customer, 100_000, idempotency_key="p1", reason="x")
    orders.close_cutoff(session, date(2026, 12, 10), now=NOW.replace(hour=18))  # 10 Des ditagih
    subscriptions.pause(session, sub, None, now=NOW.replace(hour=19))
    assert dates_of(session, sub, "confirmed") == [date(2026, 12, 10)]
    assert date(2026, 12, 11) not in dates_of(session, sub, "placed")


def test_stop_cancels_future_orders_and_is_final(session, setup):
    sub = make(session, setup)
    subscriptions.stop(session, sub, now=NOW)
    assert sub.status == "stopped" and dates_of(session, sub, "placed") == []
    assert subscriptions.generate_orders(session, now=NOW) == []
    with pytest.raises(subscriptions.SubscriptionError):
        subscriptions.resume(session, sub, now=NOW)


def test_change_applies_from_the_next_cutoff_and_keeps_paid_days(session, setup):
    customer, plan = setup
    sub = make(session, setup, qty=2)
    ledger.top_up(session, customer, 100_000, idempotency_key="p1", reason="x")
    orders.close_cutoff(session, date(2026, 12, 10), now=NOW.replace(hour=18))
    changed = NOW.replace(hour=19)
    subscriptions.update(session, sub, now=changed, quantity=3, weekdays=[1, 3])
    paid = session.scalar(select(Order).where(Order.delivery_date == date(2026, 12, 10)))
    assert (paid.status, paid.quantity) == ("confirmed", 2)
    placed = session.scalars(
        select(Order).where(Order.subscription_id == sub.id, Order.status == "placed")
    ).all()
    assert sorted(o.delivery_date for o in placed) == [date(2026, 12, 14), date(2026, 12, 16)]
    assert {o.quantity for o in placed} == {3}


def test_end_date_is_respected(session, setup):
    customer, plan = setup
    sub = subscriptions.create_subscription(
        session, customer, plan, MON_FRI, 1, now=NOW, end_date=date(2026, 12, 11)
    )
    assert dates_of(session, sub) == [date(2026, 12, 10), date(2026, 12, 11)]


def test_cannot_subscribe_to_an_inactive_plan(session, setup):
    customer, plan = setup
    plan.active = False
    with pytest.raises(subscriptions.SubscriptionError):
        subscriptions.create_subscription(session, customer, plan, MON_FRI, 1, now=NOW)


def test_deactivating_a_plan_stops_new_orders_but_keeps_the_subscription(session, setup):
    customer, plan = setup
    sub = make(session, setup)
    plan.active = False
    session.flush()
    later = datetime(2026, 12, 10, 9, 0, tzinfo=WIB)
    assert subscriptions.generate_orders(session, now=later) == []
    assert sub.status == "active"


def test_manual_order_for_the_same_day_is_left_alone(session, setup):
    customer, plan = setup
    manual = orders.place_order(session, customer, plan, date(2026, 12, 11), 5, now=NOW)
    sub = make(session, setup)
    assert date(2026, 12, 11) not in dates_of(session, sub)
    assert manual.status == "placed" and manual.quantity == 5


def test_one_open_subscription_per_customer_and_plan(session, setup):
    make(session, setup)
    with pytest.raises(subscriptions.DuplicateSubscription):
        make(session, setup)


@pytest.mark.parametrize("weekdays,qty", [([], 1), ([0], 1), ([8], 1), ([1], 0), ([1], 51)])
def test_validation(session, setup, weekdays, qty):
    with pytest.raises(subscriptions.SubscriptionError):
        make(session, setup, weekdays=weekdays, qty=qty)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("senin-jumat", [1, 2, 3, 4, 5]),
        ("Sen - Jum", [1, 2, 3, 4, 5]),
        ("sen,rab,jum", [1, 3, 5]),
        ("senin rabu jumat", [1, 3, 5]),
        ("setiap hari", [1, 2, 3, 4, 5, 6, 7]),
        ("tiap hari", [1, 2, 3, 4, 5, 6, 7]),
        ("sabtu minggu", [6, 7]),
        ("jumat-senin", [1, 5, 6, 7]),
    ],
)
def test_parse_weekdays(text, expected):
    assert subscriptions.parse_weekdays(text) == expected


@pytest.mark.parametrize("text", ["", "foo", "senin-foo", "kapan saja"])
def test_parse_weekdays_rejects_garbage(text):
    assert subscriptions.parse_weekdays(text) is None

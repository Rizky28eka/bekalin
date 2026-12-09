from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from bekalin_api import ledger, orders
from bekalin_api.models import Customer, Plan

WIB = ZoneInfo("Asia/Jakarta")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=WIB)


@pytest.fixture
def setup(session):
    customer = Customer(phone="6281200000001", name="Ani")
    plan = Plan(code="sarapan", name="Sarapan Harian", meal_type="breakfast", daily_price=15_000)
    session.add_all([customer, plan])
    session.flush()
    return customer, plan


def test_cutoff_is_previous_day_at_configured_time():
    assert orders.cutoff_at(date(2026, 12, 11)) == at(10, 18, 0)


def test_place_order_before_cutoff_locks_price_and_status(session, setup):
    customer, plan = setup
    order = orders.place_order(session, customer, plan, date(2026, 12, 11), 2, now=at(10, 17, 59))
    assert order.status == "placed"
    assert order.unit_price == 15_000
    assert order.total == 30_000


def test_place_order_after_cutoff_is_refused(session, setup):
    customer, plan = setup
    with pytest.raises(orders.CutoffPassed):
        orders.place_order(session, customer, plan, date(2026, 12, 11), 1, now=at(10, 18, 0))


def test_place_order_for_past_date_is_refused(session, setup):
    customer, plan = setup
    with pytest.raises(orders.CutoffPassed):
        orders.place_order(session, customer, plan, date(2026, 12, 9), 1, now=at(9, 8, 0))


def test_duplicate_active_order_same_day_and_plan_is_refused(session, setup):
    customer, plan = setup
    orders.place_order(session, customer, plan, date(2026, 12, 11), 1, now=at(9, 8))
    with pytest.raises(orders.DuplicateOrder):
        orders.place_order(session, customer, plan, date(2026, 12, 11), 1, now=at(9, 9))


def test_quantity_must_be_between_1_and_50(session, setup):
    customer, plan = setup
    for bad in (0, -1, 51):
        with pytest.raises(orders.InvalidQuantity):
            orders.place_order(session, customer, plan, date(2026, 12, 11), bad, now=at(9, 8))


def test_inactive_plan_cannot_be_ordered(session, setup):
    customer, plan = setup
    plan.active = False
    with pytest.raises(orders.PlanInactive):
        orders.place_order(session, customer, plan, date(2026, 12, 11), 1, now=at(9, 8))


def test_skip_before_cutoff_frees_the_day_without_moving_money(session, setup):
    customer, plan = setup
    order = orders.place_order(session, customer, plan, date(2026, 12, 11), 1, now=at(9, 8))
    orders.skip_order(session, order, now=at(10, 12))
    assert order.status == "skipped"
    assert ledger.customer_balance(session, customer) == 0
    # hari yang sama bisa dipesan lagi setelah dilewati
    again = orders.place_order(session, customer, plan, date(2026, 12, 11), 1, now=at(10, 13))
    assert again.status == "placed"


def test_skip_after_cutoff_is_refused(session, setup):
    customer, plan = setup
    order = orders.place_order(session, customer, plan, date(2026, 12, 11), 1, now=at(9, 8))
    with pytest.raises(orders.CutoffPassed):
        orders.skip_order(session, order, now=at(10, 18, 1))


def test_close_cutoff_before_time_is_refused(session, setup):
    with pytest.raises(orders.CutoffNotReached):
        orders.close_cutoff(session, date(2026, 12, 11), now=at(10, 17, 0))


def test_close_cutoff_charges_paid_orders_and_releases_unpaid(session, setup):
    customer, plan = setup
    rich = customer
    poor = Customer(phone="6281200000002", name="Budi")
    session.add(poor)
    session.flush()
    ledger.top_up(session, rich, 40_000, idempotency_key="p1", reason="x")
    ledger.top_up(session, poor, 10_000, idempotency_key="p2", reason="x")
    o1 = orders.place_order(session, rich, plan, date(2026, 12, 11), 2, now=at(9, 8))
    o2 = orders.place_order(session, poor, plan, date(2026, 12, 11), 1, now=at(9, 9))

    result = orders.close_cutoff(session, date(2026, 12, 11), now=at(10, 18, 0))

    assert (o1.status, o2.status) == ("confirmed", "released")
    assert {r.order_id: r.outcome for r in result} == {o1.id: "confirmed", o2.id: "released"}
    assert ledger.customer_balance(session, rich) == 10_000
    assert ledger.customer_balance(session, poor) == 10_000  # tidak ditagih
    assert ledger.account_balance(session, "revenue") == 30_000


def test_close_cutoff_is_idempotent(session, setup):
    customer, plan = setup
    ledger.top_up(session, customer, 40_000, idempotency_key="p1", reason="x")
    orders.place_order(session, customer, plan, date(2026, 12, 11), 2, now=at(9, 8))
    orders.close_cutoff(session, date(2026, 12, 11), now=at(10, 18, 0))
    again = orders.close_cutoff(session, date(2026, 12, 11), now=at(10, 19, 0))
    assert again == []
    assert ledger.customer_balance(session, customer) == 10_000


def test_earlier_order_is_served_first_when_balance_covers_only_one(session, setup):
    customer, plan = setup
    plan2 = Plan(code="bekal", name="Bekal Siang", meal_type="lunch_box", daily_price=20_000)
    session.add(plan2)
    session.flush()
    ledger.top_up(session, customer, 22_000, idempotency_key="p1", reason="x")
    first = orders.place_order(session, customer, plan, date(2026, 12, 11), 1, now=at(9, 8))
    second = orders.place_order(session, customer, plan2, date(2026, 12, 11), 1, now=at(9, 9))
    orders.close_cutoff(session, date(2026, 12, 11), now=at(10, 18, 0))
    assert (first.status, second.status) == ("confirmed", "released")

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from bekalin_api import closures, ledger, orders, subscriptions
from bekalin_api.models import Customer, KitchenClosure, Order, Plan

WIB = ZoneInfo("Asia/Jakarta")
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=WIB)
DAY = date(2026, 12, 11)  # Jumat


@pytest.fixture
def setup(session):
    customer = Customer(phone="6281200000001", name="Ani")
    plan = Plan(code="sarapan", name="Sarapan Harian", meal_type="breakfast", daily_price=15_000)
    session.add_all([customer, plan])
    session.flush()
    return customer, plan


def test_closing_a_day_cancels_unpaid_orders_manual_and_subscription(session, setup):
    customer, plan = setup
    manual = orders.place_order(session, customer, plan, DAY, 1, now=NOW)
    other = Customer(phone="6281200000002", name="Budi")
    session.add(other)
    session.flush()
    subscriptions.create_subscription(session, other, plan, [1, 2, 3, 4, 5], 2, now=NOW)

    result = closures.close_day(session, DAY, "Libur nasional", actor="pemilik", now=NOW)

    assert session.get(KitchenClosure, DAY).reason == "Libur nasional"
    on_day = session.scalars(select(Order).where(Order.delivery_date == DAY)).all()
    assert {o.status for o in on_day} == {"cancelled"}
    assert manual.status == "cancelled"
    assert {c.id for c in result.customers} == {customer.id, other.id}
    assert result.refunded_total == 0


def test_closing_a_day_after_charging_refunds_in_full(session, setup):
    customer, plan = setup
    ledger.top_up(session, customer, 40_000, idempotency_key="p1", reason="x")
    order = orders.place_order(session, customer, plan, DAY, 2, now=NOW)
    orders.close_cutoff(session, DAY, now=datetime(2026, 12, 10, 18, 0, tzinfo=WIB))
    assert ledger.customer_balance(session, customer) == 10_000

    result = closures.close_day(
        session, DAY, "Dapur tutup", actor="pemilik", now=datetime(2026, 12, 10, 19, 0, tzinfo=WIB)
    )

    assert order.status == "cancelled"
    assert ledger.customer_balance(session, customer) == 40_000
    assert ledger.account_balance(session, "revenue") == 0
    assert result.refunded_total == 30_000
    assert ledger.total_of_all_entries(session) == 0


def test_released_and_skipped_orders_are_left_alone(session, setup):
    customer, plan = setup
    order = orders.place_order(session, customer, plan, DAY, 1, now=NOW)
    orders.skip_order(session, order, now=NOW)
    closures.close_day(session, DAY, "Libur", actor="pemilik", now=NOW)
    assert order.status == "skipped"


@pytest.mark.parametrize("day", [date(2026, 12, 9), date(2026, 12, 1)])
def test_past_or_today_cannot_be_closed(session, day):
    with pytest.raises(closures.ClosureError):
        closures.close_day(session, day, "Libur", actor="pemilik", now=NOW)


def test_reason_is_required_and_a_day_closes_once(session):
    with pytest.raises(closures.ClosureError):
        closures.close_day(session, DAY, "ab", actor="pemilik", now=NOW)
    closures.close_day(session, DAY, "Libur nasional", actor="pemilik", now=NOW)
    with pytest.raises(closures.ClosureError):
        closures.close_day(session, DAY, "Libur nasional", actor="pemilik", now=NOW)


def test_a_closed_day_cannot_be_ordered_and_is_not_generated(session, setup):
    customer, plan = setup
    closures.close_day(session, DAY, "Libur", actor="pemilik", now=NOW)
    with pytest.raises(orders.KitchenClosed):
        orders.place_order(session, customer, plan, DAY, 1, now=NOW)
    sub = subscriptions.create_subscription(session, customer, plan, [1, 2, 3, 4, 5], 1, now=NOW)
    dates = list(session.scalars(select(Order.delivery_date).where(Order.subscription_id == sub.id)))
    assert DAY not in dates and date(2026, 12, 10) in dates


def test_reopening_restores_subscription_orders(session, setup):
    customer, plan = setup
    sub = subscriptions.create_subscription(session, customer, plan, [1, 2, 3, 4, 5], 1, now=NOW)
    closures.close_day(session, DAY, "Libur", actor="pemilik", now=NOW)
    restored = closures.reopen_day(session, DAY, now=NOW)
    assert [o.delivery_date for o in restored] == [DAY]
    again = session.scalar(
        select(Order).where(
            Order.subscription_id == sub.id, Order.delivery_date == DAY, Order.status == "placed"
        )
    )
    assert again is not None
    assert session.get(KitchenClosure, DAY) is None


def test_reopening_an_unknown_day_is_an_error(session):
    with pytest.raises(closures.ClosureError):
        closures.reopen_day(session, DAY, now=NOW)

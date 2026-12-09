from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from bekalin_api import subscriptions
from bekalin_api.models import Customer, Order, Plan, Subscription

TZ = ZoneInfo("Asia/Jakarta")
NOW = datetime(2026, 12, 10, 9, 0, tzinfo=TZ)  # Kamis; hari pertama yang bisa dipesan: 11 Des


@pytest.fixture
def world(session):
    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000,
                weekly_discount_percent=5, monthly_discount_percent=10)  # fmt: skip
    ani = Customer(phone="6281200000001", name="Ani")
    session.add_all([plan, ani])
    session.commit()
    return plan, ani


def orders_of(session, sub):
    return list(
        session.scalars(select(Order).where(Order.subscription_id == sub.id).order_by(Order.delivery_date))
    )


def test_term_end_dates():
    assert subscriptions.term_end_for("weekly", date(2026, 12, 11)) == date(2026, 12, 17)
    assert subscriptions.term_end_for("monthly", date(2026, 12, 11)) == date(2027, 1, 10)
    assert subscriptions.term_end_for("monthly", date(2026, 1, 31)) == date(
        2026, 2, 27
    )  # 28 Feb dikurangi sehari
    assert subscriptions.term_end_for("monthly", date(2026, 12, 31)) == date(2027, 1, 30)
    assert subscriptions.term_end_for("open", date(2026, 12, 11)) is None


def test_discount_is_floored_to_whole_rupiah():
    plan = Plan(code="x", name="x", meal_type="breakfast", daily_price=15_001)
    assert subscriptions.discounted_price(plan, 10) == 13_500  # 13.500,9 -> 13.500
    assert subscriptions.discounted_price(plan, 0) == 15_001


def test_weekly_subscription_locks_the_discount_in_order_prices(session, world):
    plan, ani = world
    sub = subscriptions.create_subscription(
        session, ani, plan, [1, 2, 3, 4, 5, 6, 7], 1, now=NOW, term="weekly"
    )
    assert (sub.term_start, sub.term_end, sub.discount_percent) == (date(2026, 12, 11), date(2026, 12, 17), 5)
    prices = {o.unit_price for o in orders_of(session, sub)}
    assert prices == {14_250}  # 15.000 - 5%


def test_open_subscription_pays_the_normal_price(session, world):
    plan, ani = world
    sub = subscriptions.create_subscription(session, ani, plan, [1, 2, 3, 4, 5, 6, 7], 1, now=NOW)
    assert sub.term == "open" and sub.discount_percent == 0 and sub.term_end is None
    assert {o.unit_price for o in orders_of(session, sub)} == {15_000}


def test_auto_renew_rolls_the_term_and_rereads_the_current_discount(session, world):
    plan, ani = world
    sub = subscriptions.create_subscription(
        session, ani, plan, [1, 2, 3, 4, 5, 6, 7], 1, now=NOW, term="weekly"
    )
    plan.weekly_discount_percent = 8  # pemilik mengubah diskon sebelum masa berikutnya
    session.commit()
    later = NOW + timedelta(days=6)  # 16 Des: jendela 7 hari kini melewati 17 Des
    subscriptions.generate_orders(session, later)
    session.refresh(sub)
    rows = orders_of(session, sub)
    by_day = {o.delivery_date: o.unit_price for o in rows}
    assert by_day[date(2026, 12, 17)] == 14_250  # masa pertama tetap harga terkunci
    assert by_day[date(2026, 12, 18)] == 13_800  # masa kedua memakai diskon 8%
    assert (
        sub.term_start == date(2026, 12, 18)
        and sub.term_end == date(2026, 12, 24)
        and sub.discount_percent == 8
    )


def test_without_auto_renew_orders_stop_at_the_term_end_and_the_subscription_ends(session, world):
    plan, ani = world
    sub = subscriptions.create_subscription(
        session, ani, plan, [1, 2, 3, 4, 5, 6, 7], 1, now=NOW, term="weekly", auto_renew=False
    )
    assert max(o.delivery_date for o in orders_of(session, sub)) == date(2026, 12, 17)
    subscriptions.generate_orders(session, NOW + timedelta(days=6))
    assert max(o.delivery_date for o in orders_of(session, sub)) == date(2026, 12, 17)
    assert sub.status == "active"
    subscriptions.generate_orders(session, NOW + timedelta(days=8))  # 18 Des: masa sudah lewat
    session.refresh(sub)
    assert sub.status == "stopped"


def test_price_already_placed_is_not_changed_by_a_later_discount_change(session, world):
    plan, ani = world
    sub = subscriptions.create_subscription(
        session, ani, plan, [1, 2, 3, 4, 5, 6, 7], 1, now=NOW, term="monthly"
    )
    plan.monthly_discount_percent = 0
    session.commit()
    subscriptions.generate_orders(session, NOW + timedelta(hours=1))
    assert {o.unit_price for o in orders_of(session, sub)} == {13_500}


def test_plan_change_applies_the_new_plans_discount_from_the_next_cutoff(session, world):
    plan, ani = world
    cheaper = Plan(code="bekal", name="Bekal", meal_type="lunch_box", daily_price=20_000,
                   weekly_discount_percent=20)  # fmt: skip
    session.add(cheaper)
    session.commit()
    sub = subscriptions.create_subscription(
        session, ani, plan, [1, 2, 3, 4, 5, 6, 7], 1, now=NOW, term="weekly"
    )
    subscriptions.update(session, sub, now=NOW, plan=cheaper)
    assert sub.discount_percent == 20
    assert {o.unit_price for o in orders_of(session, sub) if o.status == "placed"} == {16_000}


def test_invalid_term_is_refused(session, world):
    plan, ani = world
    with pytest.raises(subscriptions.SubscriptionError):
        subscriptions.create_subscription(session, ani, plan, [1], 1, now=NOW, term="tahunan")
    assert session.scalar(select(Subscription)) is None

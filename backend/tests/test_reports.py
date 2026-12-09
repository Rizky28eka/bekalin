from datetime import date, timedelta

import pytest

from bekalin_api import reports
from bekalin_api.models import Customer, Order, Plan, ProductionRun, Subscription

D1 = date(2026, 12, 14)
D2 = date(2026, 12, 15)


@pytest.fixture
def world(session):
    a = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    b = Plan(code="bekal", name="Bekal", meal_type="lunch_box", daily_price=25_000)
    c = [Customer(phone=f"62812000000{i}", name=f"P{i}") for i in range(3)]
    session.add_all([a, b, *c])
    session.flush()

    def order(cust, plan, day, qty, status="confirmed"):
        session.add(
            Order(customer_id=cust.id, plan_id=plan.id, delivery_date=day, quantity=qty,
                  unit_price=plan.daily_price, status=status)
        )  # fmt: skip

    order(c[0], a, D1, 2)
    order(c[1], a, D1, 3)
    order(c[0], b, D1, 1)
    order(c[0], a, D2, 4)
    order(c[2], a, D2, 5, "released")  # tidak terhitung
    order(c[2], a, D2, 1, "skipped")
    order(c[1], b, D2, 2, "held")  # piutang, bukan terjual
    session.commit()
    return a, b, c


def test_revenue_and_portions_count_only_confirmed_orders(session, world):
    r = reports.build(session, D1, D2)
    assert r["summary"]["revenue"] == (2 + 3 + 4) * 15_000 + 25_000
    assert r["summary"]["portions_sold"] == 10
    day1, day2 = r["daily"]
    assert (day1["portions_sold"], day1["orders"]) == (6, 3) and day2["portions_sold"] == 4
    assert {p["plan"]: p["sold"] for p in r["plans"]} == {"Sarapan": 9, "Bekal": 1}


def test_receivables_from_held_orders(session, world):
    assert reports.build(session, D1, D2)["receivables"] == {"held_orders": 1, "held_total": 50_000}


def test_active_customers_in_range(session, world):
    assert reports.build(session, D1, D1)["customers"]["active"] == 2
    assert reports.build(session, D2, D2)["customers"]["active"] == 1


def test_produced_waste_and_accuracy(session, world):
    a = world[0]
    session.add(ProductionRun(delivery_date=D1, plan_id=a.id, produced=8, recorded_by="x", target=7))
    session.add(ProductionRun(delivery_date=D2, plan_id=a.id, produced=3, recorded_by="x", target=6))
    session.commit()
    r = reports.build(session, D1, D2)
    assert r["summary"]["portions_produced"] == 11
    assert r["summary"]["waste"] == 3  # 8 dimasak, 5 terjual; 3 dimasak, 4 terjual (tidak negatif)
    assert r["summary"]["waste_percent"] == round(100 * 3 / 11, 1)
    assert r["daily"][0]["portions_produced"] == 8
    acc = r["accuracy"]
    assert acc["count"] == 2 and [x["error"] for x in acc["rows"]] == [2, 2]
    assert acc["mean_abs_error"] == 2.0 and acc["bias"] == 2.0


def test_days_without_production_records_have_no_waste_or_accuracy(session, world):
    r = reports.build(session, D1, D2)
    assert r["summary"]["portions_produced"] == 0 and r["summary"]["waste_percent"] is None
    assert r["accuracy"]["count"] == 0 and r["accuracy"]["mean_abs_error"] is None


def test_new_customers_and_stopped_subscriptions(session, world):
    c = world[2][0]
    p = world[0]
    session.add(Subscription(customer_id=c.id, plan_id=p.id, weekdays=[1], quantity=1, status="stopped",
                             start_date=D1))  # fmt: skip
    session.commit()
    today = date.today()
    r = reports.build(session, today, today)
    assert r["customers"]["new"] == 3 and r["customers"]["stopped_subscriptions"] == 1
    assert reports.build(session, D1, D1)["customers"]["new"] == 0


def test_range_is_validated(session):
    with pytest.raises(reports.ReportError):
        reports.build(session, D2, D1)
    with pytest.raises(reports.ReportError):
        reports.build(session, D1, D1 + timedelta(days=reports.MAX_DAYS))


def test_csv_has_a_header_and_one_row_per_day(session, world):
    lines = reports.daily_csv(reports.build(session, D1, D2)).strip().splitlines()
    assert lines[0].startswith("tanggal,") and lines[1] == "2026-12-14,3,6,,0,100000"
    assert len(lines) == 3

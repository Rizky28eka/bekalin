from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from bekalin_api import production
from bekalin_api.models import (
    ForecastOverride,
    Ingredient,
    KitchenClosure,
    Order,
    Plan,
    RecipeLine,
)

DAY = date(2026, 12, 15)  # Selasa


@pytest.fixture
def kitchen(session):
    from bekalin_api.models import Customer

    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    box = Plan(code="bekal", name="Bekal", meal_type="lunch_box", daily_price=25_000)
    rice = Ingredient(name="Beras", unit="g", supplier="Pasar", stock=1_000)
    egg = Ingredient(name="Telur", unit="pcs", supplier="Toko A", stock=10)
    ani = Customer(phone="6281200000001", name="Ani")
    session.add_all([plan, box, rice, egg, ani])
    session.flush()
    session.add_all(
        [
            RecipeLine(plan_id=plan.id, ingredient_id=rice.id, quantity=100, waste_percent=10),
            RecipeLine(plan_id=plan.id, ingredient_id=egg.id, quantity=1, waste_percent=0),
            RecipeLine(plan_id=box.id, ingredient_id=rice.id, quantity=150, waste_percent=0),
        ]
    )
    session.commit()
    return plan, box, rice, egg, ani


def add_order(session, kitchen, day, qty, status="confirmed", plan=0, subscription=False):
    from bekalin_api.models import Customer

    ani = kitchen[4]
    p = kitchen[plan]
    if not subscription:  # satu pelanggan per paket per hari, jadi tiap pesanan tes memakai pelanggan baru
        ani = Customer(phone=f"62812{session.scalar(select(func.count(Customer.id))) + 100:08d}", name="Tamu")
        session.add(ani)
        session.flush()
    sub_id = None
    if subscription:
        from bekalin_api import subscriptions

        sub = subscriptions.create_subscription(session, ani, p, [1, 2, 3, 4, 5, 6, 7], 1)
        sub_id = sub.id
    session.add(
        Order(customer_id=ani.id, plan_id=p.id, delivery_date=day, quantity=qty, unit_price=p.daily_price,
              status=status, subscription_id=sub_id)
    )  # fmt: skip
    session.flush()


def row(sheet, plan):
    return next(r for r in sheet["plans"] if r["plan_id"] == plan.id)


def test_committed_counts_active_orders_only(session, kitchen):
    sarapan = kitchen[0]
    add_order(session, kitchen, DAY, 3, "confirmed")
    add_order(session, kitchen, DAY, 2, "placed")
    add_order(session, kitchen, DAY, 4, "skipped")
    add_order(session, kitchen, DAY, 5, "cancelled")
    sheet = production.sheet(session, DAY, today=DAY - timedelta(days=1))
    assert row(sheet, sarapan)["committed"] == 5


def test_forecast_adds_weighted_walkups_from_same_weekday(session, kitchen):
    sarapan = kitchen[0]
    add_order(session, kitchen, DAY, 10)  # sudah pasti
    # pemesan langsung (bukan langganan) di Selasa-Selasa sebelumnya: bobot 4,3,2,1 untuk 1..4 minggu lalu
    for weeks_ago, qty in {1: 8, 2: 6, 3: 4, 4: 2}.items():
        add_order(session, kitchen, DAY - timedelta(weeks=weeks_ago), qty)
    sheet = production.sheet(session, DAY, today=DAY - timedelta(days=1))
    r = row(sheet, sarapan)
    # (4*8 + 3*6 + 2*4 + 1*2) / 10 = 6.0
    assert r["walkup"] == 6
    assert r["forecast"] == 16
    assert (r["low"], r["high"]) == (12, 18)  # 10 + min(2) .. 10 + max(8)
    assert r["target"] == 16


def test_subscription_orders_do_not_count_as_walkups(session, kitchen):
    sarapan = kitchen[0]
    add_order(session, kitchen, DAY - timedelta(weeks=1), 9, subscription=True)
    sheet = production.sheet(session, DAY, today=DAY - timedelta(days=1))
    assert row(sheet, sarapan)["walkup"] == 0


def test_closed_days_are_left_out_of_history(session, kitchen):
    sarapan = kitchen[0]
    for weeks in (1, 3, 4):
        add_order(session, kitchen, DAY - timedelta(weeks=weeks), 8)
    session.add(KitchenClosure(delivery_date=DAY - timedelta(weeks=2), reason="libur", created_by="x"))
    session.flush()
    sheet = production.sheet(session, DAY, today=DAY - timedelta(days=1))
    assert row(sheet, sarapan)["walkup"] == 8  # pekan yang libur tidak menarik rata-rata ke nol


def test_safety_margin_rounds_up_and_never_goes_below_committed(session, kitchen):
    sarapan = kitchen[0]
    sarapan.safety_margin_percent = 10
    add_order(session, kitchen, DAY, 11)
    sheet = production.sheet(session, DAY, today=DAY - timedelta(days=1))
    assert row(sheet, sarapan)["target"] == 13  # ceil(11 * 1.1)


def test_override_replaces_forecast_but_not_below_committed(session, kitchen):
    sarapan, _, _, _, _ = kitchen
    add_order(session, kitchen, DAY, 10)
    production.set_override(
        session, DAY, sarapan, 25, "ada acara kantor", actor="pemilik", today=DAY - timedelta(days=1)
    )
    assert row(production.sheet(session, DAY, today=DAY - timedelta(days=1)), sarapan)["target"] == 25
    production.set_override(session, DAY, sarapan, 4, "uji", actor="pemilik", today=DAY - timedelta(days=1))
    r = row(production.sheet(session, DAY, today=DAY - timedelta(days=1)), sarapan)
    assert r["override"] == 4 and r["target"] == 10  # pesanan yang sudah pasti tetap dimasak


def test_override_needs_a_reason_and_future_day(session, kitchen):
    sarapan = kitchen[0]
    with pytest.raises(production.ProductionError):
        production.set_override(session, DAY, sarapan, 5, " ", actor="x", today=DAY - timedelta(days=1))
    with pytest.raises(production.ProductionError):
        production.set_override(session, DAY, sarapan, 5, "alasan", actor="x", today=DAY)


def test_clear_override(session, kitchen):
    sarapan = kitchen[0]
    production.set_override(session, DAY, sarapan, 25, "acara", actor="x", today=DAY - timedelta(days=1))
    production.clear_override(session, DAY, sarapan)
    assert session.scalars(select(ForecastOverride)).all() == []


def test_ingredient_needs_include_waste_and_shortage(session, kitchen):
    sarapan, box, rice, egg, _ = kitchen
    add_order(session, kitchen, DAY, 8)  # sarapan: beras 8*100*1.1 = 880, telur 8
    add_order(session, kitchen, DAY, 2, plan=1)  # bekal: beras 2*150 = 300
    sheet = production.sheet(session, DAY, today=DAY - timedelta(days=1))
    need = {i["name"]: i for i in sheet["ingredients"]}
    assert need["Beras"]["needed"] == 1_180 and need["Beras"]["shortfall"] == 180
    assert need["Telur"]["needed"] == 8 and need["Telur"]["shortfall"] == 0
    assert sheet["shopping"] == [
        {"supplier": "Pasar", "items": [{"name": "Beras", "unit": "g", "quantity": 180}]}
    ]
    assert "Pasar" in sheet["shopping_text"] and "Beras: 180 g" in sheet["shopping_text"]


def test_closed_day_produces_nothing(session, kitchen):
    sarapan = kitchen[0]
    add_order(session, kitchen, DAY, 8)
    session.add(KitchenClosure(delivery_date=DAY, reason="libur", created_by="x"))
    session.flush()
    sheet = production.sheet(session, DAY, today=DAY - timedelta(days=1))
    assert sheet["closed"] is True and row(sheet, sarapan)["target"] == 0 and sheet["shopping"] == []


def test_recording_production_deducts_stock_and_stops_counting_the_need(session, kitchen):
    sarapan, _, rice, egg, _ = kitchen
    add_order(session, kitchen, DAY, 8)
    shortage = production.record_production(session, DAY, sarapan, 8, actor="juru", today=DAY)
    session.refresh(rice)
    session.refresh(egg)
    assert (rice.stock, egg.stock) == (120, 2) and shortage == {}  # 1000-880, 10-8
    sheet = production.sheet(session, DAY, today=DAY)
    assert row(sheet, sarapan)["produced"] == 8
    assert all(i["needed"] == 0 for i in sheet["ingredients"])


def test_recording_again_only_deducts_the_difference(session, kitchen):
    sarapan, _, rice, _, _ = kitchen
    production.record_production(session, DAY, sarapan, 8, actor="juru", today=DAY)
    production.record_production(session, DAY, sarapan, 5, actor="juru", today=DAY)
    session.refresh(rice)
    assert rice.stock == 1_000 - 550  # 5 porsi * 100 * 1.1


def test_recording_with_short_stock_clamps_to_zero_and_reports(session, kitchen):
    sarapan, _, rice, _, _ = kitchen
    rice.stock = 300
    session.flush()
    shortage = production.record_production(session, DAY, sarapan, 8, actor="juru", today=DAY)
    session.refresh(rice)
    assert rice.stock == 0 and shortage == {"Beras": 580}


def test_cannot_record_for_a_future_day_or_negative(session, kitchen):
    sarapan = kitchen[0]
    with pytest.raises(production.ProductionError):
        production.record_production(session, DAY, sarapan, 3, actor="x", today=DAY - timedelta(days=1))
    with pytest.raises(production.ProductionError):
        production.record_production(session, DAY, sarapan, -1, actor="x", today=DAY)


def test_week_forecast_lists_each_day(session, kitchen):
    add_order(session, kitchen, DAY, 4)
    week = production.week(session, DAY - timedelta(days=1), days=3)
    assert [d["date"] for d in week] == [DAY - timedelta(days=1), DAY, DAY + timedelta(days=1)]
    assert week[1]["plans"][0]["committed"] == 4


def test_first_recording_keeps_the_forecast_target_for_reports(session, kitchen):
    from bekalin_api.models import ProductionRun

    sarapan = kitchen[0]
    add_order(session, kitchen, DAY, 8)
    production.record_production(session, DAY, sarapan, 6, actor="juru", today=DAY)
    production.record_production(session, DAY, sarapan, 7, actor="juru", today=DAY)
    run = session.get(ProductionRun, (DAY, sarapan.id))
    assert run.produced == 7 and run.target == 8  # target tidak ikut berubah saat dicatat ulang

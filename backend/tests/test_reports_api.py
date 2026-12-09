import pytest

from bekalin_api import orders
from bekalin_api.models import Customer, Order, Plan
from tests.test_panel_subscriptions import login_as


@pytest.fixture
def seeded(session):
    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    ani = Customer(phone="6281200000001", name="Ani")
    session.add_all([plan, ani])
    session.flush()
    session.add(
        Order(customer_id=ani.id, plan_id=plan.id, delivery_date=orders.now_local().date(), quantity=2,
              unit_price=15_000, status="confirmed")
    )  # fmt: skip
    session.commit()


def test_owner_and_admin_read_the_report_but_not_the_kitchen_roles(session, seeded):
    for role in ("owner", "admin"):
        r = login_as(session, role).get("/api/reports")
        assert r.status_code == 200 and r.json()["summary"]["revenue"] == 30_000
    for role in ("cook", "courier"):
        client = login_as(session, role)
        assert client.get("/api/reports").status_code == 403
        assert client.get("/api/reports.csv").status_code == 403


def test_default_range_is_the_last_two_weeks_and_bad_ranges_are_422(session, seeded):
    owner = login_as(session, "owner")
    assert len(owner.get("/api/reports").json()["daily"]) == 14
    assert owner.get("/api/reports?from=2026-12-10&to=2026-12-01").status_code == 422
    assert owner.get("/api/reports?from=2026-01-01&to=2026-12-01").status_code == 422
    assert owner.get("/api/reports?from=bukan-tanggal").status_code == 422


def test_csv_download(session, seeded):
    r = login_as(session, "admin").get("/api/reports.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    assert r.text.splitlines()[0].startswith("tanggal,")
    assert "30000" in r.text

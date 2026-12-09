import pytest
from sqlalchemy import select

from bekalin_api import ledger, reports
from bekalin_api.channels import get_simulator
from bekalin_api.config import get_settings
from bekalin_api.models import Customer, Voucher
from tests.test_panel_subscriptions import login_as
from tests.test_payments_api import SECRET, post_payment  # noqa: F401


@pytest.fixture(autouse=True)
def payments_on(monkeypatch):
    monkeypatch.setenv("PAYMENT_ENABLED", "true")
    monkeypatch.setenv("PAYMENT_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("PAYMENT_INSTRUCTIONS", "BCA 123")
    get_settings.cache_clear()
    get_simulator().clear()
    yield
    get_settings.cache_clear()
    get_simulator().clear()


NEW = {"code": "hemat10", "kind": "fixed", "value": 10_000, "min_topup": 50_000}


def chat(phone, text):
    from fastapi.testclient import TestClient

    from bekalin_api.main import app

    return TestClient(app).post("/dev/simulate", json={"phone": phone, "text": text}).json()["replies"]


def test_owner_creates_admin_reads_and_rules_are_validated(session):
    owner, admin = login_as(session, "owner"), login_as(session, "admin")
    assert owner.post("/api/vouchers", json=NEW).json()["code"] == "HEMAT10"
    assert owner.post("/api/vouchers", json=NEW).status_code == 409
    assert admin.post("/api/vouchers", json={**NEW, "code": "LAIN"}).status_code == 403
    assert admin.get("/api/vouchers").json()[0]["used"] == 0
    assert (
        owner.post("/api/vouchers", json={**NEW, "code": "PCT", "kind": "percent", "value": 150}).status_code
        == 422
    )
    assert owner.post("/api/vouchers", json={**NEW, "code": "X1", "kind": "bonus"}).status_code == 422
    bad_dates = {**NEW, "code": "DT1", "valid_from": "2026-12-10", "valid_until": "2026-12-01"}
    assert owner.post("/api/vouchers", json=bad_dates).status_code == 422
    assert owner.patch("/api/vouchers/1", json={"active": False}).json()["active"] is False


def test_full_chat_topup_with_voucher_then_payment_gives_the_bonus(session):
    session.add(Voucher(code="HEMAT10", kind="fixed", value=10_000, min_topup=50_000))
    session.commit()
    phone = "6281288880001"
    chat(phone, "halo")
    chat(phone, "Rina")
    chat(phone, "8")
    assert "kode voucher" in chat(phone, "50rb")[0]
    assert "Voucher tidak bisa" in chat(phone, "SALAH")[0]
    reply = chat(phone, "hemat10")
    assert "Bonus Rp 10.000" in reply[0]
    reference = [w for w in reply[0].replace(".", " ").split() if w.startswith("BKL")][0]
    assert post_payment({"event_id": "v1", "reference": reference, "amount": 50_000}).json() == {
        "outcome": "credited"
    }
    session.expire_all()
    customer = session.scalar(select(Customer).where(Customer.phone == phone))
    assert ledger.customer_balance(session, customer) == 60_000
    assert "plus bonus voucher Rp 10.000" in get_simulator().outbox[-1][1]
    assert (
        reports.build(session, __import__("datetime").date.today(), __import__("datetime").date.today())[
            "summary"
        ]["promo_cost"]
        == 10_000
    )


def test_topup_skips_the_voucher_question_when_no_voucher_exists(session):
    phone = "6281288880002"
    chat(phone, "halo")
    chat(phone, "Rina")
    chat(phone, "8")
    assert "Transfer tepat" in chat(phone, "50rb")[0]


def test_declining_the_voucher_continues_without_one(session):
    session.add(Voucher(code="HEMAT10", kind="fixed", value=10_000))
    session.commit()
    phone = "6281288880003"
    for text in ("halo", "Rina", "8", "50rb"):
        chat(phone, text)
    reply = chat(phone, "tidak")
    assert "Transfer tepat" in reply[0] and "Bonus" not in reply[0]


def test_referral_chat_flow(session):
    a, b = "6281288880004", "6281288880005"
    for p, n in ((a, "Ani"), (b, "Budi")):
        chat(p, "halo")
        chat(p, n)
    reply = chat(a, "9")[0]
    code = reply.split("Kode referral Anda: ")[1].split(".")[0]
    assert code.startswith("REF")
    assert "sendiri" in chat(a, f"referral {code}")[0]
    assert "dipakai" in chat(b, f"referral {code}")[0]
    assert "sudah memakai" in chat(b, f"referral {code}")[0]


def test_referrals_listing_for_the_panel(session):
    from bekalin_api import referrals

    a, b = Customer(phone="6281200000001", name="Ani"), Customer(phone="6281200000002", name="Budi")
    session.add_all([a, b])
    session.flush()
    referrals.apply(session, b, referrals.ensure_code(session, a))
    session.commit()
    rows = login_as(session, "admin").get("/api/referrals").json()
    assert rows[0]["referrer"] == "Ani" and rows[0]["referred"] == "Budi" and rows[0]["rewarded"] is False

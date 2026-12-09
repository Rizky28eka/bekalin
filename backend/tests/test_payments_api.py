import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bekalin_api import ledger
from bekalin_api.channels import get_simulator
from bekalin_api.config import get_settings
from bekalin_api.main import app
from bekalin_api.models import AuditLog, Customer, Payment
from tests.test_panel_subscriptions import login_as

SECRET = "rahasia-webhook-uji"


@pytest.fixture(autouse=True)
def payments_on(monkeypatch):
    monkeypatch.setenv("PAYMENT_ENABLED", "true")
    monkeypatch.setenv("PAYMENT_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("PAYMENT_INSTRUCTIONS", "BCA 123 a.n. Warung")
    get_settings.cache_clear()
    get_simulator().clear()
    yield
    get_settings.cache_clear()
    get_simulator().clear()


@pytest.fixture
def ani(session):
    c = Customer(phone="6281200000001", name="Ani")
    session.add(c)
    session.commit()
    return c


def chat(phone, text):
    return TestClient(app).post("/dev/simulate", json={"phone": phone, "text": text}).json()["replies"]


def post_payment(payload, secret=SECRET, signature=None):
    body = json.dumps(payload).encode()
    sig = signature if signature is not None else hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return TestClient(app).post("/webhooks/payment", content=body, headers={"X-Signature": sig})


def make_request(session, ani, amount=50_000):
    from bekalin_api import payments

    p = payments.create_request(session, ani, amount, settings=get_settings())
    session.commit()
    return p


def test_webhook_rejects_bad_signature_and_is_off_by_default(session, ani, monkeypatch):
    p = make_request(session, ani)
    payload = {"event_id": "e1", "reference": p.reference, "amount": 50_000}
    assert post_payment(payload, signature="salah").status_code == 401
    assert post_payment(payload, secret="lain").status_code == 401
    monkeypatch.setenv("PAYMENT_ENABLED", "false")
    get_settings.cache_clear()
    assert post_payment(payload).status_code == 404
    assert ledger.customer_balance(session, ani) == 0


def test_signed_webhook_credits_notifies_and_is_idempotent(session, ani):
    p = make_request(session, ani)
    payload = {"event_id": "e1", "reference": p.reference, "amount": 50_000}
    assert post_payment(payload).json() == {"outcome": "credited"}
    assert post_payment(payload).json() == {"outcome": "duplicate"}
    session.expire_all()
    assert ledger.customer_balance(session, ani) == 50_000
    assert [t for _, t in get_simulator().outbox if "sudah masuk" in t] == [
        "Pembayaran Rp 50.000 sudah masuk. Saldo Anda sekarang Rp 50.000."
    ]


def test_wrong_amount_is_queued_and_not_credited(session, ani):
    p = make_request(session, ani)
    out = post_payment({"event_id": "e2", "reference": p.reference, "amount": 10_000}).json()
    session.expire_all()
    assert out == {"outcome": "unmatched"} and ledger.customer_balance(session, ani) == 0
    assert "payment_unmatched" in [a.action for a in session.scalars(select(AuditLog))]


def test_non_paid_status_is_ignored(session, ani):
    p = make_request(session, ani)
    out = post_payment({"event_id": "e3", "reference": p.reference, "amount": 50_000, "status": "failed"})
    assert out.json() == {"outcome": "ignored"}


def test_chat_topup_flow_creates_a_request_with_instructions(session):
    phone = "6281299999999"
    chat(phone, "halo")
    chat(phone, "Rina")  # mendaftar lewat chat
    replies = chat(phone, "8")
    assert "Berapa nominal" in replies[0]
    assert "tidak terbaca" in chat(phone, "banyak")[0]
    assert "Tidak bisa" in chat(phone, "5000")[0]
    done = chat(phone, "50rb")
    assert "Rp 50.000" in done[0] and "BCA 123" in done[0] and "BKL" in done[0]
    assert session.scalars(select(Payment)).one().status == "pending"


def test_amount_parser():
    from bekalin_api.conversation import parse_amount

    texts = ("50000", "50.000", "rp 50.000", "50rb", "50k", "1,500,000", "abc", "5 juta")
    expected = [50_000, 50_000, 50_000, 50_000, 50_000, 1_500_000, None, None]
    assert [parse_amount(t) for t in texts] == expected


def test_panel_queue_assign_and_dismiss_with_roles(session, ani):
    owner, admin = login_as(session, "owner"), login_as(session, "admin")
    post_payment({"event_id": "u1", "reference": "BKLSALAH", "amount": 25_000})
    post_payment({"event_id": "u2", "reference": "BKLLAIN", "amount": 900_000})
    rows = admin.get("/api/payments").json()
    small = next(r for r in rows if r["amount"] == 25_000)
    big = next(r for r in rows if r["amount"] == 900_000)
    assert admin.post(f"/api/payments/{big['id']}/assign", json={"customer_id": ani.id}).status_code == 403
    assert owner.post(f"/api/payments/{big['id']}/assign", json={"customer_id": ani.id}).status_code == 200
    assert admin.post(f"/api/payments/{small['id']}/dismiss", json={"note": "x"}).status_code == 422
    assert (
        admin.post(f"/api/payments/{small['id']}/dismiss", json={"note": "dikembalikan"}).status_code == 200
    )
    assert admin.post(f"/api/payments/{small['id']}/assign", json={"customer_id": ani.id}).status_code == 409
    session.expire_all()
    assert ledger.customer_balance(session, ani) == 900_000
    assert admin.get("/api/payments").json() == []
    assert len(admin.get("/api/payments?status=assigned").json()) == 1
    assert admin.get("/api/payments?status=aneh").status_code == 422


def test_cook_cannot_see_payments(session):
    assert login_as(session, "cook").get("/api/payments").status_code == 403

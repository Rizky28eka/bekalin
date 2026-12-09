from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from bekalin_api import ledger, payments
from bekalin_api.config import Settings
from bekalin_api.models import Customer, LedgerTransaction, Payment

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=ZoneInfo("Asia/Jakarta"))
SETTINGS = Settings(payment_instructions="BCA 123 a.n. Warung", payment_ttl_hours=24)


@pytest.fixture
def ani(session):
    c = Customer(phone="6281200000001", name="Ani")
    session.add(c)
    session.commit()
    return c


def event(ref, reference, amount, event_id="evt-1"):
    return payments.PaymentEvent(provider_ref=event_id, reference=reference, amount=amount)


def request(session, ani, amount=50_000):
    p = payments.create_request(session, ani, amount, now=NOW, settings=SETTINGS)
    session.commit()
    return p


def test_request_has_unique_reference_instructions_and_expiry(session, ani):
    a, b = request(session, ani), request(session, ani)
    assert a.reference != b.reference and a.reference.startswith("BKL")
    assert a.status == "pending" and a.expires_at == NOW + timedelta(hours=24)
    assert "BCA 123" in a.instructions and a.reference in a.instructions and "Rp 50.000" in a.instructions


def test_request_amount_limits(session, ani):
    for bad in (9_999, 5_000_001):
        with pytest.raises(payments.PaymentError):
            payments.create_request(session, ani, bad, now=NOW, settings=SETTINGS)


def test_matching_payment_credits_the_balance_once(session, ani):
    p = request(session, ani)
    result = payments.handle_event(session, event("x", p.reference, 50_000), now=NOW)
    session.commit()
    assert result.outcome == "credited" and result.customer.id == ani.id
    assert ledger.customer_balance(session, ani) == 50_000
    session.refresh(p)
    assert p.status == "paid" and p.paid_at == NOW and p.ledger_txn_id is not None


def test_repeated_callback_never_credits_twice(session, ani):
    p = request(session, ani)
    for _ in range(3):
        payments.handle_event(session, event("x", p.reference, 50_000), now=NOW)
        session.commit()
    assert ledger.customer_balance(session, ani) == 50_000
    assert session.scalar(select(func.count()).select_from(Payment).where(Payment.status == "unmatched")) == 0


def test_amount_mismatch_goes_to_the_unmatched_queue_without_crediting(session, ani):
    p = request(session, ani, 50_000)
    result = payments.handle_event(session, event("x", p.reference, 40_000), now=NOW)
    session.commit()
    assert result.outcome == "unmatched" and ledger.customer_balance(session, ani) == 0
    queued = session.scalars(select(Payment).where(Payment.status == "unmatched")).one()
    assert queued.amount == 40_000 and queued.customer_id == ani.id and "50.000" in queued.note
    session.refresh(p)
    assert p.status == "pending"  # permintaan aslinya masih bisa dibayar benar


def test_unknown_reference_is_queued(session, ani):
    result = payments.handle_event(session, event("x", "BKLTIDAKADA", 25_000), now=NOW)
    session.commit()
    assert result.outcome == "unmatched" and result.customer is None
    assert session.scalars(select(Payment).where(Payment.status == "unmatched")).one().amount == 25_000


def test_second_payment_for_an_already_paid_reference_is_queued(session, ani):
    p = request(session, ani)
    payments.handle_event(session, event("a", p.reference, 50_000, "evt-a"), now=NOW)
    payments.handle_event(session, event("b", p.reference, 50_000, "evt-b"), now=NOW)
    session.commit()
    assert ledger.customer_balance(session, ani) == 50_000
    assert session.scalar(select(func.count()).select_from(Payment).where(Payment.status == "unmatched")) == 1


def test_late_payment_after_expiry_still_credits(session, ani):
    p = request(session, ani)
    assert payments.expire_due(session, now=NOW + timedelta(days=2)) == 1
    session.commit()
    session.refresh(p)
    assert p.status == "expired"
    result = payments.handle_event(session, event("x", p.reference, 50_000), now=NOW + timedelta(days=2))
    session.commit()
    assert result.outcome == "credited" and ledger.customer_balance(session, ani) == 50_000


def test_assign_credits_the_chosen_customer_once(session, ani):
    payments.handle_event(session, event("x", "BKLSALAH", 25_000, "evt-9"), now=NOW)
    session.commit()
    queued = session.scalars(select(Payment).where(Payment.status == "unmatched")).one()
    payments.assign(session, queued, ani, actor="kasir", now=NOW)
    session.commit()
    assert ledger.customer_balance(session, ani) == 25_000 and queued.status == "assigned"
    with pytest.raises(payments.PaymentError):
        payments.assign(session, queued, ani, actor="kasir", now=NOW)
    assert ledger.customer_balance(session, ani) == 25_000


def test_dismiss_needs_a_note_and_credits_nothing(session, ani):
    payments.handle_event(session, event("x", "BKLSALAH", 25_000, "evt-9"), now=NOW)
    session.commit()
    queued = session.scalars(select(Payment).where(Payment.status == "unmatched")).one()
    with pytest.raises(payments.PaymentError):
        payments.dismiss(session, queued, "", actor="kasir")
    payments.dismiss(session, queued, "dikembalikan ke pengirim", actor="kasir")
    assert queued.status == "dismissed" and ledger.customer_balance(session, ani) == 0
    assert (
        session.scalar(
            select(func.count()).select_from(LedgerTransaction).where(LedgerTransaction.kind == "topup")
        )
        == 0
    )


def test_expire_only_touches_overdue_pending_requests(session, ani):
    fresh = request(session, ani)
    assert payments.expire_due(session, now=NOW + timedelta(hours=1)) == 0
    session.refresh(fresh)
    assert fresh.status == "pending"

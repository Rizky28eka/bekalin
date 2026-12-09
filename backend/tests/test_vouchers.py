from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from bekalin_api import ledger, payments, vouchers
from bekalin_api.config import Settings
from bekalin_api.models import Customer, LedgerEntry, Voucher, VoucherRedemption

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=ZoneInfo("Asia/Jakarta"))
TODAY = NOW.date()
SETTINGS = Settings(payment_instructions="BCA 123")


@pytest.fixture
def ani(session):
    c = Customer(phone="6281200000001", name="Ani")
    session.add(c)
    session.commit()
    return c


def voucher(session, **kw):
    base = dict(code="HEMAT10", kind="fixed", value=10_000, min_topup=50_000)
    v = Voucher(**{**base, **kw})
    session.add(v)
    session.commit()
    return v


def topup(session, customer, amount, code, event="e1"):
    p = payments.create_request(session, customer, amount, now=NOW, settings=SETTINGS, voucher_code=code)
    session.commit()
    res = payments.handle_event(session, payments.PaymentEvent(event, p.reference, amount), now=NOW)
    session.commit()
    return p, res


def test_fixed_and_percent_bonus_with_cap(session):
    assert vouchers.bonus_for(Voucher(kind="fixed", value=10_000), 100_000) == 10_000
    pct = Voucher(kind="percent", value=10, max_bonus=15_000)
    assert vouchers.bonus_for(pct, 100_000) == 10_000
    assert vouchers.bonus_for(pct, 500_000) == 15_000  # dipotong batas bonus


@pytest.mark.parametrize(
    ("changes", "amount", "message"),
    [
        ({"active": False}, 50_000, "tidak aktif"),
        ({"valid_from": TODAY + timedelta(days=1)}, 50_000, "berlaku mulai"),
        ({"valid_until": TODAY - timedelta(days=1)}, 50_000, "kedaluwarsa"),
        ({}, 49_999, "minimal Rp 50.000"),
    ],
)
def test_validation_rules(session, ani, changes, amount, message):
    v = voucher(session, **changes)
    with pytest.raises(vouchers.VoucherError, match=message):
        vouchers.validate(session, v, ani, amount, TODAY)


def test_unknown_code_is_rejected(session, ani):
    with pytest.raises(vouchers.VoucherError):
        vouchers.validate(session, vouchers.find(session, "TIDAKADA"), ani, 50_000, TODAY)


def test_bonus_is_credited_together_with_the_payment(session, ani):
    voucher(session)
    _, res = topup(session, ani, 50_000, "hemat10")  # huruf kecil tetap dikenali
    assert res.outcome == "credited" and res.bonus == 10_000
    assert ledger.customer_balance(session, ani) == 60_000
    promo = ledger.get_account(session, "promo")
    assert (
        session.scalar(select(func.sum(LedgerEntry.amount)).where(LedgerEntry.account_id == promo.id))
        == -10_000
    )


def test_one_use_per_customer(session, ani):
    voucher(session)
    topup(session, ani, 50_000, "HEMAT10", "e1")
    with pytest.raises(payments.PaymentError, match="sudah pernah"):
        payments.create_request(session, ani, 50_000, now=NOW, settings=SETTINGS, voucher_code="HEMAT10")


def test_usage_cap_is_enforced(session):
    voucher(session, usage_cap=1)
    first = Customer(phone="6281200000011", name="A")
    second = Customer(phone="6281200000012", name="B")
    session.add_all([first, second])
    session.commit()
    topup(session, first, 50_000, "HEMAT10", "e1")
    with pytest.raises(payments.PaymentError, match="kuota"):
        payments.create_request(session, second, 50_000, now=NOW, settings=SETTINGS, voucher_code="HEMAT10")


def test_repeated_callback_never_gives_a_second_bonus(session, ani):
    voucher(session)
    p, _ = topup(session, ani, 50_000, "HEMAT10", "e1")
    again = payments.handle_event(session, payments.PaymentEvent("e1", p.reference, 50_000), now=NOW)
    session.commit()
    assert again.outcome == "duplicate" and ledger.customer_balance(session, ani) == 60_000
    assert session.scalar(select(func.count()).select_from(VoucherRedemption)) == 1


def test_voucher_expired_before_the_money_arrives_still_credits_without_bonus(session, ani):
    v = voucher(session, valid_until=TODAY)
    p = payments.create_request(session, ani, 50_000, now=NOW, settings=SETTINGS, voucher_code="HEMAT10")
    session.commit()
    v.valid_until = TODAY - timedelta(days=1)  # dinonaktifkan sementara pembayaran berjalan
    session.commit()
    res = payments.handle_event(session, payments.PaymentEvent("e9", p.reference, 50_000), now=NOW)
    assert res.outcome == "credited" and res.bonus == 0 and "kedaluwarsa" in res.bonus_note
    assert ledger.customer_balance(session, ani) == 50_000


def test_request_without_voucher_is_unchanged_and_instructions_mention_the_bonus(session, ani):
    voucher(session)
    plain = payments.create_request(session, ani, 50_000, now=NOW, settings=SETTINGS)
    with_code = payments.create_request(
        session, ani, 60_000, now=NOW, settings=SETTINGS, voucher_code="HEMAT10"
    )
    assert "onus" not in plain.instructions and "Bonus Rp 10.000" in with_code.instructions


def test_any_active(session):
    assert vouchers.any_active(session, TODAY) is False
    voucher(session, valid_until=date(2026, 12, 1))
    assert vouchers.any_active(session, TODAY) is False
    voucher(session, code="BARU", valid_until=None)
    assert vouchers.any_active(session, TODAY) is True

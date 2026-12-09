from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from bekalin_api import delivery, ledger, referrals
from bekalin_api.config import Settings
from bekalin_api.models import Customer, Order, Plan, Referral

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=ZoneInfo("Asia/Jakarta"))
SETTINGS = Settings(referral_reward=10_000, referral_referee_reward=5_000, referral_max_per_referrer=2)


@pytest.fixture
def pair(session):
    a = Customer(phone="6281200000001", name="Ani")
    b = Customer(phone="6281200000002", name="Budi")
    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    session.add_all([a, b, plan])
    session.commit()
    return a, b, plan


def delivered_order(session, customer, plan):
    ledger.top_up(session, customer, 50_000, idempotency_key=f"seed-{customer.id}", reason="uji")
    charge = ledger.charge(session, customer, 15_000, idempotency_key=f"c-{customer.id}", reason="uji")
    o = Order(
        customer_id=customer.id, plan_id=plan.id, delivery_date=NOW.date(), quantity=1,
        unit_price=15_000, status="confirmed", charge_txn_id=charge.id,
    )  # fmt: skip
    session.add(o)
    session.flush()
    return o


def test_code_is_stable_and_unique_looking(session, pair):
    a, b, _ = pair
    code = referrals.ensure_code(session, a)
    assert code.startswith("REF") and len(code) == 8
    assert referrals.ensure_code(session, a) == code and referrals.ensure_code(session, b) != code


def test_apply_rules(session, pair):
    a, b, plan = pair
    code = referrals.ensure_code(session, a)
    with pytest.raises(referrals.ReferralError, match="tidak dikenal"):
        referrals.apply(session, b, "REFSALAH")
    with pytest.raises(referrals.ReferralError, match="sendiri"):
        referrals.apply(session, a, code)
    assert referrals.apply(session, b, code.lower()).id == a.id
    with pytest.raises(referrals.ReferralError, match="sudah memakai"):
        referrals.apply(session, b, code)


def test_only_new_customers_can_apply(session, pair):
    a, b, plan = pair
    code = referrals.ensure_code(session, a)
    delivered_order(session, b, plan)
    with pytest.raises(referrals.ReferralError, match="pelanggan baru"):
        referrals.apply(session, b, code)


def test_reward_comes_only_after_the_first_successful_delivery_and_only_once(session, pair):
    a, b, plan = pair
    referrals.apply(session, b, referrals.ensure_code(session, a))
    order = delivered_order(session, b, plan)
    assert ledger.customer_balance(session, a) == 0  # belum ada kiriman berhasil
    out = delivery.record(session, order, "delivered", None, actor="kurir", now=NOW, settings=SETTINGS)
    assert out.reward is not None and out.reward.referrer.id == a.id
    assert ledger.customer_balance(session, a) == 10_000
    assert ledger.customer_balance(session, b) == 50_000 - 15_000 + 5_000
    assert (
        delivery.record(session, order, "neighbour", None, actor="kurir", now=NOW, settings=SETTINGS).reward
        is None
    )
    assert ledger.customer_balance(session, a) == 10_000  # tidak dobel


def test_failed_delivery_gives_no_reward(session, pair):
    a, b, plan = pair
    referrals.apply(session, b, referrals.ensure_code(session, a))
    order = delivered_order(session, b, plan)
    out = delivery.record(session, order, "failed", "rumah kosong", actor="kurir", now=NOW, settings=SETTINGS)
    assert out.reward is None and ledger.customer_balance(session, a) == 0


def test_reward_cap_per_referrer(session, pair):
    a, _, plan = pair
    code = referrals.ensure_code(session, a)
    rewards = []
    for i in range(3):
        friend = Customer(phone=f"62812999000{i}", name=f"T{i}")
        session.add(friend)
        session.flush()
        referrals.apply(session, friend, code)
        order = delivered_order(session, friend, plan)
        rewards.append(
            delivery.record(session, order, "delivered", None, actor="k", now=NOW, settings=SETTINGS).reward
        )
    assert [r is not None for r in rewards] == [True, True, False]
    assert ledger.customer_balance(session, a) == 20_000


def test_customer_without_referral_gets_nothing(session, pair):
    _, b, plan = pair
    order = delivered_order(session, b, plan)
    assert (
        delivery.record(session, order, "delivered", None, actor="k", now=NOW, settings=SETTINGS).reward
        is None
    )
    assert session.get(Referral, b.id) is None

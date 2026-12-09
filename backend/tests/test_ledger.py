import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from bekalin_api import ledger
from bekalin_api.models import Customer


def make_customer(session, phone="6281200000001", name="Ani") -> Customer:
    c = Customer(phone=phone, name=name)
    session.add(c)
    session.flush()
    return c


def test_top_up_credits_customer_and_clearing_account(session):
    c = make_customer(session)
    ledger.top_up(session, c, 50_000, idempotency_key="pay-1", reason="topup qris")
    session.commit()
    assert ledger.customer_balance(session, c) == 50_000
    assert ledger.total_of_all_entries(session) == 0


def test_same_idempotency_key_never_credits_twice(session):
    c = make_customer(session)
    t1 = ledger.top_up(session, c, 50_000, idempotency_key="pay-1", reason="x")
    t2 = ledger.top_up(session, c, 50_000, idempotency_key="pay-1", reason="x")
    session.commit()
    assert t1.id == t2.id
    assert ledger.customer_balance(session, c) == 50_000


def test_same_key_with_different_amount_is_rejected(session):
    c = make_customer(session)
    ledger.top_up(session, c, 50_000, idempotency_key="pay-1", reason="x")
    with pytest.raises(ledger.IdempotencyConflict):
        ledger.top_up(session, c, 60_000, idempotency_key="pay-1", reason="x")


def test_charge_cannot_overdraw_balance(session):
    c = make_customer(session)
    ledger.top_up(session, c, 10_000, idempotency_key="pay-1", reason="x")
    with pytest.raises(ledger.InsufficientBalance):
        ledger.charge(session, c, 15_000, idempotency_key="chg-1", reason="order")
    assert ledger.customer_balance(session, c) == 10_000


def test_charge_moves_money_to_revenue(session):
    c = make_customer(session)
    ledger.top_up(session, c, 30_000, idempotency_key="pay-1", reason="x")
    ledger.charge(session, c, 12_000, idempotency_key="chg-1", reason="order 1")
    session.commit()
    assert ledger.customer_balance(session, c) == 18_000
    assert ledger.account_balance(session, "revenue") == 12_000


def test_refund_returns_money_from_revenue(session):
    c = make_customer(session)
    ledger.top_up(session, c, 30_000, idempotency_key="pay-1", reason="x")
    ledger.charge(session, c, 12_000, idempotency_key="chg-1", reason="order 1")
    ledger.refund(session, c, 12_000, idempotency_key="ref-1", reason="skipped day")
    session.commit()
    assert ledger.customer_balance(session, c) == 30_000
    assert ledger.account_balance(session, "revenue") == 0


def test_unbalanced_transaction_is_refused_by_service(session):
    c = make_customer(session)
    acct = ledger.customer_account(session, c)
    clearing = ledger.get_account(session, "gateway_clearing")
    with pytest.raises(ledger.UnbalancedTransaction):
        ledger.post(session, "topup", [(acct, 100), (clearing, -90)], reason="bad")


def test_zero_and_single_entry_transactions_are_refused(session):
    c = make_customer(session)
    acct = ledger.customer_account(session, c)
    with pytest.raises(ledger.UnbalancedTransaction):
        ledger.post(session, "topup", [(acct, 0)], reason="bad")


def test_database_rejects_unbalanced_transaction_even_if_service_is_bypassed(session):
    c = make_customer(session)
    acct = ledger.customer_account(session, c)
    session.execute(
        text("insert into ledger_transactions (id, kind, reason) values (9001, 'topup', 'bypass')")
    )
    session.execute(
        text("insert into ledger_entries (transaction_id, account_id, amount) values (9001, :a, 500)"),
        {"a": acct.id},
    )
    with pytest.raises(DBAPIError):
        session.commit()
    session.rollback()


def test_ledger_is_append_only(session):
    c = make_customer(session)
    ledger.top_up(session, c, 5_000, idempotency_key="pay-1", reason="x")
    session.commit()
    with pytest.raises(DBAPIError):
        session.execute(text("update ledger_entries set amount = amount + 1"))
    session.rollback()
    with pytest.raises(DBAPIError):
        session.execute(text("delete from ledger_entries"))
    session.rollback()
    with pytest.raises(DBAPIError):
        session.execute(text("delete from ledger_transactions"))
    session.rollback()


@settings(max_examples=25, deadline=None)
@given(ops=st.lists(st.tuples(st.sampled_from(["top", "chg", "ref"]), st.integers(1, 50_000)), max_size=12))
def test_property_total_is_zero_and_balance_matches_replay(engine, ops):
    from sqlalchemy.orm import Session

    with Session(engine) as s:
        s.execute(
            text(
                "TRUNCATE ledger_entries, ledger_transactions, ledger_accounts, "
                "customers RESTART IDENTITY CASCADE"
            )
        )
        c = make_customer(s)
        expected = 0
        revenue = 0
        for i, (kind, amount) in enumerate(ops):
            key = f"op-{i}"
            if kind == "top":
                ledger.top_up(s, c, amount, idempotency_key=key, reason="p")
                expected += amount
            elif kind == "chg":
                try:
                    ledger.charge(s, c, amount, idempotency_key=key, reason="p")
                except ledger.InsufficientBalance:
                    continue
                expected -= amount
                revenue += amount
            else:
                if revenue < amount:
                    continue
                ledger.refund(s, c, amount, idempotency_key=key, reason="p")
                expected += amount
                revenue -= amount
        s.commit()
        assert ledger.total_of_all_entries(s) == 0
        assert ledger.customer_balance(s, c) == expected
        assert ledger.replay_balance(s, c) == expected
        assert ledger.account_balance(s, "revenue") == revenue
        s.execute(
            text(
                "TRUNCATE ledger_entries, ledger_transactions, ledger_accounts, "
                "customers RESTART IDENTITY CASCADE"
            )
        )
        s.commit()

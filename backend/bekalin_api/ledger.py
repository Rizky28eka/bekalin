"""Buku besar saldo: double-entry, hanya ditambah, idempoten.

Konvensi tanda: jumlah positif = kredit ke akun itu. Setiap transaksi berjumlah nol.
Saldo pelanggan = jumlah semua entri pada akun pelanggan, bukan kolom yang bisa diubah.
"""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api.models import Customer, LedgerAccount, LedgerEntry, LedgerTransaction

SYSTEM_ACCOUNTS = {
    "revenue": "revenue",
    "gateway_clearing": "clearing",
    "adjustment": "adjustment",
    "promo": "promo",
}


class LedgerError(Exception):
    pass


class UnbalancedTransaction(LedgerError):
    pass


class InsufficientBalance(LedgerError):
    pass


class IdempotencyConflict(LedgerError):
    pass


def get_account(session: Session, code: str) -> LedgerAccount:
    account = session.scalar(select(LedgerAccount).where(LedgerAccount.code == code))
    if account is None:
        if code not in SYSTEM_ACCOUNTS:
            raise LedgerError(f"akun tidak dikenal: {code}")
        account = LedgerAccount(code=code, kind=SYSTEM_ACCOUNTS[code])
        session.add(account)
        session.flush()
    return account


def customer_account(session: Session, customer: Customer) -> LedgerAccount:
    code = f"customer:{customer.id}"
    account = session.scalar(select(LedgerAccount).where(LedgerAccount.code == code))
    if account is None:
        account = LedgerAccount(code=code, kind="customer_balance", customer_id=customer.id)
        session.add(account)
        session.flush()
    return account


def _existing(session: Session, key: str | None) -> LedgerTransaction | None:
    if key is None:
        return None
    return session.scalar(select(LedgerTransaction).where(LedgerTransaction.idempotency_key == key))


def _entries_of(session: Session, txn: LedgerTransaction) -> set[tuple[int, int]]:
    rows = session.execute(
        select(LedgerEntry.account_id, LedgerEntry.amount).where(LedgerEntry.transaction_id == txn.id)
    )
    return {(a, m) for a, m in rows}


def post(
    session: Session,
    kind: str,
    entries: list[tuple[LedgerAccount, int]],
    *,
    idempotency_key: str | None = None,
    reason: str | None = None,
) -> LedgerTransaction:
    if len(entries) < 2 or any(amount == 0 for _, amount in entries):
        raise UnbalancedTransaction("transaksi butuh minimal dua entri bernilai bukan nol")
    if sum(amount for _, amount in entries) != 0:
        raise UnbalancedTransaction("jumlah entri harus nol")
    wanted = {(account.id, amount) for account, amount in entries}

    existing = _existing(session, idempotency_key)
    if existing is not None:
        if _entries_of(session, existing) != wanted:
            raise IdempotencyConflict(f"kunci {idempotency_key} sudah dipakai untuk transaksi lain")
        return existing

    try:
        with session.begin_nested():
            txn = LedgerTransaction(kind=kind, reason=reason, idempotency_key=idempotency_key)
            session.add(txn)
            session.flush()
            for account, amount in entries:
                session.add(LedgerEntry(transaction_id=txn.id, account_id=account.id, amount=amount))
            session.flush()
    except IntegrityError:
        # Dua permintaan dengan kunci sama berbalapan: yang kalah mengambil yang sudah ada.
        existing = _existing(session, idempotency_key)
        if existing is None:
            raise
        if _entries_of(session, existing) != wanted:
            raise IdempotencyConflict(f"kunci {idempotency_key} sudah dipakai untuk transaksi lain") from None
        return existing
    return txn


def _balance_of_account_id(session: Session, account_id: int) -> int:
    return int(
        session.scalar(
            select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(LedgerEntry.account_id == account_id)
        )
        or 0
    )


def account_balance(session: Session, code: str) -> int:
    return _balance_of_account_id(session, get_account(session, code).id)


def customer_balance(session: Session, customer: Customer) -> int:
    return _balance_of_account_id(session, customer_account(session, customer).id)


def replay_balance(session: Session, customer: Customer) -> int:
    """Hitung ulang saldo dari awal entri, untuk membuktikan saldo bisa dijelaskan."""
    account = customer_account(session, customer)
    rows = session.scalars(
        select(LedgerEntry.amount).where(LedgerEntry.account_id == account.id).order_by(LedgerEntry.id)
    )
    return sum(rows)


def total_of_all_entries(session: Session) -> int:
    return int(session.scalar(select(func.coalesce(func.sum(LedgerEntry.amount), 0))) or 0)


def _positive(amount: int) -> int:
    if not isinstance(amount, int) or amount <= 0:
        raise ValueError("jumlah harus bilangan bulat positif (rupiah)")
    return amount


def top_up(
    session: Session, customer: Customer, amount: int, *, idempotency_key: str, reason: str
) -> LedgerTransaction:
    _positive(amount)
    acct = customer_account(session, customer)
    clearing = get_account(session, "gateway_clearing")
    return post(
        session,
        "topup",
        [(acct, amount), (clearing, -amount)],
        idempotency_key=idempotency_key,
        reason=reason,
    )


def charge(
    session: Session, customer: Customer, amount: int, *, idempotency_key: str, reason: str
) -> LedgerTransaction:
    _positive(amount)
    existing = _existing(session, idempotency_key)
    acct = customer_account(session, customer)
    revenue = get_account(session, "revenue")
    if existing is not None:
        return post(
            session,
            "charge",
            [(acct, -amount), (revenue, amount)],
            idempotency_key=idempotency_key,
            reason=reason,
        )
    # Kunci baris akun agar dua penagihan bersamaan tidak sama-sama lolos cek saldo.
    session.execute(select(LedgerAccount.id).where(LedgerAccount.id == acct.id).with_for_update())
    if _balance_of_account_id(session, acct.id) < amount:
        raise InsufficientBalance("saldo tidak cukup")
    return post(
        session,
        "charge",
        [(acct, -amount), (revenue, amount)],
        idempotency_key=idempotency_key,
        reason=reason,
    )


def refund(
    session: Session, customer: Customer, amount: int, *, idempotency_key: str, reason: str
) -> LedgerTransaction:
    _positive(amount)
    acct = customer_account(session, customer)
    revenue = get_account(session, "revenue")
    return post(
        session,
        "refund",
        [(acct, amount), (revenue, -amount)],
        idempotency_key=idempotency_key,
        reason=reason,
    )


def bonus(
    session: Session, customer: Customer, amount: int, *, idempotency_key: str, reason: str
) -> LedgerTransaction:
    """Saldo gratis dari promo (bonus voucher, hadiah referral). Biayanya tercatat di akun `promo`."""
    _positive(amount)
    return post(
        session,
        "bonus",
        [(customer_account(session, customer), amount), (get_account(session, "promo"), -amount)],
        idempotency_key=idempotency_key,
        reason=reason,
    )

"""Isi saldo lewat transfer dengan kode referensi, dan pencocokan pembayaran masuk.

Alur: pelanggan meminta isi saldo -> sistem membuat permintaan `pending` dengan kode unik dan instruksi
transfer -> pembayaran masuk lewat webhook bertanda tangan -> bila kode dan jumlahnya cocok, saldo
bertambah lewat buku besar. Yang tidak cocok (kode tidak dikenal, jumlah beda, bayar dua kali) tidak
pernah dikreditkan otomatis: masuk antrean `unmatched` untuk diputuskan admin.

Idempoten: id kejadian dari penyedia (`provider_ref`) unik, dan kunci idempotensi buku besar diturunkan
darinya, jadi callback yang dikirim berulang atau bersamaan tidak pernah mengkredit dua kali.
"""

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import ledger, orders, vouchers
from bekalin_api.config import Settings, get_settings
from bekalin_api.models import Customer, Payment, Voucher


class PaymentError(Exception):
    pass


@dataclass(frozen=True)
class PaymentEvent:
    provider_ref: str  # id kejadian unik dari penyedia
    reference: str  # kode yang kita berikan ke pelanggan
    amount: int


@dataclass
class EventResult:
    outcome: str  # credited | unmatched | duplicate
    payment: Payment
    customer: Customer | None
    amount: int
    bonus: int = 0
    bonus_note: str = ""


def _rp(amount: int) -> str:
    from bekalin_api.conversation import rp

    return rp(amount)


def create_request(
    session: Session,
    customer: Customer,
    amount: int,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
    voucher_code: str | None = None,
) -> Payment:
    settings = settings or get_settings()
    now = now or orders.now_local()
    if not settings.payment_min <= amount <= settings.payment_max:
        raise PaymentError(
            f"nominal harus antara {_rp(settings.payment_min)} dan {_rp(settings.payment_max)}"
        )
    voucher, bonus = None, 0
    if voucher_code:
        voucher = vouchers.find(session, voucher_code)
        try:
            bonus = vouchers.validate(session, voucher, customer, amount, now.date())
        except vouchers.VoucherError as exc:
            raise PaymentError(str(exc)) from exc
    reference = "BKL" + secrets.token_hex(4).upper()
    expires = now + timedelta(hours=settings.payment_ttl_hours)
    destination = settings.payment_instructions or "rekening yang diberikan admin"
    text = (
        f"Transfer tepat {_rp(amount)} ke {destination} dengan kode {reference}. "
        f"Berlaku sampai {expires:%d/%m %H:%M}. Saldo bertambah otomatis setelah pembayaran terdeteksi."
    )
    if voucher is not None:
        text += f" Bonus {_rp(bonus)} dari voucher {voucher.code} ditambahkan bersama saldo."

    payment = Payment(
        reference=reference, customer_id=customer.id, amount=amount, status="pending",
        instructions=text, expires_at=expires, voucher_id=voucher.id if voucher else None,
    )  # fmt: skip
    session.add(payment)
    session.flush()
    return payment


def _queue(
    session: Session, event: PaymentEvent, now: datetime, customer_id: int | None, note: str
) -> Payment:
    queued = Payment(
        reference=f"unmatched-{event.provider_ref}", provider_ref=event.provider_ref, customer_id=customer_id,
        amount=event.amount, status="unmatched", note=note, paid_at=now,
    )  # fmt: skip
    session.add(queued)
    session.flush()
    return queued


def handle_event(session: Session, event: PaymentEvent, *, now: datetime | None = None) -> EventResult:
    now = now or orders.now_local()
    # Kunci permintaan dulu: callback kembar yang bersamaan menunggu di sini, lalu terlihat sebagai duplikat.
    pending = session.scalar(select(Payment).where(Payment.reference == event.reference).with_for_update())
    existing = session.scalar(select(Payment).where(Payment.provider_ref == event.provider_ref))
    if existing is not None:
        return EventResult(
            "duplicate",
            existing,
            session.get(Customer, existing.customer_id) if existing.customer_id else None,
            existing.amount,
        )

    if pending is None:
        note, hint = "kode referensi tidak dikenal", None
    elif pending.status not in ("pending", "expired"):
        note, hint = "kode itu sudah dibayar sebelumnya (kelebihan bayar?)", pending.customer_id
    elif pending.amount != event.amount:
        note = f"jumlah tidak sama: diminta {_rp(pending.amount)}, masuk {_rp(event.amount)}"
        hint = pending.customer_id
    else:
        customer = session.get(Customer, pending.customer_id)
        try:
            with session.begin_nested():
                pending.provider_ref = event.provider_ref
                session.flush()
        except IntegrityError:
            existing = session.scalar(select(Payment).where(Payment.provider_ref == event.provider_ref))
            return EventResult("duplicate", existing, customer, event.amount)
        txn = ledger.top_up(
            session, customer, event.amount,
            idempotency_key=f"payment-{event.provider_ref}", reason=f"isi saldo {pending.reference}",
        )  # fmt: skip
        pending.status, pending.paid_at, pending.ledger_txn_id = "paid", now, txn.id
        session.flush()
        bonus, note = 0, ""
        if pending.voucher_id is not None:
            voucher = session.get(Voucher, pending.voucher_id)
            try:
                with session.begin_nested():
                    bonus = vouchers.redeem(session, voucher, customer, pending, event.amount, now.date())
            except vouchers.VoucherError as exc:
                note = f"bonus voucher tidak diberikan: {exc}"
        return EventResult("credited", pending, customer, event.amount, bonus, note)

    try:
        with session.begin_nested():
            queued = _queue(session, event, now, hint, note)
    except IntegrityError:
        existing = session.scalar(select(Payment).where(Payment.provider_ref == event.provider_ref))
        return EventResult("duplicate", existing, None, event.amount)
    return EventResult("unmatched", queued, session.get(Customer, hint) if hint else None, event.amount)


def assign(
    session: Session, payment: Payment, customer: Customer, *, actor: str, now: datetime | None = None
) -> None:
    session.refresh(payment, with_for_update=True)
    if payment.status != "unmatched":
        raise PaymentError("pembayaran ini sudah diputuskan")
    txn = ledger.top_up(
        session, customer, payment.amount,
        idempotency_key=f"payment-{payment.provider_ref}",
        reason=f"pembayaran {payment.provider_ref} dicocokkan oleh {actor}",
    )  # fmt: skip
    payment.status, payment.customer_id, payment.ledger_txn_id = "assigned", customer.id, txn.id
    session.flush()


def dismiss(session: Session, payment: Payment, note: str, *, actor: str) -> None:
    note = note.strip()
    if len(note) < 3:
        raise PaymentError("tulis alasan singkat (mis. dikembalikan ke pengirim)")
    session.refresh(payment, with_for_update=True)
    if payment.status != "unmatched":
        raise PaymentError("pembayaran ini sudah diputuskan")
    payment.status, payment.note = "dismissed", f"{payment.note or ''} | ditutup oleh {actor}: {note}"
    session.flush()


def expire_due(session: Session, *, now: datetime | None = None) -> int:
    now = now or orders.now_local()
    result = session.execute(
        update(Payment).where(Payment.status == "pending", Payment.expires_at < now).values(status="expired")
    )
    return result.rowcount or 0

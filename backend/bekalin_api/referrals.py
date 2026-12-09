"""Referral: pelanggan mengajak teman dengan kode, hadiah cair setelah kiriman pertama temannya berhasil.

Pengaman: tidak bisa memakai kode sendiri, satu pengajak per pelanggan, kode hanya bisa dimasukkan sebelum
pelanggan punya pesanan yang ditagih, hadiah hanya sekali per teman, dan jumlah hadiah per pengajak dibatasi.
"""

import secrets
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import ledger, orders
from bekalin_api.config import Settings, get_settings
from bekalin_api.models import Customer, Order, Referral

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # tanpa huruf dan angka yang mudah tertukar


class ReferralError(Exception):
    pass


@dataclass
class Reward:
    referrer: Customer
    referred: Customer
    referrer_amount: int
    referred_amount: int


def ensure_code(session: Session, customer: Customer) -> str:
    if customer.referral_code:
        return customer.referral_code
    for _ in range(10):
        code = "REF" + "".join(secrets.choice(ALPHABET) for _ in range(5))
        try:
            with session.begin_nested():
                customer.referral_code = code
                session.flush()
            return code
        except IntegrityError:
            continue
    raise ReferralError("gagal membuat kode referral, coba lagi")


def apply(session: Session, referred: Customer, code: str) -> Customer:
    referrer = session.scalar(select(Customer).where(Customer.referral_code == code.strip().upper()))
    if referrer is None:
        raise ReferralError("kode referral tidak dikenal")
    if referrer.id == referred.id:
        raise ReferralError("kode referral sendiri tidak bisa dipakai")
    if session.get(Referral, referred.id) is not None:
        raise ReferralError("Anda sudah memakai kode referral")
    has_paid = session.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.customer_id == referred.id, Order.status == "confirmed")
    )
    if has_paid:
        raise ReferralError("kode referral hanya untuk pelanggan baru yang belum pernah membayar pesanan")
    session.add(Referral(referred_id=referred.id, referrer_id=referrer.id))
    session.flush()
    return referrer


def reward_first_delivery(
    session: Session, referred: Customer, *, now: datetime | None = None, settings: Settings | None = None
) -> Reward | None:
    """Dipanggil saat sebuah kiriman berhasil. Memberi hadiah sekali, atau None bila tidak berhak."""
    settings = settings or get_settings()
    now = now or orders.now_local()
    referral = session.get(Referral, referred.id, with_for_update=True)
    if referral is None or referral.rewarded_at is not None:
        return None
    referrer = session.get(Customer, referral.referrer_id)
    already = session.scalar(
        select(func.count())
        .select_from(Referral)
        .where(Referral.referrer_id == referrer.id, Referral.rewarded_at.is_not(None))
    )
    if (already or 0) >= settings.referral_max_per_referrer:
        return None
    if settings.referral_reward > 0:
        ledger.bonus(
            session, referrer, settings.referral_reward,
            idempotency_key=f"referral-{referred.id}-referrer", reason=f"hadiah referral: {referred.name}",
        )  # fmt: skip
    if settings.referral_referee_reward > 0:
        ledger.bonus(
            session, referred, settings.referral_referee_reward,
            idempotency_key=f"referral-{referred.id}-referred", reason="hadiah bergabung lewat referral",
        )  # fmt: skip
    referral.rewarded_at, referral.reward = now, settings.referral_reward
    session.flush()
    return Reward(referrer, referred, settings.referral_reward, settings.referral_referee_reward)

"""Voucher bonus isi saldo.

Voucher menambah saldo gratis saat pelanggan mengisi saldo, bukan memotong harga pesanan, jadi harga yang
dikunci saat memesan tidak terganggu dan biaya promo terlihat jelas di akun `promo` buku besar.

Aturan (ditegakkan di server, juga oleh batas unik database): masa berlaku, minimal isi saldo, batas total
pemakaian, satu kali per pelanggan, dan satu voucher per isi saldo (tidak ditumpuk). Voucher dicek saat
permintaan dibuat dan dicek ulang saat uangnya masuk; bila sudah tidak berlaku saat itu, saldo tetap
bertambah tanpa bonus.
"""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bekalin_api import ledger, orders
from bekalin_api.models import Customer, Payment, Voucher, VoucherRedemption


class VoucherError(Exception):
    pass


def normalize(code: str) -> str:
    return code.strip().upper()


def find(session: Session, code: str, *, lock: bool = False) -> Voucher | None:
    stmt = select(Voucher).where(Voucher.code == normalize(code))
    return session.scalar(stmt.with_for_update() if lock else stmt)


def bonus_for(voucher: Voucher, amount: int) -> int:
    bonus = voucher.value if voucher.kind == "fixed" else amount * voucher.value // 100
    if voucher.kind == "percent" and voucher.max_bonus is not None:
        bonus = min(bonus, voucher.max_bonus)
    return bonus


def used_count(session: Session, voucher: Voucher) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(VoucherRedemption)
            .where(VoucherRedemption.voucher_id == voucher.id)
        )
        or 0
    )


def validate(
    session: Session, voucher: Voucher | None, customer: Customer, amount: int, today: date | None = None
) -> int:
    """Kembalikan bonus yang akan diterima, atau lempar VoucherError berisi alasannya."""
    today = today or orders.now_local().date()
    if voucher is None or not voucher.active:
        raise VoucherError("kode voucher tidak dikenal atau sudah tidak aktif")
    if voucher.valid_from and today < voucher.valid_from:
        raise VoucherError(f"voucher berlaku mulai {voucher.valid_from}")
    if voucher.valid_until and today > voucher.valid_until:
        raise VoucherError("voucher sudah kedaluwarsa")
    if amount < voucher.min_topup:
        raise VoucherError(f"voucher ini butuh isi saldo minimal Rp {voucher.min_topup:,}".replace(",", "."))
    if voucher.usage_cap is not None and used_count(session, voucher) >= voucher.usage_cap:
        raise VoucherError("kuota voucher sudah habis")
    if session.get(VoucherRedemption, (voucher.id, customer.id)) is not None:
        raise VoucherError("voucher ini sudah pernah Anda pakai")
    bonus = bonus_for(voucher, amount)
    if bonus <= 0:
        raise VoucherError("voucher ini tidak memberi bonus untuk nominal itu")
    return bonus


def redeem(
    session: Session,
    voucher: Voucher,
    customer: Customer,
    payment: Payment,
    amount: int,
    today: date | None = None,
) -> int:
    """Tebus saat uang masuk; voucher dikunci agar penebusan bersamaan tidak melampaui batas pakai."""
    voucher = find(session, voucher.code, lock=True)
    bonus = validate(session, voucher, customer, amount, today)
    session.add(
        VoucherRedemption(voucher_id=voucher.id, customer_id=customer.id, payment_id=payment.id, bonus=bonus)
    )
    session.flush()
    ledger.bonus(
        session, customer, bonus,
        idempotency_key=f"voucher-{voucher.id}-{customer.id}", reason=f"bonus voucher {voucher.code}",
    )  # fmt: skip
    return bonus


def any_active(session: Session, today: date | None = None) -> bool:
    today = today or orders.now_local().date()
    return (
        session.scalar(
            select(func.count())
            .select_from(Voucher)
            .where(
                Voucher.active,
                (Voucher.valid_until.is_(None)) | (Voucher.valid_until >= today),
            )
        )
        or 0
    ) > 0

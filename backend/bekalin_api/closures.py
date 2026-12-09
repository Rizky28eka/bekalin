"""Hari libur dapur: pesanan hari itu dibatalkan, yang sudah ditagih dikembalikan penuh."""

from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api import ledger, orders, subscriptions
from bekalin_api.models import Customer, KitchenClosure, Order


class ClosureError(Exception):
    pass


class ClosureExists(ClosureError):
    pass


class ClosureNotFound(ClosureError):
    pass


@dataclass
class ClosureResult:
    customers: list[Customer] = field(default_factory=list)
    refunds: dict[int, int] = field(default_factory=dict)  # id pelanggan -> jumlah dikembalikan
    refunded_total: int = 0
    cancelled_orders: int = 0


def close_day(
    session: Session, day: date, reason: str, *, actor: str, now: datetime | None = None
) -> ClosureResult:
    now = now or orders.now_local()
    reason = reason.strip()
    if day <= now.date():
        raise ClosureError("hanya hari setelah hari ini yang bisa ditutup")
    if not 3 <= len(reason) <= 200:
        raise ClosureError("alasan 3 sampai 200 karakter")
    if session.get(KitchenClosure, day) is not None:
        raise ClosureExists("hari itu sudah ditandai tutup")
    session.add(KitchenClosure(delivery_date=day, reason=reason, created_by=actor))
    session.flush()

    result = ClosureResult()
    seen: set[int] = set()
    affected = session.scalars(
        select(Order).where(Order.delivery_date == day, Order.status.in_(("placed", "held", "confirmed")))
    ).all()
    for order in affected:
        customer = session.get(Customer, order.customer_id)
        if order.status == "confirmed":
            ledger.refund(
                session, customer, order.total,
                idempotency_key=f"closure-{order.id}-refund", reason=f"dapur tutup {day}: {reason}",
            )  # fmt: skip
            result.refunded_total += order.total
            result.refunds[customer.id] = result.refunds.get(customer.id, 0) + order.total
        order.status = "cancelled"
        result.cancelled_orders += 1
        if customer.id not in seen:
            seen.add(customer.id)
            result.customers.append(customer)
    session.flush()
    return result


def reopen_day(session: Session, day: date, *, now: datetime | None = None) -> list[Order]:
    """Buka kembali hari yang ditutup. Pesanan langganan dibuat ulang; pesanan manual tidak."""
    now = now or orders.now_local()
    closure = session.get(KitchenClosure, day)
    if closure is None:
        raise ClosureNotFound("hari itu tidak ditandai tutup")
    session.delete(closure)
    session.flush()
    return subscriptions.generate_orders(session, now)

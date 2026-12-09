"""Pesanan dengan batas jam. Penagihan terjadi saat batas jam, bukan saat memesan."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import allergens, ledger
from bekalin_api.config import Settings, get_settings
from bekalin_api.models import Customer, KitchenClosure, Order, Plan

MAX_QUANTITY = 50


class OrderError(Exception):
    pass


class CutoffPassed(OrderError):
    pass


class CutoffNotReached(OrderError):
    pass


class DuplicateOrder(OrderError):
    pass


class InvalidQuantity(OrderError):
    pass


class KitchenClosed(OrderError):
    pass


class PlanInactive(OrderError):
    pass


@dataclass(frozen=True)
class CutoffResult:
    order_id: int
    customer_id: int
    outcome: str  # "confirmed" atau "released"


def cutoff_at(delivery_date: date, settings: Settings | None = None) -> datetime:
    s = settings or get_settings()
    return datetime.combine(delivery_date - timedelta(days=1), s.cutoff_time, tzinfo=ZoneInfo(s.timezone))


def now_local(settings: Settings | None = None) -> datetime:
    s = settings or get_settings()
    return datetime.now(ZoneInfo(s.timezone))


def place_order(
    session: Session,
    customer: Customer,
    plan: Plan,
    delivery_date: date,
    quantity: int,
    *,
    now: datetime | None = None,
    variant_id: int | None = None,
) -> Order:
    now = now or now_local()
    if not plan.active:
        raise PlanInactive(plan.code)
    if not isinstance(quantity, int) or not 1 <= quantity <= MAX_QUANTITY:
        raise InvalidQuantity(f"jumlah harus 1 sampai {MAX_QUANTITY}")
    if now >= cutoff_at(delivery_date):
        raise CutoffPassed(f"batas jam untuk {delivery_date} sudah lewat")
    closure = session.get(KitchenClosure, delivery_date)
    if closure is not None:
        raise KitchenClosed(f"dapur tutup pada {delivery_date}: {closure.reason}")
    try:
        allergens.check_variant(session, plan, variant_id)
    except allergens.AllergenError as exc:
        raise OrderError(str(exc)) from exc
    order = Order(
        variant_id=variant_id,
        customer_id=customer.id,
        plan_id=plan.id,
        delivery_date=delivery_date,
        quantity=quantity,
        unit_price=plan.daily_price,
        status="placed",
    )
    try:
        with session.begin_nested():
            session.add(order)
            session.flush()
    except IntegrityError as exc:
        raise DuplicateOrder(f"sudah ada pesanan {plan.code} untuk {delivery_date}") from exc
    return order


def skip_order(session: Session, order: Order, *, now: datetime | None = None) -> Order:
    now = now or now_local()
    if order.status not in ("placed", "held"):
        raise OrderError(f"pesanan berstatus {order.status} tidak bisa dilewati")
    if now >= cutoff_at(order.delivery_date):
        raise CutoffPassed(f"batas jam untuk {order.delivery_date} sudah lewat")
    order.status = "skipped"
    session.flush()
    return order


def close_cutoff(session: Session, delivery_date: date, *, now: datetime | None = None) -> list[CutoffResult]:
    """Tagih pesanan 'placed' untuk tanggal itu; saldo kurang berarti dilepas, bukan diproduksi."""
    now = now or now_local()
    if now < cutoff_at(delivery_date):
        raise CutoffNotReached(f"batas jam untuk {delivery_date} belum tiba")
    pending = session.scalars(
        select(Order)
        .where(Order.delivery_date == delivery_date, Order.status.in_(("placed", "held")))
        .order_by(Order.created_at, Order.id)
        .with_for_update()
    ).all()
    results: list[CutoffResult] = []
    for order in pending:
        customer = session.get(Customer, order.customer_id)
        try:
            txn = ledger.charge(
                session,
                customer,
                order.total,
                idempotency_key=f"order-{order.id}-charge",
                reason=f"pesanan {order.id} untuk {delivery_date}",
            )
        except ledger.InsufficientBalance:
            order.status = "released"
            results.append(CutoffResult(order.id, order.customer_id, "released"))
            continue
        order.status = "confirmed"
        order.charge_txn_id = txn.id
        results.append(CutoffResult(order.id, order.customer_id, "confirmed"))
    session.flush()
    return results


def upcoming_orders(session: Session, customer: Customer, today: date) -> list[Order]:
    return list(
        session.scalars(
            select(Order)
            .where(
                Order.customer_id == customer.id,
                Order.delivery_date >= today,
                Order.status.in_(("placed", "held", "confirmed")),
            )
            .order_by(Order.delivery_date, Order.id)
        )
    )


def recent_orders(session: Session, customer: Customer, limit: int = 5) -> list[Order]:
    return list(
        session.scalars(
            select(Order)
            .where(Order.customer_id == customer.id)
            .order_by(Order.delivery_date.desc(), Order.id.desc())
            .limit(limit)
        )
    )

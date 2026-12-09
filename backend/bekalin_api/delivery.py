"""Lembar rute per hari (dikelompokkan menurut jadwal dan zona) dan hasil pengiriman tiap kotak.

Hasil: `delivered`, `neighbour` (dititipkan ke tetangga), atau `failed` (wajib beralasan). Aturan gagal kirim
ditentukan pemilik lewat `FAILED_DELIVERY_RULE`: `refund` membatalkan pesanan dan mengembalikan uangnya,
`charge` membiarkan pesanan tetap ditagih. Pengiriman yang sudah gagal tidak bisa diubah lagi, karena uangnya
mungkin sudah dikembalikan.
"""

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api import ledger, orders, referrals
from bekalin_api.config import Settings, get_settings
from bekalin_api.models import (
    DELIVERY_STATUSES,
    Customer,
    Delivery,
    DeliverySlot,
    DeliveryZone,
    Order,
    Plan,
    PlanVariant,
)

NO_ZONE = "Tanpa zona"
NO_SLOT = "Tanpa jadwal"


class DeliveryError(Exception):
    pass


@dataclass
class Outcome:
    order: Order
    customer: Customer
    status: str
    refunded: int = 0
    reward: referrals.Reward | None = None


def route_sheet(session: Session, day: date) -> dict:
    rows = session.execute(
        select(Order, Customer, Plan, Delivery, DeliveryZone, DeliverySlot, PlanVariant)
        .join(Customer, Customer.id == Order.customer_id)
        .join(Plan, Plan.id == Order.plan_id)
        .outerjoin(Delivery, Delivery.order_id == Order.id)
        .outerjoin(DeliveryZone, DeliveryZone.id == Customer.zone_id)
        .outerjoin(DeliverySlot, DeliverySlot.id == Customer.slot_id)
        .outerjoin(PlanVariant, PlanVariant.id == Order.variant_id)
        .where(Order.delivery_date == day, Order.status == "confirmed")
    ).all()
    groups: dict[tuple[int, str, str], dict] = {}
    for order, customer, plan, delivery, zone, slot, variant in rows:
        slot_label = slot.label if slot else NO_SLOT
        zone_name = zone.name if zone else NO_ZONE
        key = (slot.sort_order if slot else 10_000, slot_label, zone_name)
        group = groups.setdefault(key, {"slot": slot_label, "zone": zone_name, "stops": []})
        group["stops"].append(
            {
                "order_id": order.id,
                "customer": customer.name,
                "phone": customer.phone,
                "address": customer.address,
                "plan": plan.name,
                "variant": variant.name if variant else None,
                "quantity": order.quantity,
                "result": delivery.status if delivery else None,
                "reason": delivery.reason if delivery else None,
            }
        )
    ordered = [groups[k] for k in sorted(groups)]
    for g in ordered:
        g["stops"].sort(key=lambda s: s["customer"].lower())
    stops = [s for g in ordered for s in g["stops"]]
    return {
        "date": day,
        "groups": ordered,
        "total": len(stops),
        "done": sum(1 for s in stops if s["result"] is not None),
        "failed": sum(1 for s in stops if s["result"] == "failed"),
    }


def record(
    session: Session,
    order: Order,
    status: str,
    reason: str | None,
    *,
    actor: str,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> Outcome:
    settings = settings or get_settings()
    today = (now or orders.now_local()).date()
    reason = (reason or "").strip() or None
    if status not in DELIVERY_STATUSES:
        raise DeliveryError("hasil pengiriman tidak dikenal")
    if status == "failed" and (reason is None or len(reason) < 3):
        raise DeliveryError("gagal kirim wajib disertai alasan")
    if order.delivery_date > today:
        raise DeliveryError("pengiriman belum tiba harinya")
    session.refresh(order, with_for_update=True)
    existing = session.get(Delivery, order.id)
    if existing is not None and existing.status == "failed":
        raise DeliveryError("pengiriman ini sudah dicatat gagal dan tidak bisa diubah")
    if existing is None and order.status != "confirmed":
        raise DeliveryError("hanya pesanan yang sudah ditagih yang dikirim")
    customer = session.get(Customer, order.customer_id)
    refunded = 0
    if status == "failed" and settings.failed_delivery_rule == "refund":
        ledger.refund(
            session, customer, order.total,
            idempotency_key=f"delivery-{order.id}-refund",
            reason=f"gagal kirim {order.delivery_date}: {reason}",
        )  # fmt: skip
        order.status = "cancelled"
        refunded = order.total
    if existing is None:
        session.add(Delivery(order_id=order.id, status=status, reason=reason, recorded_by=actor))
    else:
        existing.status, existing.reason, existing.recorded_by = status, reason, actor
    session.flush()
    reward = None
    if status in ("delivered", "neighbour"):
        reward = referrals.reward_first_delivery(session, customer, now=now, settings=settings)
    return Outcome(order, customer, status, refunded, reward)

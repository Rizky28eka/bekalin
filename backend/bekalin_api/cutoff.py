"""Penagihan otomatis saat batas jam, dan pesan hasilnya ke pelanggan.

Aman dijalankan berulang atau oleh beberapa proses: `close_cutoff` hanya menyentuh pesanan yang masih
`placed` atau `held` dan mengunci barisnya, sehingga proses kedua menunggu lalu tidak menemukan apa-apa.
Penagihan di-commit lebih dulu; kegagalan mengirim pesan tidak pernah membatalkan penagihan.
"""

import logging
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api import conversation, messaging, orders
from bekalin_api.channels import Channel
from bekalin_api.models import AuditLog, Customer, Order

log = logging.getLogger("bekalin.cutoff")


def due_dates(session: Session, now: datetime) -> list[date]:
    days = session.scalars(
        select(Order.delivery_date)
        .where(Order.status.in_(("placed", "held")))
        .distinct()
        .order_by(Order.delivery_date)
    )
    return [d for d in days if now >= orders.cutoff_at(d)]


def notify(session: Session, channel: Channel, day: date, results: list[orders.CutoffResult]) -> None:
    label = conversation.fmt_date(day)
    for r in results:
        customer = session.get(Customer, r.customer_id)
        if r.outcome == "confirmed":
            if customer.opted_out_reminders:
                continue
            text = f"Pesanan {label} terkonfirmasi dan ditagih dari saldo."
        else:
            text = f"Pesanan {label} dilepas karena saldo kurang. Isi saldo lalu pesan lagi bila masih ingin."
        try:
            messaging.send(session, channel, customer, text)
        except Exception:
            log.exception("gagal mengirim hasil penagihan ke pelanggan %s", customer.id)


def run_due(session: Session, channel: Channel, now: datetime | None = None) -> dict[date, int]:
    """Tagih semua hari yang batas jamnya sudah lewat, termasuk yang terlewat saat layanan mati."""
    now = now or orders.now_local()
    done: dict[date, int] = {}
    for day in due_dates(session, now):
        results = orders.close_cutoff(session, day, now=now)
        if not results:
            continue
        session.add(
            AuditLog(
                actor="sistem", action="cutoff", details={"date": day.isoformat(), "count": len(results)}
            )
        )
        session.commit()
        done[day] = len(results)
        notify(session, channel, day, results)
    return done

"""Pengingat sebelum batas jam: saldo belum cukup untuk pesanan besok, atau saldo hampir habis.

Dikirim satu kali per pelanggan per hari (catatan `reminders_sent`), hanya di jendela beberapa jam sebelum
batas jam besok, dan tidak pernah ke pelanggan yang berhenti menerima pengingat.
"""

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import conversation, ledger, messaging, orders
from bekalin_api.channels import Channel
from bekalin_api.config import Settings, get_settings
from bekalin_api.models import Customer, Order, ReminderSent

log = logging.getLogger("bekalin.reminders")


def _message(customer: Customer, balance: int, days: list[tuple[date, int]], tomorrow: date, cutoff: str):
    """Pilih jenis dan isi pengingat. `days` = (tanggal, total tagihan) berurutan. None bila saldo cukup."""
    remaining, covered = balance, 0
    for _, total in days:
        if remaining < total:
            break
        remaining -= total
        covered += 1
    if covered == len(days):
        return None
    if days[covered][0] == tomorrow:
        need = days[covered][1]
        text = (
            f"Halo {customer.name}, saldo {conversation.rp(balance)} belum cukup untuk pesanan "
            f"{conversation.fmt_date(tomorrow)} ({conversation.rp(need)}). "
            f"Isi saldo sebelum jam {cutoff} agar pesanan tidak dilepas."
        )
        return "urgent", text
    text = (
        f"Halo {customer.name}, saldo {conversation.rp(balance)} hanya cukup untuk {covered} dari "
        f"{len(days)} hari pesanan ke depan. Isi saldo agar pengiriman tidak terhenti."
    )
    return "low", text


def run_due(
    session: Session, channel: Channel, now: datetime | None = None, settings: Settings | None = None
) -> int:
    settings = settings or get_settings()
    now = now or orders.now_local()
    tomorrow = now.date() + timedelta(days=1)
    cutoff = orders.cutoff_at(tomorrow)
    if not cutoff - timedelta(hours=settings.reminder_lead_hours) <= now < cutoff:
        return 0

    horizon = tomorrow + timedelta(days=settings.low_balance_days - 1)
    rows = session.execute(
        select(Order.customer_id, Order.delivery_date, Order.quantity, Order.unit_price)
        .join(Customer, Customer.id == Order.customer_id)
        .where(
            Order.status.in_(("placed", "held")),
            Order.delivery_date.between(tomorrow, horizon),
            Customer.opted_out_reminders.is_(False),
        )
    )
    per_customer: dict[int, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    for customer_id, day, quantity, price in rows:
        per_customer[customer_id][day] += quantity * price

    sent = 0
    for customer_id, by_day in sorted(per_customer.items()):
        customer = session.get(Customer, customer_id)
        days = sorted(by_day.items())
        picked = _message(
            customer, ledger.customer_balance(session, customer), days, tomorrow, cutoff.strftime("%H.%M")
        )
        if picked is None:
            continue
        kind, text = picked
        try:
            with session.begin_nested():
                session.add(ReminderSent(customer_id=customer.id, kind=kind, for_date=tomorrow))
                session.flush()
        except IntegrityError:
            continue  # sudah dikirim hari ini
        session.commit()
        try:
            messaging.send(session, channel, customer, text, now)
            sent += 1
        except Exception:
            log.exception("gagal mengirim pengingat ke pelanggan %s", customer.id)
            session.query(ReminderSent).filter_by(
                customer_id=customer.id, kind=kind, for_date=tomorrow
            ).delete()
            session.commit()  # dicoba lagi pada putaran berikutnya
    return sent

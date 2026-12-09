"""Kirim pesan ke pelanggan sesuai aturan WhatsApp: teks bebas hanya di dalam jendela 24 jam sejak
pesan masuk terakhir pelanggan; di luar itu harus lewat templat yang sudah disetujui."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api import orders
from bekalin_api.channels import Channel
from bekalin_api.models import Conversation, Customer

WINDOW = timedelta(hours=24)


def in_window(session: Session, customer: Customer, now: datetime) -> bool:
    last = session.scalar(select(Conversation.last_inbound_at).where(Conversation.phone == customer.phone))
    return last is not None and now - last < WINDOW


def send(
    session: Session, channel: Channel, customer: Customer, text: str, now: datetime | None = None
) -> None:
    now = now or orders.now_local()
    if in_window(session, customer, now):
        channel.send_text(customer.phone, text)
    else:
        channel.send_template(customer.phone, text)

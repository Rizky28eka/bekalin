"""Pembuat pesanan langganan berkala di dalam proses API.

Tiap putaran: (1) memastikan pesanan hari-hari ke depan sudah ada agar pelanggan sempat melihat dan
melewatinya, (2) menagih semua hari yang batas jamnya sudah lewat, lalu (3) mengirim pengingat saldo
beberapa jam sebelum batas jam besok. Keduanya idempoten dan aman
dijalankan beberapa proses sekaligus. Tombol di panel tetap ada sebagai cadangan.
"""

import asyncio
import logging

from sqlalchemy.orm import Session

from bekalin_api import cutoff, payments, reminders, subscriptions
from bekalin_api.channels import get_channel
from bekalin_api.config import get_settings
from bekalin_api.db import get_engine

log = logging.getLogger("bekalin.scheduler")


def generate_once() -> int:
    with Session(get_engine()) as session:
        created = subscriptions.generate_orders(session)
        session.commit()
        return len(created)


def charge_once() -> int:
    with Session(get_engine()) as session:
        return sum(cutoff.run_due(session, get_channel()).values())


def expire_payments_once() -> int:
    with Session(get_engine()) as session:
        expired = payments.expire_due(session)
        session.commit()
        return expired


def remind_once() -> int:
    with Session(get_engine()) as session:
        return reminders.run_due(session, get_channel())


async def run_forever() -> None:
    while True:
        try:
            created = await asyncio.to_thread(generate_once)
            if created:
                log.info("membuat %s pesanan langganan", created)
        except Exception:
            log.exception("gagal membuat pesanan langganan; dicoba lagi pada putaran berikutnya")
        try:
            charged = await asyncio.to_thread(charge_once)
            if charged:
                log.info("menagih %s pesanan saat batas jam", charged)
        except Exception:
            log.exception("gagal menagih saat batas jam; dicoba lagi pada putaran berikutnya")
        try:
            reminded = await asyncio.to_thread(remind_once)
            if reminded:
                log.info("mengirim %s pengingat saldo", reminded)
        except Exception:
            log.exception("gagal mengirim pengingat; dicoba lagi pada putaran berikutnya")
        try:
            await asyncio.to_thread(expire_payments_once)
        except Exception:
            log.exception("gagal menandai permintaan isi saldo kedaluwarsa")
        await asyncio.sleep(get_settings().scheduler_interval_seconds)

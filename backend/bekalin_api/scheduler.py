"""Pembuat pesanan langganan berkala di dalam proses API.

Idempoten: aman dijalankan oleh beberapa proses sekaligus (indeks unik mencegah ganda). Penagihan saat
batas jam tetap dijalankan dari panel; penjadwal ini hanya memastikan pesanan hari-hari ke depan sudah ada
sehingga pelanggan sempat melihat dan melewatinya.
"""

import asyncio
import logging

from sqlalchemy.orm import Session

from bekalin_api import subscriptions
from bekalin_api.config import get_settings
from bekalin_api.db import get_engine

log = logging.getLogger("bekalin.scheduler")


def generate_once() -> int:
    with Session(get_engine()) as session:
        created = subscriptions.generate_orders(session)
        session.commit()
        return len(created)


async def run_forever() -> None:
    while True:
        try:
            created = await asyncio.to_thread(generate_once)
            if created:
                log.info("membuat %s pesanan langganan", created)
        except Exception:
            log.exception("gagal membuat pesanan langganan; dicoba lagi pada putaran berikutnya")
        await asyncio.sleep(get_settings().scheduler_interval_seconds)

"""Siapkan database khusus tes browser: skema baru dan data tetap yang dikenal tes.

MENGHAPUS SELURUH ISI database. Karena itu menolak berjalan kecuali nama databasenya berakhiran `_e2e`.
Kata sandi di sini hanya untuk database uji itu.
"""

import os
import subprocess
import sys
from datetime import timedelta

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from bekalin_api import auth, ledger, orders
from bekalin_api.models import (
    Customer,
    DeliverySlot,
    DeliveryZone,
    Ingredient,
    Order,
    Plan,
    RecipeLine,
    User,
)

PASSWORD = "e2e-sandi-uji-1"
USERS = {"pemilik": "owner", "kasir": "admin", "juru": "cook", "kurir": "courier"}


def main() -> None:
    url = make_url(os.environ["DATABASE_URL"])
    if not (url.database or "").endswith("_e2e"):
        raise SystemExit(f"menolak: database '{url.database}' bukan database e2e (harus berakhiran _e2e)")
    admin_engine = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        exists = conn.execute(
            text("select 1 from pg_database where datname = :n"), {"n": url.database}
        ).scalar()
        if not exists:
            conn.execute(text(f'create database "{url.database}"'))
    admin_engine.dispose()

    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("drop schema public cascade"))
        conn.execute(text("create schema public"))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)

    with Session(engine) as s:
        for username, role in USERS.items():
            s.add(User(username=username, password_hash=auth.hash_password(PASSWORD), role=role))
        plan = Plan(code="sarapan", name="Sarapan Harian", meal_type="breakfast", daily_price=15_000)
        zone, slot = DeliveryZone(name="Selatan"), DeliverySlot(label="06.00-08.00", sort_order=1)
        rice = Ingredient(name="Beras", unit="g", supplier="Pasar Induk", stock=5_000)
        s.add_all([plan, zone, slot, rice])
        s.flush()
        s.add(RecipeLine(plan_id=plan.id, ingredient_id=rice.id, quantity=100, waste_percent=10))
        today = orders.now_local().date()
        for i, name in enumerate(("Ani", "Budi", "Citra"), start=1):
            c = Customer(
                phone=f"628120000000{i}",
                name=name,
                address=f"Jl. Melati {i}",
                zone_id=zone.id,
                slot_id=slot.id,
            )
            s.add(c)
            s.flush()
            ledger.top_up(s, c, 100_000, idempotency_key=f"e2e-top-{c.id}", reason="saldo awal uji")
            charge = ledger.charge(s, c, 15_000, idempotency_key=f"e2e-charge-{c.id}", reason="uji")
            s.add(Order(customer_id=c.id, plan_id=plan.id, delivery_date=today, quantity=1, unit_price=15_000,
                        status="confirmed", charge_txn_id=charge.id))  # fmt: skip
            tomorrow = today + timedelta(days=1)
            s.add(Order(customer_id=c.id, plan_id=plan.id, delivery_date=tomorrow, quantity=2,
                        unit_price=15_000, status="placed"))  # fmt: skip
        s.commit()
    print("database e2e siap")


if __name__ == "__main__":
    main()

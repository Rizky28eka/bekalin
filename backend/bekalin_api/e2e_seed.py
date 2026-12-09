"""Siapkan database khusus tes browser: skema baru dan data tetap yang dikenal tes.

MENGHAPUS SELURUH ISI database. Karena itu menolak berjalan kecuali nama databasenya berakhiran `_e2e`.
Kata sandi di sini hanya untuk database uji itu. Dengan E2E_DEMO=1 data ilustrasi yang lebih kaya ditambahkan
(untuk tangkapan layar mockup); tes biasa tidak memakainya.
"""

import os
import random
import subprocess
import sys
from datetime import timedelta

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from bekalin_api import auth, ledger, orders
from bekalin_api.models import (
    Customer,
    Delivery,
    DeliverySlot,
    DeliveryZone,
    Ingredient,
    Order,
    Payment,
    Plan,
    PlanVariant,
    ProductionRun,
    RecipeLine,
    Subscription,
    User,
    Voucher,
    VoucherRedemption,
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
            tomorrow = today + timedelta(days=1)
            s.add(Order(customer_id=c.id, plan_id=plan.id, delivery_date=today, quantity=1, unit_price=15_000,
                        status="confirmed", charge_txn_id=charge.id))  # fmt: skip
            s.add(Order(customer_id=c.id, plan_id=plan.id, delivery_date=tomorrow, quantity=2,
                        unit_price=15_000, status="placed"))  # fmt: skip
        s.commit()
        if os.environ.get("E2E_DEMO"):
            _demo(s)
            s.commit()
    print("database e2e siap")


def _charge(s: Session, c: Customer, amount: int, key: str) -> object:
    try:
        return ledger.charge(s, c, amount, idempotency_key=key, reason="ilustrasi")
    except ledger.InsufficientBalance:  # isi saldo dulu, seperti pelanggan sungguhan
        ledger.top_up(s, c, 150_000, idempotency_key=f"{key}-isi", reason="isi saldo ilustrasi")
        return ledger.charge(s, c, amount, idempotency_key=key, reason="ilustrasi")


def _demo(s: Session) -> None:
    """Data ilustrasi untuk tangkapan layar mockup. Bukan data usaha nyata."""
    rnd = random.Random(7)
    now = orders.now_local()
    today = now.date()
    sarapan = s.query(Plan).filter_by(code="sarapan").one()
    sarapan.weekly_discount_percent, sarapan.monthly_discount_percent = 4, 8
    bekal = Plan(code="bekal", name="Bekal Siang", meal_type="lunch_box", daily_price=25_000,
                 weekly_discount_percent=5, monthly_discount_percent=10)  # fmt: skip
    paket = Plan(code="paket", name="Sarapan dan Bekal", meal_type="both", daily_price=38_000)
    s.add_all([bekal, paket])
    s.flush()
    pedas = PlanVariant(plan_id=sarapan.id, name="Tanpa pedas")
    s.add_all([pedas, PlanVariant(plan_id=bekal.id, name="Porsi besar")])
    egg = Ingredient(name="Telur", unit="pcs", supplier="Toko Sumber", stock=40, allergens=["egg"])
    chicken = Ingredient(name="Ayam", unit="g", supplier="Pasar Induk", stock=3_000)
    tempe = Ingredient(name="Tempe", unit="g", supplier="Pasar Induk", stock=1_200, allergens=["soy"])
    s.add_all([egg, chicken, tempe])
    s.flush()
    rice = s.query(Ingredient).filter_by(name="Beras").one()
    for plan, ing, qty, waste in (
        (sarapan, egg, 1, 0), (sarapan, tempe, 40, 5), (bekal, rice, 150, 10), (bekal, chicken, 120, 5),
        (paket, rice, 220, 10), (paket, egg, 1, 0), (paket, chicken, 100, 5),
    ):  # fmt: skip
        s.add(RecipeLine(plan_id=plan.id, ingredient_id=ing.id, quantity=qty, waste_percent=waste))
    zones = list(s.query(DeliveryZone).all())
    for name in ("Utara", "Tengah"):
        z = DeliveryZone(name=name)
        s.add(z)
        zones.append(z)
    late = DeliverySlot(label="11.00-13.00", sort_order=2)
    s.add(late)
    s.flush()
    slots = [s.query(DeliverySlot).filter_by(label="06.00-08.00").one(), late]

    names = [
        "Rina Wulandari", "Dimas Prakoso", "Sari Utami", "Agus Salim", "Maya Putri", "Hendra Gunawan",
        "Lestari Dewi", "Bagus Pratama", "Nadia Safitri", "Yoga Mahendra", "Tika Anggraini", "Fajar Nugroho",
    ]  # fmt: skip
    people = []
    for i, name in enumerate(names):
        street = rnd.choice(["Melati", "Kenanga", "Mawar", "Anggrek"])
        c = Customer(
            phone=f"62813{i:08d}", name=name, address=f"Jl. {street} No. {rnd.randint(1, 60)}",
            zone_id=rnd.choice(zones).id, slot_id=rnd.choice(slots).id,
            allergies=["egg"] if i in (2, 9) else ["peanut"] if i == 5 else [],
        )  # fmt: skip
        s.add(c)
        s.flush()
        ledger.top_up(s, c, rnd.choice([75_000, 150_000, 300_000]), idempotency_key=f"demo-top-{c.id}",
                      reason="saldo awal ilustrasi")  # fmt: skip
        people.append(c)

    plans = [sarapan, bekal, paket]
    for back in range(7):  # tujuh hari terakhir sampai hari ini: sudah ditagih
        day = today - timedelta(days=back)
        for c in rnd.sample(people, rnd.randint(6, 10)):
            plan, qty = rnd.choice(plans), rnd.randint(1, 3)
            charge = _charge(s, c, qty * plan.daily_price, f"demo-c-{c.id}-{back}")
            variant = pedas.id if plan is sarapan and rnd.random() < 0.4 else None
            o = Order(customer_id=c.id, plan_id=plan.id, delivery_date=day, quantity=qty,
                      unit_price=plan.daily_price, status="confirmed", charge_txn_id=charge.id,
                      variant_id=variant)  # fmt: skip
            s.add(o)
            s.flush()
            if back > 0:
                s.add(Delivery(order_id=o.id, status="delivered", recorded_by="kurir"))
            elif rnd.random() < 0.6:
                status = rnd.choice(["delivered", "delivered", "neighbour"])
                s.add(Delivery(order_id=o.id, status=status, recorded_by="kurir"))
        s.flush()
        if back > 0:
            for plan in plans:
                sold = sum(
                    o.quantity
                    for o in s.query(Order).filter_by(delivery_date=day, plan_id=plan.id, status="confirmed")
                )
                s.add(ProductionRun(delivery_date=day, plan_id=plan.id, produced=sold + rnd.randint(0, 3),
                                    recorded_by="juru", target=sold + rnd.randint(0, 4)))  # fmt: skip
    for ahead in (1, 2, 3):
        day = today + timedelta(days=ahead)
        for c in rnd.sample(people, 7):
            plan = rnd.choice(plans)
            if s.query(Order).filter_by(customer_id=c.id, plan_id=plan.id, delivery_date=day).first():
                continue
            s.add(Order(customer_id=c.id, plan_id=plan.id, delivery_date=day, quantity=rnd.randint(1, 3),
                        unit_price=plan.daily_price, status="placed"))  # fmt: skip
    start = today + timedelta(days=1)
    for i, (term, plan) in enumerate(
        (("weekly", bekal), ("monthly", sarapan), ("open", paket), ("weekly", sarapan))
    ):
        end = None if term == "open" else start + timedelta(days=6 if term == "weekly" else 29)
        s.add(Subscription(
            customer_id=people[i + 6].id, plan_id=plan.id, weekdays=[1, 2, 3, 4, 5], quantity=1 + i % 2,
            status="paused" if i == 2 else "active", start_date=start, term=term, auto_renew=i != 3,
            term_start=None if term == "open" else start, term_end=end,
            discount_percent={"weekly": 5, "monthly": 8}.get(term, 0),
        ))  # fmt: skip
    hemat = Voucher(code="HEMAT10", kind="fixed", value=10_000, min_topup=50_000, usage_cap=50,
                    valid_until=today + timedelta(days=30))  # fmt: skip
    promo = Voucher(code="PROMO15", kind="percent", value=15, max_bonus=20_000, min_topup=100_000)
    s.add_all([hemat, promo])
    s.flush()
    for c in people[:3]:
        s.add(VoucherRedemption(voucher_id=hemat.id, customer_id=c.id, bonus=10_000))
    s.add_all([
        Payment(reference="unmatched-demo-1", provider_ref="demo-1", amount=75_000, status="unmatched",
                paid_at=now, note="kode referensi tidak dikenal"),
        Payment(reference="unmatched-demo-2", provider_ref="demo-2", amount=40_000, status="unmatched",
                paid_at=now, customer_id=people[4].id,
                note="jumlah tidak sama: diminta Rp 50.000, masuk Rp 40.000"),
        Payment(reference="BKL7F3A9C21", customer_id=people[1].id, amount=100_000, status="pending",
                expires_at=now + timedelta(hours=20), instructions="demo"),
    ])  # fmt: skip


if __name__ == "__main__":
    main()

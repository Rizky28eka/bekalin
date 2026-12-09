"""Mesin percakapan terpandu, bebas kanal. Masukan: teks pelanggan. Keluaran: daftar balasan.

Setiap perubahan uang atau pesanan didahului pesan konfirmasi. Pesan yang tidak dipahami selalu
membawa pelanggan kembali ke menu, dan setelah dua kali berturut-turut bot menawarkan admin.
"""

import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api import ledger, orders
from bekalin_api.config import get_settings
from bekalin_api.models import Conversation, Customer, Order, Plan

HANDOVER_TIMEOUT_HOURS = 12
MAX_DAYS_AHEAD = 60

DAYS = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
STATUS_LABEL = {
    "placed": "menunggu penagihan",
    "confirmed": "terkonfirmasi",
    "held": "ditahan",
    "released": "dilepas (saldo kurang)",
    "skipped": "dilewati",
    "cancelled": "dibatalkan",
}


def rp(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}Rp {abs(amount):,}".replace(",", ".")


def fmt_date(d: date) -> str:
    return f"{DAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]} {d.year}"


def parse_date(text: str, today: date) -> date | None:
    text = text.strip().lower()
    if text == "besok":
        return today + timedelta(days=1)
    if text == "lusa":
        return today + timedelta(days=2)
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?", text)
    if not m:
        return None
    day, month = int(m.group(1)), int(m.group(2))
    try:
        if m.group(3):
            return date(int(m.group(3)), month, day)
        result = date(today.year, month, day)
        return result if result >= today else date(today.year + 1, month, day)
    except ValueError:
        return None


def menu(customer: Customer) -> str:
    return (
        f"Halo {customer.name}! Balas angka atau kata:\n"
        "1. Pesan\n2. Pesanan saya\n3. Lewati pesanan\n4. Saldo\n5. Riwayat\n"
        "6. Bicara dengan admin\n"
        "Ketik STOP untuk berhenti menerima pengingat."
    )


def _cutoff_note(d: date) -> str:
    c = orders.cutoff_at(d)
    return f"{fmt_date(c.date())} pukul {c:%H:%M}"


def _set(conv: Conversation, state: str, **context: object) -> None:
    conv.state = state
    conv.context = dict(context)


def _to_menu(conv: Conversation, customer: Customer) -> list[str]:
    _set(conv, "idle")
    return [menu(customer)]


def _active_plans(session: Session) -> list[Plan]:
    return list(session.scalars(select(Plan).where(Plan.active).order_by(Plan.id)))


def handle_message(session: Session, phone: str, text: str, *, now: datetime | None = None) -> list[str]:
    now = now or orders.now_local()
    conv = session.scalar(select(Conversation).where(Conversation.phone == phone))
    created = conv is None
    if conv is None:
        conv = Conversation(phone=phone, state="register_name", context={}, misunderstood_count=0)
        session.add(conv)
        session.flush()
    conv.last_inbound_at = now

    if conv.handed_over:
        started = conv.context.get("handed_over_at")
        if started and now - datetime.fromisoformat(started) > timedelta(hours=HANDOVER_TIMEOUT_HOURS):
            conv.handed_over = False
            _set(conv, "idle")
        else:
            return []

    customer = session.get(Customer, conv.customer_id) if conv.customer_id else None
    word = text.strip().lower()

    if customer is None:
        if created:
            return ["Halo! Saya asisten Bekalin untuk sarapan dan bekal harian. Siapa nama Anda?"]
        name = text.strip()
        if not 2 <= len(name) <= 60:
            return ["Nama harus 2 sampai 60 karakter. Siapa nama Anda?"]
        customer = Customer(phone=phone, name=name)
        session.add(customer)
        session.flush()
        conv.customer_id = customer.id
        return [f"Senang berkenalan, {customer.name}!"] + _to_menu(conv, customer)

    if word in ("batal", "menu", "0", "halo", "hai", "hi", "p"):
        conv.misunderstood_count = 0
        return _to_menu(conv, customer)
    if word == "stop":
        customer.opted_out_reminders = True
        return ["Pengingat dimatikan. Ketik MULAI untuk menyalakan lagi."] + _to_menu(conv, customer)
    if word == "mulai":
        customer.opted_out_reminders = False
        return ["Pengingat dinyalakan kembali."] + _to_menu(conv, customer)
    if word in ("admin", "bantuan"):
        return _handover(conv, now)

    handler = {
        "idle": _idle,
        "order_plan": _order_plan,
        "order_date": _order_date,
        "order_qty": _order_qty,
        "order_confirm": _order_confirm,
        "skip_choose": _skip_choose,
        "skip_confirm": _skip_confirm,
        "offer_human": _offer_human,
    }.get(conv.state, _idle)
    replies = handler(session, conv, customer, word, now)
    if conv.state in ("idle", "offer_human") and replies and replies[0].startswith("__unknown__"):
        return _unknown(conv, customer, now)
    conv.misunderstood_count = (
        0 if replies and not replies[0].startswith("__unknown__") else conv.misunderstood_count
    )
    return replies


def _handover(conv: Conversation, now: datetime) -> list[str]:
    conv.handed_over = True
    _set(conv, "idle", handed_over_at=now.isoformat())
    return ["Baik, admin akan membalas Anda di sini. Mohon tunggu."]


def _unknown(conv: Conversation, customer: Customer, now: datetime) -> list[str]:
    conv.misunderstood_count += 1
    if conv.misunderstood_count >= 2:
        _set(conv, "offer_human")
        return ["Maaf, saya belum paham. Mau disambungkan ke admin? Balas YA atau TIDAK."]
    _set(conv, "idle")
    return ["Maaf, saya belum paham pesan itu.", menu(customer)]


def _offer_human(session, conv, customer, word, now):
    if word in ("ya", "y", "iya"):
        conv.misunderstood_count = 0
        return _handover(conv, now)
    if word in ("tidak", "tdk", "t", "nggak"):
        conv.misunderstood_count = 0
        return _to_menu(conv, customer)
    return ["__unknown__"]


def _idle(session, conv, customer, word, now):
    skip_with_date = re.fullmatch(r"(?:skip|lewati)\s+(.+)", word)
    if skip_with_date:
        return _skip_for_date(session, conv, customer, skip_with_date.group(1), now)
    if word in ("1", "pesan"):
        plans = _active_plans(session)
        if not plans:
            return ["Maaf, belum ada paket yang tersedia."]
        _set(conv, "order_plan", plan_ids=[p.id for p in plans])
        lines = [f"{i}. {p.name}, {rp(p.daily_price)} per porsi" for i, p in enumerate(plans, 1)]
        return ["Pilih paket (balas nomor):\n" + "\n".join(lines)]
    if word in ("2", "pesanan", "pesanan saya"):
        upcoming = orders.upcoming_orders(session, customer, now.date())
        if not upcoming:
            return ["Belum ada pesanan mendatang. Ketik PESAN untuk memesan."]
        return ["Pesanan Anda:\n" + "\n".join(_order_line(session, o) for o in upcoming)]
    if word in ("3", "skip", "lewati"):
        skippable = [
            o
            for o in orders.upcoming_orders(session, customer, now.date())
            if o.status in ("placed", "held") and now < orders.cutoff_at(o.delivery_date)
        ]
        if not skippable:
            return ["Tidak ada pesanan yang masih bisa dilewati (batas jam sudah lewat atau belum ada)."]
        _set(conv, "skip_choose", order_ids=[o.id for o in skippable])
        lines = [f"{i}. {_order_line(session, o)}" for i, o in enumerate(skippable, 1)]
        return ["Pesanan mana yang dilewati? Balas nomor:\n" + "\n".join(lines)]
    if word in ("4", "saldo"):
        balance = ledger.customer_balance(session, customer)
        due = sum(
            o.total for o in orders.upcoming_orders(session, customer, now.date()) if o.status == "placed"
        )
        text = f"Saldo Anda: {rp(balance)}."
        if due:
            text += f" Pesanan menunggu penagihan: {rp(due)}."
        return [text + " Untuk isi saldo, hubungi admin (ketik ADMIN); saldo masuk setelah dikonfirmasi."]
    if word in ("5", "riwayat"):
        recent = orders.recent_orders(session, customer)
        if not recent:
            return ["Belum ada riwayat pesanan."]
        return ["Riwayat terakhir:\n" + "\n".join(_order_line(session, o) for o in recent)]
    if word == "6":
        return _handover(conv, now)
    return ["__unknown__"]


def _order_line(session: Session, order: Order) -> str:
    plan = session.get(Plan, order.plan_id)
    return (
        f"{fmt_date(order.delivery_date)}: {plan.name} x{order.quantity} "
        f"({rp(order.total)}), {STATUS_LABEL[order.status]}"
    )


def _order_plan(session, conv, customer, word, now):
    ids = conv.context.get("plan_ids", [])
    chosen = None
    if word.isdigit() and 1 <= int(word) <= len(ids):
        chosen = session.get(Plan, ids[int(word) - 1])
    if chosen is None:
        return ["Pilihan tidak dikenal. Balas nomor paket, atau BATAL."]
    _set(conv, "order_date", plan_id=chosen.id)
    return [
        f"{chosen.name}. Untuk tanggal berapa? Ketik BESOK, LUSA, atau tanggal seperti 15/12. "
        "Pesanan ditutup pukul "
        f"{get_settings().cutoff_time:%H:%M} sehari sebelumnya."
    ]


def _order_date(session, conv, customer, word, now):
    d = parse_date(word, now.date())
    if d is None:
        return ["Tanggal tidak dikenali. Ketik BESOK, LUSA, atau tanggal seperti 15/12."]
    if d > now.date() + timedelta(days=MAX_DAYS_AHEAD):
        return [f"Maksimal {MAX_DAYS_AHEAD} hari ke depan. Pilih tanggal lain."]
    if now >= orders.cutoff_at(d):
        return [f"Batas jam untuk {fmt_date(d)} sudah lewat (ditutup {_cutoff_note(d)}). Pilih tanggal lain."]
    _set(conv, "order_qty", plan_id=conv.context["plan_id"], date=d.isoformat())
    return ["Berapa porsi? (1 sampai 50)"]


def _order_qty(session, conv, customer, word, now):
    if not word.isdigit() or not 1 <= int(word) <= orders.MAX_QUANTITY:
        return [f"Jumlah harus 1 sampai {orders.MAX_QUANTITY}. Berapa porsi?"]
    ctx = conv.context
    plan = session.get(Plan, ctx["plan_id"])
    d = date.fromisoformat(ctx["date"])
    qty = int(word)
    total = qty * plan.daily_price
    _set(conv, "order_confirm", plan_id=plan.id, date=d.isoformat(), qty=qty)
    text = f"Konfirmasi: {plan.name} x{qty} untuk {fmt_date(d)}, total {rp(total)}."
    balance = ledger.customer_balance(session, customer)
    if balance < total:
        text += (
            f"\nSaldo Anda {rp(balance)} belum cukup. Pesanan tetap dicatat, tetapi ditagih saat "
            f"batas jam ({_cutoff_note(d)}); isi saldo sebelum itu agar tidak dilepas."
        )
    return [text + "\nBalas YA untuk konfirmasi, atau BATAL."]


def _order_confirm(session, conv, customer, word, now):
    if word not in ("ya", "y", "iya"):
        return ["Balas YA untuk konfirmasi, atau BATAL."]
    ctx = conv.context
    plan = session.get(Plan, ctx["plan_id"])
    d = date.fromisoformat(ctx["date"])
    try:
        order = orders.place_order(session, customer, plan, d, ctx["qty"], now=now)
    except orders.DuplicateOrder:
        return ["Pesanan yang sama sudah ada untuk tanggal itu."] + _to_menu(conv, customer)
    except orders.CutoffPassed:
        return ["Maaf, batas jam baru saja lewat."] + _to_menu(conv, customer)
    except orders.OrderError as exc:
        return [f"Pesanan tidak bisa dibuat: {exc}"] + _to_menu(conv, customer)
    _set(conv, "idle")
    return [
        f"Pesanan tercatat: {plan.name} x{order.quantity} untuk {fmt_date(d)} ({rp(order.total)}). "
        f"Ditagih dari saldo pada {_cutoff_note(d)}.",
        menu(customer),
    ]


def _skip_for_date(session, conv, customer, date_word, now):
    d = parse_date(date_word, now.date())
    if d is None:
        return ["Tanggal tidak dikenali. Ketik SKIP BESOK atau SKIP 15/12."]
    matches = [
        o
        for o in orders.upcoming_orders(session, customer, now.date())
        if o.delivery_date == d and o.status in ("placed", "held")
    ]
    if not matches:
        return [f"Tidak ada pesanan yang bisa dilewati untuk {fmt_date(d)}."]
    if now >= orders.cutoff_at(d):
        return [f"Batas jam untuk {fmt_date(d)} sudah lewat, pesanan tidak bisa dilewati."]
    if len(matches) > 1:
        _set(conv, "skip_choose", order_ids=[o.id for o in matches])
        lines = [f"{i}. {_order_line(session, o)}" for i, o in enumerate(matches, 1)]
        return ["Pesanan mana yang dilewati? Balas nomor:\n" + "\n".join(lines)]
    return _ask_skip_confirm(session, conv, matches[0])


def _ask_skip_confirm(session, conv, order):
    _set(conv, "skip_confirm", order_id=order.id)
    return [f"Lewati pesanan ini?\n{_order_line(session, order)}\nBalas YA untuk konfirmasi, atau BATAL."]


def _skip_choose(session, conv, customer, word, now):
    ids = conv.context.get("order_ids", [])
    if not (word.isdigit() and 1 <= int(word) <= len(ids)):
        return ["Pilihan tidak dikenal. Balas nomor pesanan, atau BATAL."]
    return _ask_skip_confirm(session, conv, session.get(Order, ids[int(word) - 1]))


def _skip_confirm(session, conv, customer, word, now):
    if word not in ("ya", "y", "iya"):
        return ["Balas YA untuk konfirmasi, atau BATAL."]
    order = session.get(Order, conv.context["order_id"])
    try:
        orders.skip_order(session, order, now=now)
    except orders.OrderError as exc:
        return [f"Tidak bisa dilewati: {exc}"] + _to_menu(conv, customer)
    _set(conv, "idle")
    return [f"Pesanan {fmt_date(order.delivery_date)} dilewati. Tidak ada tagihan.", menu(customer)]

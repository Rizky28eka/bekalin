"""Mesin percakapan terpandu, bebas kanal. Masukan: teks pelanggan. Keluaran: daftar balasan.

Setiap perubahan uang atau pesanan didahului pesan konfirmasi. Pesan yang tidak dipahami selalu
membawa pelanggan kembali ke menu, dan setelah dua kali berturut-turut bot menawarkan admin.
"""

import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api import allergens, ledger, orders, payments, referrals, subscriptions, vouchers
from bekalin_api.config import get_settings
from bekalin_api.models import (
    Conversation,
    Customer,
    KitchenClosure,
    Order,
    Plan,
    PlanVariant,
    Subscription,
)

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
        "6. Langganan\n7. Bicara dengan admin\n8. Isi saldo\n9. Ajak teman (referral)\n10. Alergi makanan\n"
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


def _allergy_block(session: Session, customer: Customer, plan: Plan) -> str | None:
    found = allergens.conflicts(session, customer, plan)
    if not found:
        return None
    return (
        f"Paket {plan.name} mengandung {allergens.describe(found)}, yang Anda catat sebagai alergi, "
        "jadi tidak bisa dipesan lewat chat. Ketik ADMIN bila ingin bertanya, "
        "atau ALERGI untuk mengubah catatan."
    )


def _variant_prompt(session: Session, plan: Plan) -> tuple[list[int], str] | None:
    variants = allergens.active_variants(session, plan)
    if not variants:
        return None
    lines = [f"{i}. {v.name}" for i, v in enumerate(variants, 1)]
    lines.append(f"{len(variants) + 1}. Standar (tanpa varian)")
    return [v.id for v in variants], f"Pilih varian {plan.name} (balas nomor):\n" + "\n".join(lines)


def _pick_variant(ctx: dict, word: str) -> tuple[bool, int | None]:
    ids = ctx.get("variant_ids", [])
    if word.isdigit() and 1 <= int(word) <= len(ids) + 1:
        n = int(word)
        return True, (ids[n - 1] if n <= len(ids) else None)
    return False, None


def _variant_name(session: Session, variant_id: int | None) -> str:
    variant = session.get(PlanVariant, variant_id) if variant_id else None
    return f" ({variant.name})" if variant else ""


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
        "sub_plan": _sub_plan,
        "sub_days": _sub_days,
        "sub_qty": _sub_qty,
        "sub_confirm": _sub_confirm,
        "sub_pick": _sub_pick,
        "pause_until": _pause_until,
        "pause_confirm": _pause_confirm,
        "stop_confirm": _stop_confirm,
        "order_variant": _order_variant,
        "sub_variant": _sub_variant,
        "sub_term": _sub_term,
        "topup_amount": _topup_amount,
        "topup_voucher": _topup_voucher,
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
        if get_settings().payment_enabled:
            return [text + " Ketik ISI SALDO untuk menambah saldo."]
        return [text + " Untuk isi saldo, hubungi admin (ketik ADMIN); saldo masuk setelah dikonfirmasi."]
    if word in ("5", "riwayat"):
        recent = orders.recent_orders(session, customer)
        if not recent:
            return ["Belum ada riwayat pesanan."]
        return ["Riwayat terakhir:\n" + "\n".join(_order_line(session, o) for o in recent)]
    if word in ("6", "langganan"):
        return _sub_overview(session, customer)
    if word in ("buat langganan", "langganan baru"):
        return _sub_start(session, conv)
    pause_cmd = re.fullmatch(r"(?:jeda|pause)(?:\s+(?:sampai\s+)?(.+))?", word)
    if pause_cmd:
        return _sub_command(session, conv, customer, "pause", pause_cmd.group(1), now)
    if word in ("lanjut", "lanjutkan", "resume"):
        return _sub_command(session, conv, customer, "resume", None, now)
    if word in ("berhenti langganan", "batalkan langganan", "stop langganan"):
        return _sub_command(session, conv, customer, "stop", None, now)
    if word == "7":
        return _handover(conv, now)
    allergy_cmd = re.fullmatch(r"alergi(?:\s+(.+))?", word)
    if word == "10" or allergy_cmd:
        return _allergy_command(conv, customer, allergy_cmd.group(1) if allergy_cmd else None)
    if word in ("9", "referral", "ajak teman"):
        code = referrals.ensure_code(session, customer)
        s = get_settings()
        reward = f"Anda dapat saldo {rp(s.referral_reward)} setelah kiriman pertama teman Anda berhasil."
        return [
            f"Kode referral Anda: {code}. Teman baru bisa mengetik REFERRAL {code} sebelum "
            f"pesanan pertamanya. {reward}"
        ]
    referral_cmd = re.fullmatch(r"(?:kode\s+)?referral\s+(\S+)", word)
    if referral_cmd:
        try:
            referrer = referrals.apply(session, customer, referral_cmd.group(1))
        except referrals.ReferralError as exc:
            return [f"Tidak bisa: {exc}."]
        return [f"Kode referral dari {referrer.name} dipakai. Selamat bergabung!"]
    if word in ("8", "isi saldo", "isi", "topup", "top up"):
        if not get_settings().payment_enabled:
            return ["Isi saldo dilakukan lewat admin. Ketik ADMIN, saldo masuk setelah dikonfirmasi."]
        s = get_settings()
        _set(conv, "topup_amount")
        return [
            "Berapa nominal isi saldo? Contoh 50000 atau 50rb "
            f"(min {rp(s.payment_min)}, maks {rp(s.payment_max)})."
        ]
    return ["__unknown__"]


def _order_line(session: Session, order: Order) -> str:
    plan = session.get(Plan, order.plan_id)
    return (
        f"{fmt_date(order.delivery_date)}: {plan.name}{_variant_name(session, order.variant_id)} "
        f"x{order.quantity} "
        f"({rp(order.total)}), {STATUS_LABEL[order.status]}"
    )


def _order_plan(session, conv, customer, word, now):
    ids = conv.context.get("plan_ids", [])
    chosen = None
    if word.isdigit() and 1 <= int(word) <= len(ids):
        chosen = session.get(Plan, ids[int(word) - 1])
    if chosen is None:
        return ["Pilihan tidak dikenal. Balas nomor paket, atau BATAL."]
    blocked = _allergy_block(session, customer, chosen)
    if blocked:
        return [blocked] + _to_menu(conv, customer)
    prompt = _variant_prompt(session, chosen)
    if prompt:
        _set(conv, "order_variant", plan_id=chosen.id, variant_ids=prompt[0])
        return [prompt[1]]
    return _ask_order_date(conv, chosen, None)


def _order_variant(session, conv, customer, word, now):
    ok, variant_id = _pick_variant(conv.context, word)
    if not ok:
        return ["Pilihan tidak dikenal. Balas nomor varian, atau BATAL."]
    return _ask_order_date(conv, session.get(Plan, conv.context["plan_id"]), variant_id)


def _ask_order_date(conv, chosen, variant_id):
    _set(conv, "order_date", plan_id=chosen.id, variant_id=variant_id)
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
    closure = session.get(KitchenClosure, d)
    if closure is not None:
        return [f"Dapur tutup pada {fmt_date(d)}: {closure.reason}. Pilih tanggal lain."]
    _set(
        conv,
        "order_qty",
        plan_id=conv.context["plan_id"],
        variant_id=conv.context.get("variant_id"),
        date=d.isoformat(),
    )
    return ["Berapa porsi? (1 sampai 50)"]


def _order_qty(session, conv, customer, word, now):
    if not word.isdigit() or not 1 <= int(word) <= orders.MAX_QUANTITY:
        return [f"Jumlah harus 1 sampai {orders.MAX_QUANTITY}. Berapa porsi?"]
    ctx = conv.context
    plan = session.get(Plan, ctx["plan_id"])
    d = date.fromisoformat(ctx["date"])
    qty = int(word)
    total = qty * plan.daily_price
    variant_id = ctx.get("variant_id")
    _set(conv, "order_confirm", plan_id=plan.id, variant_id=variant_id, date=d.isoformat(), qty=qty)
    name = f"{plan.name}{_variant_name(session, variant_id)}"
    text = f"Konfirmasi: {name} x{qty} untuk {fmt_date(d)}, total {rp(total)}."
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
        order = orders.place_order(
            session, customer, plan, d, ctx["qty"], now=now, variant_id=ctx.get("variant_id")
        )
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


# ---- langganan ------------------------------------------------------------------------------------

SUB_STATUS = {"active": "aktif", "paused": "dijeda"}


def _sub_line(session: Session, sub: Subscription) -> str:
    plan = session.get(Plan, sub.plan_id)
    text = (
        f"{plan.name} x{sub.quantity}, {subscriptions.describe_weekdays(sub.weekdays)} "
        f"({SUB_STATUS[sub.status]}"
    )
    if sub.status == "paused":
        text += f" sampai {fmt_date(sub.paused_until)}" if sub.paused_until else " tanpa batas"
    text += ")"
    if sub.term != "open":
        label = subscriptions.TERM_LABEL[sub.term]
        text += f", {label} hemat {sub.discount_percent}% sampai {fmt_date(sub.term_end)}"
    return text


def _sub_overview(session, customer):
    open_subs = subscriptions.open_subscriptions(session, customer)
    if not open_subs:
        return ["Anda belum punya langganan. Balas BUAT LANGGANAN untuk membuatnya."]
    lines = [f"{i}. {_sub_line(session, s)}" for i, s in enumerate(open_subs, 1)]
    return [
        "Langganan Anda:\n"
        + "\n".join(lines)
        + "\nBalas: BUAT LANGGANAN, JEDA, LANJUT, atau BERHENTI LANGGANAN. "
        "Untuk melewati satu hari ketik SKIP BESOK."
    ]


def _sub_start(session, conv):
    plans = _active_plans(session)
    if not plans:
        return ["Maaf, belum ada paket yang tersedia."]
    _set(conv, "sub_plan", plan_ids=[p.id for p in plans])
    lines = [f"{i}. {p.name}, {rp(p.daily_price)} per porsi" for i, p in enumerate(plans, 1)]
    return ["Langganan paket apa? Balas nomor:\n" + "\n".join(lines)]


def _sub_plan(session, conv, customer, word, now):
    ids = conv.context.get("plan_ids", [])
    if not (word.isdigit() and 1 <= int(word) <= len(ids)):
        return ["Pilihan tidak dikenal. Balas nomor paket, atau BATAL."]
    plan = session.get(Plan, ids[int(word) - 1])
    blocked = _allergy_block(session, customer, plan)
    if blocked:
        return [blocked] + _to_menu(conv, customer)
    prompt = _variant_prompt(session, plan)
    if prompt:
        _set(conv, "sub_variant", plan_id=plan.id, variant_ids=prompt[0])
        return [prompt[1]]
    return _ask_sub_term(conv, plan, None)


def _sub_variant(session, conv, customer, word, now):
    ok, variant_id = _pick_variant(conv.context, word)
    if not ok:
        return ["Pilihan tidak dikenal. Balas nomor varian, atau BATAL."]
    return _ask_sub_term(conv, session.get(Plan, conv.context["plan_id"]), variant_id)


def _term_options(plan: Plan) -> list[tuple[str, str]]:
    options = [("open", "Fleksibel, tanpa masa, harga normal")]
    for term, percent in (
        ("weekly", plan.weekly_discount_percent),
        ("monthly", plan.monthly_discount_percent),
    ):
        if percent:
            options.append(
                (term, f"{subscriptions.TERM_LABEL[term].capitalize()}, hemat {percent}% per porsi")
            )
    return options


def _ask_sub_term(conv, plan, variant_id):
    options = _term_options(plan)
    if len(options) == 1:  # paket tanpa diskon masa: langsung ke pilihan hari seperti biasa
        return _ask_sub_days(conv, plan, variant_id, "open")
    _set(conv, "sub_term", plan_id=plan.id, variant_id=variant_id, terms=[t for t, _ in options])
    lines = [f"{i}. {label}" for i, (_, label) in enumerate(options, 1)]
    return ["Pilih jenis langganan (balas nomor):\n" + "\n".join(lines)]


def _sub_term(session, conv, customer, word, now):
    terms = conv.context.get("terms", [])
    if not (word.isdigit() and 1 <= int(word) <= len(terms)):
        return ["Pilihan tidak dikenal. Balas nomor jenis langganan, atau BATAL."]
    plan = session.get(Plan, conv.context["plan_id"])
    return _ask_sub_days(conv, plan, conv.context.get("variant_id"), terms[int(word) - 1])


def _ask_sub_days(conv, plan, variant_id, term="open"):
    _set(conv, "sub_days", plan_id=plan.id, variant_id=variant_id, term=term)
    return ["Hari apa saja? Contoh: senin-jumat, sen,rab,jum, atau setiap hari."]


def _sub_days(session, conv, customer, word, now):
    days = subscriptions.parse_weekdays(word)
    if days is None:
        return ["Hari tidak dikenali. Contoh: senin-jumat, sen,rab,jum, atau setiap hari."]
    ctx = conv.context
    _set(
        conv, "sub_qty", plan_id=ctx["plan_id"], variant_id=ctx.get("variant_id"),
        term=ctx.get("term", "open"), days=days,
    )  # fmt: skip
    return ["Berapa porsi per hari? (1 sampai 50)"]


def _sub_qty(session, conv, customer, word, now):
    if not word.isdigit() or not 1 <= int(word) <= orders.MAX_QUANTITY:
        return [f"Jumlah harus 1 sampai {orders.MAX_QUANTITY}. Berapa porsi per hari?"]
    ctx = conv.context
    plan = session.get(Plan, ctx["plan_id"])
    qty = int(word)
    first = subscriptions.first_orderable_date(now)
    variant_id = ctx.get("variant_id")
    term = ctx.get("term", "open")
    percent = subscriptions.plan_discount(plan, term)
    price = subscriptions.discounted_price(plan, percent)
    _set(conv, "sub_confirm", plan_id=plan.id, variant_id=variant_id, term=term, days=ctx["days"], qty=qty)
    text = (
        f"Konfirmasi langganan: {plan.name}{_variant_name(session, variant_id)} x{qty}, "
        f"{subscriptions.describe_weekdays(ctx['days'])}, "
        f"{rp(qty * price)} per hari. Pengiriman pertama {fmt_date(first)}."
        "\nPesanan dibuat otomatis 7 hari ke depan dan ditagih dari saldo tiap hari saat batas jam. "
        "Anda bisa melewati, menjeda, atau berhenti kapan saja sebelum batas jam."
    )
    if term != "open":
        end = subscriptions.term_end_for(term, first)
        text += (
            f"\nLangganan {subscriptions.TERM_LABEL[term]}: hemat {percent}% (harga {rp(price)} per porsi) "
            f"sampai {fmt_date(end)}, lalu diperpanjang otomatis dengan harga paket saat itu. "
            "Ketik BERHENTI LANGGANAN kapan saja untuk menghentikan."
        )
    if ledger.customer_balance(session, customer) < qty * price:
        text += "\nSaldo Anda belum cukup untuk hari pertama; isi saldo sebelum batas jam agar tidak dilepas."
    return [text + "\nBalas YA untuk konfirmasi, atau BATAL."]


def _sub_confirm(session, conv, customer, word, now):
    if word not in ("ya", "y", "iya"):
        return ["Balas YA untuk konfirmasi, atau BATAL."]
    ctx = conv.context
    plan = session.get(Plan, ctx["plan_id"])
    try:
        sub = subscriptions.create_subscription(
            session,
            customer,
            plan,
            ctx["days"],
            ctx["qty"],
            now=now,
            variant_id=ctx.get("variant_id"),
            term=ctx.get("term", "open"),
        )
    except subscriptions.DuplicateSubscription:
        return [
            "Anda sudah punya langganan untuk paket itu. Gunakan JEDA atau BERHENTI LANGGANAN."
        ] + _to_menu(conv, customer)
    except subscriptions.SubscriptionError as exc:
        return [f"Langganan tidak bisa dibuat: {exc}"] + _to_menu(conv, customer)
    _set(conv, "idle")
    return [
        f"Langganan dibuat: {_sub_line(session, sub)}. Pesanan mulai {fmt_date(sub.start_date)}; "
        "ketik PESANAN SAYA untuk melihatnya.",
        menu(customer),
    ]


def _sub_command(session, conv, customer, action, arg, now):
    wanted = {"pause": ("active", "paused"), "resume": ("paused",), "stop": ("active", "paused")}[action]
    candidates = [s for s in subscriptions.open_subscriptions(session, customer) if s.status in wanted]
    if not candidates:
        if action == "resume" and subscriptions.open_subscriptions(session, customer):
            return ["Tidak ada langganan yang sedang dijeda."]
        return ["Anda belum punya langganan. Balas BUAT LANGGANAN untuk membuatnya."]
    if len(candidates) == 1:
        return _sub_act(session, conv, customer, action, candidates[0], arg, now)
    _set(conv, "sub_pick", action=action, sub_ids=[s.id for s in candidates], arg=arg)
    lines = [f"{i}. {_sub_line(session, s)}" for i, s in enumerate(candidates, 1)]
    return ["Langganan mana? Balas nomor:\n" + "\n".join(lines)]


def _sub_pick(session, conv, customer, word, now):
    ids = conv.context.get("sub_ids", [])
    if not (word.isdigit() and 1 <= int(word) <= len(ids)):
        return ["Pilihan tidak dikenal. Balas nomor langganan, atau BATAL."]
    ctx = conv.context
    return _sub_act(
        session,
        conv,
        customer,
        ctx["action"],
        session.get(Subscription, ids[int(word) - 1]),
        ctx.get("arg"),
        now,
    )


def _sub_act(session, conv, customer, action, sub, arg, now):
    if action == "resume":
        subscriptions.resume(session, sub, now=now)
        _set(conv, "idle")
        return [f"Langganan dilanjutkan: {_sub_line(session, sub)}.", menu(customer)]
    if action == "stop":
        _set(conv, "stop_confirm", sub_id=sub.id)
        return [
            f"Berhenti dari langganan ini?\n{_sub_line(session, sub)}\n"
            "Pesanan mendatang yang belum ditagih dibatalkan, dan langganan tidak bisa dilanjutkan "
            "(buat langganan baru bila perlu). Balas YA untuk konfirmasi, atau BATAL."
        ]
    _set(conv, "pause_until", sub_id=sub.id)
    if arg:
        return _pause_until(session, conv, customer, arg.strip(), now)
    return ["Jeda sampai kapan? Ketik tanggal seperti 20/12 (hari itu kembali dikirim), atau TANPA BATAS."]


def _pause_until(session, conv, customer, word, now):
    sub_id = conv.context["sub_id"]
    if word in ("tanpa batas", "selamanya", "sampai saya lanjut"):
        until = None
    else:
        until = parse_date(word, now.date())
        if until is None:
            return ["Tanggal tidak dikenali. Ketik tanggal seperti 20/12, atau TANPA BATAS."]
        if until <= now.date():
            return ["Tanggal selesai jeda harus setelah hari ini. Ketik tanggal lain, atau TANPA BATAS."]
    sub = session.get(Subscription, sub_id)
    _set(conv, "pause_confirm", sub_id=sub_id, until=until.isoformat() if until else None)
    end = (
        f"sampai {fmt_date(until)} (hari itu kembali dikirim)"
        if until
        else "tanpa batas sampai Anda mengetik LANJUT"
    )
    return [
        f"Jeda langganan {_sub_line(session, sub)} {end}?\n"
        "Pesanan di masa jeda yang belum ditagih dibatalkan. Balas YA untuk konfirmasi, atau BATAL."
    ]


def _pause_confirm(session, conv, customer, word, now):
    if word not in ("ya", "y", "iya"):
        return ["Balas YA untuk konfirmasi, atau BATAL."]
    sub = session.get(Subscription, conv.context["sub_id"])
    raw = conv.context.get("until")
    try:
        cancelled = subscriptions.pause(session, sub, date.fromisoformat(raw) if raw else None, now=now)
    except subscriptions.SubscriptionError as exc:
        return [f"Tidak bisa dijeda: {exc}"] + _to_menu(conv, customer)
    _set(conv, "idle")
    return [f"Langganan dijeda. {cancelled} pesanan dibatalkan, tidak ada tagihan.", menu(customer)]


def _stop_confirm(session, conv, customer, word, now):
    if word not in ("ya", "y", "iya"):
        return ["Balas YA untuk konfirmasi, atau BATAL."]
    sub = session.get(Subscription, conv.context["sub_id"])
    try:
        cancelled = subscriptions.stop(session, sub, now=now)
    except subscriptions.SubscriptionError as exc:
        return [f"Tidak bisa berhenti: {exc}"] + _to_menu(conv, customer)
    _set(conv, "idle")
    return [f"Langganan dihentikan. {cancelled} pesanan mendatang dibatalkan.", menu(customer)]


def parse_amount(text: str) -> int | None:
    """ "50000", "50.000", "rp 50.000", "50rb", "50k" -> 50000. Selain itu None."""
    m = re.fullmatch(r"(?:rp\.?\s*)?(\d{1,3}(?:[.,]\d{3})+|\d+)\s*(rb|ribu|k)?", text.strip().lower())
    if not m:
        return None
    number = int(re.sub(r"[.,]", "", m.group(1)))
    return number * 1000 if m.group(2) else number


def _topup_amount(session, conv, customer, word, now):
    amount = parse_amount(word)
    if amount is None:
        return ["Nominal tidak terbaca. Ketik angka saja, mis. 50000 atau 50rb, atau BATAL."]
    if vouchers.any_active(session, now.date()):
        _set(conv, "topup_voucher", amount=amount)
        return ["Punya kode voucher? Ketik kodenya, atau TIDAK untuk lanjut tanpa voucher."]
    return _create_topup(session, conv, customer, amount, None, now)


def _topup_voucher(session, conv, customer, word, now):
    amount = conv.context.get("amount", 0)
    code = None if word in ("tidak", "t", "skip", "lewati", "-") else word
    return _create_topup(session, conv, customer, amount, code, now)


def _create_topup(session, conv, customer, amount, code, now):
    try:
        payment = payments.create_request(session, customer, amount, now=now, voucher_code=code)
    except payments.PaymentError as exc:
        if code:
            return [
                f"Voucher tidak bisa dipakai: {exc}. Ketik kode lain, atau TIDAK untuk lanjut tanpa voucher."
            ]
        return [f"Tidak bisa: {exc}. Ketik nominal lain, atau BATAL."]
    _set(conv, "idle")
    return [
        payment.instructions,
        "Setelah transfer, tidak perlu konfirmasi: kami kabari begitu pembayaran masuk.",
    ]


def _allergy_command(conv, customer, text):
    if not text:
        return [
            f"Alergi yang tercatat: {allergens.describe(customer.allergies or [])}. "
            "Untuk mengubah, ketik ALERGI diikuti daftar, mis. ALERGI telur, kacang. "
            "Ketik ALERGI TIDAK ADA untuk menghapus. Pilihan: "
            + ", ".join(allergens.ALLERGENS.values())
            + "."
        ]
    if text.strip() in allergens.NONE_WORDS:
        customer.allergies = []
        return ["Catatan alergi dihapus."]
    codes, unknown = allergens.parse(text)
    if unknown:
        return [
            f"Saya belum mengenal: {', '.join(unknown)}. Pilihan: "
            + ", ".join(allergens.ALLERGENS.values())
            + ". Untuk yang lain, ketik ADMIN."
        ]
    customer.allergies = codes
    return [
        f"Alergi dicatat: {allergens.describe(codes)}. "
        "Paket yang mengandungnya tidak bisa dipesan lewat chat. "
        "Catatan ini alat bantu; bila alergi Anda berat, tetap tanyakan ke admin."
    ]

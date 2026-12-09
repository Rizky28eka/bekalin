"""Langganan: jadwal berulang yang menghasilkan pesanan harian lewat mesin pesanan yang sama.

Pembayaran tetap per hari saat batas jam, dari saldo prabayar. Karena itu "prorata" tidak diperlukan:
hari yang tidak jadi dikirim memang tidak pernah ditagih. Aturan inti:

- Pesanan langganan dibuat ke depan (jendela `generation_horizon_days`) sehingga pelanggan sempat
  melihat dan melewatinya sebelum batas jam.
- Pesanan yang dilewati pelanggan (`skipped`) dihormati dan tidak dibuat ulang. Pesanan yang dibatalkan
  sistem (`cancelled`: jeda, hari libur dapur, perubahan langganan) boleh dibuat ulang.
- Perubahan berlaku mulai batas jam berikutnya: pesanan hari yang batas jamnya sudah lewat tidak disentuh.
"""

import calendar
import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import allergens, orders
from bekalin_api.config import get_settings
from bekalin_api.models import (
    ACTIVE_ORDER_STATUSES,
    Customer,
    KitchenClosure,
    Order,
    Plan,
    Subscription,
)

# Status pesanan yang menghalangi pembuatan ulang untuk hari yang sama.
RESPECTED_STATUSES = ("placed", "confirmed", "held", "released", "skipped")
OPEN_STATUSES = ("active", "paused")

WEEKDAY_NAMES = {
    "senin": 1, "sen": 1, "selasa": 2, "sel": 2, "rabu": 3, "rab": 3, "kamis": 4, "kam": 4,
    "jumat": 5, "jum": 5, "sabtu": 6, "sab": 6, "minggu": 7, "min": 7, "ahad": 7,
}  # fmt: skip
DAY_LABEL = {1: "Sen", 2: "Sel", 3: "Rab", 4: "Kam", 5: "Jum", 6: "Sab", 7: "Min"}


class SubscriptionError(Exception):
    pass


class DuplicateSubscription(SubscriptionError):
    pass


class InvalidPause(SubscriptionError):
    pass


def parse_weekdays(text: str) -> list[int] | None:
    """'senin-jumat', 'sen,rab,jum', 'sabtu minggu', 'setiap hari' -> daftar hari ISO terurut, atau None."""
    t = text.strip().lower()
    if not t:
        return None
    if t in ("setiap hari", "tiap hari", "setiap harinya", "semua hari"):
        return list(range(1, 8))
    m = re.fullmatch(r"([a-z]+)\s*-\s*([a-z]+)", t)
    if m:
        start, end = WEEKDAY_NAMES.get(m.group(1)), WEEKDAY_NAMES.get(m.group(2))
        if start is None or end is None:
            return None
        days, d = [start], start
        while d != end:
            d = d % 7 + 1
            days.append(d)
        return sorted(set(days))
    tokens = [x for x in re.split(r"[,\s]+", t) if x and x != "dan"]
    days = [WEEKDAY_NAMES.get(x) for x in tokens]
    if not days or any(d is None for d in days):
        return None
    return sorted(set(days))  # type: ignore[arg-type]


def describe_weekdays(weekdays: list[int]) -> str:
    days = sorted(set(weekdays))
    if days == list(range(1, 8)):
        return "setiap hari"
    if days == [1, 2, 3, 4, 5]:
        return "Senin sampai Jumat"
    return ", ".join(DAY_LABEL[d] for d in days)


def first_orderable_date(now: datetime) -> date:
    d = now.date() + timedelta(days=1)
    while now >= orders.cutoff_at(d):
        d += timedelta(days=1)
    return d


def _cutoff_open(d: date, now: datetime) -> bool:
    return now < orders.cutoff_at(d)


def _eligible(sub: Subscription, d: date, closures: set[date]) -> bool:
    if sub.status not in OPEN_STATUSES or d.isoweekday() not in sub.weekdays or d in closures:
        return False
    if d < sub.start_date or (sub.end_date is not None and d > sub.end_date):
        return False
    if sub.status == "paused":
        return sub.paused_until is not None and d >= sub.paused_until
    return True


TERMS = ("open", "weekly", "monthly")
TERM_LABEL = {"open": "fleksibel", "weekly": "mingguan", "monthly": "bulanan"}


def plan_discount(plan: Plan, term: str) -> int:
    return {"weekly": plan.weekly_discount_percent, "monthly": plan.monthly_discount_percent}.get(
        term, 0
    ) or 0


def discounted_price(plan: Plan, percent: int) -> int:
    """Harga per porsi setelah diskon masa, dibulatkan ke bawah ke rupiah penuh."""
    return plan.daily_price * (100 - percent) // 100


def _add_month(d: date) -> date:
    year, month = d.year + d.month // 12, d.month % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def term_end_for(term: str, start: date) -> date | None:
    if term == "weekly":
        return start + timedelta(days=6)
    if term == "monthly":
        return _add_month(start) - timedelta(days=1)
    return None


def _renew_until(sub: Subscription, plan: Plan, day: date) -> None:
    """Majukan masa (dan diskonnya, sesuai harga paket saat ini) sampai mencakup `day`."""
    while sub.term_end < day:
        sub.term_start = sub.term_end + timedelta(days=1)
        sub.term_end = term_end_for(sub.term, sub.term_start)
        sub.discount_percent = plan_discount(plan, sub.term)


def _end_expired_terms(session: Session, today: date) -> None:
    for sub in session.scalars(
        select(Subscription).where(
            Subscription.status.in_(OPEN_STATUSES),
            Subscription.term != "open",
            Subscription.auto_renew.is_(False),
            Subscription.term_end < today,
        )
    ):
        sub.status, sub.paused_until = "stopped", None


def _end_finished_pauses(session: Session, today: date) -> None:
    for sub in session.scalars(
        select(Subscription).where(Subscription.status == "paused", Subscription.paused_until <= today)
    ):
        sub.status, sub.paused_until = "active", None


def generate_orders(
    session: Session, now: datetime | None = None, *, subscription: Subscription | None = None
) -> list[Order]:
    """Buat pesanan langganan yang belum ada untuk jendela ke depan. Aman dipanggil berulang."""
    now = now or orders.now_local()
    _end_finished_pauses(session, now.date())
    _end_expired_terms(session, now.date())
    first = first_orderable_date(now)
    last = now.date() + timedelta(days=get_settings().generation_horizon_days)
    if last < first:
        return []
    subs = (
        [subscription]
        if subscription is not None
        else list(session.scalars(select(Subscription).where(Subscription.status.in_(OPEN_STATUSES))))
    )
    closures = set(
        session.scalars(
            select(KitchenClosure.delivery_date).where(KitchenClosure.delivery_date.between(first, last))
        )
    )
    created: list[Order] = []
    for sub in subs:
        plan = session.get(Plan, sub.plan_id)
        if plan is None or not plan.active:
            continue
        own = set(
            session.scalars(
                select(Order.delivery_date).where(
                    Order.subscription_id == sub.id,
                    Order.status.in_(RESPECTED_STATUSES),
                    Order.delivery_date.between(first, last),
                )
            )
        )
        manual = set(
            session.scalars(
                select(Order.delivery_date).where(
                    Order.customer_id == sub.customer_id,
                    Order.plan_id == sub.plan_id,
                    Order.status.in_(ACTIVE_ORDER_STATUSES),
                    Order.delivery_date.between(first, last),
                )
            )
        )
        d = first
        while d <= last:
            if sub.term != "open" and d > sub.term_end:
                if not sub.auto_renew:
                    break  # masa habis dan tidak diperpanjang: tidak ada pesanan setelahnya
                _renew_until(sub, plan, d)
            if _eligible(sub, d, closures) and d not in own and d not in manual:
                order = Order(
                    customer_id=sub.customer_id, plan_id=sub.plan_id, delivery_date=d,
                    quantity=sub.quantity, unit_price=discounted_price(plan, sub.discount_percent),
                    status="placed",
                    subscription_id=sub.id, variant_id=sub.variant_id,
                )  # fmt: skip
                try:
                    with session.begin_nested():
                        session.add(order)
                        session.flush()
                    created.append(order)
                except IntegrityError:
                    pass  # proses lain sudah membuatnya
            d += timedelta(days=1)
    return created


def _cancel_future_placed(
    session: Session, sub: Subscription, now: datetime, *, before: date | None = None
) -> int:
    rows = session.scalars(
        select(Order).where(Order.subscription_id == sub.id, Order.status == "placed")
    ).all()
    count = 0
    for order in rows:
        if not _cutoff_open(order.delivery_date, now):
            continue
        if before is not None and order.delivery_date >= before:
            continue
        order.status = "cancelled"
        count += 1
    session.flush()
    return count


def _validate(weekdays: list[int], quantity: int) -> list[int]:
    days = sorted(set(weekdays))
    if not days or any(not isinstance(d, int) or not 1 <= d <= 7 for d in days):
        raise SubscriptionError("pilih minimal satu hari antara Senin (1) dan Minggu (7)")
    if not isinstance(quantity, int) or not 1 <= quantity <= orders.MAX_QUANTITY:
        raise SubscriptionError(f"jumlah harus 1 sampai {orders.MAX_QUANTITY}")
    return days


def create_subscription(
    session: Session, customer: Customer, plan: Plan, weekdays: list[int], quantity: int,
    *, now: datetime | None = None, end_date: date | None = None, variant_id: int | None = None,
    term: str = "open", auto_renew: bool = True,
) -> Subscription:  # fmt: skip
    now = now or orders.now_local()
    days = _validate(weekdays, quantity)
    if not plan.active:
        raise SubscriptionError("paket tidak aktif")
    if term not in TERMS:
        raise SubscriptionError("masa langganan harus fleksibel, mingguan, atau bulanan")
    try:
        allergens.check_variant(session, plan, variant_id)
    except allergens.AllergenError as exc:
        raise SubscriptionError(str(exc)) from exc
    start = first_orderable_date(now)
    sub = Subscription(
        term=term, term_start=start if term != "open" else None, term_end=term_end_for(term, start),
        auto_renew=auto_renew, discount_percent=plan_discount(plan, term),
        variant_id=variant_id, customer_id=customer.id, plan_id=plan.id, weekdays=days, quantity=quantity,
        status="active", start_date=start, end_date=end_date,
    )  # fmt: skip
    try:
        with session.begin_nested():
            session.add(sub)
            session.flush()
    except IntegrityError as exc:
        raise DuplicateSubscription("pelanggan sudah punya langganan untuk paket ini") from exc
    generate_orders(session, now, subscription=sub)
    return sub


def pause(session: Session, sub: Subscription, until: date | None, *, now: datetime | None = None) -> int:
    """Jeda sampai `until` (hari itu kembali dikirim) atau tanpa batas. Mengembalikan hari yang dibatalkan."""
    now = now or orders.now_local()
    if sub.status == "stopped":
        raise SubscriptionError("langganan sudah berhenti")
    if until is not None and until <= now.date():
        raise InvalidPause("tanggal selesai jeda harus setelah hari ini")
    sub.status, sub.paused_until = "paused", until
    cancelled = _cancel_future_placed(session, sub, now, before=until)
    generate_orders(session, now, subscription=sub)
    return cancelled


def resume(session: Session, sub: Subscription, *, now: datetime | None = None) -> None:
    now = now or orders.now_local()
    if sub.status == "stopped":
        raise SubscriptionError("langganan sudah berhenti dan tidak bisa dilanjutkan")
    sub.status, sub.paused_until = "active", None
    session.flush()
    generate_orders(session, now, subscription=sub)


def stop(session: Session, sub: Subscription, *, now: datetime | None = None) -> int:
    now = now or orders.now_local()
    sub.status, sub.paused_until = "stopped", None
    return _cancel_future_placed(session, sub, now)


def update(
    session: Session, sub: Subscription, *, now: datetime | None = None, plan: Plan | None = None,
    weekdays: list[int] | None = None, quantity: int | None = None,
) -> Subscription:  # fmt: skip
    """Ubah paket, hari, atau jumlah. Berlaku mulai batas jam berikutnya; hari yang lewat batas jam tetap."""
    now = now or orders.now_local()
    if sub.status == "stopped":
        raise SubscriptionError("langganan sudah berhenti")
    days = _validate(weekdays if weekdays is not None else list(sub.weekdays), quantity or sub.quantity)
    if plan is not None and not plan.active:
        raise SubscriptionError("paket tidak aktif")
    _cancel_future_placed(session, sub, now)
    sub.weekdays, sub.quantity = days, quantity or sub.quantity
    if plan is not None:
        sub.plan_id = plan.id
        sub.discount_percent = plan_discount(
            plan, sub.term
        )  # diskon mengikuti paket baru mulai batas jam berikutnya
    try:
        with session.begin_nested():
            session.flush()
    except IntegrityError as exc:
        raise DuplicateSubscription("pelanggan sudah punya langganan untuk paket ini") from exc
    generate_orders(session, now, subscription=sub)
    return sub


def open_subscriptions(session: Session, customer: Customer) -> list[Subscription]:
    return list(
        session.scalars(
            select(Subscription)
            .where(Subscription.customer_id == customer.id, Subscription.status.in_(OPEN_STATUSES))
            .order_by(Subscription.id)
        )
    )

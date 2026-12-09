from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from bekalin_api import conversation, ledger
from bekalin_api.models import Conversation, Customer, Order, Plan

WIB = ZoneInfo("Asia/Jakarta")
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=WIB)  # Rabu
PHONE = "6281200000009"


@pytest.fixture
def plans(session):
    a = Plan(code="sarapan", name="Sarapan Harian", meal_type="breakfast", daily_price=15_000)
    b = Plan(code="bekal", name="Bekal Siang", meal_type="lunch_box", daily_price=20_000)
    session.add_all([a, b])
    session.flush()
    return a, b


class Chat:
    def __init__(self, session, now=NOW):
        self.session, self.now = session, now

    def say(self, text: str, now: datetime | None = None) -> str:
        replies = conversation.handle_message(self.session, PHONE, text, now=now or self.now)
        self.session.commit()
        return "\n".join(replies)


@pytest.fixture
def chat(session, plans):
    return Chat(session)


@pytest.fixture
def known(session, chat):
    chat.say("halo")
    chat.say("Ani")
    return chat


def customer(session) -> Customer:
    return session.scalar(select(Customer).where(Customer.phone == PHONE))


def test_first_contact_asks_name_then_shows_menu(session, chat):
    first = chat.say("halo")
    assert "nama" in first.lower()
    second = chat.say("Ani")
    assert customer(session).name == "Ani"
    assert "Pesan" in second and "Saldo" in second


def test_full_order_flow_creates_placed_order(session, known):
    listing = known.say("pesan")
    assert "Sarapan Harian" in listing and "Rp 15.000" in listing
    assert "tanggal" in known.say("1").lower()
    assert "porsi" in known.say("besok").lower()
    summary = known.say("2")
    assert "Rp 30.000" in summary and "YA" in summary
    done = known.say("ya")
    order = session.scalar(select(Order))
    assert order.status == "placed" and order.quantity == 2
    assert order.delivery_date == date(2026, 12, 10)
    assert "tercatat" in done.lower()


def test_date_after_cutoff_is_refused_and_asks_again(session, known):
    late = NOW.replace(hour=19)
    known.say("pesan", late)
    known.say("1", late)
    reply = known.say("besok", late)
    assert "batas" in reply.lower()
    assert session.scalar(select(Conversation)).state == "order_date"


def test_confirmation_warns_when_balance_is_short(session, known):
    known.say("pesan")
    known.say("1")
    known.say("besok")
    summary = known.say("2")
    assert "belum cukup" in summary.lower()


def test_balance_reply_shows_ledger_balance(session, known):
    ledger.top_up(session, customer(session), 50_000, idempotency_key="p1", reason="x")
    session.commit()
    assert "Rp 50.000" in known.say("saldo")


def test_cancel_returns_to_menu_without_creating_an_order(session, known):
    known.say("pesan")
    known.say("1")
    reply = known.say("batal")
    assert "Pesan" in reply
    assert session.scalar(select(Order)) is None


def test_invalid_quantity_asks_again(session, known):
    known.say("pesan")
    known.say("1")
    known.say("besok")
    assert "1 sampai 50" in known.say("100")
    assert session.scalar(select(Conversation)).state == "order_qty"


def test_duplicate_order_is_explained(session, known):
    for _ in range(2):
        known.say("pesan")
        known.say("1")
        known.say("besok")
        known.say("1")
        reply = known.say("ya")
    assert "sudah ada" in reply.lower()
    assert len(session.scalars(select(Order)).all()) == 1


def test_skip_flow_with_confirmation(session, known, plans):
    order = Order(
        customer_id=customer(session).id,
        plan_id=plans[0].id,
        delivery_date=date(2026, 12, 11),
        quantity=1,
        unit_price=15_000,
        status="placed",
    )
    session.add(order)
    session.commit()
    listing = known.say("skip")
    assert "11 Des" in listing
    assert "YA" in known.say("1")
    known.say("ya")
    session.refresh(order)
    assert order.status == "skipped"


def test_skip_tomorrow_shortcut(session, known, plans):
    order = Order(
        customer_id=customer(session).id,
        plan_id=plans[0].id,
        delivery_date=date(2026, 12, 10),
        quantity=1,
        unit_price=15_000,
        status="placed",
    )
    session.add(order)
    session.commit()
    assert "YA" in known.say("skip besok")
    known.say("ya")
    session.refresh(order)
    assert order.status == "skipped"


def test_two_misunderstood_messages_offer_a_human(session, known):
    known.say("asdfgh")
    reply = known.say("qwerty")
    assert "admin" in reply.lower()
    known.say("ya")
    assert session.scalar(select(Conversation)).handed_over is True


def test_bot_is_silent_while_handed_over_and_resumes_after_timeout(session, known):
    known.say("admin")
    assert known.say("halo?") == ""
    later = NOW + timedelta(hours=conversation.HANDOVER_TIMEOUT_HOURS + 1)
    assert "Pesan" in known.say("halo", later)


def test_stop_opts_out_of_reminders(session, known):
    known.say("stop")
    assert customer(session).opted_out_reminders is True


def test_history_lists_recent_orders(session, known, plans):
    session.add(
        Order(
            customer_id=customer(session).id,
            plan_id=plans[1].id,
            delivery_date=date(2026, 12, 8),
            quantity=1,
            unit_price=20_000,
            status="confirmed",
        )
    )
    session.commit()
    assert "Bekal Siang" in known.say("riwayat")


@pytest.mark.parametrize(
    "text,expected",
    [
        ("besok", date(2026, 12, 10)),
        ("lusa", date(2026, 12, 11)),
        ("15/12", date(2026, 12, 15)),
        ("15-12-2026", date(2026, 12, 15)),
    ],
)
def test_parse_date(text, expected):
    assert conversation.parse_date(text, date(2026, 12, 9)) == expected


@pytest.mark.parametrize("text", ["kemarin", "31/02", "hari ini", ""])
def test_parse_date_rejects_garbage(text):
    assert conversation.parse_date(text, date(2026, 12, 9)) is None


# ---- langganan ------------------------------------------------------------------------------------


def subs(session):
    from bekalin_api.models import Subscription

    return session.scalars(select(Subscription).order_by(Subscription.id)).all()


def order_dates(session, *statuses):
    stmt = select(Order.delivery_date).order_by(Order.delivery_date)
    if statuses:
        stmt = stmt.where(Order.status.in_(statuses))
    return list(session.scalars(stmt))


def subscribe(chat, days="senin-jumat", qty="2", plan="1"):
    chat.say("buat langganan")
    chat.say(plan)
    chat.say(days)
    chat.say(qty)
    return chat.say("ya")


def test_menu_lists_subscription_and_seven_opens_a_human(session, known):
    menu = known.say("menu")
    assert "Langganan" in menu
    known.say("7")
    assert session.scalar(select(Conversation)).handed_over is True


def test_subscription_overview_without_any(session, known):
    assert "BUAT" in known.say("langganan")


def test_create_subscription_flow(session, known):
    assert "Sarapan Harian" in known.say("buat langganan")
    known.say("1")
    assert "hari" in known.say("senin-jumat").lower()
    summary = known.say("2")
    assert "Senin sampai Jumat" in summary and "x2" in summary and "Rp 30.000" in summary
    done = known.say("ya")
    sub = subs(session)[0]
    assert sub.weekdays == [1, 2, 3, 4, 5] and sub.quantity == 2 and sub.status == "active"
    assert order_dates(session, "placed")[0] == date(2026, 12, 10)
    assert "Langganan dibuat" in done


def test_invalid_days_are_asked_again(session, known):
    known.say("buat langganan")
    known.say("1")
    assert "tidak dikenali" in known.say("kapan saja").lower()
    assert session.scalar(select(Conversation)).state == "sub_days"


def test_a_second_subscription_for_the_same_plan_is_explained(session, known):
    subscribe(known)
    reply = subscribe(known)
    assert "sudah punya langganan" in reply
    assert len(subs(session)) == 1


def test_pause_until_a_date_with_confirmation(session, known):
    subscribe(known)
    ask = known.say("jeda sampai 14/12")
    assert "14 Des" in ask and "YA" in ask
    assert subs(session)[0].status == "active"  # belum berubah sebelum konfirmasi
    known.say("ya")
    sub = subs(session)[0]
    assert sub.status == "paused" and sub.paused_until == date(2026, 12, 14)
    assert order_dates(session, "cancelled") == [date(2026, 12, 10), date(2026, 12, 11)]


def test_open_ended_pause_asks_until_when(session, known):
    subscribe(known)
    assert "sampai kapan" in known.say("jeda").lower()
    assert "YA" in known.say("tanpa batas")
    known.say("ya")
    assert subs(session)[0].status == "paused" and subs(session)[0].paused_until is None


def test_pause_date_in_the_past_is_refused(session, known):
    subscribe(known)
    known.say("jeda")
    assert "setelah hari ini" in known.say("9/12").lower()


def test_resume_is_a_single_message(session, known):
    subscribe(known)
    known.say("jeda sampai 14/12")
    known.say("ya")
    reply = known.say("lanjut")
    assert subs(session)[0].status == "active" and "dilanjutkan" in reply.lower()
    assert order_dates(session, "placed")[:2] == [date(2026, 12, 10), date(2026, 12, 11)]


def test_stop_needs_confirmation_and_cancels_future_orders(session, known):
    subscribe(known)
    assert "YA" in known.say("berhenti langganan")
    assert subs(session)[0].status == "active"
    known.say("ya")
    assert subs(session)[0].status == "stopped" and order_dates(session, "placed") == []


def test_commands_without_a_subscription_are_explained(session, known):
    for word in ("jeda", "lanjut", "berhenti langganan"):
        assert "belum punya langganan" in known.say(word).lower()


def test_pick_a_subscription_when_there_are_several(session, known):
    subscribe(known, plan="1")
    subscribe(known, plan="2", days="sen,rab", qty="1")
    listing = known.say("jeda sampai 20/12")
    assert "1." in listing and "2." in listing
    known.say("2")
    known.say("ya")
    statuses = [s.status for s in subs(session)]
    assert statuses == ["active", "paused"]


def test_ordering_a_closed_day_is_refused_with_the_reason(session, known):
    from bekalin_api import closures

    closures.close_day(session, date(2026, 12, 11), "Libur nasional", actor="pemilik", now=NOW)
    session.commit()
    known.say("pesan")
    known.say("1")
    reply = known.say("11/12")
    assert "Dapur tutup" in reply and "Libur nasional" in reply

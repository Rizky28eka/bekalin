import pytest
from sqlalchemy import select

from bekalin_api import conversation
from bekalin_api.models import Customer, Order, Plan, Subscription

PHONE = "6281200000001"


def say(session, text):
    return conversation.handle_message(session, PHONE, text)


@pytest.fixture
def start(session):
    def make(weekly=0, monthly=0):
        plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=20_000,
                    weekly_discount_percent=weekly, monthly_discount_percent=monthly)  # fmt: skip
        session.add(plan)
        session.commit()
        say(session, "halo")
        say(session, "Ani")
        session.commit()
        return plan

    return make


def test_no_term_question_when_the_plan_has_no_term_discount(session, start):
    start()
    say(session, "buat langganan")
    assert "Hari apa saja" in say(session, "1")[0]


def test_term_choice_shows_only_discounted_terms(session, start):
    start(weekly=5, monthly=10)
    say(session, "buat langganan")
    prompt = say(session, "1")[0]
    assert (
        "1. Fleksibel" in prompt and "2. Mingguan, hemat 5%" in prompt and "3. Bulanan, hemat 10%" in prompt
    )
    assert "Pilihan tidak dikenal" in say(session, "7")[0]


def test_monthly_term_flow_shows_the_discounted_price_and_creates_the_subscription(session, start):
    start(monthly=10)
    say(session, "buat langganan")
    prompt = say(session, "1")[0]
    assert "2. Bulanan, hemat 10%" in prompt and "3." not in prompt
    say(session, "2")
    say(session, "senin-jumat")
    confirm = say(session, "2")[0]
    assert "Rp 36.000 per hari" in confirm  # 2 porsi x (20.000 - 10%)
    assert "hemat 10%" in confirm and "diperpanjang otomatis" in confirm and "BERHENTI LANGGANAN" in confirm
    say(session, "ya")
    sub = session.scalar(select(Subscription))
    assert (sub.term, sub.discount_percent, sub.auto_renew) == (
        "monthly",
        10,
        True,
    ) and sub.term_end is not None
    assert {o.unit_price for o in session.scalars(select(Order))} == {18_000}
    assert "bulanan hemat 10%" in say(session, "6")[0]


def test_flexible_choice_pays_the_normal_price(session, start):
    start(weekly=5)
    say(session, "buat langganan")
    say(session, "1")
    say(session, "1")  # Fleksibel
    say(session, "senin-jumat")
    assert "Rp 20.000 per hari" in say(session, "1")[0]
    say(session, "ya")
    assert session.scalar(select(Subscription)).term == "open"
    assert {o.unit_price for o in session.scalars(select(Order))} == {20_000}


def test_customer_exists_after_registration(session, start):
    start()
    assert session.scalar(select(Customer).where(Customer.phone == PHONE)) is not None

import pytest
from sqlalchemy import select

from bekalin_api import allergens, conversation
from bekalin_api.models import Customer, Ingredient, Order, Plan, PlanVariant, RecipeLine, Subscription

PHONE = "6281200000001"


def say(session, text):
    return conversation.handle_message(session, PHONE, text)


@pytest.fixture
def registered(session):
    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    egg = Ingredient(name="Telur", unit="pcs", stock=10, allergens=["egg"])
    session.add_all([plan, egg])
    session.flush()
    session.add(RecipeLine(plan_id=plan.id, ingredient_id=egg.id, quantity=1))
    session.commit()
    say(session, "halo")
    say(session, "Ani")
    session.commit()
    return plan, session.scalar(select(Customer).where(Customer.phone == PHONE))


def test_allergy_command_sets_shows_and_clears(session, registered):
    _, customer = registered
    assert "tidak ada" in say(session, "alergi")[0]
    assert "telur, kacang tanah" in say(session, "ALERGI telur, kacang")[0]
    assert customer.allergies == ["egg", "peanut"]
    assert "Saya belum mengenal: coklat" in say(session, "alergi coklat")[0]
    assert customer.allergies == ["egg", "peanut"]  # tidak berubah bila ada yang tidak dikenal
    assert "dihapus" in say(session, "alergi tidak ada")[0]
    assert customer.allergies == []
    say(session, "10")  # menu nomor 10 menampilkan catatan


def test_ordering_a_plan_with_a_matching_allergen_is_refused(session, registered):
    _, customer = registered
    say(session, "alergi telur")
    say(session, "1")  # Pesan
    reply = say(session, "1")  # pilih Sarapan
    assert "mengandung telur" in reply[0] and "tidak bisa dipesan" in reply[0]
    assert session.scalar(select(Order)) is None


def test_subscribing_to_a_plan_with_a_matching_allergen_is_refused(session, registered):
    say(session, "alergi telur")
    say(session, "buat langganan")
    assert "mengandung telur" in say(session, "1")[0]
    assert session.scalar(select(Subscription)) is None


def test_non_allergic_customer_orders_normally(session, registered):
    say(session, "1")
    assert "Untuk tanggal berapa" in say(session, "1")[0]


def test_variant_step_appears_only_when_the_plan_has_variants_and_is_carried_through(session, registered):
    plan, _ = registered
    session.add_all(
        [PlanVariant(plan_id=plan.id, name="Tanpa pedas"), PlanVariant(plan_id=plan.id, name="Porsi besar")]
    )
    session.commit()
    say(session, "1")
    prompt = say(session, "1")[0]
    assert "1. Tanpa pedas" in prompt and "2. Porsi besar" in prompt and "3. Standar" in prompt
    assert "Pilihan tidak dikenal" in say(session, "9")[0]
    assert "Untuk tanggal berapa" in say(session, "2")[0]
    say(session, "lusa")
    confirm = say(session, "2")[0]
    assert "Sarapan (Porsi besar) x2" in confirm
    say(session, "ya")
    order = session.scalar(select(Order))
    assert order.variant_id is not None and order.quantity == 2
    assert "Sarapan (Porsi besar)" in say(session, "2")[0]  # Pesanan saya


def test_choosing_standard_means_no_variant(session, registered):
    plan, _ = registered
    session.add(PlanVariant(plan_id=plan.id, name="Tanpa pedas"))
    session.commit()
    say(session, "1")
    say(session, "1")
    say(session, "2")  # Standar
    say(session, "lusa")
    say(session, "1")
    say(session, "ya")
    assert session.scalar(select(Order)).variant_id is None


def test_subscription_flow_with_variant(session, registered):
    plan, _ = registered
    session.add(PlanVariant(plan_id=plan.id, name="Tanpa pedas"))
    session.commit()
    say(session, "buat langganan")
    assert "1. Tanpa pedas" in say(session, "1")[0]
    say(session, "1")
    say(session, "senin-jumat")
    assert "Sarapan (Tanpa pedas) x1" in say(session, "1")[0]
    say(session, "ya")
    sub = session.scalar(select(Subscription))
    assert sub.variant_id is not None
    assert allergens.check_variant(session, plan, sub.variant_id).name == "Tanpa pedas"

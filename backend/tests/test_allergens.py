import pytest

from bekalin_api import allergens, orders, subscriptions
from bekalin_api.models import Customer, Ingredient, Plan, PlanVariant, RecipeLine


@pytest.fixture
def kitchen(session):
    plan = Plan(code="sarapan", name="Sarapan", meal_type="breakfast", daily_price=15_000)
    egg = Ingredient(name="Telur", unit="pcs", stock=10, allergens=["egg"])
    rice = Ingredient(name="Beras", unit="g", stock=1000, allergens=[])
    soy = Ingredient(name="Tempe", unit="g", stock=1000, allergens=["soy", "egg"])
    ani = Customer(phone="6281200000001", name="Ani", allergies=["egg"])
    budi = Customer(phone="6281200000002", name="Budi", allergies=[])
    session.add_all([plan, egg, rice, soy, ani, budi])
    session.flush()
    session.add_all([RecipeLine(plan_id=plan.id, ingredient_id=i.id, quantity=10) for i in (egg, rice, soy)])
    session.commit()
    return plan, ani, budi


def test_parse_free_text_into_codes_and_unknowns():
    assert allergens.parse("telur, kacang dan udang") == (["egg", "peanut", "shellfish"], [])
    assert allergens.parse("Tahu; gluten / coklat") == (["soy", "wheat"], ["coklat"])
    assert allergens.parse("kacang pohon") == (["tree_nut"], [])
    assert allergens.parse("") == ([], [])


def test_validate_rejects_unknown_codes_and_dedupes():
    assert allergens.validate(["egg", "egg", "milk"]) == ["egg", "milk"]
    with pytest.raises(allergens.AllergenError):
        allergens.validate(["egg", "debu"])


def test_plan_allergens_are_the_union_of_ingredient_allergens(session, kitchen):
    plan, _, _ = kitchen
    assert allergens.plan_allergens(session, plan) == ["egg", "soy"]


def test_conflicts_only_for_customers_with_a_matching_allergy(session, kitchen):
    plan, ani, budi = kitchen
    assert allergens.conflicts(session, ani, plan) == ["egg"]
    assert allergens.conflicts(session, budi, plan) == []
    ani.allergies = ["wheat"]
    assert allergens.conflicts(session, ani, plan) == []


def test_describe_uses_indonesian_labels():
    assert allergens.describe(["egg", "shellfish"]) == "telur, udang dan kerang"
    assert allergens.describe([]) == "tidak ada"


def test_variant_must_belong_to_the_plan_and_be_active(session, kitchen):
    plan, ani, _ = kitchen
    other = Plan(code="bekal", name="Bekal", meal_type="lunch_box", daily_price=25_000)
    session.add(other)
    session.flush()
    mine = PlanVariant(plan_id=plan.id, name="Tanpa pedas")
    theirs = PlanVariant(plan_id=other.id, name="Besar")
    off = PlanVariant(plan_id=plan.id, name="Lama", active=False)
    session.add_all([mine, theirs, off])
    session.commit()
    assert allergens.check_variant(session, plan, mine.id).name == "Tanpa pedas"
    assert allergens.check_variant(session, plan, None) is None
    for bad in (theirs.id, off.id, 9999):
        with pytest.raises(allergens.AllergenError):
            allergens.check_variant(session, plan, bad)
    assert [v.name for v in allergens.active_variants(session, plan)] == ["Tanpa pedas"]


def test_order_and_subscription_carry_the_variant(session, kitchen):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    plan, _, budi = kitchen
    variant = PlanVariant(plan_id=plan.id, name="Tanpa pedas")
    session.add(variant)
    session.commit()
    now = datetime(2026, 12, 10, 9, 0, tzinfo=ZoneInfo("Asia/Jakarta"))
    order = orders.place_order(
        session, budi, plan, now.date().replace(day=12), 1, now=now, variant_id=variant.id
    )
    assert order.variant_id == variant.id
    with pytest.raises(orders.OrderError):
        orders.place_order(session, budi, plan, now.date().replace(day=13), 1, now=now, variant_id=9999)
    sub = subscriptions.create_subscription(
        session, budi, plan, [1, 2, 3, 4, 5], 1, now=now, variant_id=variant.id
    )
    generated = [o for o in session.query(orders.Order).filter_by(subscription_id=sub.id)]
    assert generated and all(o.variant_id == variant.id for o in generated)

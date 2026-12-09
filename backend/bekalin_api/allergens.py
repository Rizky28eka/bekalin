"""Alergen: daftar tetap yang umum, pencocokan alergi pelanggan terhadap isi paket, dan varian paket.

Alergen paket = gabungan alergen semua bahan di resepnya. Daftar dibuat tetap (bukan teks bebas) agar
pencocokan tidak meleset karena salah ketik. Ini alat bantu dapur, bukan jaminan medis: bahan yang belum
ditandai tidak akan terdeteksi, dan pelanggan dengan alergi berat tetap perlu berbicara dengan admin.
"""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api.models import Customer, Ingredient, Plan, PlanVariant, RecipeLine

ALLERGENS = {
    "egg": "telur",
    "milk": "susu",
    "peanut": "kacang tanah",
    "tree_nut": "kacang pohon",
    "soy": "kedelai",
    "wheat": "gandum",
    "fish": "ikan",
    "shellfish": "udang dan kerang",
    "sesame": "wijen",
}
SYNONYMS = {
    "telur": "egg", "susu": "milk", "keju": "milk", "mentega": "milk", "kacang": "peanut",
    "kacang tanah": "peanut", "kacang pohon": "tree_nut", "mede": "tree_nut", "almond": "tree_nut",
    "kedelai": "soy", "tahu": "soy", "tempe": "soy", "gandum": "wheat", "terigu": "wheat",
    "gluten": "wheat", "ikan": "fish", "udang": "shellfish", "kerang": "shellfish",
    "seafood": "shellfish", "wijen": "sesame",
}  # fmt: skip
NONE_WORDS = {"tidak ada", "tidak", "tdk ada", "tdk", "kosong", "-", "tanpa"}


class AllergenError(Exception):
    pass


def label(code: str) -> str:
    return ALLERGENS.get(code, code)


def validate(codes: list[str]) -> list[str]:
    unknown = [c for c in codes if c not in ALLERGENS]
    if unknown:
        raise AllergenError(f"alergen tidak dikenal: {', '.join(unknown)}")
    return sorted(set(codes))


def parse(text: str) -> tuple[list[str], list[str]]:
    """'telur, kacang dan udang' -> (kode yang dikenal, kata yang tidak dikenal)."""
    found: list[str] = []
    unknown: list[str] = []
    for part in re.split(r"[,;/]|\bdan\b|\bdengan\b", text.lower()):
        word = part.strip()
        if not word:
            continue
        code = SYNONYMS.get(word) or next((c for c, name in ALLERGENS.items() if name == word), None)
        if code:
            found.append(code)
        else:
            unknown.append(word)
    return sorted(set(found)), unknown


def describe(codes: list[str]) -> str:
    return ", ".join(label(c) for c in codes) if codes else "tidak ada"


def plan_allergens(session: Session, plan: Plan) -> list[str]:
    rows = session.scalars(
        select(Ingredient.allergens)
        .join(RecipeLine, RecipeLine.ingredient_id == Ingredient.id)
        .where(RecipeLine.plan_id == plan.id)
    )
    return sorted({a for allergens in rows for a in allergens or []})


def conflicts(session: Session, customer: Customer, plan: Plan) -> list[str]:
    """Alergen yang ada di paket sekaligus dicatat sebagai alergi pelanggan."""
    mine = set(customer.allergies or [])
    return sorted(mine & set(plan_allergens(session, plan))) if mine else []


def active_variants(session: Session, plan: Plan) -> list[PlanVariant]:
    return list(
        session.scalars(
            select(PlanVariant)
            .where(PlanVariant.plan_id == plan.id, PlanVariant.active)
            .order_by(PlanVariant.id)
        )
    )


def check_variant(session: Session, plan: Plan, variant_id: int | None) -> PlanVariant | None:
    if variant_id is None:
        return None
    variant = session.get(PlanVariant, variant_id)
    if variant is None or variant.plan_id != plan.id or not variant.active:
        raise AllergenError("varian tidak tersedia untuk paket ini")
    return variant

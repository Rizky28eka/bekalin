"""Peramalan porsi, lembar produksi, kebutuhan bahan, dan daftar belanja.

Perkiraan = pesanan yang sudah pasti + rata-rata berbobot pemesan langsung pada hari yang sama di empat
pekan terakhir. Pemilik bisa menimpa angkanya (tercatat dengan alasan), dan margin aman per paket
ditambahkan di atas perkiraan. Angka akhir tidak pernah di bawah pesanan yang sudah pasti.
"""

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bekalin_api import allergens, orders
from bekalin_api.models import (
    ACTIVE_ORDER_STATUSES,
    Customer,
    ForecastOverride,
    Ingredient,
    KitchenClosure,
    Order,
    Plan,
    PlanVariant,
    ProductionRun,
    RecipeLine,
)

HISTORY_WEIGHTS = {1: 4, 2: 3, 3: 2, 4: 1}  # pekan lalu -> bobot; yang terbaru paling berpengaruh
MAX_PORTIONS = 10_000


class ProductionError(Exception):
    pass


def _today(today: date | None) -> date:
    return today or orders.now_local().date()


def _ceil_div(a: int, b: int) -> int:
    return -(-a // b)


def _committed(session: Session, day: date) -> dict[int, int]:
    rows = session.execute(
        select(Order.plan_id, func.sum(Order.quantity))
        .where(Order.delivery_date == day, Order.status.in_(ACTIVE_ORDER_STATUSES))
        .group_by(Order.plan_id)
    )
    return {plan_id: int(total) for plan_id, total in rows}


def _walkup_history(session: Session, day: date, today: date) -> dict[int, list[tuple[int, int]]]:
    """Per paket: daftar (bobot, porsi pemesan langsung) dari hari yang sama di pekan-pekan lalu."""
    dates = {}
    for weeks, weight in HISTORY_WEIGHTS.items():
        past = day - timedelta(weeks=weeks)
        if past <= today:  # hari yang belum terjadi belum punya data lengkap
            dates[past] = weight
    if not dates:
        return {}
    closed = set(
        session.scalars(select(KitchenClosure.delivery_date).where(KitchenClosure.delivery_date.in_(dates)))
    )
    usable = [d for d in dates if d not in closed]
    totals = {
        (plan_id, d): int(total)
        for plan_id, d, total in session.execute(
            select(Order.plan_id, Order.delivery_date, func.sum(Order.quantity))
            .where(
                Order.delivery_date.in_(usable), Order.status == "confirmed", Order.subscription_id.is_(None)
            )
            .group_by(Order.plan_id, Order.delivery_date)
        )
    }
    history: dict[int, list[tuple[int, int]]] = defaultdict(list)
    plan_ids = set(session.scalars(select(Plan.id)))
    for plan_id in plan_ids:
        for d in usable:
            history[plan_id].append((dates[d], totals.get((plan_id, d), 0)))
    return history


def _plan_forecast(
    plan: Plan, committed: int, history: list[tuple[int, int]], override: int | None, closed: bool
) -> dict:
    if history:
        weighted = sum(w * v for w, v in history) / sum(w for w, _ in history)
        walkup = int(weighted + 0.5)
        low, high = committed + min(v for _, v in history), committed + max(v for _, v in history)
    else:
        walkup, low, high = 0, committed, committed
    forecast = committed + walkup
    if closed:
        target = 0
    elif override is not None:
        target = max(override, committed)
    else:
        target = max(_ceil_div(forecast * (100 + plan.safety_margin_percent), 100), committed)
    return {
        "plan_id": plan.id,
        "code": plan.code,
        "name": plan.name,
        "committed": committed,
        "walkup": walkup,
        "forecast": forecast,
        "low": low,
        "high": high,
        "margin_percent": plan.safety_margin_percent,
        "override": override,
        "target": target,
    }


def _plan_rows(session: Session, day: date, today: date) -> tuple[list[dict], bool]:
    closed = session.get(KitchenClosure, day) is not None
    committed = _committed(session, day)
    history = _walkup_history(session, day, today)
    overrides = {
        o.plan_id: o.portions
        for o in session.scalars(select(ForecastOverride).where(ForecastOverride.delivery_date == day))
    }
    rows = []
    for plan in session.scalars(select(Plan).order_by(Plan.id)):
        if not plan.active and not committed.get(plan.id):
            continue
        rows.append(
            _plan_forecast(
                plan, committed.get(plan.id, 0), history.get(plan.id, []), overrides.get(plan.id), closed
            )
        )
    return rows, closed


def _line_need(portions: int, line: RecipeLine) -> int:
    return _ceil_div(portions * line.quantity * (100 + line.waste_percent), 100)


def _shopping(missing: list[dict], day: date) -> tuple[list[dict], str]:
    by_supplier: dict[str, list[dict]] = defaultdict(list)
    for item in missing:
        by_supplier[item["supplier"] or "Tanpa pemasok"].append(
            {"name": item["name"], "unit": item["unit"], "quantity": item["shortfall"]}
        )
    groups = [
        {"supplier": s, "items": sorted(by_supplier[s], key=lambda i: i["name"])} for s in sorted(by_supplier)
    ]
    if not groups:
        return [], ""
    lines = [f"Belanja untuk {day.isoformat()}:"]
    for group in groups:
        lines += ["", group["supplier"]]
        lines += [f"- {i['name']}: {i['quantity']} {i['unit']}" for i in group["items"]]
    return groups, "\n".join(lines)


def _diet_breakdown(session: Session, day: date, rows: list[dict]) -> None:
    """Varian dan penanda alergi dari pesanan pasti, tanpa identitas pelanggan (untuk juru masak)."""
    names = {v.id: v.name for v in session.scalars(select(PlanVariant))}
    plan_allergens = {
        r["plan_id"]: set(allergens.plan_allergens(session, session.get(Plan, r["plan_id"]))) for r in rows
    }
    by_plan: dict[int, dict] = {
        r["plan_id"]: {"variants": defaultdict(int), "flags": defaultdict(int), "conflicts": 0} for r in rows
    }
    orders_today = session.execute(
        select(Order.plan_id, Order.variant_id, Order.quantity, Customer.allergies)
        .join(Customer, Customer.id == Order.customer_id)
        .where(Order.delivery_date == day, Order.status.in_(ACTIVE_ORDER_STATUSES))
    )
    for plan_id, variant_id, quantity, allergies in orders_today:
        info = by_plan.get(plan_id)
        if info is None:
            continue
        info["variants"][names.get(variant_id, "Standar") if variant_id else "Standar"] += quantity
        mine = set(allergies or [])
        for code in mine:
            info["flags"][allergens.label(code)] += quantity
        if mine & plan_allergens.get(plan_id, set()):
            info["conflicts"] += quantity  # seharusnya 0; muncul bila resep berubah setelah pesanan dibuat
    for row in rows:
        info = by_plan[row["plan_id"]]
        row["variants"] = [{"name": n, "portions": q} for n, q in sorted(info["variants"].items())]
        row["allergy_flags"] = [{"allergen": n, "portions": q} for n, q in sorted(info["flags"].items())]
        row["allergy_conflicts"] = info["conflicts"]
        row["contains"] = [allergens.label(c) for c in sorted(plan_allergens[row["plan_id"]])]


def sheet(session: Session, day: date, today: date | None = None) -> dict:
    today = _today(today)
    rows, closed = _plan_rows(session, day, today)
    _diet_breakdown(session, day, rows)
    runs = {
        r.plan_id: r.produced
        for r in session.scalars(select(ProductionRun).where(ProductionRun.delivery_date == day))
    }
    for row in rows:
        row["produced"] = runs.get(row["plan_id"])

    pending = {
        r["plan_id"]: r["target"] for r in rows if r["produced"] is None
    }  # yang sudah dimasak sudah memotong stok
    needed: dict[int, int] = defaultdict(int)
    for line in session.scalars(select(RecipeLine).where(RecipeLine.plan_id.in_(pending))):
        needed[line.ingredient_id] += _line_need(pending[line.plan_id], line)
    ingredients = []
    for ing in session.scalars(select(Ingredient).where(Ingredient.active).order_by(Ingredient.name)):
        need = needed.get(ing.id, 0)
        ingredients.append(
            {
                "id": ing.id,
                "name": ing.name,
                "unit": ing.unit,
                "supplier": ing.supplier,
                "stock": ing.stock,
                "needed": need,
                "shortfall": max(0, need - ing.stock),
            }
        )
    shopping, text = _shopping([i for i in ingredients if i["shortfall"] > 0], day)
    return {
        "date": day,
        "closed": closed,
        "plans": rows,
        "ingredients": ingredients,
        "shopping": shopping,
        "shopping_text": text,
    }


def week(session: Session, start: date, days: int = 7, today: date | None = None) -> list[dict]:
    today = _today(today)
    result = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        rows, closed = _plan_rows(session, day, today)
        result.append({"date": day, "closed": closed, "plans": rows})
    return result


def set_override(
    session: Session,
    day: date,
    plan: Plan,
    portions: int,
    reason: str,
    *,
    actor: str,
    today: date | None = None,
) -> None:
    reason = reason.strip()
    if day <= _today(today):
        raise ProductionError("hanya hari setelah hari ini yang bisa dikoreksi")
    if not 3 <= len(reason) <= 200:
        raise ProductionError("alasan 3 sampai 200 karakter")
    if not 0 <= portions <= MAX_PORTIONS:
        raise ProductionError("jumlah porsi tidak masuk akal")
    session.merge(
        ForecastOverride(
            delivery_date=day, plan_id=plan.id, portions=portions, reason=reason, created_by=actor
        )
    )
    session.flush()


def clear_override(session: Session, day: date, plan: Plan) -> None:
    existing = session.get(ForecastOverride, (day, plan.id))
    if existing is not None:
        session.delete(existing)
        session.flush()


def record_production(
    session: Session,
    day: date,
    plan: Plan,
    produced: int,
    *,
    actor: str,
    today: date | None = None,
) -> dict[str, int]:
    """Catat porsi yang benar-benar dimasak dan potong stok; mengembalikan bahan yang kurang."""
    if day > _today(today):
        raise ProductionError("produksi hanya bisa dicatat untuk hari ini atau yang lalu")
    if not 0 <= produced <= MAX_PORTIONS:
        raise ProductionError("jumlah porsi tidak masuk akal")
    run = session.get(ProductionRun, (day, plan.id))
    before = run.produced if run else 0
    shortage: dict[str, int] = {}
    for line in session.scalars(select(RecipeLine).where(RecipeLine.plan_id == plan.id)):
        ing = session.get(Ingredient, line.ingredient_id, with_for_update=True)
        delta = _line_need(produced, line) - _line_need(before, line)
        if delta > ing.stock:
            shortage[ing.name] = delta - ing.stock
            ing.stock = 0
        else:
            ing.stock -= delta  # delta negatif mengembalikan stok
    if run is None:
        rows, _ = _plan_rows(session, day, _today(today))
        target = next((r["target"] for r in rows if r["plan_id"] == plan.id), None)
        session.add(
            ProductionRun(
                delivery_date=day, plan_id=plan.id, produced=produced, recorded_by=actor, target=target
            )
        )
    else:
        run.produced, run.recorded_by = produced, actor
    session.flush()
    return shortage

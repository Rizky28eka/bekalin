"""Endpoint dapur: bahan, resep, peramalan, dan lembar produksi.

Juru masak melihat lembar produksi dan bahan, mencatat hasil masak dan stok, tetapi tidak melihat
pelanggan, saldo, atau pendapatan. Resep, koreksi peramalan, dan data bahan hanya dikelola pemilik.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import auth, orders, production
from bekalin_api.db import get_session
from bekalin_api.models import INGREDIENT_UNITS, ForecastOverride, Ingredient, Plan, RecipeLine, User
from bekalin_api.panel import audit

router = APIRouter(prefix="/api", dependencies=[Depends(auth.csrf_guard)])

kitchen_user = auth.require_roles("owner", "admin", "cook")
cooking_user = auth.require_roles("owner", "cook")
forecast_user = auth.require_roles("owner", "admin")
owner_only = auth.require_roles("owner")


def _plan(session: Session, plan_id: int) -> Plan:
    plan = session.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="paket tidak ditemukan")
    return plan


def _ingredient(session: Session, ingredient_id: int) -> Ingredient:
    ing = session.get(Ingredient, ingredient_id)
    if ing is None:
        raise HTTPException(status_code=404, detail="bahan tidak ditemukan")
    return ing


def _problem(exc: production.ProductionError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


# ---- bahan --------------------------------------------------------------------------------------


class IngredientIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    unit: str
    supplier: str | None = Field(default=None, max_length=60)
    stock: int = Field(default=0, ge=0, le=100_000_000)

    def check(self) -> None:
        if self.unit not in INGREDIENT_UNITS:
            raise HTTPException(status_code=422, detail="satuan harus g, ml, atau pcs")


class IngredientPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    supplier: str | None = Field(default=None, max_length=60)
    active: bool | None = None


class StockIn(BaseModel):
    stock: int = Field(ge=0, le=100_000_000)
    reason: str = Field(min_length=3, max_length=200)


def _ingredient_row(ing: Ingredient) -> dict:
    return {
        "id": ing.id,
        "name": ing.name,
        "unit": ing.unit,
        "supplier": ing.supplier,
        "stock": ing.stock,
        "active": ing.active,
    }


@router.get("/ingredients")
def list_ingredients(
    user: User = Depends(kitchen_user), session: Session = Depends(get_session)
) -> list[dict]:
    return [_ingredient_row(i) for i in session.scalars(select(Ingredient).order_by(Ingredient.name))]


@router.post("/ingredients")
def create_ingredient(
    data: IngredientIn, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> dict:
    data.check()
    ing = Ingredient(name=data.name.strip(), unit=data.unit, supplier=data.supplier or None, stock=data.stock)
    try:
        with session.begin_nested():
            session.add(ing)
            session.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="nama bahan sudah dipakai") from exc
    audit(session, user.username, "ingredient_create", name=ing.name, unit=ing.unit)
    return _ingredient_row(ing)


@router.patch("/ingredients/{ingredient_id}")
def update_ingredient(
    ingredient_id: int,
    data: IngredientPatch,
    user: User = Depends(owner_only),
    session: Session = Depends(get_session),
) -> dict:
    ing = _ingredient(session, ingredient_id)
    changes = data.model_dump(exclude_unset=True)
    try:
        with session.begin_nested():
            for key, value in changes.items():
                setattr(ing, key, value or None if key == "supplier" else value)
            session.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="nama bahan sudah dipakai") from exc
    audit(session, user.username, "ingredient_update", ingredient=ing.name, changes=changes)
    return _ingredient_row(ing)


@router.post("/ingredients/{ingredient_id}/stock")
def set_stock(
    ingredient_id: int,
    data: StockIn,
    user: User = Depends(cooking_user),
    session: Session = Depends(get_session),
) -> dict:
    """Hitung ulang stok (belanja masuk atau selisih hitung). Selalu tercatat dengan alasannya."""
    ing = session.get(Ingredient, ingredient_id, with_for_update=True)
    if ing is None:
        raise HTTPException(status_code=404, detail="bahan tidak ditemukan")
    before, ing.stock = ing.stock, data.stock
    audit(
        session,
        user.username,
        "stock_set",
        ingredient=ing.name,
        before=before,
        after=data.stock,
        reason=data.reason,
    )
    return _ingredient_row(ing)


# ---- resep --------------------------------------------------------------------------------------


class RecipeLineIn(BaseModel):
    ingredient_id: int
    quantity: int = Field(gt=0, le=1_000_000)
    waste_percent: int = Field(default=0, ge=0, le=100)


class RecipeIn(BaseModel):
    lines: list[RecipeLineIn] = Field(max_length=60)


def _recipe(session: Session, plan: Plan) -> list[dict]:
    rows = session.execute(
        select(RecipeLine, Ingredient)
        .join(Ingredient, Ingredient.id == RecipeLine.ingredient_id)
        .where(RecipeLine.plan_id == plan.id)
        .order_by(Ingredient.name)
    )
    return [
        {
            "ingredient_id": ing.id,
            "name": ing.name,
            "unit": ing.unit,
            "quantity": line.quantity,
            "waste_percent": line.waste_percent,
        }
        for line, ing in rows
    ]


@router.get("/recipes")
def list_recipes(user: User = Depends(kitchen_user), session: Session = Depends(get_session)) -> list[dict]:
    """Semua paket dengan resepnya. Tanpa harga, agar juru masak tidak perlu melihat data keuangan."""
    return [
        {
            "plan_id": p.id,
            "code": p.code,
            "name": p.name,
            "active": p.active,
            "safety_margin_percent": p.safety_margin_percent,
            "lines": _recipe(session, p),
        }
        for p in session.scalars(select(Plan).order_by(Plan.id))
    ]


@router.get("/plans/{plan_id}/recipe")
def get_recipe(
    plan_id: int, user: User = Depends(kitchen_user), session: Session = Depends(get_session)
) -> list[dict]:
    return _recipe(session, _plan(session, plan_id))


@router.put("/plans/{plan_id}/recipe")
def put_recipe(
    plan_id: int, data: RecipeIn, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> list[dict]:
    plan = _plan(session, plan_id)
    ids = [line.ingredient_id for line in data.lines]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="satu bahan hanya boleh muncul sekali dalam resep")
    known = set(session.scalars(select(Ingredient.id).where(Ingredient.id.in_(ids))))
    if known != set(ids):
        raise HTTPException(status_code=422, detail="ada bahan yang tidak dikenal")
    for old in session.scalars(select(RecipeLine).where(RecipeLine.plan_id == plan.id)):
        session.delete(old)
    session.flush()
    for line in data.lines:
        session.add(RecipeLine(plan_id=plan.id, **line.model_dump()))
    session.flush()
    audit(session, user.username, "recipe_set", plan=plan.code, lines=len(data.lines))
    return _recipe(session, plan)


# ---- lembar produksi dan peramalan --------------------------------------------------------------


def _tomorrow() -> date:
    return orders.now_local().date() + timedelta(days=1)


@router.get("/production")
def production_sheet(
    day: date | None = Query(default=None, alias="date"),
    user: User = Depends(kitchen_user),
    session: Session = Depends(get_session),
) -> dict:
    return production.sheet(session, day or _tomorrow())


@router.get("/forecast")
def forecast_week(
    days: int = Query(default=7, ge=1, le=14),
    user: User = Depends(forecast_user),
    session: Session = Depends(get_session),
) -> list[dict]:
    return production.week(session, _tomorrow(), days)


class OverrideIn(BaseModel):
    portions: int = Field(ge=0, le=production.MAX_PORTIONS)
    reason: str = Field(min_length=3, max_length=200)


@router.put("/production/{day}/{plan_id}/override")
def put_override(
    day: date,
    plan_id: int,
    data: OverrideIn,
    user: User = Depends(owner_only),
    session: Session = Depends(get_session),
) -> dict:
    plan = _plan(session, plan_id)
    previous = session.get(ForecastOverride, (day, plan.id))
    try:
        production.set_override(session, day, plan, data.portions, data.reason, actor=user.username)
    except production.ProductionError as exc:
        raise _problem(exc) from exc
    audit(
        session,
        user.username,
        "forecast_override",
        plan=plan.code,
        date=day.isoformat(),
        portions=data.portions,
        previous=previous.portions if previous else None,
        reason=data.reason.strip(),
    )
    return production.sheet(session, day)


@router.delete("/production/{day}/{plan_id}/override")
def delete_override(
    day: date, plan_id: int, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> dict:
    plan = _plan(session, plan_id)
    production.clear_override(session, day, plan)
    audit(session, user.username, "forecast_override_clear", plan=plan.code, date=day.isoformat())
    return production.sheet(session, day)


class ProducedIn(BaseModel):
    produced: int = Field(ge=0, le=production.MAX_PORTIONS)


@router.post("/production/{day}/{plan_id}/produced")
def record_produced(
    day: date,
    plan_id: int,
    data: ProducedIn,
    user: User = Depends(cooking_user),
    session: Session = Depends(get_session),
) -> dict:
    plan = _plan(session, plan_id)
    try:
        shortage = production.record_production(session, day, plan, data.produced, actor=user.username)
    except production.ProductionError as exc:
        raise _problem(exc) from exc
    audit(
        session,
        user.username,
        "production_recorded",
        plan=plan.code,
        date=day.isoformat(),
        produced=data.produced,
        shortage=shortage,
    )
    return {"sheet": production.sheet(session, day), "shortage": shortage}

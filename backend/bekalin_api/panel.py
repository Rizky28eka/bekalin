from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import auth, closures, conversation, cutoff, ledger, orders, subscriptions
from bekalin_api.channels import Channel, get_channel
from bekalin_api.config import Settings, get_settings
from bekalin_api.db import get_session
from bekalin_api.models import (
    ACTIVE_ORDER_STATUSES,
    MEAL_TYPES,
    AuditLog,
    Conversation,
    Customer,
    KitchenClosure,
    LedgerAccount,
    LedgerEntry,
    LedgerTransaction,
    Order,
    Plan,
    Subscription,
    User,
)

router = APIRouter(prefix="/api", dependencies=[Depends(auth.csrf_guard)])


def audit(session: Session, actor: str, action: str, **details: object) -> None:
    session.add(AuditLog(actor=actor, action=action, details=details))


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: int
    username: str
    role: str


@router.post("/auth/login")
def login(
    data: LoginIn,
    response: Response,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> UserOut:
    username = data.username.strip().lower()
    user = session.scalar(select(User).where(User.username == username))
    if user is not None and auth.is_locked(user):
        raise HTTPException(status_code=429, detail="terlalu banyak percobaan, coba lagi nanti")
    ok = auth.verify_password(data.password, user.password_hash if user else auth.DUMMY_HASH)
    if user is None or not user.active or not ok:
        if user is not None and user.active:
            locked = auth.register_failure(user)
            audit(session, username, "login_locked" if locked else "login_failed")
            session.commit()  # simpan hitungan gagal walau permintaan berakhir dengan galat
        raise HTTPException(status_code=401, detail="nama pengguna atau kata sandi salah")
    user.failed_attempts, user.locked_until = 0, None
    audit(session, username, "login")
    response.set_cookie(
        auth.COOKIE_NAME,
        auth.make_token(user),
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    return UserOut(id=user.id, username=user.username, role=user.role)


@router.post("/auth/logout")
def logout(
    response: Response, user: User = Depends(auth.current_user), session: Session = Depends(get_session)
) -> dict[str, bool]:
    user.token_version += 1  # mencabut semua token lama milik pengguna ini
    audit(session, user.username, "logout")
    response.delete_cookie(auth.COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(auth.current_user)) -> UserOut:
    return UserOut(id=user.id, username=user.username, role=user.role)


PANEL_ROLES = ("owner", "admin")
panel_user = auth.require_roles(*PANEL_ROLES)
owner_only = auth.require_roles("owner")


def _balances():
    return (
        select(LedgerAccount.customer_id, func.coalesce(func.sum(LedgerEntry.amount), 0).label("balance"))
        .join(LedgerEntry, LedgerEntry.account_id == LedgerAccount.id)
        .where(LedgerAccount.kind == "customer_balance")
        .group_by(LedgerAccount.customer_id)
        .subquery()
    )


# ---- dasbor -------------------------------------------------------------------------------------


@router.get("/dashboard")
def dashboard(user: User = Depends(panel_user), session: Session = Depends(get_session)) -> dict:
    now = orders.now_local()
    tomorrow = now.date() + timedelta(days=1)
    bal = _balances()
    by_status = dict(
        session.execute(
            select(Order.status, func.count()).where(Order.delivery_date == tomorrow).group_by(Order.status)
        ).all()
    )
    active = [s for s in ACTIVE_ORDER_STATUSES]
    portions = dict(
        session.execute(
            select(Order.delivery_date, func.sum(Order.quantity))
            .where(
                Order.delivery_date.between(tomorrow, tomorrow + timedelta(days=6)),
                Order.status.in_(active),
            )
            .group_by(Order.delivery_date)
        ).all()
    )
    next_day = tomorrow if now < orders.cutoff_at(tomorrow) else tomorrow + timedelta(days=1)
    return {
        "customers": session.scalar(select(func.count()).select_from(Customer)) or 0,
        "total_balance": int(session.scalar(select(func.coalesce(func.sum(bal.c.balance), 0))) or 0),
        "revenue_total": ledger.account_balance(session, "revenue"),
        "orders_tomorrow": {
            "date": tomorrow.isoformat(),
            **{s: by_status.get(s, 0) for s in ("placed", "confirmed", "released", "skipped")},
            "portions": int(portions.get(tomorrow, 0) or 0),
        },
        "subscriptions_active": session.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.status == "active")
        )
        or 0,
        "subscriptions_paused": session.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.status == "paused")
        )
        or 0,
        "handed_over": session.scalar(
            select(func.count()).select_from(Conversation).where(Conversation.handed_over)
        )
        or 0,
        "next_cutoff": orders.cutoff_at(next_day).isoformat(),
        "next_cutoff_delivery_date": next_day.isoformat(),
        "portions_next_7_days": [
            {
                "date": (tomorrow + timedelta(days=i)).isoformat(),
                "portions": int(portions.get(tomorrow + timedelta(days=i), 0) or 0),
            }
            for i in range(7)
        ],
    }


# ---- pelanggan ----------------------------------------------------------------------------------


@router.get("/customers")
def list_customers(
    q: str = Query(default="", max_length=60),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
) -> list[dict]:
    bal = _balances()
    stmt = select(Customer, func.coalesce(bal.c.balance, 0)).outerjoin(bal, bal.c.customer_id == Customer.id)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Customer.name.ilike(like), Customer.phone.like(like)))
    rows = session.execute(
        stmt.order_by(Customer.created_at.desc(), Customer.id.desc()).limit(limit).offset(offset)
    )
    return [
        {
            "id": c.id,
            "name": c.name,
            "phone": c.phone,
            "address": c.address,
            "balance": int(b),
            "opted_out_reminders": c.opted_out_reminders,
            "created_at": c.created_at.isoformat(),
        }
        for c, b in rows
    ]


@router.get("/customers/{customer_id}")
def customer_detail(
    customer_id: int, user: User = Depends(panel_user), session: Session = Depends(get_session)
) -> dict:
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="pelanggan tidak ditemukan")
    account = ledger.customer_account(session, customer)
    entries = session.execute(
        select(
            LedgerEntry.amount, LedgerTransaction.kind, LedgerTransaction.reason, LedgerTransaction.created_at
        )
        .join(LedgerTransaction, LedgerTransaction.id == LedgerEntry.transaction_id)
        .where(LedgerEntry.account_id == account.id)
        .order_by(LedgerEntry.id.desc())
        .limit(50)
    ).all()
    recent = orders.recent_orders(session, customer, limit=20)
    return {
        "id": customer.id,
        "name": customer.name,
        "phone": customer.phone,
        "address": customer.address,
        "zone_id": customer.zone_id,
        "slot_id": customer.slot_id,
        "allergies": customer.allergies or [],
        "opted_out_reminders": customer.opted_out_reminders,
        "balance": ledger.customer_balance(session, customer),
        "ledger": [
            {"amount": a, "kind": k, "reason": r, "created_at": c.isoformat()} for a, k, r, c in entries
        ],
        "orders": [_order_row(session, o) for o in recent],
        "subscriptions": [_sub_row(session, s) for s in subscriptions.open_subscriptions(session, customer)],
    }


class TopUpIn(BaseModel):
    amount: int = Field(gt=0, le=10_000_000)
    idempotency_key: str = Field(min_length=6, max_length=100)
    reason: str = Field(min_length=3, max_length=200)


@router.post("/customers/{customer_id}/topups")
def topup(
    customer_id: int,
    data: TopUpIn,
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    channel: Channel = Depends(get_channel),
) -> dict[str, int]:
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="pelanggan tidak ditemukan")
    if user.role != "owner" and data.amount > settings.admin_topup_limit:
        raise HTTPException(
            status_code=403,
            detail=f"top-up di atas {conversation.rp(settings.admin_topup_limit)} perlu pemilik",
        )
    already = session.scalar(
        select(LedgerTransaction.id).where(LedgerTransaction.idempotency_key == data.idempotency_key)
    )
    try:
        txn = ledger.top_up(
            session, customer, data.amount, idempotency_key=data.idempotency_key, reason=data.reason
        )
    except ledger.IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    balance = ledger.customer_balance(session, customer)
    if already is None:  # pengulangan permintaan yang sama tidak mengirim pesan dan catatan audit lagi
        audit(
            session,
            user.username,
            "topup",
            customer_id=customer.id,
            amount=data.amount,
            txn=txn.id,
            reason=data.reason,
        )
        channel.send_text(
            customer.phone,
            f"Saldo Anda bertambah {conversation.rp(data.amount)}. "
            f"Saldo sekarang {conversation.rp(balance)}.",
        )
    return {"transaction_id": txn.id, "balance": balance}


# ---- pesanan ------------------------------------------------------------------------------------


def _order_row(session: Session, order: Order) -> dict:
    plan = session.get(Plan, order.plan_id)
    customer = session.get(Customer, order.customer_id)
    return {
        "id": order.id,
        "delivery_date": order.delivery_date.isoformat(),
        "customer": customer.name,
        "customer_id": customer.id,
        "plan": plan.name,
        "quantity": order.quantity,
        "unit_price": order.unit_price,
        "total": order.total,
        "status": order.status,
    }


@router.get("/orders")
def list_orders(
    date_: date | None = Query(default=None, alias="date"),
    status: str | None = Query(default=None, max_length=20),
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
) -> list[dict]:
    stmt = select(Order)
    if date_:
        stmt = stmt.where(Order.delivery_date == date_)
    if status:
        stmt = stmt.where(Order.status == status)
    rows = session.scalars(stmt.order_by(Order.delivery_date.desc(), Order.id).limit(500))
    return [_order_row(session, o) for o in rows]


@router.post("/orders/cutoff/{delivery_date}")
def run_cutoff(
    delivery_date: date,
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
    channel: Channel = Depends(get_channel),
) -> dict:
    try:
        results = orders.close_cutoff(session, delivery_date)
    except orders.CutoffNotReached as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    cutoff.notify(session, channel, delivery_date, results)
    audit(session, user.username, "cutoff", date=delivery_date.isoformat(), count=len(results))
    return {"results": [{"order_id": r.order_id, "outcome": r.outcome} for r in results]}


# ---- percakapan ---------------------------------------------------------------------------------


@router.get("/conversations")
def list_conversations(
    handed_over: bool = Query(default=True),
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
) -> list[dict]:
    rows = session.scalars(
        select(Conversation)
        .where(Conversation.handed_over == handed_over)
        .order_by(Conversation.updated_at.desc())
        .limit(200)
    )
    result = []
    for c in rows:
        customer = session.get(Customer, c.customer_id) if c.customer_id else None
        result.append(
            {
                "id": c.id,
                "phone": c.phone,
                "customer": customer.name if customer else None,
                "handed_over": c.handed_over,
                "last_inbound_at": c.last_inbound_at.isoformat() if c.last_inbound_at else None,
            }
        )
    return result


@router.post("/conversations/{conversation_id}/close-handover")
def close_handover(
    conversation_id: int, user: User = Depends(panel_user), session: Session = Depends(get_session)
) -> dict[str, bool]:
    conv = session.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="percakapan tidak ditemukan")
    conv.handed_over = False
    conv.state, conv.context = "idle", {}
    audit(session, user.username, "close_handover", phone=conv.phone)
    return {"handed_over": False}


# ---- paket --------------------------------------------------------------------------------------


class PlanIn(BaseModel):
    code: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,29}$")
    name: str = Field(min_length=1, max_length=60)
    meal_type: str
    daily_price: int = Field(gt=0, le=10_000_000)

    def check(self) -> None:
        if self.meal_type not in MEAL_TYPES:
            raise HTTPException(status_code=422, detail="jenis makanan tidak dikenal")


class PlanPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    daily_price: int | None = Field(default=None, gt=0, le=10_000_000)
    active: bool | None = None
    safety_margin_percent: int | None = Field(default=None, ge=0, le=50)
    weekly_discount_percent: int | None = Field(default=None, ge=0, le=50)
    monthly_discount_percent: int | None = Field(default=None, ge=0, le=50)


def _plan_row(p: Plan) -> dict:
    return {
        "id": p.id,
        "code": p.code,
        "name": p.name,
        "meal_type": p.meal_type,
        "daily_price": p.daily_price,
        "active": p.active,
        "safety_margin_percent": p.safety_margin_percent,
        "weekly_discount_percent": p.weekly_discount_percent,
        "monthly_discount_percent": p.monthly_discount_percent,
    }


@router.get("/plans")
def list_plans(user: User = Depends(panel_user), session: Session = Depends(get_session)) -> list[dict]:
    return [_plan_row(p) for p in session.scalars(select(Plan).order_by(Plan.id))]


@router.post("/plans")
def create_plan(
    data: PlanIn, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> dict:
    data.check()
    plan = Plan(
        code=data.code, name=data.name, meal_type=data.meal_type, daily_price=data.daily_price, active=True
    )
    try:
        with session.begin_nested():
            session.add(plan)
            session.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="kode paket sudah dipakai") from exc
    audit(session, user.username, "plan_create", code=plan.code, price=plan.daily_price)
    return _plan_row(plan)


@router.patch("/plans/{plan_id}")
def update_plan(
    plan_id: int, data: PlanPatch, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> dict:
    plan = session.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="paket tidak ditemukan")
    changes = data.model_dump(exclude_none=True)
    before = {k: getattr(plan, k) for k in changes}
    for key, value in changes.items():
        setattr(plan, key, value)
    audit(session, user.username, "plan_update", plan=plan.code, before=before, after=changes)
    return _plan_row(plan)


# ---- audit --------------------------------------------------------------------------------------


@router.get("/audit")
def list_audit(
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(owner_only),
    session: Session = Depends(get_session),
) -> list[dict]:
    rows = session.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))
    return [
        {
            "id": a.id,
            "actor": a.actor,
            "action": a.action,
            "details": a.details,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


# ---- langganan ----------------------------------------------------------------------------------


def _sub_row(session: Session, sub: Subscription) -> dict:
    plan = session.get(Plan, sub.plan_id)
    customer = session.get(Customer, sub.customer_id)
    return {
        "id": sub.id, "customer": customer.name, "customer_id": customer.id, "plan": plan.name,
        "plan_id": plan.id, "weekdays": list(sub.weekdays),
        "weekdays_label": subscriptions.describe_weekdays(list(sub.weekdays)), "quantity": sub.quantity,
        "status": sub.status, "paused_until": sub.paused_until.isoformat() if sub.paused_until else None,
        "start_date": sub.start_date.isoformat(),
        "end_date": sub.end_date.isoformat() if sub.end_date else None,
        "term": sub.term, "term_label": subscriptions.TERM_LABEL[sub.term],
        "term_end": sub.term_end.isoformat() if sub.term_end else None,
        "auto_renew": sub.auto_renew, "discount_percent": sub.discount_percent,
        "unit_price": subscriptions.discounted_price(plan, sub.discount_percent),
    }  # fmt: skip


def _get_sub(session: Session, sub_id: int) -> Subscription:
    sub = session.get(Subscription, sub_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="langganan tidak ditemukan")
    return sub


def _tell(session: Session, channel: Channel, sub: Subscription, text: str) -> None:
    channel.send_text(session.get(Customer, sub.customer_id).phone, text)


@router.get("/subscriptions")
def list_subscriptions(
    status: str | None = Query(default=None, max_length=10),
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
) -> list[dict]:
    stmt = select(Subscription).order_by(Subscription.id.desc()).limit(500)
    if status:
        stmt = stmt.where(Subscription.status == status)
    return [_sub_row(session, s) for s in session.scalars(stmt)]


class SubscriptionIn(BaseModel):
    customer_id: int
    plan_id: int
    weekdays: list[int] = Field(min_length=1, max_length=7)
    quantity: int = Field(ge=1, le=50)
    term: str = "open"
    auto_renew: bool = True


class SubscriptionPatch(BaseModel):
    plan_id: int | None = None
    weekdays: list[int] | None = Field(default=None, min_length=1, max_length=7)
    quantity: int | None = Field(default=None, ge=1, le=50)
    auto_renew: bool | None = None


class PauseIn(BaseModel):
    until: date | None = None


def _wrap(call):
    try:
        return call()
    except subscriptions.DuplicateSubscription as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except subscriptions.InvalidPause as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except subscriptions.SubscriptionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/subscriptions")
def create_subscription(
    data: SubscriptionIn, user: User = Depends(panel_user), session: Session = Depends(get_session)
) -> dict:
    customer = session.get(Customer, data.customer_id)
    plan = session.get(Plan, data.plan_id)
    if customer is None or plan is None:
        raise HTTPException(status_code=404, detail="pelanggan atau paket tidak ditemukan")
    try:
        sub = subscriptions.create_subscription(
            session, customer, plan, data.weekdays, data.quantity, term=data.term, auto_renew=data.auto_renew
        )
    except subscriptions.DuplicateSubscription as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except subscriptions.SubscriptionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit(session, user.username, "subscription_create", subscription=sub.id, customer_id=customer.id)
    return _sub_row(session, sub)


@router.patch("/subscriptions/{sub_id}")
def update_subscription(
    sub_id: int, data: SubscriptionPatch, user: User = Depends(panel_user),
    session: Session = Depends(get_session),
) -> dict:  # fmt: skip
    sub = _get_sub(session, sub_id)
    plan = session.get(Plan, data.plan_id) if data.plan_id else None
    if data.plan_id and plan is None:
        raise HTTPException(status_code=404, detail="paket tidak ditemukan")
    try:
        subscriptions.update(session, sub, plan=plan, weekdays=data.weekdays, quantity=data.quantity)
        if data.auto_renew is not None:
            sub.auto_renew = data.auto_renew
    except subscriptions.DuplicateSubscription as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except subscriptions.SubscriptionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit(
        session,
        user.username,
        "subscription_update",
        subscription=sub.id,
        changes=data.model_dump(exclude_none=True),
    )
    return _sub_row(session, sub)


@router.post("/subscriptions/{sub_id}/pause")
def pause_subscription(
    sub_id: int, data: PauseIn, user: User = Depends(panel_user), session: Session = Depends(get_session),
    channel: Channel = Depends(get_channel),
) -> dict:  # fmt: skip
    sub = _get_sub(session, sub_id)
    cancelled = _wrap(lambda: subscriptions.pause(session, sub, data.until))
    audit(session, user.username, "subscription_pause", subscription=sub.id,
          until=data.until.isoformat() if data.until else None, cancelled=cancelled)  # fmt: skip
    end = f"sampai {conversation.fmt_date(data.until)}" if data.until else "sampai Anda mengetik LANJUT"
    _tell(session, channel, sub, f"Langganan Anda dijeda oleh admin {end}. {cancelled} pesanan dibatalkan.")
    return {**_sub_row(session, sub), "cancelled": cancelled}


@router.post("/subscriptions/{sub_id}/resume")
def resume_subscription(
    sub_id: int, user: User = Depends(panel_user), session: Session = Depends(get_session),
    channel: Channel = Depends(get_channel),
) -> dict:  # fmt: skip
    sub = _get_sub(session, sub_id)
    _wrap(lambda: subscriptions.resume(session, sub))
    audit(session, user.username, "subscription_resume", subscription=sub.id)
    _tell(session, channel, sub, "Langganan Anda dilanjutkan oleh admin.")
    return _sub_row(session, sub)


@router.post("/subscriptions/{sub_id}/stop")
def stop_subscription(
    sub_id: int, user: User = Depends(panel_user), session: Session = Depends(get_session),
    channel: Channel = Depends(get_channel),
) -> dict:  # fmt: skip
    sub = _get_sub(session, sub_id)
    cancelled = _wrap(lambda: subscriptions.stop(session, sub))
    audit(session, user.username, "subscription_stop", subscription=sub.id, cancelled=cancelled)
    _tell(session, channel, sub, f"Langganan Anda dihentikan oleh admin. {cancelled} pesanan dibatalkan.")
    return {**_sub_row(session, sub), "cancelled": cancelled}


@router.post("/orders/generate")
def generate_orders(
    user: User = Depends(panel_user), session: Session = Depends(get_session)
) -> dict[str, int]:
    return {"created": len(subscriptions.generate_orders(session))}


# ---- hari libur dapur -----------------------------------------------------------------------------


class ClosureIn(BaseModel):
    date: date
    reason: str = Field(min_length=3, max_length=200)


@router.get("/closures")
def list_closures(user: User = Depends(panel_user), session: Session = Depends(get_session)) -> list[dict]:
    since = orders.now_local().date() - timedelta(days=30)
    rows = session.scalars(
        select(KitchenClosure)
        .where(KitchenClosure.delivery_date >= since)
        .order_by(KitchenClosure.delivery_date)
    )
    return [
        {"date": c.delivery_date.isoformat(), "reason": c.reason, "created_by": c.created_by} for c in rows
    ]


@router.post("/closures")
def close_day(
    data: ClosureIn, user: User = Depends(owner_only), session: Session = Depends(get_session),
    channel: Channel = Depends(get_channel),
) -> dict:  # fmt: skip
    try:
        result = closures.close_day(session, data.date, data.reason, actor=user.username)
    except closures.ClosureExists as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except closures.ClosureError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    day = conversation.fmt_date(data.date)
    for customer in result.customers:
        refund = result.refunds.get(customer.id, 0)
        text = f"Dapur tutup pada {day}: {data.reason.strip()}. Pesanan Anda untuk hari itu dibatalkan"
        text += f", {conversation.rp(refund)} dikembalikan ke saldo." if refund else "."
        channel.send_text(customer.phone, text)
    audit(session, user.username, "closure_create", date=data.date.isoformat(), reason=data.reason,
          cancelled=result.cancelled_orders, refunded=result.refunded_total)  # fmt: skip
    return {"cancelled_orders": result.cancelled_orders, "refunded_total": result.refunded_total}


@router.delete("/closures/{day}")
def reopen_day(day: date, user: User = Depends(owner_only), session: Session = Depends(get_session)) -> dict:
    try:
        restored = closures.reopen_day(session, day)
    except closures.ClosureNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    audit(session, user.username, "closure_remove", date=day.isoformat(), restored=len(restored))
    return {"restored": len(restored)}

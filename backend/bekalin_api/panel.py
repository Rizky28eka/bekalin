from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import auth, conversation, ledger, orders
from bekalin_api.channels import Channel, get_channel
from bekalin_api.config import Settings, get_settings
from bekalin_api.db import get_session
from bekalin_api.models import (
    ACTIVE_ORDER_STATUSES,
    MEAL_TYPES,
    AuditLog,
    Conversation,
    Customer,
    LedgerAccount,
    LedgerEntry,
    LedgerTransaction,
    Order,
    Plan,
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
        "opted_out_reminders": customer.opted_out_reminders,
        "balance": ledger.customer_balance(session, customer),
        "ledger": [
            {"amount": a, "kind": k, "reason": r, "created_at": c.isoformat()} for a, k, r, c in entries
        ],
        "orders": [_order_row(session, o) for o in recent],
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
    day = conversation.fmt_date(delivery_date)
    for r in results:
        customer = session.get(Customer, r.customer_id)
        if r.outcome == "confirmed":
            if customer.opted_out_reminders:
                continue
            text = f"Pesanan {day} terkonfirmasi dan ditagih dari saldo."
        else:
            text = f"Pesanan {day} dilepas karena saldo kurang. Isi saldo lalu pesan lagi bila masih ingin."
        channel.send_text(customer.phone, text)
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


def _plan_row(p: Plan) -> dict:
    return {
        "id": p.id,
        "code": p.code,
        "name": p.name,
        "meal_type": p.meal_type,
        "daily_price": p.daily_price,
        "active": p.active,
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

"""Antrean pembayaran di panel: daftar, cocokkan ke pelanggan, atau tutup dengan alasan."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from bekalin_api import auth, payments
from bekalin_api.config import Settings, get_settings
from bekalin_api.db import get_session
from bekalin_api.models import PAYMENT_STATUSES, Customer, Payment, User
from bekalin_api.panel import audit, panel_user

router = APIRouter(prefix="/api", dependencies=[Depends(auth.csrf_guard)])


def _row(session: Session, p: Payment) -> dict:
    customer = session.get(Customer, p.customer_id) if p.customer_id else None
    return {
        "id": p.id,
        "reference": p.reference,
        "provider_ref": p.provider_ref,
        "amount": p.amount,
        "status": p.status,
        "customer_id": p.customer_id,
        "customer": customer.name if customer else None,
        "note": p.note,
        "created_at": p.created_at.isoformat(),
        "paid_at": p.paid_at.isoformat() if p.paid_at else None,
    }


@router.get("/payments")
def list_payments(
    status: str = Query(default="unmatched"),
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
) -> list[dict]:
    if status not in PAYMENT_STATUSES:
        raise HTTPException(status_code=422, detail="status tidak dikenal")
    rows = session.scalars(
        select(Payment).where(Payment.status == status).order_by(Payment.id.desc()).limit(200)
    )
    return [_row(session, p) for p in rows]


class AssignIn(BaseModel):
    customer_id: int


class DismissIn(BaseModel):
    note: str = Field(min_length=3, max_length=200)


def _get(session: Session, payment_id: int) -> Payment:
    payment = session.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="pembayaran tidak ditemukan")
    return payment


@router.post("/payments/{payment_id}/assign")
def assign_payment(
    payment_id: int,
    data: AssignIn,
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    payment = _get(session, payment_id)
    customer = session.get(Customer, data.customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="pelanggan tidak ditemukan")
    if user.role != "owner" and payment.amount > settings.admin_topup_limit:
        raise HTTPException(status_code=403, detail="jumlah di atas batas admin; minta pemilik mencocokkan")
    try:
        payments.assign(session, payment, customer, actor=user.username)
    except payments.PaymentError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    audit(
        session,
        user.username,
        "payment_assign",
        payment=payment.id,
        customer=customer.id,
        amount=payment.amount,
    )
    return _row(session, payment)


@router.post("/payments/{payment_id}/dismiss")
def dismiss_payment(
    payment_id: int,
    data: DismissIn,
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
) -> dict:
    payment = _get(session, payment_id)
    try:
        payments.dismiss(session, payment, data.note, actor=user.username)
    except payments.PaymentError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    audit(
        session, user.username, "payment_dismiss", payment=payment.id, amount=payment.amount, note=data.note
    )
    return _row(session, payment)

import hmac
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import conversation, ledger, orders
from bekalin_api.channels import Channel, get_channel
from bekalin_api.channels.whatsapp import parse_webhook, verify_signature
from bekalin_api.config import Settings, get_settings
from bekalin_api.db import get_session
from bekalin_api.models import AuditLog, Conversation, Customer, InboundMessage

router = APIRouter()


def require_admin(
    x_admin_key: str | None = Header(default=None), settings: Settings = Depends(get_settings)
) -> str:
    """Kunci admin sementara untuk fase 1. Kosong di konfigurasi berarti endpoint admin mati."""
    if not settings.admin_api_key:
        raise HTTPException(status_code=404)
    if not x_admin_key or not hmac.compare_digest(x_admin_key, settings.admin_api_key):
        raise HTTPException(status_code=401, detail="kunci admin salah")
    return "admin-key"


def audit(session: Session, actor: str, action: str, **details: object) -> None:
    session.add(AuditLog(actor=actor, action=action, details=details))


def deliver(session: Session, channel: Channel, phone: str, text: str) -> list[str]:
    replies = conversation.handle_message(session, phone, text)
    for reply in replies:
        channel.send_text(phone, reply)
    return replies


# ---- WhatsApp ---------------------------------------------------------------------------------


@router.get("/webhooks/whatsapp")
def whatsapp_verify(
    mode: str = Query(alias="hub.mode", default=""),
    token: str = Query(alias="hub.verify_token", default=""),
    challenge: str = Query(alias="hub.challenge", default=""),
    settings: Settings = Depends(get_settings),
) -> Response:
    if not settings.whatsapp_enabled:
        raise HTTPException(status_code=404)
    if (
        mode != "subscribe"
        or not settings.whatsapp_verify_token
        or not hmac.compare_digest(token, settings.whatsapp_verify_token)
    ):
        raise HTTPException(status_code=403)
    return Response(content=challenge, media_type="text/plain")


@router.post("/webhooks/whatsapp")
async def whatsapp_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    channel: Channel = Depends(get_channel),
) -> dict[str, int]:
    if not settings.whatsapp_enabled:
        raise HTTPException(status_code=404)
    body = await request.body()
    if not verify_signature(body, x_hub_signature_256, settings.whatsapp_app_secret):
        raise HTTPException(status_code=401, detail="tanda tangan tidak valid")
    processed = 0
    for inbound in parse_webhook(await request.json()):
        try:
            with session.begin_nested():
                session.add(
                    InboundMessage(
                        provider_message_id=inbound.provider_message_id,
                        phone=inbound.phone,
                        body=inbound.text,
                    )
                )
                session.flush()
        except IntegrityError:
            continue  # pesan yang sama dikirim ulang oleh WhatsApp: abaikan
        deliver(session, channel, inbound.phone, inbound.text)
        processed += 1
    return {"processed": processed}


# ---- Simulator (hanya pengembangan) -------------------------------------------------------------


class SimulateIn(BaseModel):
    phone: str = Field(pattern=r"^\d{8,15}$")
    text: str = Field(max_length=1000)


@router.post("/dev/simulate")
def simulate(
    data: SimulateIn,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, list[str]]:
    if settings.environment != "development":
        raise HTTPException(status_code=404)
    return {"replies": conversation.handle_message(session, data.phone, data.text)}


# ---- Admin -----------------------------------------------------------------------------------


class TopUpIn(BaseModel):
    phone: str = Field(pattern=r"^\d{8,15}$")
    amount: int = Field(gt=0, le=10_000_000)
    idempotency_key: str = Field(min_length=6, max_length=100)
    reason: str = Field(min_length=3, max_length=200)


@router.post("/admin/topups")
def admin_topup(
    data: TopUpIn,
    actor: str = Depends(require_admin),
    session: Session = Depends(get_session),
    channel: Channel = Depends(get_channel),
) -> dict[str, int]:
    customer = session.scalar(select(Customer).where(Customer.phone == data.phone))
    if customer is None:
        raise HTTPException(status_code=404, detail="pelanggan tidak ditemukan")
    try:
        txn = ledger.top_up(
            session, customer, data.amount, idempotency_key=data.idempotency_key, reason=data.reason
        )
    except ledger.IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    audit(
        session,
        actor,
        "topup",
        phone=data.phone,
        amount=data.amount,
        txn=txn.id,
        reason=data.reason,
    )
    balance = ledger.customer_balance(session, customer)
    channel.send_text(
        data.phone,
        f"Saldo Anda bertambah {conversation.rp(data.amount)}. Saldo sekarang {conversation.rp(balance)}.",
    )
    return {"transaction_id": txn.id, "balance": balance}


@router.post("/admin/conversations/{phone}/close-handover")
def close_handover(
    phone: str, actor: str = Depends(require_admin), session: Session = Depends(get_session)
) -> dict[str, bool]:
    conv = session.scalar(select(Conversation).where(Conversation.phone == phone))
    if conv is None:
        raise HTTPException(status_code=404)
    conv.handed_over = False
    conv.state, conv.context = "idle", {}
    audit(session, actor, "close_handover", phone=phone)
    return {"handed_over": False}


@router.post("/admin/cutoff/{delivery_date}")
def run_cutoff(
    delivery_date: date,
    actor: str = Depends(require_admin),
    session: Session = Depends(get_session),
    channel: Channel = Depends(get_channel),
) -> dict[str, list[dict[str, object]]]:
    try:
        results = orders.close_cutoff(session, delivery_date)
    except orders.CutoffNotReached as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    for r in results:
        customer = session.get(Customer, r.customer_id)
        if customer.opted_out_reminders and r.outcome == "confirmed":
            continue
        if r.outcome == "confirmed":
            text = f"Pesanan {conversation.fmt_date(delivery_date)} terkonfirmasi dan ditagih dari saldo."
        else:
            text = (
                f"Pesanan {conversation.fmt_date(delivery_date)} dilepas karena saldo kurang. "
                "Isi saldo lalu pesan lagi bila masih ingin."
            )
        channel.send_text(customer.phone, text)
    audit(session, actor, "cutoff", date=delivery_date.isoformat(), count=len(results))
    return {"results": [{"order_id": r.order_id, "outcome": r.outcome} for r in results]}

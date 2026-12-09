import hashlib
import hmac
import logging
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import conversation, ledger, messaging, payments
from bekalin_api.channels import Channel, get_channel
from bekalin_api.channels.whatsapp import parse_webhook, verify_signature
from bekalin_api.config import Settings, get_settings
from bekalin_api.db import get_session
from bekalin_api.models import AuditLog, InboundMessage

router = APIRouter()
log = logging.getLogger("bekalin.payments")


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


# ---- Pembayaran ---------------------------------------------------------------------------------


def verify_payment_signature(body: bytes, header: str | None, secret: str) -> bool:
    """HMAC-SHA256 hex dari badan permintaan, dikirim di header X-Signature."""
    if not secret or not header:
        return False
    return hmac.compare_digest(hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), header)


class PaymentIn(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)
    reference: str = Field(min_length=1, max_length=60)
    amount: int = Field(gt=0, le=1_000_000_000)
    status: str = "paid"


def process_payment(session: Session, channel: Channel, data: PaymentIn) -> dict[str, str]:
    if data.status != "paid":
        return {"outcome": "ignored"}
    result = payments.handle_event(
        session, payments.PaymentEvent(data.event_id, data.reference.strip(), data.amount)
    )
    if result.outcome == "credited":
        audit(session, "sistem", "payment_credited", reference=data.reference, amount=data.amount)
        balance = ledger.customer_balance(session, result.customer)
        text = (
            f"Pembayaran {conversation.rp(data.amount)} sudah masuk. "
            f"Saldo Anda sekarang {conversation.rp(balance)}."
        )
        if result.bonus:
            text = text.replace(
                "sudah masuk.", f"sudah masuk, plus bonus voucher {conversation.rp(result.bonus)}."
            )
        elif result.bonus_note:
            text += f" ({result.bonus_note})"
        try:
            messaging.send(session, channel, result.customer, text)
        except Exception:
            log.exception("gagal memberi tahu pelanggan %s soal pembayaran", result.customer.id)
    elif result.outcome == "unmatched":
        audit(session, "sistem", "payment_unmatched", reference=data.reference, amount=data.amount)
    return {"outcome": result.outcome}


@router.post("/webhooks/payment")
async def payment_webhook(
    request: Request,
    x_signature: str | None = Header(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    channel: Channel = Depends(get_channel),
) -> dict[str, str]:
    if not settings.payment_enabled:
        raise HTTPException(status_code=404)
    body = await request.body()
    if not verify_payment_signature(body, x_signature, settings.payment_webhook_secret):
        raise HTTPException(status_code=401, detail="tanda tangan tidak valid")
    try:
        data = PaymentIn.model_validate_json(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="isi webhook tidak valid") from exc
    return process_payment(session, channel, data)


class SimulatePaymentIn(BaseModel):
    reference: str
    amount: int = Field(gt=0)


@router.post("/dev/simulate-payment")
def simulate_payment(
    data: SimulatePaymentIn,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    channel: Channel = Depends(get_channel),
) -> dict[str, str]:
    """Tiru callback pembayaran tanpa tanda tangan. Hanya development."""
    if settings.environment != "development":
        raise HTTPException(status_code=404)
    event = PaymentIn(event_id=f"sim-{secrets.token_hex(6)}", reference=data.reference, amount=data.amount)
    return process_payment(session, channel, event)

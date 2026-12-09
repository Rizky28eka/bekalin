import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import conversation
from bekalin_api.channels import Channel, get_channel
from bekalin_api.channels.whatsapp import parse_webhook, verify_signature
from bekalin_api.config import Settings, get_settings
from bekalin_api.db import get_session
from bekalin_api.models import AuditLog, InboundMessage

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

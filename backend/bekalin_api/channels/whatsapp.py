"""Adaptor WhatsApp Cloud API: verifikasi tanda tangan webhook, penguraian pesan, dan pengiriman."""

import hashlib
import hmac

import httpx

from bekalin_api.channels.base import InboundText

GRAPH_URL = "https://graph.facebook.com/v21.0"


def verify_signature(body: bytes, header: str | None, app_secret: str) -> bool:
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def parse_webhook(payload: dict) -> list[InboundText]:
    """Ambil pesan teks masuk. Tipe lain (gambar, status pengiriman) diabaikan."""
    messages: list[InboundText] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                if msg.get("type") == "text" and msg.get("id") and msg.get("from"):
                    body = msg.get("text", {}).get("body", "")
                    messages.append(InboundText(msg["id"], msg["from"], body))
    return messages


class WhatsAppCloudChannel:
    def __init__(self, token: str, phone_number_id: str, client: httpx.Client | None = None) -> None:
        self._token = token
        self._phone_number_id = phone_number_id
        self._client = client or httpx.Client(timeout=10)

    def send_text(self, phone: str, text: str) -> None:
        response = self._client.post(
            f"{GRAPH_URL}/{self._phone_number_id}/messages",
            headers={"Authorization": f"Bearer {self._token}"},
            json={
                "messaging_product": "whatsapp",
                "to": phone,
                "type": "text",
                "text": {"body": text},
            },
        )
        response.raise_for_status()

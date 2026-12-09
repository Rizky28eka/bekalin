import hashlib
import hmac
import json
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from bekalin_api.channels import get_channel, get_simulator
from bekalin_api.channels.whatsapp import WhatsAppCloudChannel, parse_webhook, verify_signature
from bekalin_api.config import get_settings
from bekalin_api.main import app
from bekalin_api.models import Customer, InboundMessage

client = TestClient(app)
WIB = ZoneInfo("Asia/Jakarta")


@pytest.fixture(autouse=True)
def clean_outbox():
    get_simulator().clear()
    yield
    get_simulator().clear()


@pytest.fixture
def customer(session):
    c = Customer(phone="6281200000001", name="Ani")
    session.add(c)
    session.commit()
    return c


def test_simulate_runs_a_conversation(session):
    first = client.post("/dev/simulate", json={"phone": "6281200000042", "text": "halo"})
    assert first.status_code == 200 and "nama" in first.json()["replies"][0].lower()


def test_simulate_validates_phone():
    assert client.post("/dev/simulate", json={"phone": "abc", "text": "x"}).status_code == 422


# ---- WhatsApp -----------------------------------------------------------------------------------


def wa_payload(message_id="wamid.1", text="halo", phone="6281200000077"):
    return {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": message_id,
                                    "from": phone,
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }


def sign(body: bytes, secret="rahasia-uji") -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


@pytest.fixture
def wa_enabled(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_enabled", True)
    monkeypatch.setattr(s, "whatsapp_app_secret", "rahasia-uji")
    monkeypatch.setattr(s, "whatsapp_verify_token", "token-uji")
    # Jangan kirim ke Graph API sungguhan: arahkan kanal keluar ke simulator.
    app.dependency_overrides[get_channel] = get_simulator
    yield
    app.dependency_overrides.pop(get_channel, None)


def test_webhook_is_off_when_whatsapp_is_disabled():
    assert client.get("/webhooks/whatsapp").status_code == 404
    assert client.post("/webhooks/whatsapp", json={}).status_code == 404


def test_webhook_verification_handshake(wa_enabled):
    ok = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "token-uji", "hub.challenge": "12345"},
    )
    assert ok.status_code == 200 and ok.text == "12345"
    bad = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "salah", "hub.challenge": "1"},
    )
    assert bad.status_code == 403


def test_webhook_rejects_bad_signature(wa_enabled):
    body = json.dumps(wa_payload()).encode()
    response = client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": "sha256=00"})
    assert response.status_code == 401
    assert client.post("/webhooks/whatsapp", content=body).status_code == 401


def test_webhook_processes_message_once_even_if_redelivered(session, wa_enabled):
    body = json.dumps(wa_payload()).encode()
    headers = {"X-Hub-Signature-256": sign(body)}
    first = client.post("/webhooks/whatsapp", content=body, headers=headers)
    second = client.post("/webhooks/whatsapp", content=body, headers=headers)
    assert first.json() == {"processed": 1} and second.json() == {"processed": 0}
    assert len(get_simulator().outbox) == 1
    assert session.query(InboundMessage).count() == 1


def test_parse_webhook_ignores_non_text_and_statuses():
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [{"id": "a", "from": "62811", "type": "image"}],
                            "statuses": [{"id": "b"}],
                        }
                    }
                ]
            }
        ]
    }
    assert parse_webhook(payload) == []


def test_verify_signature_requires_secret_and_prefix():
    assert not verify_signature(b"x", "sha256=abc", "")
    assert not verify_signature(b"x", None, "s")
    assert verify_signature(b"x", sign(b"x", "s"), "s")


def test_cloud_channel_posts_to_graph_api():
    import httpx

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["auth"] = str(request.url), request.headers["authorization"]
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json={})

    channel = WhatsAppCloudChannel("tok", "123", httpx.Client(transport=httpx.MockTransport(handler)))
    channel.send_text("6281", "halo")
    assert seen["url"].endswith("/123/messages") and seen["auth"] == "Bearer tok"
    assert seen["json"]["to"] == "6281" and seen["json"]["text"]["body"] == "halo"


def test_cloud_channel_sends_a_template_with_a_single_line_body():
    import httpx

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json={})

    channel = WhatsAppCloudChannel("tok", "123", httpx.Client(transport=httpx.MockTransport(handler)))
    channel.send_template("6281", "baris satu\n\nbaris   dua")
    body = seen["json"]
    assert body["type"] == "template" and body["template"]["name"] == "bekalin_notifikasi"
    assert body["template"]["language"]["code"] == "id"
    assert body["template"]["components"][0]["parameters"][0]["text"] == "baris satu baris dua"

from bekalin_api.config import Settings, production_problems

GOOD = dict(environment="production", session_secret="x" * 40, cookie_secure=True)


def problems(**over):
    return production_problems(Settings(**{**GOOD, **over}))


def test_development_is_never_blocked():
    assert production_problems(Settings(environment="development", session_secret="")) == []


def test_a_complete_production_configuration_passes():
    assert problems() == []


def test_missing_or_short_session_secret_is_refused():
    assert any("SESSION_SECRET" in p for p in problems(session_secret=""))
    assert any("SESSION_SECRET" in p for p in problems(session_secret="pendek"))


def test_insecure_cookie_is_refused():
    assert any("COOKIE_SECURE" in p for p in problems(cookie_secure=False))


def test_whatsapp_needs_all_credentials():
    assert any("WHATSAPP" in p for p in problems(whatsapp_enabled=True, whatsapp_token="t"))
    full = dict(whatsapp_enabled=True, whatsapp_verify_token="v", whatsapp_app_secret="a",
                whatsapp_token="t", whatsapp_phone_number_id="1")  # fmt: skip
    assert problems(**full) == []


def test_payment_needs_a_secret_and_a_destination():
    found = problems(payment_enabled=True)
    assert any("PAYMENT_WEBHOOK_SECRET" in p for p in found) and any(
        "PAYMENT_INSTRUCTIONS" in p for p in found
    )
    assert (
        problems(payment_enabled=True, payment_webhook_secret="s" * 20, payment_instructions="BCA 123") == []
    )


def test_unknown_failed_delivery_rule_is_refused():
    assert any("FAILED_DELIVERY_RULE" in p for p in problems(failed_delivery_rule="hapus"))

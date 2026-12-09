from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bekalin_api import auth
from bekalin_api.main import app
from bekalin_api.models import AuditLog, User

CSRF = {"X-Requested-With": "bekalin-panel"}


def make_user(session, username="rina", password="kata-sandi-panjang", role="owner", **kw) -> User:
    user = User(username=username, password_hash=auth.hash_password(password), role=role, **kw)
    session.add(user)
    session.commit()
    return user


def new_client() -> TestClient:
    return TestClient(app, headers=CSRF)


def test_password_hash_is_salted_and_verifies():
    h1, h2 = auth.hash_password("rahasia-banget-1"), auth.hash_password("rahasia-banget-1")
    assert h1 != h2 and h1.startswith("scrypt$")
    assert auth.verify_password("rahasia-banget-1", h1)
    assert not auth.verify_password("salah", h1)
    assert not auth.verify_password("x", "bukan-hash")


def test_short_passwords_are_refused():
    with pytest.raises(ValueError):
        auth.hash_password("pendek")


def test_login_sets_httponly_samesite_cookie_and_me_works(session):
    make_user(session)
    client = new_client()
    r = client.post("/api/auth/login", json={"username": "Rina", "password": "kata-sandi-panjang"})
    assert r.status_code == 200 and r.json()["role"] == "owner"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["username"] == "rina"


def test_wrong_password_and_unknown_user_look_the_same(session):
    make_user(session)
    client = new_client()
    a = client.post("/api/auth/login", json={"username": "rina", "password": "salah-salah-1"})
    b = client.post("/api/auth/login", json={"username": "tidakada", "password": "salah-salah-1"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_five_failures_lock_the_account_even_for_the_right_password(session):
    make_user(session)
    client = new_client()
    for _ in range(5):
        client.post("/api/auth/login", json={"username": "rina", "password": "salah-salah-1"})
    locked = client.post("/api/auth/login", json={"username": "rina", "password": "kata-sandi-panjang"})
    assert locked.status_code == 429
    session.expire_all()
    user = session.scalar(select(User))
    user.locked_until = user.locked_until - timedelta(minutes=30)
    session.commit()
    ok = client.post("/api/auth/login", json={"username": "rina", "password": "kata-sandi-panjang"})
    assert ok.status_code == 200


def test_inactive_user_cannot_log_in(session):
    make_user(session, active=False)
    r = new_client().post("/api/auth/login", json={"username": "rina", "password": "kata-sandi-panjang"})
    assert r.status_code == 401


def test_endpoints_need_a_session():
    assert new_client().get("/api/dashboard").status_code == 401


def test_state_changing_calls_need_the_csrf_header(session):
    make_user(session)
    client = TestClient(app)  # tanpa header X-Requested-With
    r = client.post("/api/auth/login", json={"username": "rina", "password": "kata-sandi-panjang"})
    assert r.status_code == 403


def test_logout_clears_the_session_and_old_tokens_stop_working(session):
    user = make_user(session)
    client = new_client()
    client.post("/api/auth/login", json={"username": "rina", "password": "kata-sandi-panjang"})
    stolen = client.cookies.get("bekalin_session")
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    replay = new_client()
    replay.cookies.set("bekalin_session", stolen)
    assert replay.get("/api/auth/me").status_code == 401
    session.expire_all()
    assert session.get(User, user.id).token_version == 1


def test_tampered_or_expired_token_is_rejected(session):
    user = make_user(session)
    client = new_client()
    client.cookies.set("bekalin_session", "bukan.token.valid")
    assert client.get("/api/auth/me").status_code == 401
    expired = auth.make_token(user, issued_at=0)
    client.cookies.set("bekalin_session", expired)
    assert client.get("/api/auth/me").status_code == 401


def test_cook_and_courier_roles_have_no_panel_data_access_yet(session):
    make_user(session, username="juru", role="cook")
    client = new_client()
    client.post("/api/auth/login", json={"username": "juru", "password": "kata-sandi-panjang"})
    assert client.get("/api/auth/me").status_code == 200
    assert client.get("/api/dashboard").status_code == 403


def test_login_failures_and_lockouts_are_audited(session):
    make_user(session)
    client = new_client()
    for _ in range(5):
        client.post("/api/auth/login", json={"username": "rina", "password": "salah-salah-1"})
    actions = [a.action for a in session.scalars(select(AuditLog))]
    assert "login_locked" in actions


def test_create_user_cli_creates_a_user_that_can_log_in(session, monkeypatch):
    from bekalin_api import create_user

    answers = iter(["kata-sandi-cli-1", "kata-sandi-cli-1"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))
    assert create_user.main(["--username", "Pemilik", "--role", "owner"]) == 0
    r = new_client().post("/api/auth/login", json={"username": "pemilik", "password": "kata-sandi-cli-1"})
    assert r.status_code == 200 and r.json()["role"] == "owner"


def test_create_user_cli_refuses_weak_or_mismatched_password(session, monkeypatch):
    from bekalin_api import create_user

    monkeypatch.setattr("getpass.getpass", lambda prompt="": "pendek")
    assert create_user.main(["--username", "pemilik", "--role", "owner"]) == 2
    answers = iter(["kata-sandi-cli-1", "beda-sandi-cli-2"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))
    assert create_user.main(["--username", "pemilik", "--role", "owner"]) == 2

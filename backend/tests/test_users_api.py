import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from bekalin_api import auth
from bekalin_api.main import app
from bekalin_api.models import AuditLog, User
from tests.test_panel_subscriptions import PASSWORD, login_as

NEW = {"username": "juru.baru", "role": "cook", "password": "kata-sandi-baru-1"}


@pytest.fixture
def owner(session):
    return login_as(session, "owner")


def login(username, password):
    client = TestClient(app, headers={auth.CSRF_HEADER: auth.CSRF_VALUE})
    return client, client.post("/api/auth/login", json={"username": username, "password": password})


def user_id(session, username):
    session.expire_all()
    return session.scalar(select(User.id).where(User.username == username))


def test_only_the_owner_manages_users(session):
    for role in ("admin", "cook", "courier"):
        client = login_as(session, role)
        assert client.get("/api/users").status_code == 403
        assert client.post("/api/users", json=NEW).status_code == 403


def test_create_user_who_can_then_sign_in(owner, session):
    r = owner.post("/api/users", json=NEW)
    assert r.status_code == 200 and r.json()["role"] == "cook" and "password" not in str(r.json())
    assert login(NEW["username"], NEW["password"])[1].status_code == 200
    assert "user_create" in [a.action for a in session.scalars(select(AuditLog))]


def test_create_validates_username_role_password_and_uniqueness(owner):
    assert owner.post("/api/users", json={**NEW, "username": "A B"}).status_code == 422
    assert owner.post("/api/users", json={**NEW, "role": "dewa"}).status_code == 422
    assert owner.post("/api/users", json={**NEW, "password": "pendek"}).status_code == 422
    assert owner.post("/api/users", json=NEW).status_code == 200
    assert owner.post("/api/users", json=NEW).status_code == 409


def test_deactivating_blocks_login_and_revokes_the_session(owner, session):
    owner.post("/api/users", json=NEW)
    client, _ = login(NEW["username"], NEW["password"])
    uid = user_id(session, NEW["username"])
    assert client.get("/api/auth/me").status_code == 200
    assert owner.patch(f"/api/users/{uid}", json={"active": False}).json()["active"] is False
    assert client.get("/api/auth/me").status_code == 401
    assert login(NEW["username"], NEW["password"])[1].status_code == 401
    owner.patch(f"/api/users/{uid}", json={"active": True})
    assert login(NEW["username"], NEW["password"])[1].status_code == 200


def test_role_change_takes_effect_and_revokes_old_sessions(owner, session):
    owner.post("/api/users", json=NEW)
    client, _ = login(NEW["username"], NEW["password"])
    uid = user_id(session, NEW["username"])
    assert owner.patch(f"/api/users/{uid}", json={"role": "admin"}).json()["role"] == "admin"
    assert client.get("/api/auth/me").status_code == 401
    client2, _ = login(NEW["username"], NEW["password"])
    assert client2.get("/api/customers").status_code == 200


def test_owner_cannot_demote_or_deactivate_themselves(owner, session):
    me = user_id(session, "owner")
    assert owner.patch(f"/api/users/{me}", json={"active": False}).status_code == 409
    assert owner.patch(f"/api/users/{me}", json={"role": "admin"}).status_code == 409


def test_the_last_active_owner_cannot_be_removed_but_a_second_can(owner, session):
    owner.post("/api/users", json={**NEW, "username": "pemilik2", "role": "owner"})
    second = user_id(session, "pemilik2")
    assert owner.patch(f"/api/users/{second}", json={"active": False}).status_code == 200
    owner.patch(f"/api/users/{second}", json={"active": True})
    second_client, _ = login("pemilik2", NEW["password"])
    me = user_id(session, "owner")
    assert (
        second_client.patch(f"/api/users/{me}", json={"role": "admin"}).status_code == 200
    )  # masih ada pemilik lain
    assert second_client.patch(f"/api/users/{second}", json={"role": "admin"}).status_code == 409  # sendiri


def test_password_reset_replaces_the_password_unlocks_and_revokes(owner, session):
    owner.post("/api/users", json=NEW)
    client, _ = login(NEW["username"], NEW["password"])
    uid = user_id(session, NEW["username"])
    for _ in range(5):
        login(NEW["username"], "salah-salah-salah")
    assert login(NEW["username"], NEW["password"])[1].status_code == 429
    assert owner.post(f"/api/users/{uid}/password", json={"password": "pendek"}).status_code == 422
    assert owner.post(f"/api/users/{uid}/password", json={"password": "sandi-pengganti-2"}).status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert login(NEW["username"], NEW["password"])[1].status_code == 401
    assert login(NEW["username"], "sandi-pengganti-2")[1].status_code == 200
    assert PASSWORD not in str([a.details for a in session.scalars(select(AuditLog))])


def test_unlock_and_revoke(owner, session):
    owner.post("/api/users", json=NEW)
    uid = user_id(session, NEW["username"])
    for _ in range(5):
        login(NEW["username"], "salah-salah-salah")
    assert owner.get("/api/users").json()[-1]["locked"] is True
    assert owner.post(f"/api/users/{uid}/unlock").json()["locked"] is False
    client, _ = login(NEW["username"], NEW["password"])
    assert owner.post(f"/api/users/{uid}/revoke").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_unknown_user_is_404(owner):
    assert owner.patch("/api/users/999", json={"active": False}).status_code == 404

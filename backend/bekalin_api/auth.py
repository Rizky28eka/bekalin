"""Autentikasi panel: kata sandi di-hash scrypt, sesi berupa cookie bertanda tangan.

Peran ditegakkan di server lewat `require_roles`. Menyembunyikan menu di panel bukan kontrol akses.
"""

import hashlib
import hmac
import os
import secrets
import time
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy.orm import Session

from bekalin_api.config import Settings, get_settings
from bekalin_api.db import get_session
from bekalin_api.models import User

COOKIE_NAME = "bekalin_session"
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "bekalin-panel"
ROLES = ("owner", "admin", "cook", "courier")
MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15
MIN_PASSWORD_LENGTH = 10

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1
_EPHEMERAL_SECRET = secrets.token_urlsafe(32)  # hanya dipakai di development bila SESSION_SECRET kosong


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"kata sandi minimal {MIN_PASSWORD_LENGTH} karakter")
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p), dklen=32
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


DUMMY_HASH = hash_password("kata-sandi-palsu-untuk-waktu")  # menyamakan waktu untuk pengguna yang tidak ada


def _serializer(settings: Settings) -> URLSafeSerializer:
    secret = settings.session_secret
    if not secret:
        if settings.environment != "development":
            raise RuntimeError("SESSION_SECRET wajib diisi di luar development")
        secret = _EPHEMERAL_SECRET
    return URLSafeSerializer(secret, salt="bekalin-session")


def make_token(user: User, *, issued_at: float | None = None, settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    payload = {
        "uid": user.id,
        "tv": user.token_version,
        "iat": time.time() if issued_at is None else issued_at,
    }
    return _serializer(settings).dumps(payload)


def read_token(token: str, settings: Settings | None = None) -> dict | None:
    settings = settings or get_settings()
    try:
        payload = _serializer(settings).loads(token)
    except BadSignature:
        return None
    if (
        not isinstance(payload, dict)
        or time.time() - float(payload.get("iat", 0)) > settings.session_ttl_hours * 3600
    ):
        return None
    return payload


def now_utc() -> datetime:
    return datetime.now(UTC)


def is_locked(user: User) -> bool:
    return user.locked_until is not None and user.locked_until > now_utc()


def register_failure(user: User) -> bool:
    """Catat satu kegagalan login. Mengembalikan True bila akun baru saja terkunci."""
    user.failed_attempts += 1
    if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
        user.failed_attempts = 0
        user.locked_until = now_utc() + timedelta(minutes=LOCK_MINUTES)
        return True
    return False


def csrf_guard(request: Request) -> None:
    """Cookie SameSite=Strict ditambah header khusus, agar permintaan lintas situs tertolak."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise HTTPException(status_code=403, detail="header permintaan panel tidak ada")


def current_user(request: Request, session: Session = Depends(get_session)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    payload = read_token(token) if token else None
    user = session.get(User, payload["uid"]) if payload else None
    if user is None or not user.active or user.token_version != payload["tv"]:
        raise HTTPException(status_code=401, detail="belum masuk")
    return user


def require_roles(*roles: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="peran tidak diizinkan")
        return user

    return dependency

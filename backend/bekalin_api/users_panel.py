"""Manajemen pengguna panel, khusus pemilik. Semua perubahan diaudit dan mencabut sesi yang terkait."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import auth
from bekalin_api.db import get_session
from bekalin_api.models import User
from bekalin_api.panel import audit

router = APIRouter(prefix="/api", dependencies=[Depends(auth.csrf_guard)])
owner_only = auth.require_roles("owner")

USERNAME = r"^[a-z0-9][a-z0-9._-]{2,39}$"


def _row(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "role": u.role,
        "active": u.active,
        "locked": auth.is_locked(u),
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


def _get(session: Session, user_id: int) -> User:
    user = session.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status_code=404, detail="pengguna tidak ditemukan")
    return user


def _active_owners(session: Session) -> int:
    return (
        session.scalar(select(func.count()).select_from(User).where(User.role == "owner", User.active)) or 0
    )


def _password(value: str) -> str:
    try:
        return auth.hash_password(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class UserCreate(BaseModel):
    username: str = Field(pattern=USERNAME)
    role: str
    password: str = Field(max_length=200)


class UserPatch(BaseModel):
    role: str | None = None
    active: bool | None = None


class PasswordIn(BaseModel):
    password: str = Field(max_length=200)


def _check_role(role: str) -> None:
    if role not in auth.ROLES:
        raise HTTPException(status_code=422, detail="peran tidak dikenal")


@router.get("/users")
def list_users(user: User = Depends(owner_only), session: Session = Depends(get_session)) -> list[dict]:
    return [_row(u) for u in session.scalars(select(User).order_by(User.id))]


@router.post("/users")
def create_user(
    data: UserCreate, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> dict:
    _check_role(data.role)
    new = User(username=data.username, password_hash=_password(data.password), role=data.role)
    try:
        with session.begin_nested():
            session.add(new)
            session.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="nama pengguna sudah dipakai") from exc
    audit(session, user.username, "user_create", username=new.username, role=new.role)
    return _row(new)


@router.patch("/users/{user_id}")
def update_user(
    user_id: int, data: UserPatch, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> dict:
    target = _get(session, user_id)
    if data.role is not None:
        _check_role(data.role)
    leaving_owner = target.role == "owner" and target.active and (
        (data.role is not None and data.role != "owner") or data.active is False
    )  # fmt: skip
    if target.id == user.id and (
        leaving_owner or data.active is False or (data.role not in (None, target.role))
    ):
        raise HTTPException(status_code=409, detail="Anda tidak bisa mengubah peran atau status akun sendiri")
    if leaving_owner and _active_owners(session) <= 1:
        raise HTTPException(status_code=409, detail="harus ada setidaknya satu pemilik aktif")
    changes = data.model_dump(exclude_none=True)
    before = {k: getattr(target, k) for k in changes}
    for key, value in changes.items():
        setattr(target, key, value)
    if changes:
        target.token_version += 1  # peran atau status berubah: sesi lama tidak berlaku lagi
    audit(session, user.username, "user_update", username=target.username, before=before, after=changes)
    return _row(target)


@router.post("/users/{user_id}/password")
def reset_password(
    user_id: int, data: PasswordIn, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> dict:
    target = _get(session, user_id)
    target.password_hash = _password(data.password)
    target.failed_attempts, target.locked_until = 0, None
    target.token_version += 1
    audit(session, user.username, "user_password_reset", username=target.username)
    return _row(target)


@router.post("/users/{user_id}/revoke")
def revoke_sessions(
    user_id: int, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> dict:
    target = _get(session, user_id)
    target.token_version += 1
    audit(session, user.username, "user_revoke", username=target.username)
    return _row(target)


@router.post("/users/{user_id}/unlock")
def unlock(user_id: int, user: User = Depends(owner_only), session: Session = Depends(get_session)) -> dict:
    target = _get(session, user_id)
    target.failed_attempts, target.locked_until = 0, None
    audit(session, user.username, "user_unlock", username=target.username)
    return _row(target)

"""Voucher dan referral di panel. Pemilik membuat dan mengubah voucher; admin hanya melihat."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import auth, vouchers
from bekalin_api.db import get_session
from bekalin_api.models import Customer, Referral, User, Voucher, VoucherRedemption
from bekalin_api.panel import audit, panel_user

router = APIRouter(prefix="/api", dependencies=[Depends(auth.csrf_guard)])
owner_only = auth.require_roles("owner")


def _row(session: Session, v: Voucher) -> dict:
    used, spent = session.execute(
        select(func.count(), func.coalesce(func.sum(VoucherRedemption.bonus), 0)).where(
            VoucherRedemption.voucher_id == v.id
        )
    ).one()
    return {
        "id": v.id,
        "code": v.code,
        "kind": v.kind,
        "value": v.value,
        "max_bonus": v.max_bonus,
        "min_topup": v.min_topup,
        "valid_from": v.valid_from,
        "valid_until": v.valid_until,
        "usage_cap": v.usage_cap,
        "active": v.active,
        "used": used,
        "bonus_total": int(spent),
    }


class VoucherIn(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9]{3,30}$")
    kind: str
    value: int = Field(gt=0, le=10_000_000)
    max_bonus: int | None = Field(default=None, gt=0)
    min_topup: int = Field(default=0, ge=0)
    valid_from: date | None = None
    valid_until: date | None = None
    usage_cap: int | None = Field(default=None, gt=0)

    def check(self) -> None:
        if self.kind not in ("fixed", "percent"):
            raise HTTPException(status_code=422, detail="jenis voucher harus fixed atau percent")
        if self.kind == "percent" and self.value > 100:
            raise HTTPException(status_code=422, detail="persen tidak boleh lebih dari 100")
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise HTTPException(status_code=422, detail="tanggal akhir sebelum tanggal awal")


class VoucherPatch(BaseModel):
    active: bool | None = None
    usage_cap: int | None = Field(default=None, gt=0)
    valid_until: date | None = None


@router.get("/vouchers")
def list_vouchers(user: User = Depends(panel_user), session: Session = Depends(get_session)) -> list[dict]:
    return [_row(session, v) for v in session.scalars(select(Voucher).order_by(Voucher.id.desc()))]


@router.post("/vouchers")
def create_voucher(
    data: VoucherIn, user: User = Depends(owner_only), session: Session = Depends(get_session)
) -> dict:
    data.check()
    voucher = Voucher(**{**data.model_dump(), "code": vouchers.normalize(data.code)})
    try:
        with session.begin_nested():
            session.add(voucher)
            session.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="kode voucher sudah dipakai") from exc
    audit(session, user.username, "voucher_create", code=voucher.code, kind=voucher.kind, value=voucher.value)
    return _row(session, voucher)


@router.patch("/vouchers/{voucher_id}")
def update_voucher(
    voucher_id: int,
    data: VoucherPatch,
    user: User = Depends(owner_only),
    session: Session = Depends(get_session),
) -> dict:
    voucher = session.get(Voucher, voucher_id)
    if voucher is None:
        raise HTTPException(status_code=404, detail="voucher tidak ditemukan")
    changes = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(voucher, key, value)
    audit(
        session,
        user.username,
        "voucher_update",
        code=voucher.code,
        changes={k: str(v) for k, v in changes.items()},
    )
    return _row(session, voucher)


@router.get("/referrals")
def list_referrals(user: User = Depends(panel_user), session: Session = Depends(get_session)) -> list[dict]:
    referrer, referred = Customer.__table__.alias("a"), Customer.__table__.alias("b")
    rows = session.execute(
        select(Referral, referrer.c.name, referred.c.name)
        .join(referrer, referrer.c.id == Referral.referrer_id)
        .join(referred, referred.c.id == Referral.referred_id)
        .order_by(Referral.created_at.desc())
        .limit(200)
    )
    return [
        {
            "referrer": a,
            "referred": b,
            "created_at": r.created_at.isoformat(),
            "rewarded": r.rewarded_at is not None,
            "reward": r.reward,
        }
        for r, a, b in rows
    ]

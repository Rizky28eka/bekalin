"""Endpoint pengiriman: zona, jadwal, penempatan pelanggan, lembar rute, dan hasil pengiriman.

Kurir hanya mendapat lembar rute (nama, alamat, nomor, isi kotak) dan mencatat hasil; ia tidak melihat saldo,
pesanan lain, atau pendapatan.
"""

import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bekalin_api import auth, conversation, delivery, messaging, orders
from bekalin_api.channels import Channel, get_channel
from bekalin_api.db import get_session
from bekalin_api.models import Customer, DeliverySlot, DeliveryZone, Order, User
from bekalin_api.panel import audit, panel_user

router = APIRouter(prefix="/api", dependencies=[Depends(auth.csrf_guard)])
route_user = auth.require_roles("owner", "admin", "courier")
log = logging.getLogger("bekalin.delivery")


# ---- zona dan jadwal ----------------------------------------------------------------------------


class ZoneIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class ZonePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    active: bool | None = None


class SlotIn(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    sort_order: int = Field(default=0, ge=0, le=1000)


class SlotPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=40)
    sort_order: int | None = Field(default=None, ge=0, le=1000)
    active: bool | None = None


def _zone(z: DeliveryZone) -> dict:
    return {"id": z.id, "name": z.name, "active": z.active}


def _slot(s: DeliverySlot) -> dict:
    return {"id": s.id, "label": s.label, "sort_order": s.sort_order, "active": s.active}


def _save(session: Session, obj: object, taken: str) -> None:
    try:
        with session.begin_nested():
            session.add(obj)
            session.flush()
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail=taken) from exc


@router.get("/zones")
def list_zones(user: User = Depends(panel_user), session: Session = Depends(get_session)) -> list[dict]:
    return [_zone(z) for z in session.scalars(select(DeliveryZone).order_by(DeliveryZone.name))]


@router.post("/zones")
def create_zone(
    data: ZoneIn, user: User = Depends(panel_user), session: Session = Depends(get_session)
) -> dict:
    zone = DeliveryZone(name=data.name.strip())
    _save(session, zone, "nama zona sudah dipakai")
    audit(session, user.username, "zone_create", name=zone.name)
    return _zone(zone)


@router.patch("/zones/{zone_id}")
def update_zone(
    zone_id: int, data: ZonePatch, user: User = Depends(panel_user), session: Session = Depends(get_session)
) -> dict:
    zone = session.get(DeliveryZone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="zona tidak ditemukan")
    changes = data.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(zone, key, value.strip() if isinstance(value, str) else value)
    _save(session, zone, "nama zona sudah dipakai")
    audit(session, user.username, "zone_update", zone=zone.name, changes=changes)
    return _zone(zone)


@router.get("/slots")
def list_slots(user: User = Depends(panel_user), session: Session = Depends(get_session)) -> list[dict]:
    return [
        _slot(s)
        for s in session.scalars(select(DeliverySlot).order_by(DeliverySlot.sort_order, DeliverySlot.id))
    ]


@router.post("/slots")
def create_slot(
    data: SlotIn, user: User = Depends(panel_user), session: Session = Depends(get_session)
) -> dict:
    slot = DeliverySlot(label=data.label.strip(), sort_order=data.sort_order)
    _save(session, slot, "jadwal itu sudah ada")
    audit(session, user.username, "slot_create", label=slot.label)
    return _slot(slot)


@router.patch("/slots/{slot_id}")
def update_slot(
    slot_id: int, data: SlotPatch, user: User = Depends(panel_user), session: Session = Depends(get_session)
) -> dict:
    slot = session.get(DeliverySlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="jadwal tidak ditemukan")
    changes = data.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(slot, key, value.strip() if isinstance(value, str) else value)
    _save(session, slot, "jadwal itu sudah ada")
    audit(session, user.username, "slot_update", slot=slot.label, changes=changes)
    return _slot(slot)


class PlacementIn(BaseModel):
    zone_id: int | None = None
    slot_id: int | None = None
    address: str | None = Field(default=None, max_length=300)


@router.patch("/customers/{customer_id}/delivery")
def set_placement(
    customer_id: int,
    data: PlacementIn,
    user: User = Depends(panel_user),
    session: Session = Depends(get_session),
) -> dict:
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="pelanggan tidak ditemukan")
    if data.zone_id is not None and session.get(DeliveryZone, data.zone_id) is None:
        raise HTTPException(status_code=422, detail="zona tidak dikenal")
    if data.slot_id is not None and session.get(DeliverySlot, data.slot_id) is None:
        raise HTTPException(status_code=422, detail="jadwal tidak dikenal")
    customer.zone_id, customer.slot_id = data.zone_id, data.slot_id
    customer.address = (data.address or "").strip() or None
    audit(
        session,
        user.username,
        "customer_delivery",
        customer=customer.id,
        zone=data.zone_id,
        slot=data.slot_id,
    )
    return {"zone_id": customer.zone_id, "slot_id": customer.slot_id, "address": customer.address}


# ---- rute dan hasil -----------------------------------------------------------------------------


@router.get("/route")
def route(
    day: date | None = Query(default=None, alias="date"),
    user: User = Depends(route_user),
    session: Session = Depends(get_session),
) -> dict:
    return delivery.route_sheet(session, day or orders.now_local().date())


class ResultIn(BaseModel):
    status: str
    reason: str | None = Field(default=None, max_length=200)


@router.post("/route/{order_id}/result")
def record_result(
    order_id: int,
    data: ResultIn,
    user: User = Depends(route_user),
    session: Session = Depends(get_session),
    channel: Channel = Depends(get_channel),
) -> dict:
    order = session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="pesanan tidak ditemukan")
    try:
        outcome = delivery.record(session, order, data.status, data.reason, actor=user.username)
    except delivery.DeliveryError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    audit(
        session, user.username, "delivery_result", order=order.id, status=data.status,
        reason=data.reason, refunded=outcome.refunded,
    )  # fmt: skip
    if data.status == "failed":
        day = conversation.fmt_date(order.delivery_date)
        tail = (
            f"Pesanan dibatalkan dan {conversation.rp(outcome.refunded)} dikembalikan ke saldo Anda."
            if outcome.refunded
            else "Pesanan tetap ditagih sesuai kebijakan kami."
        )
        try:
            messaging.send(
                session, channel, outcome.customer, f"Pengiriman {day} tidak berhasil ({data.reason}). {tail}"
            )
        except Exception:
            log.exception("gagal memberi tahu pelanggan %s soal pengiriman gagal", outcome.customer.id)
    if outcome.reward is not None:
        r = outcome.reward
        try:
            text = (
                f"Kiriman pertama {r.referred.name} berhasil. "
                f"Saldo Anda bertambah {conversation.rp(r.referrer_amount)} sebagai hadiah referral."
            )
            messaging.send(session, channel, r.referrer, text)
        except Exception:
            log.exception("gagal memberi tahu pengajak %s soal hadiah referral", r.referrer.id)
    return delivery.route_sheet(session, order.delivery_date)

"""Endpoint laporan untuk pemilik dan admin (belum ada data biaya, jadi keduanya melihat angka sama)."""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from bekalin_api import auth, orders, reports
from bekalin_api.db import get_session
from bekalin_api.models import User

router = APIRouter(prefix="/api", dependencies=[Depends(auth.csrf_guard)])
report_user = auth.require_roles("owner", "admin")


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or orders.now_local().date()
    return start or end - timedelta(days=13), end


def _build(session: Session, start: date | None, end: date | None) -> dict:
    start, end = _range(start, end)
    try:
        return reports.build(session, start, end)
    except reports.ReportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/reports")
def report(
    start: date | None = Query(default=None, alias="from"),
    end: date | None = Query(default=None, alias="to"),
    user: User = Depends(report_user),
    session: Session = Depends(get_session),
) -> dict:
    return _build(session, start, end)


@router.get("/reports.csv")
def report_csv(
    start: date | None = Query(default=None, alias="from"),
    end: date | None = Query(default=None, alias="to"),
    user: User = Depends(report_user),
    session: Session = Depends(get_session),
) -> Response:
    data = _build(session, start, end)
    name = f"laporan-{data['from']}-{data['to']}.csv"
    return Response(
        reports.daily_csv(data),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )

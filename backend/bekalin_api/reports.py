"""Laporan usaha untuk rentang tanggal pengiriman.

Semua angka dihitung dari pesanan yang terkonfirmasi (sudah ditagih), jadi pesanan yang dilepas,
dilewati, atau dibatalkan tidak pernah dihitung sebagai terjual."""

import csv
import io
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bekalin_api.models import (
    Customer,
    LedgerAccount,
    LedgerEntry,
    LedgerTransaction,
    Order,
    Plan,
    ProductionRun,
    Subscription,
)

MAX_DAYS = 92


class ReportError(Exception):
    pass


def check_range(start: date, end: date) -> None:
    if end < start:
        raise ReportError("tanggal akhir sebelum tanggal awal")
    if (end - start).days + 1 > MAX_DAYS:
        raise ReportError(f"rentang maksimal {MAX_DAYS} hari")


def build(session: Session, start: date, end: date) -> dict:
    check_range(start, end)
    plans = {p.id: p for p in session.scalars(select(Plan))}

    sold_rows = session.execute(
        select(
            Order.delivery_date,
            Order.plan_id,
            func.sum(Order.quantity),
            func.sum(Order.quantity * Order.unit_price),
            func.count(),
        )
        .where(Order.status == "confirmed", Order.delivery_date.between(start, end))
        .group_by(Order.delivery_date, Order.plan_id)
    ).all()
    sold = {(d, p): (int(q), int(r), int(n)) for d, p, q, r, n in sold_rows}
    runs = {
        (r.delivery_date, r.plan_id): r
        for r in session.scalars(select(ProductionRun).where(ProductionRun.delivery_date.between(start, end)))
    }

    daily, per_plan, accuracy = [], {}, []
    day = start
    while day <= end:
        d = {
            "date": day,
            "revenue": 0,
            "orders": 0,
            "portions_sold": 0,
            "portions_produced": None,
            "waste": 0,
        }
        for plan_id in plans:
            qty, revenue, count = sold.get((day, plan_id), (0, 0, 0))
            run = runs.get((day, plan_id))
            d["revenue"] += revenue
            d["orders"] += count
            d["portions_sold"] += qty
            agg = per_plan.setdefault(
                plan_id, {"plan": plans[plan_id].name, "sold": 0, "revenue": 0, "produced": 0, "waste": 0}
            )
            agg["sold"] += qty
            agg["revenue"] += revenue
            if run is not None:
                waste = max(0, run.produced - qty)
                d["portions_produced"] = (d["portions_produced"] or 0) + run.produced
                d["waste"] += waste
                agg["produced"] += run.produced
                agg["waste"] += waste
                if run.target is not None:
                    accuracy.append(
                        {
                            "date": day,
                            "plan": plans[plan_id].name,
                            "target": run.target,
                            "actual": qty,
                            "error": run.target - qty,
                        }
                    )
        daily.append(d)
        day += timedelta(days=1)

    errors = [a["error"] for a in accuracy]
    scored = [a for a in accuracy if a["actual"] > 0]
    summary = {
        "revenue": sum(d["revenue"] for d in daily),
        "portions_sold": sum(d["portions_sold"] for d in daily),
        "portions_produced": sum(a["produced"] for a in per_plan.values()),
        "waste": sum(d["waste"] for d in daily),
    }
    promo = session.scalar(
        select(func.coalesce(-func.sum(LedgerEntry.amount), 0))
        .join(LedgerAccount, LedgerAccount.id == LedgerEntry.account_id)
        .join(LedgerTransaction, LedgerTransaction.id == LedgerEntry.transaction_id)
        .where(LedgerAccount.code == "promo", func.date(LedgerTransaction.created_at).between(start, end))
    )
    summary["promo_cost"] = int(promo or 0)  # bonus voucher dan hadiah referral yang diberikan
    produced_total = summary["portions_produced"]
    summary["waste_percent"] = round(100 * summary["waste"] / produced_total, 1) if produced_total else None

    held = session.execute(
        select(func.count(), func.coalesce(func.sum(Order.quantity * Order.unit_price), 0)).where(
            Order.status == "held"
        )
    ).one()
    active = session.scalar(
        select(func.count(func.distinct(Order.customer_id))).where(
            Order.status == "confirmed", Order.delivery_date.between(start, end)
        )
    )
    return {
        "from": start,
        "to": end,
        "summary": summary,
        "daily": daily,
        "plans": list(per_plan.values()),
        "accuracy": {
            "rows": accuracy,
            "count": len(accuracy),
            "mean_abs_error": round(sum(abs(e) for e in errors) / len(errors), 1) if errors else None,
            "bias": round(sum(errors) / len(errors), 1)
            if errors
            else None,  # positif = terlalu banyak dimasak
            "mean_abs_percent": (
                round(100 * sum(abs(a["error"]) / a["actual"] for a in scored) / len(scored), 1)
                if scored
                else None
            ),
        },
        "customers": {
            "active": active or 0,
            "new": session.scalar(
                select(func.count())
                .select_from(Customer)
                .where(func.date(Customer.created_at).between(start, end))
            )
            or 0,
            "active_subscriptions": session.scalar(
                select(func.count()).select_from(Subscription).where(Subscription.status == "active")
            )
            or 0,
            "stopped_subscriptions": session.scalar(
                select(func.count())
                .select_from(Subscription)
                .where(
                    Subscription.status == "stopped", func.date(Subscription.updated_at).between(start, end)
                )
            )
            or 0,
        },
        "receivables": {"held_orders": held[0], "held_total": int(held[1])},
    }


def daily_csv(report: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["tanggal", "pesanan", "porsi_terjual", "porsi_dimasak", "sisa_masakan", "pendapatan_rp"])
    for d in report["daily"]:
        produced = "" if d["portions_produced"] is None else d["portions_produced"]
        writer.writerow(
            [d["date"].isoformat(), d["orders"], d["portions_sold"], produced, d["waste"], d["revenue"]]
        )
    return out.getvalue()

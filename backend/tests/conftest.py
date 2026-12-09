import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://bekalin@127.0.0.1:54329/bekalin_test")
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ.setdefault("SESSION_SECRET", "rahasia-sesi-untuk-tes-saja")
os.environ.setdefault("SCHEDULER_ENABLED", "false")

BACKEND = Path(__file__).resolve().parents[1]
TABLES = (
    "audit_log, referrals, voucher_redemptions, vouchers, deliveries, payments, reminders_sent, "
    "production_runs, forecast_overrides, recipe_lines, ingredients, inbound_messages, conversations, "
    "orders, subscriptions, kitchen_closures, ledger_entries, ledger_transactions, ledger_accounts, "
    "plan_variants, plans, customers, delivery_zones, delivery_slots, users"
)


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(TEST_DB_URL)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        check=True,
        env={**os.environ, "DATABASE_URL": TEST_DB_URL},
    )
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))

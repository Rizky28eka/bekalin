"""langganan, kolom asal pesanan, dan hari libur dapur

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"

UPGRADE_SQL = """
create table subscriptions (
    id bigserial primary key,
    customer_id bigint not null references customers(id),
    plan_id bigint not null references plans(id),
    weekdays smallint[] not null check (
        cardinality(weekdays) between 1 and 7 and weekdays <@ array[1, 2, 3, 4, 5, 6, 7]::smallint[]
    ),
    quantity integer not null check (quantity between 1 and 50),
    status text not null check (status in ('active', 'paused', 'stopped')),
    paused_until date,
    start_date date not null,
    end_date date,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create unique index subscriptions_one_open_per_plan
    on subscriptions(customer_id, plan_id) where status in ('active', 'paused');

alter table orders add column subscription_id bigint references subscriptions(id);
-- Satu pesanan per langganan per hari. Pesanan yang dibatalkan sistem (jeda, hari libur, ubah paket)
-- tidak dihitung, sehingga bisa dibuat ulang; pesanan yang dilewati pelanggan tetap dihormati.
create unique index orders_one_per_subscription_day
    on orders(subscription_id, delivery_date)
    where subscription_id is not null
      and status in ('placed', 'confirmed', 'held', 'released', 'skipped');

create table kitchen_closures (
    delivery_date date primary key,
    reason text not null check (length(reason) between 3 and 200),
    created_by text not null,
    created_at timestamptz not null default now()
);
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute("drop table if exists kitchen_closures")
    op.execute("alter table orders drop column if exists subscription_id")
    op.execute("drop table if exists subscriptions")

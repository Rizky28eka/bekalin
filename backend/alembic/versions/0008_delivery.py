"""zona dan jadwal kirim, penempatan pelanggan, dan hasil pengiriman

Revision ID: 0008
Revises: 0007
"""

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.execute(
        """
        create table delivery_zones (
            id bigserial primary key,
            name text not null unique check (length(name) between 1 and 60),
            active boolean not null default true
        );
        create table delivery_slots (
            id bigserial primary key,
            label text not null unique check (length(label) between 1 and 40),
            sort_order smallint not null default 0,
            active boolean not null default true
        );
        alter table customers add column zone_id bigint references delivery_zones(id);
        alter table customers add column slot_id bigint references delivery_slots(id);

        create table deliveries (
            order_id bigint primary key references orders(id),
            status text not null check (status in ('delivered', 'neighbour', 'failed')),
            reason text,
            recorded_by text not null,
            recorded_at timestamptz not null default now(),
            check (status <> 'failed' or length(coalesce(reason, '')) >= 3)
        );
        """
    )


def downgrade() -> None:
    op.execute("drop table if exists deliveries")
    op.execute("alter table customers drop column if exists slot_id")
    op.execute("alter table customers drop column if exists zone_id")
    op.execute("drop table if exists delivery_slots")
    op.execute("drop table if exists delivery_zones")

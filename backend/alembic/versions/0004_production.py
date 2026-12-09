"""bahan, resep, margin aman paket, koreksi peramalan, dan catatan produksi

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"

UPGRADE_SQL = """
create table ingredients (
    id bigserial primary key,
    name text not null unique check (length(name) between 1 and 60),
    unit text not null check (unit in ('g', 'ml', 'pcs')),
    supplier text check (supplier is null or length(supplier) <= 60),
    stock bigint not null default 0 check (stock >= 0),
    active boolean not null default true
);

-- Takaran per porsi dalam satuan bahan; waste_percent menambah susut bahan saat memasak.
create table recipe_lines (
    plan_id bigint not null references plans(id),
    ingredient_id bigint not null references ingredients(id),
    quantity bigint not null check (quantity > 0),
    waste_percent smallint not null default 0 check (waste_percent between 0 and 100),
    primary key (plan_id, ingredient_id)
);

alter table plans add column safety_margin_percent smallint not null default 0
    check (safety_margin_percent between 0 and 50);

create table forecast_overrides (
    delivery_date date not null,
    plan_id bigint not null references plans(id),
    portions integer not null check (portions between 0 and 10000),
    reason text not null check (length(reason) between 3 and 200),
    created_by text not null,
    created_at timestamptz not null default now(),
    primary key (delivery_date, plan_id)
);

create table production_runs (
    delivery_date date not null,
    plan_id bigint not null references plans(id),
    produced integer not null check (produced between 0 and 10000),
    recorded_by text not null,
    recorded_at timestamptz not null default now(),
    primary key (delivery_date, plan_id)
);
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute("drop table if exists production_runs")
    op.execute("drop table if exists forecast_overrides")
    op.execute("alter table plans drop column if exists safety_margin_percent")
    op.execute("drop table if exists recipe_lines")
    op.execute("drop table if exists ingredients")

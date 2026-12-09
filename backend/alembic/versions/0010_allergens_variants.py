"""alergen bahan, alergi pelanggan, dan varian paket pada pesanan dan langganan

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.execute(
        """
        alter table ingredients add column allergens text[] not null default '{}';
        alter table customers add column allergies text[] not null default '{}';

        create table plan_variants (
            id bigserial primary key,
            plan_id bigint not null references plans(id),
            name text not null check (length(name) between 1 and 40),
            active boolean not null default true,
            unique (plan_id, name)
        );
        alter table orders add column variant_id bigint references plan_variants(id);
        alter table subscriptions add column variant_id bigint references plan_variants(id);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        alter table subscriptions drop column if exists variant_id;
        alter table orders drop column if exists variant_id;
        drop table if exists plan_variants;
        alter table customers drop column if exists allergies;
        alter table ingredients drop column if exists allergens;
        """
    )

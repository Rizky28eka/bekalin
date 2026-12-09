"""masa langganan mingguan atau bulanan dengan diskon dan perpanjangan otomatis

Revision ID: 0011
Revises: 0010
"""

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.execute(
        """
        alter table plans add column weekly_discount_percent smallint not null default 0
            check (weekly_discount_percent between 0 and 50);
        alter table plans add column monthly_discount_percent smallint not null default 0
            check (monthly_discount_percent between 0 and 50);

        alter table subscriptions add column term text not null default 'open'
            check (term in ('open', 'weekly', 'monthly'));
        alter table subscriptions add column term_start date;
        alter table subscriptions add column term_end date;
        alter table subscriptions add column auto_renew boolean not null default true;
        alter table subscriptions add column discount_percent smallint not null default 0
            check (discount_percent between 0 and 50);
        alter table subscriptions add check (
            term = 'open' or (term_start is not null and term_end is not null)
        );
        """
    )


def downgrade() -> None:
    op.execute(
        """
        alter table subscriptions drop column if exists discount_percent;
        alter table subscriptions drop column if exists auto_renew;
        alter table subscriptions drop column if exists term_end;
        alter table subscriptions drop column if exists term_start;
        alter table subscriptions drop column if exists term;
        alter table plans drop column if exists monthly_discount_percent;
        alter table plans drop column if exists weekly_discount_percent;
        """
    )

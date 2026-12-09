"""catatan pengingat yang sudah terkirim, agar tidak terkirim dua kali

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.execute(
        """
        create table reminders_sent (
            customer_id bigint not null references customers(id),
            kind text not null check (kind in ('urgent', 'low')),
            for_date date not null,
            sent_at timestamptz not null default now(),
            primary key (customer_id, kind, for_date)
        )
        """
    )


def downgrade() -> None:
    op.execute("drop table if exists reminders_sent")

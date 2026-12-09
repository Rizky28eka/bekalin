"""permintaan isi saldo dan pembayaran masuk, termasuk antrean yang belum cocok

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute(
        """
        create table payments (
            id bigserial primary key,
            reference text not null unique,
            provider_ref text unique,
            customer_id bigint references customers(id),
            amount bigint not null check (amount > 0),
            status text not null check (
                status in ('pending', 'paid', 'unmatched', 'assigned', 'dismissed', 'expired')
            ),
            instructions text,
            note text,
            expires_at timestamptz,
            paid_at timestamptz,
            ledger_txn_id bigint references ledger_transactions(id),
            created_at timestamptz not null default now()
        );
        create index payments_status on payments(status);
        """
    )


def downgrade() -> None:
    op.execute("drop table if exists payments")

"""pengguna panel admin dengan peran

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"

UPGRADE_SQL = """
create table users (
    id bigserial primary key,
    username text not null unique check (username = lower(username) and length(username) between 3 and 40),
    password_hash text not null,
    role text not null check (role in ('owner', 'admin', 'cook', 'courier')),
    active boolean not null default true,
    failed_attempts integer not null default 0,
    locked_until timestamptz,
    token_version integer not null default 0,
    created_at timestamptz not null default now()
);
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute("drop table if exists users")

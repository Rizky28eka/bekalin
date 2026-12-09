"""simpan target perkiraan saat produksi pertama dicatat, untuk laporan akurasi

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("alter table production_runs add column target integer check (target is null or target >= 0)")


def downgrade() -> None:
    op.execute("alter table production_runs drop column if exists target")

"""Persist host descriptions, moderation timestamps and idempotency age.

Revision ID: c0d8a7215e34
Revises: ab20e4169c73
"""

from alembic import op

revision = "c0d8a7215e34"
down_revision = "ab20e4169c73"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE hosts ADD COLUMN about text NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE hosts ADD COLUMN decided_at timestamptz")
    op.execute(
        "ALTER TABLE idempotency_keys ADD COLUMN created_at timestamptz NOT NULL DEFAULT now()"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE idempotency_keys DROP COLUMN created_at")
    op.execute("ALTER TABLE hosts DROP COLUMN decided_at")
    op.execute("ALTER TABLE hosts DROP COLUMN about")

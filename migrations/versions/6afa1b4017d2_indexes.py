"""indexes

Revision ID: 6afa1b4017d2
Revises: 7c6deef95c03
Create Date: 2026-12-03 01:23:31.845808

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6afa1b4017d2"
down_revision: str | Sequence[str] | None = "7c6deef95c03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Мои брони, свежие сверху - требование FR-03
    op.execute("""
        CREATE INDEX bookings_owner_recent_idx
            ON bookings (owner_id, starts_at DESC)
    """)

    # Брони на дату для списка - требование FR-01.
    op.execute("""
        CREATE INDEX bookings_active_start_idx
            ON bookings (starts_at)
            WHERE status IN ('requested', 'confirmed')
    """)


def downgrade() -> None:
    op.execute("DROP INDEX bookings_active_start_idx")
    op.execute("DROP INDEX bookings_owner_recent_idx")

"""stay dates: expand (release 0.9.0)

Expand-then-contract, step 1 of 3. A stay is a set of nights, so its bounds
are dates, not moments (docs/domain/ubiquitous-language.md, StayPeriod).
`starts_at` / `ends_at` (timestamptz, UTC midnight) are replaced by
`check_in` / `check_out` (date). Dropping the old columns is irreversible for
a running service, hence three releases:

  0.9.0 (this one): new nullable columns, backfilled; the service writes both
        pairs and still reads the old one. Old instances keep working.
  0.9.1: new columns NOT NULL with their CHECK and index; the service reads
        the new pair, still writes both. Rollback to 0.9.0 stays possible.
  0.9.2: old columns dropped; the service writes the new pair only.

Revision ID: c4a8e1f37b62
Revises: b7e05f9a2d18
Create Date: 2026-12-04 11:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c4a8e1f37b62"
down_revision: str | Sequence[str] | None = "b7e05f9a2d18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE bookings
            ADD COLUMN check_in  date,
            ADD COLUMN check_out date
    """)
    # Rows written before this release: the date of the stored UTC midnight.
    op.execute("""
        UPDATE bookings
           SET check_in  = (starts_at AT TIME ZONE 'UTC')::date,
               check_out = (ends_at   AT TIME ZONE 'UTC')::date
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE bookings
            DROP COLUMN check_out,
            DROP COLUMN check_in
    """)

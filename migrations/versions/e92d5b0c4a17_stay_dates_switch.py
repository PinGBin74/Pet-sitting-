"""stay dates: switch reads (release 0.9.1)

Expand-then-contract, step 2 of 3 (see c4a8e1f37b62). Every row now has the
new columns: they become NOT NULL with the И-1 check, and the confirmed
periods query moves to a date range with its own index. The service reads
`check_in` / `check_out` and still writes the old pair, so rolling the code
back to 0.9.0 is safe.

Revision ID: e92d5b0c4a17
Revises: c4a8e1f37b62
Create Date: 2026-12-04 11:10:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e92d5b0c4a17"
down_revision: str | Sequence[str] | None = "c4a8e1f37b62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Rows a 0.8.x instance may have written after the backfill.
    op.execute("""
        UPDATE bookings
           SET check_in  = (starts_at AT TIME ZONE 'UTC')::date,
               check_out = (ends_at   AT TIME ZONE 'UTC')::date
         WHERE check_in IS NULL OR check_out IS NULL
    """)
    op.execute("""
        ALTER TABLE bookings
            ALTER COLUMN check_in  SET NOT NULL,
            ALTER COLUMN check_out SET NOT NULL,
            -- И-1: at least one night.
            ADD CONSTRAINT bookings_stay_at_least_one_night CHECK (check_out > check_in)
    """)
    # Query: confirmed bookings of a host that share a night with a period
    # (postgres_booking_repository._FIND_CONFIRMED_OVERLAPPING). Half-open '[)':
    # check-out on the 14th and check-in on the 14th do not share a night.
    op.execute("""
        CREATE INDEX bookings_confirmed_stay_idx
            ON bookings USING gist (host_id, daterange(check_in, check_out, '[)'))
            WHERE status = 'confirmed'
    """)
    # The timestamp-based index no longer serves any query.
    op.execute("DROP INDEX bookings_confirmed_period_idx")


def downgrade() -> None:
    op.execute("""
        CREATE INDEX bookings_confirmed_period_idx
            ON bookings USING gist (host_id, tstzrange(starts_at, ends_at, '[)'))
            WHERE status = 'confirmed'
    """)
    op.execute("DROP INDEX bookings_confirmed_stay_idx")
    op.execute("""
        ALTER TABLE bookings
            DROP CONSTRAINT bookings_stay_at_least_one_night,
            ALTER COLUMN check_out DROP NOT NULL,
            ALTER COLUMN check_in  DROP NOT NULL
    """)

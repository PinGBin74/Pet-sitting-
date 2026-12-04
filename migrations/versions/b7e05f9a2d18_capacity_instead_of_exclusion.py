"""capacity instead of exclusion

`bookings_no_overlap` allowed one confirmed booking per host per night, i.e.
capacity 1. A host takes up to `hosts.capacity` pets at once (FR-01, И-5), so
the constraint rejects valid confirmations. An exclusion constraint cannot
count rows; the capacity rule is checked when the host confirms, with the
host row locked (ADR-0005, ADR-0007).

The GiST index that backed the constraint served the "confirmed bookings of a
host that overlap a period" query (BookingRepository.confirmed_periods); it is
kept as a plain partial index for that query.

Rollback is not complete: the constraint cannot be restored while a host has
overlapping confirmed bookings; the downgrade fails then, on purpose.

Revision ID: b7e05f9a2d18
Revises: 8d21e6a4b5c3
Create Date: 2026-12-04 10:20:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b7e05f9a2d18"
down_revision: str | Sequence[str] | None = "8d21e6a4b5c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE bookings DROP CONSTRAINT bookings_no_overlap")
    # Query: confirmed bookings of a host that share a night with a period
    # (postgres_booking_repository._FIND_CONFIRMED_OVERLAPPING).
    op.execute("""
        CREATE INDEX bookings_confirmed_period_idx
            ON bookings USING gist (host_id, tstzrange(starts_at, ends_at, '[)'))
            WHERE status = 'confirmed'
    """)


def downgrade() -> None:
    op.execute("DROP INDEX bookings_confirmed_period_idx")
    op.execute("""
        ALTER TABLE bookings ADD CONSTRAINT bookings_no_overlap
            EXCLUDE USING gist (
                host_id WITH =,
                tstzrange(starts_at, ends_at, '[)') WITH &&
            ) WHERE (status = 'confirmed')
    """)

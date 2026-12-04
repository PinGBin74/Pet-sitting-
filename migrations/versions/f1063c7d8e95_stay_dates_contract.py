"""stay dates: contract (release 0.9.2)

Expand-then-contract, step 3 of 3 (see c4a8e1f37b62). No running instance
reads or writes `starts_at` / `ends_at` since 0.9.1: they are dropped together
with the indexes built on them.

`bookings_active_start_idx` ("bookings on a date", FR-01 of the coworking
example) served no query of this service and is not recreated.
`bookings_owner_recent_idx` is recreated on the new column.

The downgrade restores the columns from the dates (UTC midnight, exactly what
0.9.1 wrote), so it is complete.

Revision ID: f1063c7d8e95
Revises: e92d5b0c4a17
Create Date: 2026-12-04 11:20:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f1063c7d8e95"
down_revision: str | Sequence[str] | None = "e92d5b0c4a17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Drops bookings_owner_recent_idx, bookings_active_start_idx and the
    # bookings_period_positive check along with the columns.
    op.execute("""
        ALTER TABLE bookings
            DROP COLUMN starts_at,
            DROP COLUMN ends_at
    """)
    # Query: "my bookings, latest stays first" — GET /v1/bookings?as=owner
    # (docs/api/resources.md, FR-05), implemented in LR 4B.
    op.execute("""
        CREATE INDEX bookings_owner_recent_idx
            ON bookings (owner_id, check_in DESC)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX bookings_owner_recent_idx")
    op.execute("""
        ALTER TABLE bookings
            ADD COLUMN starts_at timestamptz,
            ADD COLUMN ends_at   timestamptz
    """)
    op.execute("""
        UPDATE bookings
           SET starts_at = check_in::timestamp  AT TIME ZONE 'UTC',
               ends_at   = check_out::timestamp AT TIME ZONE 'UTC'
    """)
    op.execute("""
        ALTER TABLE bookings
            ALTER COLUMN starts_at SET NOT NULL,
            ALTER COLUMN ends_at   SET NOT NULL,
            ADD CONSTRAINT bookings_period_positive CHECK (ends_at > starts_at)
    """)
    op.execute("CREATE INDEX bookings_owner_recent_idx ON bookings (owner_id, starts_at DESC)")
    op.execute("""
        CREATE INDEX bookings_active_start_idx
            ON bookings (starts_at)
            WHERE status IN ('requested', 'confirmed')
    """)

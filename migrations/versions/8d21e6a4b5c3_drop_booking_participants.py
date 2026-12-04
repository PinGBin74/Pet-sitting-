"""drop booking participants

A booking in this domain has one owner and one pet; "participants" came from
the coworking example and match no requirement (docs/requirements.md) and no
aggregate (docs/domain/aggregates.md).

Rollback is not complete: the table comes back empty, the rows dropped by the
upgrade are lost. Acceptable: nothing in the service ever wrote them.

Revision ID: 8d21e6a4b5c3
Revises: 3f9b2c1d7e40
Create Date: 2026-12-04 10:10:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "8d21e6a4b5c3"
down_revision: str | Sequence[str] | None = "3f9b2c1d7e40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP TABLE booking_participants")


def downgrade() -> None:
    op.execute("""
        CREATE TABLE booking_participants (
            booking_id  uuid        NOT NULL,
            user_id     uuid        NOT NULL,
            role        text        NOT NULL DEFAULT 'participant',
            added_at    timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT booking_participants_pk PRIMARY KEY (booking_id, user_id),
            CONSTRAINT booking_participants_booking_fk
                FOREIGN KEY (booking_id) REFERENCES bookings(id) ON DELETE CASCADE,
            CONSTRAINT booking_participants_user_fk
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
            CONSTRAINT booking_participants_role_allowed
                CHECK (role IN ('organizer', 'participant'))
        )
    """)

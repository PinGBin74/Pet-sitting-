"""booking participants

Revision ID: 1a1d24aa05f5
Revises: 6afa1b4017d2
Create Date: 2026-12-03 01:25:53.704496

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1a1d24aa05f5"
down_revision: str | Sequence[str] | None = "6afa1b4017d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Участники брони
    # Отдельная таблица, потому что это связь "многие ко многим"
    # с собственными атрибутами
    op.execute("""
        CREATE TABLE booking_participants (
            booking_id  uuid        NOT NULL,
            user_id     uuid        NOT NULL,
            role        text        NOT NULL DEFAULT 'participant',
            added_at    timestamptz NOT NULL DEFAULT now(),

            -- Инвариант И-6: участник не повторяется в брони.
            -- Первичный ключ (booking_id, user_id) это гарантирует.
            CONSTRAINT booking_participants_pk PRIMARY KEY (booking_id, user_id),
            CONSTRAINT booking_participants_booking_fk
                FOREIGN KEY (booking_id) REFERENCES bookings(id) ON DELETE CASCADE,
            CONSTRAINT booking_participants_user_fk
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
            CONSTRAINT booking_participants_role_allowed
                CHECK (role IN ('organizer', 'participant'))
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE booking_participants")

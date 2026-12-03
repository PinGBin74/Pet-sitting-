"""initial schema

Revision ID: 7c6deef95c03
Revises:
Create Date: 2026-12-03 01:16:37.668830

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c6deef95c03"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Расширение для ограничения пересечения интервалов
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    # Пользователи
    op.execute("""
        CREATE TABLE users (
            id            uuid        PRIMARY KEY,
            email         text        NOT NULL,
            display_name  text        NOT NULL,
            role          text        NOT NULL DEFAULT 'visitor',
            created_at    timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT users_email_unique      UNIQUE (email),
            CONSTRAINT users_email_not_blank   CHECK (length(trim(email)) > 0),
            CONSTRAINT users_name_not_blank    CHECK (length(trim(display_name)) > 0),
            CONSTRAINT users_role_allowed      CHECK (role IN ('visitor', 'admin'))
        )
    """)

    # Питомцы
    op.execute("""
        CREATE TABLE pets (
            id                uuid        PRIMARY KEY,
            owner_id          uuid        NOT NULL,
            species           text        NOT NULL,
            breed             text        NOT NULL,
            weight            float       NOT NULL,
            vaccination_date  date,
            notes             text        DEFAULT '',
            created_at        timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT pets_owner_fk FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE,
            CONSTRAINT pets_species_allowed CHECK (species IN ('cat', 'dog')),
            CONSTRAINT pets_weight_positive CHECK (weight > 0)
        )
    """)

    # Хосты
    op.execute("""
        CREATE TABLE hosts (
            id                uuid        PRIMARY KEY,
            user_id           uuid        NOT NULL,
            district          text        NOT NULL,
            price_per_night   integer     NOT NULL,
            capacity          integer     NOT NULL,
            status            text        NOT NULL DEFAULT 'pending',
            rejection_reason  text,
            created_at        timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT hosts_user_fk FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
            CONSTRAINT hosts_user_unique UNIQUE (user_id),
            CONSTRAINT hosts_price_positive CHECK (price_per_night >= 0),
            CONSTRAINT hosts_capacity_positive CHECK (capacity > 0),
            CONSTRAINT hosts_status_allowed CHECK (status IN ('pending', 'approved', 'rejected'))
        )
    """)

    # Брони
    op.execute("""
        CREATE TABLE bookings (
            id            uuid        PRIMARY KEY,
            host_id       uuid        NOT NULL,
            owner_id      uuid        NOT NULL,
            pet_id        uuid        NOT NULL,
            starts_at     timestamptz NOT NULL,
            ends_at       timestamptz NOT NULL,
            status        text        NOT NULL DEFAULT 'requested',
            pet_snapshot  jsonb       NOT NULL,
            cancel_reason text,
            cancelled_by  uuid,
            created_at    timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT bookings_host_fk FOREIGN KEY (host_id) REFERENCES hosts(id) ON DELETE RESTRICT,
            CONSTRAINT bookings_owner_fk FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE RESTRICT,
            CONSTRAINT bookings_pet_fk FOREIGN KEY (pet_id) REFERENCES pets(id) ON DELETE RESTRICT,
            CONSTRAINT bookings_cancelled_by_fk FOREIGN KEY (cancelled_by) REFERENCES users(id) ON DELETE SET NULL,

            CONSTRAINT bookings_period_positive CHECK (ends_at > starts_at),
            CONSTRAINT bookings_status_allowed CHECK (status IN ('requested', 'confirmed', 'declined', 'cancelled', 'expired')),
            CONSTRAINT bookings_cancelled_has_reason CHECK (status <> 'cancelled' OR cancel_reason IS NOT NULL)
        )
    """)

    # Ограничение исключения для пересечения броней
    # Один хост не может иметь две подтверждённые брони с пересечением дат
    op.execute("""
        ALTER TABLE bookings ADD CONSTRAINT bookings_no_overlap
            EXCLUDE USING gist (
                host_id WITH =,
                tstzrange(starts_at, ends_at, '[)') WITH &&
            ) WHERE (status = 'confirmed')
    """)


def downgrade() -> None:
    op.execute("DROP TABLE bookings")
    op.execute("DROP TABLE hosts")
    op.execute("DROP TABLE pets")
    op.execute("DROP TABLE users")
    op.execute("DROP EXTENSION IF EXISTS btree_gist")

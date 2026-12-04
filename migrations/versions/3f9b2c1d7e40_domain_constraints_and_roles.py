"""domain constraints and roles

Roles follow docs/api/resources.md: `user` and `moderator` instead of the
`visitor` / `admin` left from the coworking example. Invariants of the Hosts
and Members contexts (docs/domain/aggregates.md) that the first schema missed:
И-6 price > 0, И-7 district is given, И-8 a rejection has a reason; breed is
not blank.

Revision ID: 3f9b2c1d7e40
Revises: 1a1d24aa05f5
Create Date: 2026-12-04 10:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "3f9b2c1d7e40"
down_revision: str | Sequence[str] | None = "1a1d24aa05f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE users DROP CONSTRAINT users_role_allowed")
    op.execute("""
        UPDATE users
           SET role = CASE role WHEN 'admin' THEN 'moderator' ELSE 'user' END
    """)
    op.execute("ALTER TABLE users ALTER COLUMN role SET DEFAULT 'user'")
    op.execute("""
        ALTER TABLE users
            ADD CONSTRAINT users_role_allowed CHECK (role IN ('user', 'moderator'))
    """)

    op.execute("ALTER TABLE hosts DROP CONSTRAINT hosts_price_positive")
    op.execute("""
        ALTER TABLE hosts
            ADD CONSTRAINT hosts_price_positive CHECK (price_per_night > 0),
            ADD CONSTRAINT hosts_district_not_blank CHECK (length(trim(district)) > 0),
            ADD CONSTRAINT hosts_rejection_has_reason
                CHECK (status <> 'rejected' OR length(trim(coalesce(rejection_reason, ''))) > 0)
    """)
    op.execute("""
        ALTER TABLE pets
            ADD CONSTRAINT pets_breed_not_blank CHECK (length(trim(breed)) > 0)
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE pets DROP CONSTRAINT pets_breed_not_blank")
    op.execute("""
        ALTER TABLE hosts
            DROP CONSTRAINT hosts_rejection_has_reason,
            DROP CONSTRAINT hosts_district_not_blank,
            DROP CONSTRAINT hosts_price_positive
    """)
    op.execute("""
        ALTER TABLE hosts
            ADD CONSTRAINT hosts_price_positive CHECK (price_per_night >= 0)
    """)

    op.execute("ALTER TABLE users DROP CONSTRAINT users_role_allowed")
    op.execute("""
        UPDATE users
           SET role = CASE role WHEN 'moderator' THEN 'admin' ELSE 'visitor' END
    """)
    op.execute("ALTER TABLE users ALTER COLUMN role SET DEFAULT 'visitor'")
    op.execute("""
        ALTER TABLE users
            ADD CONSTRAINT users_role_allowed CHECK (role IN ('visitor', 'admin'))
    """)

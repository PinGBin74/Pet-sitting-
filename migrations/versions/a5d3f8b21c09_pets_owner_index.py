"""pets owner index

Query: "does the owner have any pet card" (postgres_pet_catalog._HAS_ANY,
AC-05.3). Without an index the owner who has no pets — exactly the case the
check exists for — costs a full scan of `pets`. The index also serves the
ON DELETE CASCADE of `pets_owner_fk`. Plans: docs/architecture/data-notes.md.

Revision ID: a5d3f8b21c09
Revises: f1063c7d8e95
Create Date: 2026-12-04 12:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a5d3f8b21c09"
down_revision: str | Sequence[str] | None = "f1063c7d8e95"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE INDEX pets_owner_idx ON pets (owner_id)")


def downgrade() -> None:
    op.execute("DROP INDEX pets_owner_idx")

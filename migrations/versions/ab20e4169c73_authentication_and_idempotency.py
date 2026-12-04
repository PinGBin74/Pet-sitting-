"""Authentication and idempotency on the existing booking schema.

Existing users are retained with NULL password hashes and cannot log in until
credentials are provisioned; no shared or plaintext password is introduced.

Revision ID: ab20e4169c73
Revises: a5d3f8b21c09
"""

from collections.abc import Sequence

from alembic import op

revision: str = "ab20e4169c73"
down_revision: str | Sequence[str] | None = "a5d3f8b21c09"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN password_hash text")
    op.execute("""
        ALTER TABLE bookings
            ADD COLUMN decided_at timestamptz,
            ADD COLUMN cancelled_at timestamptz,
            DROP CONSTRAINT bookings_cancelled_has_reason
    """)
    op.execute("""
        CREATE TABLE refresh_tokens (
            token_hash varchar(64) PRIMARY KEY,
            user_id uuid NOT NULL REFERENCES users(id),
            expires_at timestamptz NOT NULL,
            revoked boolean NOT NULL DEFAULT false
        )
    """)
    op.execute("CREATE INDEX ix_refresh_tokens_user_id ON refresh_tokens(user_id)")
    op.execute("""
        CREATE TABLE idempotency_keys (
            user_id uuid NOT NULL REFERENCES users(id),
            key varchar(200) NOT NULL,
            request_hash varchar(64) NOT NULL,
            response jsonb NOT NULL,
            location varchar(300) NOT NULL,
            PRIMARY KEY (user_id, key)
        )
    """)
    op.execute("""
        CREATE TABLE rate_limits (
            key varchar(300) PRIMARY KEY,
            window_start timestamptz NOT NULL,
            count integer NOT NULL
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE rate_limits")
    op.execute("DROP TABLE idempotency_keys")
    op.execute("DROP TABLE refresh_tokens")
    # The previous schema cannot represent a cancellation without a reason.
    op.execute("""
        UPDATE bookings SET cancel_reason = ''
         WHERE status = 'cancelled' AND cancel_reason IS NULL
    """)
    op.execute("""
        ALTER TABLE bookings
            DROP COLUMN cancelled_at,
            DROP COLUMN decided_at,
            ADD CONSTRAINT bookings_cancelled_has_reason
                CHECK (status <> 'cancelled' OR cancel_reason IS NOT NULL)
    """)
    op.execute("ALTER TABLE users DROP COLUMN password_hash")

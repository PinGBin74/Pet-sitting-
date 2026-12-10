import re
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from booking.storage import build_engine


def _config(database_url: str) -> Config:
    project_root = Path(__file__).resolve().parents[2]
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("script_location", str(project_root / "migrations"))
    # asyncpg, not psycopg: the project uses asyncpg everywhere
    config.set_main_option(
        "sqlalchemy.url",
        database_url.replace("postgresql://", "postgresql+asyncpg://"),
    )
    return config


def test_upgrade_downgrade_upgrade(empty_database_url: str) -> None:
    """The cycle is repeated three times: some errors appear only on the second run.

    It drops every table and the btree_gist extension, so it gets a database of its
    own: on the shared one it broke tests running next to it (docs/testing/flaky.md).
    """
    url = empty_database_url
    config = _config(url)
    head = ScriptDirectory.from_config(config).get_current_head()
    expected_tables = {"users", "hosts", "pets", "bookings", "refresh_tokens", "idempotency_keys"}
    engine = build_engine(url)

    def assert_committed(upgraded: bool) -> None:
        # A separate connection must see the DDL and revision after the command
        # returns. Running upgrade/downgrade without errors alone misses rollback.
        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            revision = MigrationContext.configure(connection).get_current_revision()
        if upgraded:
            assert expected_tables <= tables
            assert revision == head
        else:
            assert expected_tables.isdisjoint(tables)
            assert revision is None

    try:
        for _ in range(3):
            command.upgrade(config, "head")
            assert_committed(upgraded=True)
            command.downgrade(config, "base")
            assert_committed(upgraded=False)

        command.upgrade(config, "head")
        assert_committed(upgraded=True)
    finally:
        engine.dispose()


def test_every_migration_has_a_downgrade() -> None:
    """A migration without a rollback is a migration that cannot be undone."""
    versions = Path(__file__).resolve().parents[2] / "migrations" / "versions"
    for path in versions.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        body = re.search(r"def downgrade\(\) -> None:(.*?)(?=\ndef |\Z)", text, re.S)
        assert body, f"{path.name}: no downgrade function"
        assert not re.search(r"^\s*pass\s*(?:#.*)?$", body.group(1), re.M), (
            f"{path.name}: downgrade is empty"
        )

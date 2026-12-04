import re
from pathlib import Path

from alembic import command
from alembic.config import Config


def _config(database_url: str) -> Config:
    project_root = Path(__file__).resolve().parent.parent
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("script_location", str(project_root / "migrations"))
    # asyncpg, not psycopg: the project uses asyncpg everywhere
    config.set_main_option(
        "sqlalchemy.url",
        database_url.replace("postgresql://", "postgresql+asyncpg://"),
    )
    return config


def test_upgrade_downgrade_upgrade(postgres_container) -> None:
    """The cycle is repeated three times: some errors appear only on the second run."""
    config = _config(postgres_container.get_connection_url())

    for _ in range(3):
        command.upgrade(config, "head")
        command.downgrade(config, "base")

    command.upgrade(config, "head")


def test_every_migration_has_a_downgrade() -> None:
    """A migration without a rollback is a migration that cannot be undone."""
    versions = Path(__file__).resolve().parent.parent / "migrations" / "versions"
    for path in versions.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        body = re.search(r"def downgrade\(\) -> None:(.*?)(?=\ndef |\Z)", text, re.S)
        assert body, f"{path.name}: no downgrade function"
        assert not re.search(r"^\s*pass\s*(?:#.*)?$", body.group(1), re.M), (
            f"{path.name}: downgrade is empty"
        )

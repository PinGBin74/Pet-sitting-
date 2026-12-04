"""Apply immutable, versioned SQL migrations: ``python -m booking.migrate``.

Production PostgreSQL follows the existing Alembic chain. The packaged SQL is
only a lightweight SQLite test schema, preserving its checksum history.
"""

import hashlib
from importlib.resources import files
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import Engine

from booking.config import get_settings
from booking.storage import build_engine


def migrate(engine: Engine) -> None:
    """Apply each migration atomically, recording its version and checksum."""
    if engine.dialect.name == "postgresql":
        root = Path(__file__).resolve().parents[2]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "migrations"))
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(647126842)"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        return
    with engine.connect() as connection:
        if engine.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            connection.begin()
        try:
            connection.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(version VARCHAR(20) PRIMARY KEY, checksum VARCHAR(64) NOT NULL)"
            )
            migrations = files("booking").joinpath("migrations")
            for path in sorted(migrations.iterdir(), key=lambda item: item.name):
                if not path.name.endswith(".sql"):
                    continue
                version = path.name.split("_", 1)[0]
                source = path.read_text(encoding="utf-8")
                checksum = hashlib.sha256(source.encode()).hexdigest()
                previous = connection.execute(
                    text("SELECT checksum FROM schema_migrations WHERE version = :version"),
                    {"version": version},
                ).scalar_one_or_none()
                if previous is not None:
                    if previous != checksum:
                        raise RuntimeError(f"Applied migration {version} was modified")
                    continue
                for statement in source.split(";"):
                    if statement.strip():
                        connection.exec_driver_sql(statement)
                connection.execute(
                    text("INSERT INTO schema_migrations (version, checksum) VALUES (:v, :c)"),
                    {"v": version, "c": checksum},
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def main() -> None:
    engine = build_engine(str(get_settings().database_url))
    try:
        migrate(engine)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()

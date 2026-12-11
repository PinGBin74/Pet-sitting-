"""Persistence constraints and versioned migrations on the lightweight test database."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from booking.migrate import migrate
from booking.storage import (
    Base,
    IdempotencyRow,
    RefreshTokenRow,
    UserRow,
    build_engine,
)


def test_migration_creates_schema_and_is_repeatable(tmp_path: Path) -> None:
    engine = build_engine(f"sqlite:///{tmp_path / 'database.db'}")
    migrate(engine)
    migrate(engine)
    assert set(Base.metadata.tables) <= set(inspect(engine).get_table_names())
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT version FROM schema_migrations")
        ).scalars().all() == ["0001", "0002", "0003"]
    engine.dispose()


def test_credentials_and_refresh_survive_reopening_database(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'database.db'}"
    engine = build_engine(url)
    migrate(engine)
    user_id = str(uuid4())
    expiry = datetime.now(UTC) + timedelta(days=7)
    with Session(engine) as session:
        session.add(
            UserRow(
                id=user_id,
                email="owner@example.org",
                display_name="Owner",
                password_hash="$argon2id$test",
            )
        )
        session.commit()
        session.add(RefreshTokenRow(token_hash="digest", user_id=user_id, expires_at=expiry))
        session.commit()
    engine.dispose()
    reopened = build_engine(url)
    with Session(reopened) as session:
        user = session.get(UserRow, user_id)
        token = session.get(RefreshTokenRow, "digest")
        assert user is not None and user.password_hash == "$argon2id$test"
        assert token is not None and token.expires_at == expiry
        assert token.expires_at.tzinfo is UTC
    reopened.dispose()


def test_user_email_and_idempotency_scope_are_database_constraints() -> None:
    engine = build_engine("sqlite://")
    Base.metadata.create_all(engine)
    user_id = str(uuid4())
    with Session(engine) as session:
        session.add(
            UserRow(
                id=user_id,
                email="owner@example.org",
                display_name="Owner",
                password_hash="$argon2id$test",
            )
        )
        session.commit()
        session.add(
            UserRow(
                email="owner@example.org", display_name="Duplicate", password_hash="$argon2id$other"
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        session.add(
            IdempotencyRow(
                user_id=user_id,
                key="same",
                request_hash="hash",
                response={"id": "booking"},
                location="/v1/bookings/booking",
            )
        )
        session.commit()
        assert session.scalar(select(IdempotencyRow)).response == {"id": "booking"}
        session.add(
            IdempotencyRow(
                user_id="absent",
                key="same",
                request_hash="hash",
                response={},
                location="/v1/bookings/booking",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
    engine.dispose()


def test_failed_migration_rolls_back_version_and_schema(tmp_path: Path) -> None:
    engine = build_engine(f"sqlite:///{tmp_path / 'database.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE pets (conflicting INTEGER)")
    from sqlalchemy.exc import OperationalError

    with pytest.raises(OperationalError):
        migrate(engine)
    assert "users" not in inspect(engine).get_table_names()
    assert "schema_migrations" not in inspect(engine).get_table_names()
    engine.dispose()


def test_migration_schema_supports_all_orm_tables(tmp_path: Path) -> None:
    engine = build_engine(f"sqlite:///{tmp_path / 'database.db'}")
    migrate(engine)
    inspector = inspect(engine)
    for table in Base.metadata.sorted_tables:
        actual = {column["name"] for column in inspector.get_columns(table.name)}
        assert actual == set(table.columns.keys())
    engine.dispose()


def test_migration_refuses_changed_applied_script(tmp_path: Path) -> None:
    engine = build_engine(f"sqlite:///{tmp_path / 'database.db'}")
    migrate(engine)
    with engine.begin() as connection:
        connection.execute(text("UPDATE schema_migrations SET checksum = 'changed'"))
    with pytest.raises(RuntimeError, match="Applied migration 0001 was modified"):
        migrate(engine)
    assert "users" in inspect(engine).get_table_names()
    engine.dispose()

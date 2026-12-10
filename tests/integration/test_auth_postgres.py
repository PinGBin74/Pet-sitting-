"""Optional PostgreSQL regression for cross-client limiter lock ordering."""

import hashlib
import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session
from starlette.requests import Request

from booking.api.auth import rate_limit
from booking.migrate import migrate
from booking.storage import RateLimitRow, build_engine


@pytest.fixture
def auth_postgres_engine() -> Iterator[Engine]:
    url = os.environ.get("PETSITTING_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PETSITTING_TEST_DATABASE_URL is not configured")
    admin = build_engine(url)
    schema = f"petsitting_auth_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema},public"})
    try:
        migrate(engine)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()


def test_expired_limiter_cleanup_does_not_deadlock_other_clients(
    auth_postgres_engine: Engine,
) -> None:
    addresses = ("first-client", "second-client")
    expired = datetime.now(UTC) - timedelta(seconds=70)
    with Session(auth_postgres_engine) as session:
        session.add_all(
            RateLimitRow(
                key=f"auth:token:{hashlib.sha256(address.encode()).hexdigest()}",
                window_start=expired,
                count=10,
            )
            for address in addresses
        )
        session.commit()
    both_rows_locked = Barrier(2)

    @event.listens_for(auth_postgres_engine, "after_cursor_execute")
    def synchronize_upserts(connection, cursor, statement, parameters, context, many):  # type: ignore[no-untyped-def]
        if statement.startswith("INSERT INTO rate_limits"):
            both_rows_locked.wait(timeout=10)

    limiter = rate_limit("auth:token", 10, 60)

    def issue(address: str) -> None:
        request = Request({"type": "http", "client": (address, 1234)})
        with Session(auth_postgres_engine) as session:
            limiter(request, session)

    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(issue, addresses))


def test_logout_revokes_refresh_rotated_while_logout_waits(
    auth_postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from threading import Event

    from fastapi.testclient import TestClient

    from booking.api import auth
    from booking.app import create_app
    from booking.config import Settings

    settings = Settings(
        database_url="postgresql://test:test@localhost/test",
        jwt_secret="test signing key of at least thirty-two characters",
    )
    app = create_app(settings, engine=auth_postgres_engine)
    refresh_client = TestClient(app, base_url="https://testserver")
    registered = refresh_client.post(
        "/v1/users",
        json={
            "email": "refresh@example.com",
            "display_name": "User",
            "password": "eight123",
        },
    )
    assert registered.status_code == 201
    logged_in = refresh_client.post(
        "/v1/auth/token",
        json={
            "email": "refresh@example.com",
            "password": "eight123",
        },
    )
    assert logged_in.status_code == 200
    access = logged_in.json()["access_token"]
    refresh_has_user_lock = Event()
    logout_attempts_user_lock = Event()
    original_issue = auth._issue_session

    def issue_with_barrier(*args, **kwargs):  # type: ignore[no-untyped-def]
        refresh_has_user_lock.set()
        assert logout_attempts_user_lock.wait(timeout=10)
        return original_issue(*args, **kwargs)

    monkeypatch.setattr(auth, "_issue_session", issue_with_barrier)

    @event.listens_for(auth_postgres_engine, "before_cursor_execute")
    def detect_logout_lock(connection, cursor, statement, parameters, context, many):  # type: ignore[no-untyped-def]
        if statement.startswith("SELECT users.id \nFROM users") and "FOR UPDATE" in statement:
            logout_attempts_user_lock.set()

    logout_client = TestClient(app, base_url="https://testserver")
    with ThreadPoolExecutor(max_workers=2) as executor:
        refreshing = executor.submit(refresh_client.post, "/v1/auth/refresh")
        assert refresh_has_user_lock.wait(timeout=10)
        logging_out = executor.submit(
            logout_client.post,
            "/v1/auth/logout",
            headers={"Authorization": f"Bearer {access}"},
        )
        assert refreshing.result(timeout=15).status_code == 200
        assert logging_out.result(timeout=15).status_code == 204
    assert refresh_client.post("/v1/auth/refresh").status_code == 401

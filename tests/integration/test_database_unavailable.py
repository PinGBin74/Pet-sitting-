"""The database is the one essential dependency: without it the service refuses clearly.

ЛР 6А, check «база остановлена»: 503 with Retry-After, not 500 with a trace. Every
connection attempt fails the way psycopg fails after `docker compose stop db`;
a real closed port would do the same, but on Windows a refusal takes seconds.
"""

from collections.abc import Iterator
from datetime import date, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine

from booking.app import create_app
from booking.config import Settings
from booking.storage import build_engine
from tests.conftest import TEST_BROKER_URL, TEST_CACHE_URL


def _refuse() -> psycopg.Connection:
    raise psycopg.OperationalError(
        'connection to server at "10.0.0.9", port 5432 failed: Connection refused'
    )


@pytest.fixture
def stopped_database() -> Iterator[Engine]:
    engine = create_engine("postgresql+psycopg://nobody:nobody@10.0.0.9/gone", creator=_refuse)
    yield engine
    engine.dispose()


@pytest.fixture
def client(stopped_database: Engine) -> Iterator[TestClient]:
    settings = Settings(
        database_url="postgresql://test:test@localhost/test",
        broker_url=TEST_BROKER_URL,
        cache_url=TEST_CACHE_URL,
        create_pool_on_startup=False,
    )
    with TestClient(create_app(settings, engine=stopped_database)) as test_client:
        yield test_client


def test_search_without_database_is_503_with_retry_after(client: TestClient) -> None:
    check_in = date.today() + timedelta(days=7)
    response = client.get(
        "/v1/hosts",
        params={
            "district": "Центральный",
            "check_in": str(check_in),
            "check_out": str(check_in + timedelta(days=1)),
        },
    )

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"] == "Service Unavailable"


def test_503_does_not_leak_the_database_address(client: TestClient) -> None:
    response = client.post(
        "/v1/auth/token", json={"email": "owner@example.org", "password": "long enough password"}
    )

    assert response.status_code == 503
    assert "10.0.0.9" not in response.text
    assert "nobody" not in response.text


def test_health_does_not_depend_on_the_database(client: TestClient) -> None:
    assert client.get("/health").status_code == 200


def test_query_fault_stays_a_500_not_a_503() -> None:
    """A missing table is a defect: answering 503 would invite clients to retry it."""
    engine = build_engine("sqlite://")  # no tables: SQLite raises OperationalError
    settings = Settings(
        database_url="postgresql://test:test@localhost/test",
        broker_url=TEST_BROKER_URL,
        cache_url=TEST_CACHE_URL,
        create_pool_on_startup=False,
    )
    try:
        with TestClient(create_app(settings, engine=engine)) as client:
            response = client.post(
                "/v1/auth/token",
                json={"email": "owner@example.org", "password": "long enough password"},
            )
        assert response.status_code == 500
        assert "Retry-After" not in response.headers
    finally:
        engine.dispose()

"""Security headers, cross-origin rules and the closed API description (NFR-02, ЛР 4Б)."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from booking.api.headers import SECURITY_HEADERS
from booking.app import create_app
from booking.config import Settings
from tests.conftest import TEST_DATABASE_URL

ALLOWED = "http://localhost:5173"


def make_settings(**values: object) -> Settings:
    values.setdefault("database_url", TEST_DATABASE_URL)
    values.setdefault("create_pool_on_startup", False)
    values.setdefault("log_level", "warning")
    values.setdefault("jwt_secret", "test signing key of at least thirty-two characters")
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


@pytest.fixture
def failing_client() -> Iterator[TestClient]:
    app: FastAPI = create_app(make_settings(environment="test"))

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/health"), ("GET", "/version"), ("GET", "/no-such-path"), ("POST", "/v1/bookings")],
    ids=["ok", "ok with settings", "404", "422 from body validation"],
)
def test_every_response_carries_security_headers(
    client: TestClient, method: str, path: str
) -> None:
    response = client.request(method, path, json={})

    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value


def test_unhandled_error_response_also_carries_security_headers(
    failing_client: TestClient,
) -> None:
    response = failing_client.get("/boom")

    assert response.status_code == 500
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"


def test_listed_origin_gets_cors_answer_to_preflight(client: TestClient) -> None:
    response = client.options(
        "/v1/bookings",
        headers={
            "Origin": ALLOWED,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Idempotency-Key",
        },
    )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == ALLOWED
    assert response.headers["Access-Control-Allow-Credentials"] == "true"
    assert response.headers["X-Frame-Options"] == "DENY"


@pytest.mark.parametrize(
    ("origin", "method"),
    [("https://evil.example", "POST"), (ALLOWED, "DELETE")],
    ids=["unlisted origin", "method absent from the contract"],
)
def test_preflight_is_refused(client: TestClient, origin: str, method: str) -> None:
    response = client.options(
        "/v1/bookings",
        headers={"Origin": origin, "Access-Control-Request-Method": method},
    )

    assert response.status_code == 400
    assert response.headers.get("Access-Control-Allow-Origin") != "*"


def test_unlisted_origin_gets_no_cors_permission_on_plain_request(client: TestClient) -> None:
    response = client.get("/health", headers={"Origin": "https://evil.example"})

    assert "Access-Control-Allow-Origin" not in response.headers


@pytest.mark.parametrize(
    "origins",
    [["*"], ["localhost:5173"], [ALLOWED, "*"]],
    ids=["wildcard", "no scheme", "wildcard among others"],
)
def test_settings_reject_wildcard_or_bare_origins(origins: list[str]) -> None:
    with pytest.raises(ValidationError, match="cors_allowed_origins"):
        make_settings(cors_allowed_origins=origins)


@pytest.mark.parametrize(
    ("environment", "open_"),
    [("development", True), ("test", False), ("production", False)],
)
def test_api_description_is_open_in_development_only(environment: str, open_: bool) -> None:
    with TestClient(create_app(make_settings(environment=environment))) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert (client.get(path).status_code == 200) is open_, path

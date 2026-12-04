"""One safe problem format for all failures, including middleware failures."""

import io
from uuid import uuid4

from fastapi.testclient import TestClient

from booking.app import create_app
from booking.logging import configure_logging
from booking.storage import build_engine


def test_unknown_resource_is_problem() -> None:
    response = TestClient(create_app()).get("/missing", headers={"X-Request-ID": "problem-test"})
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["request_id"] == "problem-test"
    assert response.json()["type"]
    assert response.json()["status"] == 404


def test_unhandled_failure_hides_details() -> None:
    app = create_app()

    @app.get("/broken")
    def broken() -> None:
        raise RuntimeError("database password: private")

    response = TestClient(app).get("/broken")
    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    assert "private" not in response.text


def test_validation_never_echoes_secrets() -> None:
    response = TestClient(create_app()).post(
        "/v1/users", json={"email": "bad", "password": "private"}
    )
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["errors"]
    assert "private" not in response.text


def test_database_failure_does_not_log_credentials_or_personal_data() -> None:
    engine = build_engine("sqlite://")  # intentionally missing migrations
    stream = io.StringIO()
    app = create_app(engine=engine)
    configure_logging("info", stream)
    password = uuid4().hex
    try:
        with TestClient(app) as client:
            response = client.post(
                "/v1/users",
                json={
                    "email": "private-account@example.org",
                    "display_name": "Private Name",
                    "password": password,
                },
            )
        assert response.status_code == 500
        logs = stream.getvalue()
        assert "private-account@example.org" not in logs
        assert password not in logs
        assert "$argon2id$" not in logs
        assert "Private Name" not in logs
    finally:
        engine.dispose()

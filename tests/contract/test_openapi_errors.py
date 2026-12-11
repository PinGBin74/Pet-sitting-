"""Validation errors must satisfy ValidationProblem, without exposing inputs."""

from fastapi.testclient import TestClient

from booking.app import create_app
from tests.contract_helpers import validate_response


def test_validation_error_has_field_and_message() -> None:
    with TestClient(create_app()) as client:
        response = client.post("/v1/users", json={"email": "invalid", "password": "short"})
    assert response.status_code == 422
    validate_response(response, "post", "/v1/users")
    assert all("message" in item for item in response.json()["errors"])
    assert "short" not in response.text


def test_unreadable_body_is_a_validation_error_not_400() -> None:
    """schemathesis sent bytes that are not JSON; the framework answered an undocumented 400."""
    with TestClient(create_app()) as client:
        response = client.post(
            "/v1/users",
            content=b"\x1c\xff9\xfe",
            headers={"Content-Type": "application/json"},
        )
    assert response.status_code == 422
    validate_response(response, "post", "/v1/users")
    assert response.json()["errors"] == [{"field": "body", "message": "Body is not valid JSON"}]

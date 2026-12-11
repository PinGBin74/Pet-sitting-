"""Auth responses are checked against the unchanged, agreed OpenAPI document."""

from fastapi.testclient import TestClient

from tests.contract_helpers import validate_response
from tests.integration.test_auth import PASSWORD, register
from tests.integration.test_auth import auth_client as auth_client


def test_registration_and_session_lifecycle_follow_openapi(auth_client: TestClient) -> None:
    registration = auth_client.post(
        "/v1/users",
        json={"email": "openapi@example.com", "display_name": "OpenAPI", "password": PASSWORD},
    )
    assert registration.status_code == 201
    validate_response(registration, "post", "/v1/users")
    token = auth_client.post(
        "/v1/auth/token", json={"email": "openapi@example.com", "password": PASSWORD}
    )
    assert token.status_code == 200
    validate_response(token, "post", "/v1/auth/token")
    refreshed = auth_client.post("/v1/auth/refresh")
    assert refreshed.status_code == 200
    validate_response(refreshed, "post", "/v1/auth/refresh")
    logout = auth_client.post(
        "/v1/auth/logout", headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"}
    )
    assert logout.status_code == 204
    validate_response(logout, "post", "/v1/auth/logout")
    expired_session = auth_client.post("/v1/auth/refresh")
    assert expired_session.status_code == 401
    validate_response(expired_session, "post", "/v1/auth/refresh")


def test_invalid_authentication_responses_follow_openapi(auth_client: TestClient) -> None:
    register(auth_client)
    duplicate = auth_client.post(
        "/v1/users",
        json={"email": "owner@example.com", "display_name": "Owner", "password": PASSWORD},
    )
    assert duplicate.status_code == 409
    validate_response(duplicate, "post", "/v1/users")
    invalid = auth_client.post(
        "/v1/auth/token", json={"email": "owner@example.com", "password": "wrong"}
    )
    assert invalid.status_code == 401
    validate_response(invalid, "post", "/v1/auth/token")
    missing = auth_client.post("/v1/auth/logout")
    assert missing.status_code == 401
    validate_response(missing, "post", "/v1/auth/logout")


def test_authentication_validation_response_follows_openapi(auth_client: TestClient) -> None:
    invalid = auth_client.post(
        "/v1/users",
        json={"email": "owner@example.com", "display_name": "Owner", "password": "short"},
    )
    assert invalid.status_code == 422
    validate_response(invalid, "post", "/v1/users")

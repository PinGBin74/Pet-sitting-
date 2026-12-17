"""Authentication acceptance, token boundaries, refresh replay and rate limiting."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from pathlib import Path
from uuid import uuid4

import jwt
import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from booking.app import create_app
from booking.config import Settings
from booking.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from booking.storage import Base, RefreshTokenRow, UserRow, build_engine

SECRET = "test signing key of at least thirty-two characters"
PASSWORD = "eight123"
CONTRACT = yaml.safe_load(
    (Path(__file__).resolve().parents[2] / "docs/api/openapi.yaml").read_text(encoding="utf-8")
)


@pytest.fixture
def auth_client() -> Iterator[TestClient]:
    engine = build_engine("sqlite://")
    Base.metadata.create_all(engine)
    settings = Settings(database_url="postgresql://test:test@localhost/test", jwt_secret=SECRET)
    try:
        with TestClient(
            create_app(settings, engine=engine), base_url="https://testserver"
        ) as client:
            yield client
    finally:
        engine.dispose()


def register(client: TestClient, email: str = "owner@example.com") -> str:
    response = client.post(
        "/v1/users",
        json={
            "email": email,
            "display_name": "Owner",
            "password": PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    assert response.headers["location"].startswith("/v1/users/")
    assert "password" not in response.text
    return response.json()["id"]


def login(client: TestClient, email: str = "owner@example.com") -> str:
    response = client.post("/v1/auth/token", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    assert response.json()["token_type"] == "bearer"
    assert response.json()["expires_in"] == 900
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "secure" in response.headers["set-cookie"].lower()
    assert "samesite=strict" in response.headers["set-cookie"].lower()
    return response.json()["access_token"]


def test_argon2id_password_and_access_token_boundaries() -> None:
    password_hash = hash_password(PASSWORD)
    assert password_hash.startswith("$argon2id$")
    assert verify_password(PASSWORD, password_hash)
    assert not verify_password("wrong", password_hash)
    token = create_access_token(str(uuid4()), "user", SECRET)
    claims = decode_access_token(token, SECRET)
    assert claims["typ"] == "access"
    assert claims["exp"] - claims["iat"] == 900
    assert jwt.get_unverified_header(token)["alg"] == "HS256"


@pytest.mark.parametrize("mutation", ["expired", "wrong_type", "wrong_algorithm", "missing_exp"])
def test_reject_invalid_access_tokens(mutation: str) -> None:
    claims = {
        "sub": str(uuid4()),
        "role": "user",
        "typ": "access",
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(minutes=15),
        "jti": str(uuid4()),
    }
    algorithm = "HS256"
    if mutation == "expired":
        claims["exp"] = datetime.now(UTC) - timedelta(seconds=1)
    elif mutation == "wrong_type":
        claims["typ"] = "refresh"
    elif mutation == "wrong_algorithm":
        algorithm = "HS384"
    else:
        claims.pop("exp")
    token = jwt.encode(claims, SECRET, algorithm=algorithm)
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token, SECRET)


def test_registration_password_boundary_duplicates_and_role_injection(
    auth_client: TestClient,
) -> None:
    register(auth_client)
    response = auth_client.post(
        "/v1/users",
        json={
            "email": "OWNER@example.com",
            "display_name": "Other",
            "password": PASSWORD,
        },
    )
    assert response.status_code == 409
    assert response.json()["type"] == "https://petsitting.example/problems/email-taken"
    for extra in ({"role": "moderator"}, {"owner_id": str(uuid4())}, {"password": "seven12"}):
        body = {"email": "other@example.com", "display_name": "Other", "password": PASSWORD}
        response = auth_client.post("/v1/users", json=body | extra)
        assert response.status_code == 422


def test_login_failure_has_same_message_for_unknown_email(auth_client: TestClient) -> None:
    register(auth_client)
    wrong = auth_client.post(
        "/v1/auth/token", json={"email": "owner@example.com", "password": "wrong"}
    )
    unknown = auth_client.post(
        "/v1/auth/token", json={"email": "missing@example.com", "password": "wrong"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]
    assert wrong.json()["type"] == unknown.json()["type"]
    assert wrong.json()["type"] == "https://petsitting.example/problems/invalid-credentials"


def test_refresh_rotation_replay_and_logout(auth_client: TestClient) -> None:
    register(auth_client)
    token = login(auth_client)
    old_refresh = auth_client.cookies.get("refresh_token")
    assert old_refresh
    refreshed = auth_client.post("/v1/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert auth_client.cookies.get("refresh_token") != old_refresh
    with auth_client.app.state.engine.connect() as connection:
        rows = connection.execute(select(RefreshTokenRow.token_hash)).scalars().all()
    assert old_refresh not in rows
    replay = auth_client.post(
        "/v1/auth/refresh", headers={"Cookie": f"refresh_token={old_refresh}"}
    )
    assert replay.status_code == 401
    assert replay.json()["type"] == "https://petsitting.example/problems/invalid-refresh-token"
    logout = auth_client.post("/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert logout.status_code == 204
    assert auth_client.post("/v1/auth/refresh").status_code == 401


def test_token_issue_rate_limit_survives_new_client(auth_client: TestClient) -> None:
    for _ in range(5):
        response = auth_client.post(
            "/v1/auth/token", json={"email": "none@example.com", "password": "wrong"}
        )
        assert response.status_code == 401
    restarted = TestClient(
        create_app(auth_client.app.state.settings, engine=auth_client.app.state.engine),
        base_url="https://testserver",
    )
    response = restarted.post(
        "/v1/auth/token", json={"email": "none@example.com", "password": "wrong"}
    )
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


@pytest.mark.parametrize("field", ["password", "display_name"])
def test_registration_rejects_contract_maximum_plus_one(
    auth_client: TestClient, field: str
) -> None:
    maximum = CONTRACT["components"]["schemas"]["UserCreate"]["properties"][field]["maxLength"]
    body = {"email": "boundary@example.com", "display_name": "Boundary", "password": PASSWORD}
    response = auth_client.post("/v1/users", json=body | {field: "x" * (maximum + 1)})
    assert response.status_code == 422


@pytest.mark.parametrize("field", ["password", "display_name"])
def test_registration_accepts_contract_maximum(auth_client: TestClient, field: str) -> None:
    maximum = CONTRACT["components"]["schemas"]["UserCreate"]["properties"][field]["maxLength"]
    body = {"email": "boundary@example.com", "display_name": "Boundary", "password": PASSWORD}
    response = auth_client.post("/v1/users", json=body | {field: "x" * maximum})
    assert response.status_code == 201


@pytest.mark.parametrize("password", ["", "x" * 1025])
def test_credentials_schema_allows_any_password_string(
    auth_client: TestClient, password: str
) -> None:
    register(auth_client)
    response = auth_client.post(
        "/v1/auth/token", json={"email": "owner@example.com", "password": password}
    )
    assert response.status_code == 401  # valid request; credentials do not match


def test_refresh_cookie_path_matches_contract_for_issue_rotation_and_logout(
    auth_client: TestClient,
) -> None:
    register(auth_client)
    expected = SimpleCookie(CONTRACT["components"]["headers"]["RefreshCookie"]["example"])
    expected_path = expected["refresh_token"]["path"]
    issued = auth_client.post(
        "/v1/auth/token", json={"email": "owner@example.com", "password": PASSWORD}
    )
    assert issued.status_code == 200
    assert SimpleCookie(issued.headers["set-cookie"])["refresh_token"]["path"] == expected_path
    rotated = auth_client.post("/v1/auth/refresh")
    assert rotated.status_code == 200
    assert SimpleCookie(rotated.headers["set-cookie"])["refresh_token"]["path"] == expected_path
    logout = auth_client.post(
        "/v1/auth/logout", headers={"Authorization": f"Bearer {rotated.json()['access_token']}"}
    )
    assert logout.status_code == 204
    cookie = SimpleCookie(logout.headers["set-cookie"])["refresh_token"]
    assert cookie["path"] == expected_path
    assert cookie["max-age"] == "0"


def test_password_never_stored_in_plaintext(auth_client: TestClient) -> None:
    register(auth_client)
    with auth_client.app.state.engine.connect() as connection:
        stored = connection.execute(select(UserRow.password_hash)).scalar_one()
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


def test_protected_endpoint_rejects_missing_expired_and_refresh_type(
    auth_client: TestClient,
) -> None:
    user_id = register(auth_client)
    assert auth_client.post("/v1/auth/logout").status_code == 401
    now = datetime.now(UTC)
    for expiry, kind in (
        (now - timedelta(seconds=1), "access"),
        (now + timedelta(minutes=15), "refresh"),
    ):
        token = jwt.encode(
            {
                "sub": user_id,
                "iat": now - timedelta(seconds=2),
                "exp": expiry,
                "jti": str(uuid4()),
                "typ": kind,
            },
            SECRET,
            algorithm="HS256",
        )
        response = auth_client.post("/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401


def test_password_whitespace_is_preserved(auth_client: TestClient) -> None:
    password = " space preserved "
    response = auth_client.post(
        "/v1/users",
        json={
            "email": "spaces@example.com",
            "display_name": "Spaces",
            "password": password,
        },
    )
    assert response.status_code == 201
    assert (
        auth_client.post(
            "/v1/auth/token",
            json={
                "email": "spaces@example.com",
                "password": password,
            },
        ).status_code
        == 200
    )
    assert (
        auth_client.post(
            "/v1/auth/token",
            json={
                "email": "spaces@example.com",
                "password": password.strip(),
            },
        ).status_code
        == 401
    )


def test_expired_refresh_cannot_issue_access(auth_client: TestClient) -> None:
    register(auth_client)
    login(auth_client)
    with Session(auth_client.app.state.engine) as session:
        session.execute(
            update(RefreshTokenRow).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        session.commit()
    assert auth_client.post("/v1/auth/refresh").status_code == 401


def test_logout_does_not_revoke_another_user(auth_client: TestClient) -> None:
    register(auth_client)
    first_access = login(auth_client)
    other = TestClient(auth_client.app, base_url="https://testserver")
    register(other, "other@example.com")
    login(other, "other@example.com")
    assert (
        auth_client.post(
            "/v1/auth/logout", headers={"Authorization": f"Bearer {first_access}"}
        ).status_code
        == 204
    )
    assert other.post("/v1/auth/refresh").status_code == 200


@pytest.mark.parametrize(
    "kind",
    [
        "header_type",
        "missing_header_type",
        "unsigned",
        "overlong",
        "string_exp",
        "list_exp",
        "object_exp",
        "long_lifetime",
        "bad_subject",
    ],
)
def test_malformed_bearer_returns_401(auth_client: TestClient, kind: str) -> None:
    now = int(datetime.now(UTC).timestamp())
    claims = {
        "sub": str(uuid4()),
        "iat": now,
        "exp": now + 900,
        "jti": str(uuid4()),
        "typ": "access",
    }
    headers = {"typ": "JWT"}
    algorithm = "HS256"
    key = SECRET
    if kind == "header_type":
        headers["typ"] = "refresh"
    elif kind == "missing_header_type":
        headers["typ"] = None
    elif kind == "unsigned":
        algorithm = "none"
        key = None
    elif kind == "string_exp":
        claims["exp"] = "not-a-date"
    elif kind == "list_exp":
        claims["exp"] = []
    elif kind == "object_exp":
        claims["exp"] = {}
    elif kind == "long_lifetime":
        claims["exp"] = now + 901
    elif kind == "bad_subject":
        claims["sub"] = "not-a-uuid"
    token = (
        "x" * 4097
        if kind == "overlong"
        else jwt.encode(
            claims,
            key,
            algorithm=algorithm,
            headers=headers,
        )
    )
    response = auth_client.post("/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_signed_role_claim_cannot_grant_moderation(auth_client: TestClient) -> None:
    user_id = register(auth_client)
    token = create_access_token(user_id, "moderator", SECRET)
    response = auth_client.get(
        "/v1/host-verifications", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 403


def test_demoted_moderator_loses_permission_with_existing_bearer(auth_client: TestClient) -> None:
    user_id = register(auth_client)
    with Session(auth_client.app.state.engine) as session:
        session.execute(update(UserRow).where(UserRow.id == user_id).values(role="moderator"))
        session.commit()
    token = login(auth_client)
    headers = {"Authorization": f"Bearer {token}"}
    assert auth_client.get("/v1/host-verifications", headers=headers).status_code == 200
    with Session(auth_client.app.state.engine) as session:
        session.execute(update(UserRow).where(UserRow.id == user_id).values(role="user"))
        session.commit()
    assert auth_client.get("/v1/host-verifications", headers=headers).status_code == 403

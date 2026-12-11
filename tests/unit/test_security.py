"""Password hashing and access tokens as rules, without HTTP or a database (NFR-02, ADR-0004).

The integration tests check that a bad token becomes 401; here each rule of
`decode_access_token` is checked on its own, with boundary values.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from booking.security import (
    ACCESS_TTL,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

SECRET = "unit test signing key of at least thirty-two characters"
USER = str(uuid4())


def _token(claims: dict[str, object], *, header_typ: str = "JWT", secret: str = SECRET) -> str:
    now = int(datetime.now(UTC).timestamp())
    payload: dict[str, object] = {
        "sub": USER,
        "typ": "access",
        "iat": now,
        "exp": now + int(ACCESS_TTL.total_seconds()),
        "jti": str(uuid4()),
    }
    payload.update(claims)
    payload = {key: value for key, value in payload.items() if value is not None}
    return jwt.encode(payload, secret, algorithm="HS256", headers={"typ": header_typ})


# Passwords


def test_hash_is_argon2id_and_never_the_password() -> None:
    hashed = hash_password("eight123")
    assert hashed.startswith("$argon2id$")
    assert "eight123" not in hashed


def test_right_password_verifies_and_wrong_does_not() -> None:
    hashed = hash_password("eight123")
    assert verify_password("eight123", hashed)
    assert not verify_password("eight124", hashed)


def test_unknown_account_is_refused_after_the_same_work() -> None:
    """No hash: verified against a dummy hash, so the answer takes as long (NFR-02)."""
    assert not verify_password("eight123", None)


def test_damaged_hash_is_refused_not_raised() -> None:
    assert not verify_password("eight123", "not-a-hash")


# Access tokens: what is issued


def test_issued_token_round_trips_with_its_claims() -> None:
    claims = decode_access_token(create_access_token(USER, "user", SECRET), SECRET)
    assert claims["sub"] == USER
    assert claims["typ"] == "access"
    assert claims["roles"] == []


def test_only_the_moderator_role_is_carried() -> None:
    moderator = decode_access_token(create_access_token(USER, "moderator", SECRET), SECRET)
    other = decode_access_token(create_access_token(USER, "admin", SECRET), SECRET)
    assert moderator["roles"] == ["moderator"]
    assert other["roles"] == []


def test_issued_lifetime_is_exactly_fifteen_minutes() -> None:
    claims = decode_access_token(create_access_token(USER, "user", SECRET), SECRET)
    assert claims["exp"] - claims["iat"] == 15 * 60  # type: ignore[operator]


# Access tokens: what is refused


@pytest.mark.parametrize(
    ("token", "case"),
    [
        (_token({"typ": "refresh"}), "refresh token used as access"),
        (_token({}, header_typ="JWS"), "unexpected header type"),
        (_token({}, secret="another key of at least thirty-two characters!"), "foreign key"),
        (_token({"sub": "not-a-uuid"}), "subject is not a user id"),
        (_token({"jti": None}), "no token id"),
        (_token({"typ": None}), "no token kind"),
    ],
    ids=lambda value: value if isinstance(value, str) and " " in value else "",
)
def test_token_is_refused(token: str, case: str) -> None:
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token, SECRET)


def test_algorithm_none_is_refused() -> None:
    unsigned = jwt.encode(
        {"sub": USER, "typ": "access", "iat": 1, "exp": 2, "jti": "x"},
        key=None,
        algorithm="none",
        headers={"typ": "JWT"},
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(unsigned, SECRET)


def test_expired_token_is_refused() -> None:
    now = datetime.now(UTC)
    old = int((now - timedelta(minutes=20)).timestamp())
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(_token({"iat": old, "exp": old + 15 * 60}), SECRET)


# Boundary: lifetime of 15 minutes. Before, on and past the limit.
@pytest.mark.parametrize(
    ("lifetime", "accepted"),
    [
        (15 * 60 - 1, True),
        (15 * 60, True),
        (15 * 60 + 1, False),
        (0, False),
    ],
)
def test_lifetime_boundary(lifetime: int, accepted: bool) -> None:
    now = int(datetime.now(UTC).timestamp())
    token = _token({"iat": now, "exp": now + lifetime})
    if accepted:
        assert decode_access_token(token, SECRET)["sub"] == USER
    else:
        with pytest.raises(jwt.InvalidTokenError):
            decode_access_token(token, SECRET)


# Boundary: token length of 4096 characters.
def test_overlong_token_is_refused_before_parsing() -> None:
    with pytest.raises(jwt.InvalidTokenError, match="too long"):
        decode_access_token("a" * 4097, SECRET)


def test_token_of_the_maximum_length_is_parsed() -> None:
    """4096 characters pass the length rule and fail later, on the signature."""
    with pytest.raises(jwt.InvalidTokenError) as refused:
        decode_access_token("a" * 4096, SECRET)
    assert "too long" not in str(refused.value)

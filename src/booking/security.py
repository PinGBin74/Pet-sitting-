"""Password hashing and narrowly scoped, short lived access tokens (ADR-0004)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

ACCESS_TTL = timedelta(minutes=15)
REFRESH_TTL = timedelta(days=7)
_PASSWORDS = PasswordHasher(type=Type.ID)
# Exactly the same expensive verification is used for an unknown account.
_DUMMY_HASH = _PASSWORDS.hash(str(uuid4()))


def hash_password(password: str) -> str:
    return _PASSWORDS.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        verified = _PASSWORDS.verify(password_hash or _DUMMY_HASH, password)
        return verified and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: str, role: str, secret: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": user_id,
            "roles": ["moderator"] if role == "moderator" else [],
            "typ": "access",
            "iat": now,
            "exp": now + ACCESS_TTL,
            "jti": str(uuid4()),
        },
        secret,
        algorithm="HS256",
        headers={"typ": "JWT"},
    )


def decode_access_token(token: str, secret: str) -> dict[str, object]:
    if len(token) > 4096:
        raise jwt.InvalidTokenError("Token too long")
    if jwt.get_unverified_header(token).get("typ") != "JWT":
        raise jwt.InvalidTokenError("Invalid header type")
    claims = jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        options={"require": ["sub", "exp", "iat", "jti", "typ"]},
    )
    if claims["typ"] != "access":
        raise jwt.InvalidTokenError("Invalid token type")
    if (
        not isinstance(claims["exp"], int)
        or not isinstance(claims["iat"], int)
        or not 0 < claims["exp"] - claims["iat"] <= int(ACCESS_TTL.total_seconds())
    ):
        raise jwt.InvalidTokenError("Invalid token lifetime")
    try:
        UUID(claims["sub"])
    except (ValueError, TypeError, AttributeError) as error:
        raise jwt.InvalidTokenError("Invalid subject") from error
    return dict(claims)

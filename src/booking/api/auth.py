"""Registration, access tokens and one-use refresh sessions."""

import hashlib
import math
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, cast
from uuid import uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import Table, case, delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from booking.api.problems import ProblemError
from booking.security import (
    ACCESS_TTL,
    REFRESH_TTL,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from booking.storage import RateLimitRow, RefreshTokenRow, UserRow, get_session

router = APIRouter(tags=["auth"])
SessionDep = Annotated[Session, Depends(get_session)]
_BEARER = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_BEARER)]
TOKEN_ISSUE_LIMIT = (5, 60)
_COOKIE_PATH = "/v1/auth"
_INVALID_CREDENTIALS = "Invalid email or password"


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr = Field(max_length=254)
    display_name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=128, json_schema_extra={"writeOnly": True})

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Display name must not be blank")
        return value


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(json_schema_extra={"writeOnly": True})


class UserResponse(BaseModel):
    id: str
    email: str
    display_name: str
    role: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = int(ACCESS_TTL.total_seconds())


@dataclass(frozen=True, slots=True)
class CurrentUser:
    id: str
    role: str


def unauthorized(
    detail: str = "Invalid access token", problem: str = "unauthorized"
) -> HTTPException:
    return ProblemError(401, problem, detail, headers={"WWW-Authenticate": "Bearer"})


def optional_current_user(
    request: Request, session: SessionDep, credentials: Credentials
) -> CurrentUser | None:
    if credentials is None:
        if request.headers.get("authorization"):
            raise unauthorized()
        return None
    try:
        claims = decode_access_token(
            credentials.credentials, request.app.state.settings.jwt_secret.get_secret_value()
        )
    except jwt.InvalidTokenError:
        raise unauthorized() from None
    user = session.get(UserRow, str(claims["sub"]))
    if user is None:
        raise unauthorized()
    # The current database role decides moderation, including after a demotion.
    return CurrentUser(id=user.id, role=user.role)


def current_user(
    user: Annotated[CurrentUser | None, Depends(optional_current_user)],
) -> CurrentUser:
    if user is None:
        raise unauthorized("Authentication required")
    return user


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def rate_limit(scope: str, maximum: int, window_seconds: int) -> Callable[..., None]:
    """Atomic fixed window, shared by processes through the application database."""

    def check(request: Request, session: SessionDep) -> None:
        now = datetime.now(UTC)
        cutoff = now - timedelta(seconds=window_seconds)
        address = request.client.host if request.client else "unknown"
        key = f"{scope}:{hashlib.sha256(address.encode()).hexdigest()}"
        table = cast(Table, RateLimitRow.__table__)
        expired = table.c.window_start <= cutoff
        dialect = session.get_bind().dialect.name
        insert = pg_insert if dialect == "postgresql" else sqlite_insert
        statement = insert(table).values(key=key, window_start=now, count=1)
        upsert = statement.on_conflict_do_update(
            index_elements=[table.c.key],
            set_={
                "window_start": case((expired, now), else_=table.c.window_start),
                "count": case((expired, 1), else_=table.c.count + 1),
            },
        ).returning(table.c.count, table.c.window_start)
        count, start = session.execute(upsert).one()
        # Bound cleanup work and skip windows another request is currently resetting.
        # Deleting stale rows directly can deadlock: two clients each hold their
        # upserted row and then wait to delete the other's previously expired row.
        stale_keys = (
            select(RateLimitRow.key)
            .where(RateLimitRow.window_start < cutoff)
            .order_by(RateLimitRow.key)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        session.execute(delete(RateLimitRow).where(RateLimitRow.key.in_(stale_keys)))
        session.commit()
        if count > maximum:
            retry = max(
                1,
                math.ceil((_utc(start) + timedelta(seconds=window_seconds) - now).total_seconds()),
            )
            raise HTTPException(429, "Too many requests", headers={"Retry-After": str(retry)})

    return check


@router.post("/v1/users", status_code=201, response_model=UserResponse, operation_id="registerUser")
def register(body: Registration, response: Response, session: SessionDep) -> UserResponse:
    user = UserRow(
        id=str(uuid4()),
        email=str(body.email).lower(),
        display_name=body.display_name,
        password_hash=hash_password(body.password),
        role="user",
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ProblemError(409, "email-taken", "Email already registered") from None
    response.headers["Location"] = f"/v1/users/{user.id}"
    return UserResponse(
        id=user.id, email=user.email, display_name=user.display_name, role=user.role
    )


def _issue_session(
    user: UserRow, request: Request, response: Response, session: Session
) -> TokenResponse:
    raw_refresh = secrets.token_urlsafe(48)
    session.add(
        RefreshTokenRow(
            token_hash=hashlib.sha256(raw_refresh.encode()).hexdigest(),
            user_id=user.id,
            expires_at=datetime.now(UTC) + REFRESH_TTL,
            revoked=False,
        )
    )
    session.commit()
    response.set_cookie(
        "refresh_token",
        raw_refresh,
        max_age=int(REFRESH_TTL.total_seconds()),
        httponly=True,
        secure=True,
        samesite="strict",
        path=_COOKIE_PATH,
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return TokenResponse(
        access_token=create_access_token(
            user.id, user.role, request.app.state.settings.jwt_secret.get_secret_value()
        )
    )


@router.post(
    "/v1/auth/token",
    response_model=TokenResponse,
    operation_id="issueToken",
    dependencies=[Depends(rate_limit("auth:token", *TOKEN_ISSUE_LIMIT))],
)
def token(body: Login, request: Request, response: Response, session: SessionDep) -> TokenResponse:
    user = session.scalar(
        select(UserRow).where(UserRow.email == str(body.email).lower()).with_for_update()
    )
    if not verify_password(body.password, user.password_hash if user else None):
        raise unauthorized(_INVALID_CREDENTIALS, "invalid-credentials")
    assert user is not None
    return _issue_session(user, request, response, session)


@router.post("/v1/auth/refresh", response_model=TokenResponse, operation_id="refreshToken")
def refresh(request: Request, response: Response, session: SessionDep) -> TokenResponse:
    raw_refresh = request.cookies.get("refresh_token")
    if not raw_refresh or len(raw_refresh) > 256:
        raise unauthorized("Invalid refresh token", "invalid-refresh-token")
    token_hash = hashlib.sha256(raw_refresh.encode()).hexdigest()
    stored = session.get(RefreshTokenRow, token_hash)
    if stored is None:
        raise unauthorized("Invalid refresh token", "invalid-refresh-token")
    # Serialize session creation and logout per user so a concurrent refresh
    # cannot create a session after logout has revoked the previous sessions.
    user = session.scalar(select(UserRow).where(UserRow.id == stored.user_id).with_for_update())
    if user is None:
        raise unauthorized("Invalid refresh token", "invalid-refresh-token")
    # A conditional update consumes a refresh token once, even across workers.
    user_id = session.scalar(
        update(RefreshTokenRow)
        .where(
            RefreshTokenRow.token_hash == token_hash,
            RefreshTokenRow.revoked.is_(False),
            RefreshTokenRow.expires_at > datetime.now(UTC),
        )
        .values(revoked=True)
        .returning(RefreshTokenRow.user_id)
    )
    if user_id is None:
        session.rollback()
        raise unauthorized("Invalid refresh token", "invalid-refresh-token")
    return _issue_session(user, request, response, session)


@router.post("/v1/auth/logout", status_code=204, operation_id="logout")
def logout(
    response: Response,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(current_user)],
) -> None:
    session.execute(select(UserRow.id).where(UserRow.id == user.id).with_for_update())
    session.execute(
        update(RefreshTokenRow).where(RefreshTokenRow.user_id == user.id).values(revoked=True)
    )
    session.commit()
    response.delete_cookie(
        "refresh_token", path=_COOKIE_PATH, secure=True, httponly=True, samesite="strict"
    )
    response.headers["Cache-Control"] = "no-store"

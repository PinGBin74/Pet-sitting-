"""SQL storage shared by HTTP use cases; transactions belong to the use case."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

from fastapi import Request
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    create_engine,
    event,
)
from sqlalchemy.engine import Dialect, Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator


def _id() -> str:
    return str(uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


# Keep UUIDs as strings at the HTTP boundary while using the existing native
# PostgreSQL schema. SQLite deliberately keeps plain strings for lightweight tests.
_UUID = String(36).with_variant(Uuid(as_uuid=False), "postgresql")


def _pet_id_from_snapshot(context: Any) -> str:
    return str(context.get_current_parameters()["pet_snapshot"]["pet_id"])


class UTCDateTime(TypeDecorator[datetime]):
    """Store aware times in UTC and restore the timezone SQLite cannot retain."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("An aware datetime is required")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    pass


class UserRow(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'moderator')", name="user_role"),)

    id: Mapped[str] = mapped_column(_UUID, primary_key=True, default=_id)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    # Existing accounts have no password hash until credentials are provisioned.
    # They cannot authenticate: verification uses the dummy hash for None.
    password_hash: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20), default="user", server_default="user")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class RefreshTokenRow(Base):
    __tablename__ = "refresh_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class HostRow(Base):
    __tablename__ = "hosts"
    __table_args__ = (
        CheckConstraint("capacity >= 1", name="host_capacity"),
        CheckConstraint("price_per_night > 0", name="host_price"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="host_status"),
    )

    id: Mapped[str] = mapped_column(_UUID, primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    district: Mapped[str] = mapped_column(String(100))
    price_per_night: Mapped[int] = mapped_column(Integer)
    capacity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    about: Mapped[str] = mapped_column(Text, default="", server_default="")
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class PetRow(Base):
    __tablename__ = "pets"
    __table_args__ = (
        CheckConstraint("species IN ('cat', 'dog')", name="pet_species"),
        CheckConstraint("weight > 0", name="pet_weight"),
    )

    id: Mapped[str] = mapped_column(_UUID, primary_key=True, default=_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    species: Mapped[str] = mapped_column(String(10))
    breed: Mapped[str] = mapped_column(String(100))
    weight_kg: Mapped[Decimal] = mapped_column("weight", Numeric(8, 3))
    vaccinated_on: Mapped[date | None] = mapped_column("vaccination_date", Date)
    notes: Mapped[str | None] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class BookingRow(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("check_out > check_in", name="booking_period"),
        CheckConstraint(
            "status IN ('requested', 'confirmed', 'declined', 'cancelled', 'expired')",
            name="booking_status",
        ),
    )

    id: Mapped[str] = mapped_column(_UUID, primary_key=True, default=_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    host_id: Mapped[str] = mapped_column(ForeignKey("hosts.id"), index=True)
    pet_id: Mapped[str] = mapped_column(ForeignKey("pets.id"), default=_pet_id_from_snapshot)
    pet_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    check_in: Mapped[date] = mapped_column(Date)
    check_out: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="requested", server_default="requested")
    requested_at: Mapped[datetime] = mapped_column("created_at", UTCDateTime(), default=_now)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cancelled_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cancel_reason: Mapped[str | None] = mapped_column(Text)


class IdempotencyRow(Base):
    __tablename__ = "idempotency_keys"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict[str, Any]] = mapped_column(JSON)
    location: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now)


class RateLimitRow(Base):
    __tablename__ = "rate_limits"

    key: Mapped[str] = mapped_column(String(300), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(UTCDateTime())
    count: Mapped[int] = mapped_column(Integer)


def build_engine(database_url: str) -> Engine:
    """Construct an engine lazily, without connecting or changing the schema."""
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if database_url.startswith("sqlite"):
        engine = create_engine(
            database_url,
            hide_parameters=True,
            connect_args={"check_same_thread": False},
            **(
                {"poolclass": StaticPool}
                if database_url in ("sqlite://", "sqlite:///:memory:")
                else {}
            ),
        )

        @event.listens_for(engine, "connect")
        def _foreign_keys(connection: Any, record: Any) -> None:
            connection.execute("PRAGMA foreign_keys=ON")

        return engine
    url = make_url(database_url)
    options = str(url.query.get("options", ""))
    return create_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,
        # Preserve the asyncpg pool's command timeout for the synchronous API
        # too; a row lock must not occupy a worker indefinitely.
        connect_args={"connect_timeout": 5, "options": f"{options} -c statement_timeout=5000"},
    )


def get_session(request: Request) -> Iterator[Session]:
    """Close/rollback after every request; successful use cases commit explicitly."""
    with Session(cast(Engine, request.app.state.engine), expire_on_commit=False) as session:
        yield session

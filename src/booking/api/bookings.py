"""Booking HTTP use cases; transactions preserve capacity and idempotency."""

import asyncio
import hashlib
import re
from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse

from booking.api.auth import CurrentUser, current_user
from booking.api.dependencies import (
    SqlBookings,
    SqlHosts,
    SqlPets,
    SystemClock,
    get_event_bus,
    publish_committed,
    restore,
    save_state,
    snapshot_json,
)
from booking.api.pagination import decode_cursor, next_cursor
from booking.api.problems import ProblemError
from booking.api.rate_limit import BOOKING_CREATE_LIMIT, rate_limit
from booking.domain.booking import Booking, BookingStatus, HostUnavailableError, has_free_capacity
from booking.ports.event_bus import Event, EventBus
from booking.services.create_booking import CreateBooking, CreateBookingCommand
from booking.storage import BookingRow, HostRow, IdempotencyRow, PetRow, UserRow, get_session

router = APIRouter(tags=["bookings"])
Database = Annotated[Session, Depends(get_session)]
Authenticated = Annotated[CurrentUser, Depends(current_user)]
Events = Annotated[EventBus, Depends(get_event_bus)]


def commit_booking(session: Session, booking: Booking, bus: EventBus) -> None:
    session.commit()
    for event in booking.pull_events():
        publish_committed(bus, Event.from_booking(event))


class BookingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host_id: UUID
    pet_id: UUID
    check_in: date
    check_out: date

    @field_validator("check_in", "check_out", mode="before")
    @classmethod
    def iso_date_string(cls, value: object) -> object:
        if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
            raise ValueError("An ISO date string is required")
        return value


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result: Literal["confirmed", "declined"]


class CancellationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def supplied_reason_is_not_null(self) -> "CancellationRequest":
        if "reason" in self.model_fields_set and self.reason is None:
            raise ValueError("reason must be a string when supplied")
        return self


class BookingPet(BaseModel):
    pet_id: UUID
    species: Literal["cat", "dog"]
    breed: str
    weight_kg: float
    vaccinated_on: date
    notes: str = ""


class BookingHost(BaseModel):
    """Who the pet stays with; public facts only, contacts stay in counterpart_contact."""

    display_name: str
    district: str
    price_per_night: int


class BookingResponse(BaseModel):
    id: str
    owner_id: str
    host_id: str
    pet: BookingPet
    check_in: date
    check_out: date
    status: BookingStatus
    requested_at: datetime
    expires_at: datetime
    counterpart_contact: dict[str, str] | None
    # Added for the client (ЛР 8): a list of bookings without the host's name
    # needs a request per booking to show whom the pet stays with.
    host: BookingHost


def host_summary(session: Session, host_id: str) -> dict[str, object]:
    host = session.get(HostRow, host_id)
    assert host
    person = session.get(UserRow, host.user_id)
    assert person
    return {
        "display_name": person.display_name,
        "district": host.district,
        "price_per_night": host.price_per_night,
    }


class BookingPage(BaseModel):
    items: list[BookingResponse]
    next_cursor: str | None


def representation(booking: Booking, session: Session, viewer: CurrentUser) -> BookingResponse:
    status = booking.status_at(SystemClock().now())
    counterpart = None
    if status == BookingStatus.CONFIRMED:
        host = session.get(HostRow, str(booking.host_id))
        assert host
        other_id = host.user_id if str(booking.owner_id) == viewer.id else str(booking.owner_id)
        person = session.get(UserRow, other_id)
        assert person
        counterpart = {"display_name": person.display_name, "email": person.email}
    pet = snapshot_json(booking.pet)
    pet["weight_kg"] = float(booking.pet.weight_kg)
    return BookingResponse(
        id=str(booking.id),
        owner_id=str(booking.owner_id),
        host_id=str(booking.host_id),
        pet=BookingPet.model_validate(pet),
        check_in=booking.period.check_in,
        check_out=booking.period.check_out,
        status=status,
        requested_at=booking.requested_at,
        expires_at=booking.expires_at,
        counterpart_contact=counterpart,
        host=BookingHost.model_validate(host_summary(session, str(booking.host_id))),
    )


@router.post(
    "/v1/bookings",
    status_code=201,
    response_model=BookingResponse,
    operation_id="createBooking",
    dependencies=[Depends(rate_limit("bookings:create", *BOOKING_CREATE_LIMIT))],
)
def create_booking(
    body: BookingCreate,
    user: Authenticated,
    session: Database,
    bus: Events,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=128)],
) -> JSONResponse:
    # NO KEY UPDATE serializes first uses of a key but allows cancellation's
    # cancelled_by foreign key to take KEY SHARE without deadlocking.
    session.scalar(select(UserRow).where(UserRow.id == user.id).with_for_update(key_share=True))
    request_hash = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    previous = session.get(IdempotencyRow, (user.id, idempotency_key))
    if previous and previous.created_at + timedelta(hours=24) <= SystemClock().now():
        session.delete(previous)
        session.flush()
        previous = None
    if previous:
        if previous.request_hash != request_hash:
            raise HTTPException(422, "Idempotency-Key was already used with a different body")
        # Existing keys may predate the authored response contract. Keep their
        # original booking and timestamps; normalize the representation only.
        cached = dict(previous.response)
        if "counterpart_contact" not in cached:
            old_contacts = cached.get("contacts") or {}
            cached["counterpart_contact"] = (
                old_contacts.get("host") if cached.get("status") == "confirmed" else None
            )
        if "host" not in cached:
            cached["host"] = host_summary(session, cached["host_id"])
        result = BookingResponse.model_validate(cached).model_dump(mode="json")
        return JSONResponse(result, status_code=200, headers={"Location": previous.location})
    session.scalar(select(HostRow).where(HostRow.id == str(body.host_id)).with_for_update())
    pet = session.get(PetRow, str(body.pet_id))
    if pet is not None and pet.owner_id == user.id and pet.vaccinated_on is None:
        raise HTTPException(422, "Pet vaccination date is required")
    scenario = CreateBooking(
        bookings=SqlBookings(session),
        hosts=SqlHosts(session),
        pets=SqlPets(session),
        clock=SystemClock(),
    )
    # A synchronous route runs in FastAPI's worker pool, never its event loop.
    booking = asyncio.run(
        scenario(CreateBookingCommand(owner_id=UUID(user.id), **body.model_dump()))
    )
    result = representation(booking, session, user).model_dump(mode="json")
    location = f"/v1/bookings/{booking.id}"
    session.add(
        IdempotencyRow(
            user_id=user.id,
            key=idempotency_key,
            request_hash=request_hash,
            response=result,
            location=location,
        )
    )
    commit_booking(session, booking, bus)
    return JSONResponse(result, status_code=201, headers={"Location": location})


@router.get("/v1/bookings", response_model=BookingPage, operation_id="listBookings")
def list_bookings(
    user: Authenticated,
    session: Database,
    view: Annotated[Literal["owner", "host"], Query(alias="as")],
    status: BookingStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> BookingPage:
    query = select(BookingRow)
    if view == "owner":
        query = query.where(BookingRow.owner_id == user.id)
    else:
        query = query.join(HostRow, BookingRow.host_id == HostRow.id).where(
            HostRow.user_id == user.id
        )
    expiry = SystemClock().now() - timedelta(hours=48)
    if status == BookingStatus.EXPIRED:
        query = query.where(
            or_(
                BookingRow.status == "expired",
                and_(
                    BookingRow.status == "requested",
                    BookingRow.requested_at <= expiry,
                ),
            )
        )
    elif status == BookingStatus.REQUESTED:
        query = query.where(BookingRow.status == "requested", BookingRow.requested_at > expiry)
    elif status is not None:
        query = query.where(BookingRow.status == status.value)
    scope = f"bookings:{user.id}:{view}:{status or ''}"
    offset = decode_cursor(cursor, scope)
    rows = session.scalars(
        query.order_by(BookingRow.check_in.desc(), BookingRow.id).limit(limit + 1).offset(offset)
    ).all()
    visible = rows[:limit]
    return BookingPage(
        items=[representation(restore(row), session, user) for row in visible],
        next_cursor=next_cursor(offset, len(visible), len(rows) > limit, scope),
    )


def accessible(
    booking_id: UUID,
    user: CurrentUser,
    session: Session,
    *,
    party: Literal["either", "owner", "host"] = "either",
    lock: bool = False,
) -> BookingRow:
    row = session.get(BookingRow, str(booking_id))
    if row is None:
        raise HTTPException(404, "Not Found")
    host = (
        session.scalar(select(HostRow).where(HostRow.id == row.host_id).with_for_update())
        if lock
        else session.get(HostRow, row.host_id)
    )
    assert host
    owner_allowed = row.owner_id == user.id and party in ("owner", "either")
    host_allowed = host.user_id == user.id and party in ("host", "either")
    if not (owner_allowed or host_allowed):
        raise HTTPException(404, "Not Found")
    if lock:
        # Another request may have changed the booking while we waited on its host.
        session.refresh(row, with_for_update=True)
    return row


@router.get("/v1/bookings/{booking_id}", response_model=BookingResponse, operation_id="getBooking")
def get_booking(booking_id: UUID, user: Authenticated, session: Database) -> BookingResponse:
    return representation(restore(accessible(booking_id, user, session)), session, user)


@router.post(
    "/v1/bookings/{booking_id}/decision",
    status_code=201,
    response_model=BookingResponse,
    operation_id="decideBooking",
)
def decide_booking(
    booking_id: UUID,
    body: Decision,
    response: Response,
    user: Authenticated,
    session: Database,
    bus: Events,
) -> BookingResponse:
    row = accessible(booking_id, user, session, party="host", lock=True)
    booking = restore(row)
    now = SystemClock().now()
    if body.result == "confirmed":
        booking.confirm(now)
        host = session.get(HostRow, row.host_id)
        assert host
        confirmed = asyncio.run(
            SqlBookings(session).confirmed_periods(booking.host_id, booking.period)
        )
        if not has_free_capacity(booking.period, host.capacity, confirmed):
            raise HostUnavailableError("The host is already booked for these dates")
    else:
        booking.decline(now)
    save_state(row, booking)
    result = representation(booking, session, user)
    commit_booking(session, booking, bus)
    structlog.get_logger(__name__).info("booking.decided", booking_id=row.id, result=body.result)
    response.headers["Location"] = f"/v1/bookings/{booking_id}/decision"
    return result


@router.post(
    "/v1/bookings/{booking_id}/cancellation",
    status_code=201,
    response_model=BookingResponse,
    operation_id="cancelBooking",
)
def cancel_booking(
    booking_id: UUID,
    response: Response,
    user: Authenticated,
    session: Database,
    bus: Events,
    body: CancellationRequest | None = None,
) -> BookingResponse:
    row = accessible(booking_id, user, session, party="owner", lock=True)
    booking = restore(row)
    repeated = booking.stored_status == BookingStatus.CANCELLED
    if not repeated and booking.period.check_in <= SystemClock().today():
        raise ProblemError(409, "booking-state", "The stay has started; contact the host")
    booking.cancel(by=UUID(user.id), now=SystemClock().now(), reason=body.reason if body else None)
    save_state(row, booking)
    result = representation(booking, session, user)
    commit_booking(session, booking, bus)
    if repeated:
        response.status_code = 200
    else:
        structlog.get_logger(__name__).info(
            "booking.cancelled", booking_id=row.id, host_id=row.host_id
        )
    response.headers["Location"] = f"/v1/bookings/{booking_id}/cancellation"
    return result

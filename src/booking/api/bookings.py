"""Booking HTTP use cases; transactions preserve capacity and idempotency."""

import asyncio
import hashlib
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse

from booking.api.auth import CurrentUser, current_user
from booking.api.dependencies import (
    DeferredNotifier,
    SqlBookings,
    SqlHosts,
    SqlPets,
    SystemClock,
    restore,
    save_state,
    snapshot_json,
)
from booking.api.rate_limit import BOOKING_CREATE_LIMIT, rate_limit
from booking.domain.booking import Booking, BookingStatus, HostUnavailableError, has_free_capacity
from booking.services.create_booking import CreateBooking, CreateBookingCommand
from booking.storage import BookingRow, HostRow, IdempotencyRow, UserRow, get_session

router = APIRouter(tags=["bookings"])
Database = Annotated[Session, Depends(get_session)]
Authenticated = Annotated[CurrentUser, Depends(current_user)]


class BookingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host_id: UUID
    pet_id: UUID
    check_in: date
    check_out: date


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result: Literal["confirmed", "declined"]


class CancellationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=4000)


class BookingResponse(BaseModel):
    id: str
    owner_id: str
    host_id: str
    pet_id: str
    pet: dict[str, Any]
    check_in: date
    check_out: date
    status: BookingStatus
    requested_at: datetime
    expires_at: datetime
    decided_at: datetime | None
    cancellation: dict[str, Any] | None = None
    contacts: dict[str, Any] | None = None


class BookingPage(BaseModel):
    items: list[BookingResponse]
    limit: int
    offset: int


def representation(booking: Booking, session: Session) -> BookingResponse:
    status = booking.status_at(SystemClock().now())
    contacts = None
    if status == BookingStatus.CONFIRMED:
        host = session.get(HostRow, str(booking.host_id))
        assert host
        people = {"owner": str(booking.owner_id), "host": host.user_id}
        contacts = {}
        for party, user_id in people.items():
            person = session.get(UserRow, user_id)
            assert person
            contacts[party] = {"display_name": person.display_name, "email": person.email}
    cancellation = None
    if booking.cancellation:
        cancellation = {
            "by": str(booking.cancellation.cancelled_by),
            "at": booking.cancellation.cancelled_at,
            "reason": booking.cancellation.reason,
        }
    return BookingResponse(
        id=str(booking.id),
        owner_id=str(booking.owner_id),
        host_id=str(booking.host_id),
        pet_id=str(booking.pet.pet_id),
        pet=snapshot_json(booking.pet),
        check_in=booking.period.check_in,
        check_out=booking.period.check_out,
        status=status,
        requested_at=booking.requested_at,
        expires_at=booking.expires_at,
        decided_at=booking.decided_at,
        cancellation=cancellation,
        contacts=contacts,
    )


@router.post(
    "/v1/bookings",
    status_code=201,
    response_model=BookingResponse,
    dependencies=[Depends(rate_limit("bookings:create", *BOOKING_CREATE_LIMIT))],
)
def create_booking(
    body: BookingCreate,
    user: Authenticated,
    session: Database,
    idempotency_key: Annotated[str, Header(min_length=1, max_length=200)],
) -> JSONResponse:
    # NO KEY UPDATE serializes first uses of a key but allows cancellation's
    # cancelled_by foreign key to take KEY SHARE without deadlocking.
    session.scalar(select(UserRow).where(UserRow.id == user.id).with_for_update(key_share=True))
    request_hash = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    previous = session.get(IdempotencyRow, (user.id, idempotency_key))
    if previous:
        if previous.request_hash != request_hash:
            raise HTTPException(422, "Idempotency-Key was already used with a different body")
        return JSONResponse(
            previous.response, status_code=201, headers={"Location": previous.location}
        )
    session.scalar(select(HostRow).where(HostRow.id == str(body.host_id)).with_for_update())
    notifier = DeferredNotifier()
    scenario = CreateBooking(
        bookings=SqlBookings(session),
        hosts=SqlHosts(session),
        pets=SqlPets(session),
        notifier=notifier,
        clock=SystemClock(),
    )
    # A synchronous route runs in FastAPI's worker pool, never its event loop.
    booking = asyncio.run(
        scenario(CreateBookingCommand(owner_id=UUID(user.id), **body.model_dump()))
    )
    result = representation(booking, session).model_dump(mode="json")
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
    session.commit()
    notifier.publish()
    return JSONResponse(result, status_code=201, headers={"Location": location})


@router.get("/v1/bookings", response_model=BookingPage)
def list_bookings(
    user: Authenticated,
    session: Database,
    view: Annotated[Literal["owner", "host"], Query(alias="as")] = "owner",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> BookingPage:
    query = select(BookingRow)
    if view == "owner":
        query = query.where(BookingRow.owner_id == user.id)
    else:
        query = query.join(HostRow, BookingRow.host_id == HostRow.id).where(
            HostRow.user_id == user.id
        )
    rows = session.scalars(
        query.order_by(BookingRow.requested_at.desc(), BookingRow.id).limit(limit).offset(offset)
    ).all()
    return BookingPage(
        items=[representation(restore(row), session) for row in rows], limit=limit, offset=offset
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


@router.get("/v1/bookings/{booking_id}", response_model=BookingResponse)
def get_booking(booking_id: UUID, user: Authenticated, session: Database) -> BookingResponse:
    return representation(restore(accessible(booking_id, user, session)), session)


@router.post("/v1/bookings/{booking_id}/decision", status_code=201, response_model=BookingResponse)
def decide_booking(
    booking_id: UUID,
    body: Decision,
    response: Response,
    user: Authenticated,
    session: Database,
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
    result = representation(booking, session)
    session.commit()
    structlog.get_logger(__name__).info("booking.decided", booking_id=row.id, result=body.result)
    response.headers["Location"] = f"/v1/bookings/{booking_id}/decision"
    return result


@router.post(
    "/v1/bookings/{booking_id}/cancellation", status_code=201, response_model=BookingResponse
)
def cancel_booking(
    booking_id: UUID,
    body: CancellationRequest,
    response: Response,
    user: Authenticated,
    session: Database,
) -> BookingResponse:
    row = accessible(booking_id, user, session, party="owner", lock=True)
    booking = restore(row)
    repeated = booking.stored_status == BookingStatus.CANCELLED
    if not repeated and booking.period.check_in <= SystemClock().today():
        raise HTTPException(409, "The stay has started; contact the host")
    booking.cancel(by=UUID(user.id), now=SystemClock().now(), reason=body.reason)
    save_state(row, booking)
    result = representation(booking, session)
    session.commit()
    if repeated:
        response.status_code = 200
    else:
        structlog.get_logger(__name__).info(
            "booking.cancelled", booking_id=row.id, host_id=row.host_id
        )
    response.headers["Location"] = f"/v1/bookings/{booking_id}/cancellation"
    return result

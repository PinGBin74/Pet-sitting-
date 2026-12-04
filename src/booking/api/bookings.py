"""HTTP layer of bookings: request → scenario → response, domain errors → status codes."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from booking.api.dependencies import get_create_booking
from booking.api.rate_limit import BOOKING_CREATE_LIMIT, rate_limit
from booking.domain.booking import (
    Booking,
    BookingError,
    CheckInInPastError,
    HostNotFoundError,
    HostUnavailableError,
    InvalidStayPeriodError,
    PetCardRequiredError,
    PetNotFoundError,
)
from booking.services.create_booking import CreateBooking, CreateBookingCommand

router = APIRouter(prefix="/v1/bookings", tags=["bookings"])

# docs/api/resources.md, row FR-05.
_STATUS_BY_ERROR: dict[type[BookingError], int] = {
    InvalidStayPeriodError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    CheckInInPastError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    PetCardRequiredError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    PetNotFoundError: status.HTTP_404_NOT_FOUND,
    HostNotFoundError: status.HTTP_404_NOT_FOUND,
    HostUnavailableError: status.HTTP_409_CONFLICT,
}


class CreateBookingRequest(BaseModel):
    # Until LR 4B there is no sign-in: the owner is named in the body.
    # Then `owner_id` moves to the access token and leaves the body.
    owner_id: UUID
    host_id: UUID
    pet_id: UUID
    check_in: date
    check_out: date


class BookingResponse(BaseModel):
    id: UUID
    owner_id: UUID
    host_id: UUID
    pet_id: UUID
    check_in: date
    check_out: date
    status: str
    expires_at: datetime

    @classmethod
    def of(cls, booking: Booking) -> "BookingResponse":
        return cls(
            id=booking.id,
            owner_id=booking.owner_id,
            host_id=booking.host_id,
            pet_id=booking.pet.pet_id,
            check_in=booking.period.check_in,
            check_out=booking.period.check_out,
            status=booking.stored_status.value,
            expires_at=booking.expires_at,
        )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=BookingResponse,
    dependencies=[Depends(rate_limit("bookings:create", *BOOKING_CREATE_LIMIT))],
)
async def create_booking(
    payload: CreateBookingRequest,
    create: Annotated[CreateBooking, Depends(get_create_booking)],
) -> BookingResponse:
    command = CreateBookingCommand(
        owner_id=payload.owner_id,
        host_id=payload.host_id,
        pet_id=payload.pet_id,
        check_in=payload.check_in,
        check_out=payload.check_out,
    )
    try:
        booking = await create(command)
    except BookingError as error:
        code = _STATUS_BY_ERROR.get(type(error))
        if code is None:
            raise
        raise HTTPException(status_code=code, detail=str(error)) from error
    return BookingResponse.of(booking)

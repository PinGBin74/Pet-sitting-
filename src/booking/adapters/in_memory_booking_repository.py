"""Bookings kept in process memory. Works until PostgreSQL arrives in LR 4A."""

from uuid import UUID

from booking.domain.booking import Booking, BookingStatus, StayPeriod


class InMemoryBookingRepository:
    """Implements `BookingRepository`. Not a test double: the service runs on it.

    Data lives as long as the process; one instance per process is created by
    the composition root.
    """

    def __init__(self) -> None:
        self._bookings: dict[UUID, Booking] = {}

    async def add(self, booking: Booking) -> None:
        self._bookings[booking.id] = booking

    async def get(self, booking_id: UUID) -> Booking | None:
        return self._bookings.get(booking_id)

    async def confirmed_periods(self, host_id: UUID, overlapping: StayPeriod) -> list[StayPeriod]:
        # A confirmed booking never expires, so the stored status is enough here.
        return [
            booking.period
            for booking in self._bookings.values()
            if booking.host_id == host_id
            and booking.stored_status is BookingStatus.CONFIRMED
            and booking.period.overlaps(overlapping)
        ]

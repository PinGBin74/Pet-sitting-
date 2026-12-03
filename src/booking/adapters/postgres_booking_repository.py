"""PostgreSQL storage of bookings. A placeholder: implemented in LR 4A.

Declared now to fix the shape of the boundary: the service depends on
`BookingRepository` and will not change when the storage does. Raising
`NotImplementedError` breaks substitutability, so this class is NOT wired in
the composition root until LR 4A fills it in.
"""

from uuid import UUID

from booking.domain.booking import Booking, StayPeriod


class PostgresBookingRepository:
    def __init__(self, connection: object) -> None:
        self._connection = connection

    async def add(self, booking: Booking) -> None:
        raise NotImplementedError("LR 4A")

    async def get(self, booking_id: UUID) -> Booking | None:
        raise NotImplementedError("LR 4A")

    async def confirmed_periods(self, host_id: UUID, overlapping: StayPeriod) -> list[StayPeriod]:
        raise NotImplementedError("LR 4A")

"""Bookings in PostgreSQL. Implements `booking.ports.BookingRepository`.

Three duties and no more: run the query, map rows to domain objects, translate
database errors into domain errors. No business rules; transactions are opened
by the composition root around the whole scenario.
"""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

import asyncpg

from booking.domain.booking import (
    Booking,
    BookingError,
    BookingStatus,
    Cancellation,
    HostNotFoundError,
    PetNotFoundError,
    PetSnapshot,
    Species,
    StayPeriod,
)

# Release 0.9.0 (expand): both pairs of columns are written, the old one is read.
_INSERT = """
    INSERT INTO bookings (id, host_id, owner_id, pet_id, starts_at, ends_at,
                          check_in, check_out, status, pet_snapshot)
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
"""

_FIND_BY_ID = """
    SELECT id, host_id, owner_id, starts_at, ends_at, status, pet_snapshot,
           cancel_reason, cancelled_by, created_at
      FROM bookings
     WHERE id = $1
"""

_FIND_CONFIRMED_OVERLAPPING = """
    SELECT starts_at, ends_at
      FROM bookings
     WHERE host_id = $1
       AND status = 'confirmed'
       AND tstzrange(starts_at, ends_at, '[)') && tstzrange($2, $3, '[)')
"""

# Foreign keys of `bookings` → the domain error the caller expects.
# A missing owner is reported like a missing pet: the pet is not this owner's.
_ERROR_BY_CONSTRAINT: dict[str, type[BookingError]] = {
    "bookings_host_fk": HostNotFoundError,
    "bookings_pet_fk": PetNotFoundError,
    "bookings_owner_fk": PetNotFoundError,
}


class PostgresBookingRepository:
    def __init__(self, connection: asyncpg.Connection) -> None:
        self._connection = connection

    async def add(self, booking: Booking) -> None:
        try:
            await self._connection.execute(
                _INSERT,
                booking.id,
                booking.host_id,
                booking.owner_id,
                booking.pet.pet_id,
                _midnight(booking.period.check_in),
                _midnight(booking.period.check_out),
                booking.period.check_in,
                booking.period.check_out,
                booking.stored_status.value,
                _pet_to_json(booking.pet),
            )
        except asyncpg.exceptions.ForeignKeyViolationError as error:
            # The scenario checked host and pet; this is a race with their removal.
            raise _ERROR_BY_CONSTRAINT.get(error.constraint_name or "", BookingError)(
                f"Booking {booking.id} refers to a missing record"
            ) from None

    async def get(self, booking_id: UUID) -> Booking | None:
        row = await self._connection.fetchrow(_FIND_BY_ID, booking_id)
        return None if row is None else _to_booking(row)

    async def confirmed_periods(self, host_id: UUID, overlapping: StayPeriod) -> list[StayPeriod]:
        rows = await self._connection.fetch(
            _FIND_CONFIRMED_OVERLAPPING,
            host_id,
            _midnight(overlapping.check_in),
            _midnight(overlapping.check_out),
        )
        return [_period(row) for row in rows]


def _midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), tzinfo=UTC)


def _period(row: asyncpg.Record) -> StayPeriod:
    # Stored as UTC midnight: take the date in UTC so the night does not shift.
    return StayPeriod(
        check_in=row["starts_at"].astimezone(UTC).date(),
        check_out=row["ends_at"].astimezone(UTC).date(),
    )


def _pet_to_json(pet: PetSnapshot) -> str:
    return json.dumps(
        {
            "pet_id": str(pet.pet_id),
            "species": pet.species.value,
            "breed": pet.breed,
            "weight_kg": str(pet.weight_kg),
            "vaccinated_on": pet.vaccinated_on.isoformat() if pet.vaccinated_on else None,
            "notes": pet.notes,
        }
    )


def _pet_from_json(raw: str) -> PetSnapshot:
    data = json.loads(raw)
    return PetSnapshot(
        pet_id=UUID(data["pet_id"]),
        species=Species(data["species"]),
        breed=data["breed"],
        weight_kg=Decimal(data["weight_kg"]),
        vaccinated_on=date.fromisoformat(data["vaccinated_on"]) if data["vaccinated_on"] else None,
        notes=data.get("notes", ""),
    )


def _to_booking(row: asyncpg.Record) -> Booking:
    """Row → aggregate. One row is the whole aggregate: no extra queries, no N+1."""
    cancellation = None
    if row["cancelled_by"] is not None:
        cancellation = Cancellation(
            cancelled_by=row["cancelled_by"],
            cancelled_at=row["created_at"],
            reason=row["cancel_reason"],
        )
    return Booking(
        booking_id=row["id"],
        owner_id=row["owner_id"],
        host_id=row["host_id"],
        pet=_pet_from_json(row["pet_snapshot"]),
        period=_period(row),
        status=BookingStatus(row["status"]),
        requested_at=row["created_at"],
        cancellation=cancellation,
    )

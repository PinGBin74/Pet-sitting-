import json
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

import asyncpg

from booking.domain.booking import (
    Booking,
    BookingStatus,
    Cancellation,
    Participant,
    ParticipantRole,
    PetSnapshot,
    Species,
    StayPeriod,
)
from booking.domain.booking.errors import SeatAlreadyBooked

_INSERT = """
    INSERT INTO bookings (id, host_id, owner_id, pet_id, starts_at, ends_at, status, pet_snapshot)
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
"""

_INSERT_PARTICIPANT = """
    INSERT INTO booking_participants (booking_id, user_id, role)
    VALUES ($1, $2, $3)
"""

_FIND_BY_ID = """
    SELECT id, host_id, owner_id, pet_id, starts_at, ends_at, status, pet_snapshot,
           cancel_reason, cancelled_by, created_at
      FROM bookings
     WHERE id = $1
"""

_FIND_OVERLAPPING = """
    SELECT id, host_id, owner_id, pet_id, starts_at, ends_at, status, pet_snapshot,
           cancel_reason, cancelled_by, created_at
      FROM bookings
     WHERE host_id = $1
       AND status = 'confirmed'
       AND tstzrange(starts_at, ends_at, '[)') && tstzrange($2, $3, '[)')
"""

_FIND_PARTICIPANTS = """
    SELECT booking_id, user_id, role
      FROM booking_participants
     WHERE booking_id = ANY($1::uuid[])
     ORDER BY added_at
"""


class PostgresBookingRepository:
    """Implements BookingRepository over a PostgreSQL connection.

    Three responsibilities and no more: run the query, map rows to domain
    objects, translate database errors into domain errors. No business rules.
    """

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
                datetime.combine(booking.period.check_in, datetime.min.time(), tzinfo=UTC),
                datetime.combine(booking.period.check_out, datetime.min.time(), tzinfo=UTC),
                booking.stored_status.value,
                _pet_to_json(booking.pet),
            )
        except asyncpg.exceptions.ExclusionViolationError as error:
            raise SeatAlreadyBooked(f"host {booking.host_id} is taken") from error

        if booking.participants:
            await self._connection.executemany(
                _INSERT_PARTICIPANT,
                [(booking.id, p.user_id, p.role.value) for p in booking.participants],
            )

    async def get(self, booking_id: UUID) -> Booking | None:
        row = await self._connection.fetchrow(_FIND_BY_ID, booking_id)
        if row is None:
            return None
        [booking] = await self._with_participants([row])
        return booking

    async def confirmed_periods(self, host_id: UUID, overlapping: StayPeriod) -> list[StayPeriod]:
        rows = await self._connection.fetch(
            _FIND_OVERLAPPING,
            host_id,
            datetime.combine(overlapping.check_in, datetime.min.time(), tzinfo=UTC),
            datetime.combine(overlapping.check_out, datetime.min.time(), tzinfo=UTC),
        )
        return [
            StayPeriod(
                check_in=row["starts_at"].date(),
                check_out=row["ends_at"].date(),
            )
            for row in rows
        ]

    async def _with_participants(self, rows: list[asyncpg.Record]) -> list[Booking]:
        """Загружает участников для всех строк сразу и собирает агрегаты."""
        if not rows:
            return []
        found = await self._connection.fetch(_FIND_PARTICIPANTS, [row["id"] for row in rows])
        by_booking: dict[object, list[asyncpg.Record]] = defaultdict(list)
        for participant in found:
            by_booking[participant["booking_id"]].append(participant)
        return [_to_booking(row, by_booking[row["id"]]) for row in rows]


def _pet_to_json(pet: PetSnapshot) -> str:
    """Переводит PetSnapshot в JSON-строку (для типа jsonb)."""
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


def _to_booking(row: asyncpg.Record, participants: list[asyncpg.Record]) -> Booking:
    """Переводит строки в объект предметной области.

    Модели различаются намеренно: StayPeriod — один value object и две колонки;
    участники — часть агрегата и отдельная таблица.
    """
    # 1. Парсим JSON-строку обратно в словарь
    pet_data = json.loads(row["pet_snapshot"])

    pet = PetSnapshot(
        pet_id=UUID(str(pet_data["pet_id"])),
        species=Species(pet_data["species"]),
        breed=pet_data["breed"],
        weight_kg=Decimal(pet_data["weight_kg"]),
        vaccinated_on=(
            date.fromisoformat(pet_data["vaccinated_on"]) if pet_data["vaccinated_on"] else None
        ),
        notes=pet_data.get("notes", ""),
    )

    # 2. Приводим к UTC, чтобы избежать сдвига даты
    period = StayPeriod(
        check_in=row["starts_at"].date(),
        check_out=row["ends_at"].date(),
    )

    cancellation = None
    if row["cancel_reason"] is not None or row["cancelled_by"] is not None:
        cancellation = Cancellation(
            cancelled_by=row["cancelled_by"],
            cancelled_at=row["created_at"],
            reason=row["cancel_reason"],
        )

    return Booking(
        booking_id=row["id"],
        owner_id=row["owner_id"],
        host_id=row["host_id"],
        pet=pet,
        period=period,
        status=BookingStatus(row["status"]),
        requested_at=row["created_at"],
        cancellation=cancellation,
        participants=tuple(_to_participant(p) for p in participants),
    )


def _to_participant(row: asyncpg.Record) -> Participant:
    return Participant(user_id=UUID(str(row["user_id"])), role=ParticipantRole(row["role"]))

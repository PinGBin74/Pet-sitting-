"""SQL adapters for the existing create-booking scenario and aggregate."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from booking.domain.booking import Booking, BookingRequested, BookingStatus, PetSnapshot, StayPeriod
from booking.domain.booking.booking import Cancellation
from booking.domain.booking.pet_snapshot import Species
from booking.ports import BookableHost
from booking.storage import BookingRow, HostRow, PetRow


def pet_snapshot(row: PetRow) -> PetSnapshot:
    return PetSnapshot(
        pet_id=UUID(row.id),
        species=Species(row.species),
        breed=row.breed,
        weight_kg=row.weight_kg,
        vaccinated_on=row.vaccinated_on,
        notes=row.notes or "",
    )


def snapshot_json(pet: PetSnapshot) -> dict[str, object]:
    return {
        "pet_id": str(pet.pet_id),
        "species": pet.species.value,
        "breed": pet.breed,
        "weight_kg": str(pet.weight_kg),
        "vaccinated_on": pet.vaccinated_on.isoformat() if pet.vaccinated_on else None,
        "notes": pet.notes,
    }


def restore(row: BookingRow) -> Booking:
    pet = row.pet_snapshot
    vaccination = pet["vaccinated_on"]
    cancellation = None
    if row.cancelled_by:
        # Older rows have no separate cancellation timestamp. Match the existing
        # async adapter's fallback while retaining their actor and reason.
        cancellation = Cancellation(
            UUID(row.cancelled_by), row.cancelled_at or row.requested_at, row.cancel_reason
        )
    return Booking(
        booking_id=UUID(row.id),
        owner_id=UUID(row.owner_id),
        host_id=UUID(row.host_id),
        pet=PetSnapshot(
            pet_id=UUID(pet["pet_id"]),
            species=Species(pet["species"]),
            breed=pet["breed"],
            weight_kg=Decimal(pet["weight_kg"]),
            vaccinated_on=date.fromisoformat(vaccination) if vaccination else None,
            notes=pet.get("notes") or "",
        ),
        period=StayPeriod(row.check_in, row.check_out),
        status=BookingStatus(row.status),
        requested_at=row.requested_at,
        decided_at=row.decided_at,
        cancellation=cancellation,
    )


def save_state(row: BookingRow, booking: Booking) -> None:
    row.status = booking.stored_status.value
    row.decided_at = booking.decided_at
    if booking.cancellation:
        row.cancelled_by = str(booking.cancellation.cancelled_by)
        row.cancelled_at = booking.cancellation.cancelled_at
        row.cancel_reason = booking.cancellation.reason


class SqlBookings:
    def __init__(self, session: Session) -> None:
        self.session = session

    async def add(self, booking: Booking) -> None:
        self.session.add(
            BookingRow(
                id=str(booking.id),
                owner_id=str(booking.owner_id),
                host_id=str(booking.host_id),
                pet_id=str(booking.pet.pet_id),
                pet_snapshot=snapshot_json(booking.pet),
                check_in=booking.period.check_in,
                check_out=booking.period.check_out,
                status=booking.stored_status.value,
                requested_at=booking.requested_at,
            )
        )
        self.session.flush()

    async def get(self, booking_id: UUID) -> Booking | None:
        row = self.session.get(BookingRow, str(booking_id))
        return restore(row) if row else None

    async def confirmed_periods(self, host_id: UUID, overlapping: StayPeriod) -> list[StayPeriod]:
        rows = self.session.scalars(
            select(BookingRow).where(
                BookingRow.host_id == str(host_id),
                BookingRow.status == "confirmed",
                BookingRow.check_in < overlapping.check_out,
                BookingRow.check_out > overlapping.check_in,
            )
        )
        return [StayPeriod(row.check_in, row.check_out) for row in rows]


class SqlHosts:
    def __init__(self, session: Session) -> None:
        self.session = session

    async def find_verified(self, host_id: UUID) -> BookableHost | None:
        host = self.session.get(HostRow, str(host_id))
        return (
            BookableHost(UUID(host.id), host.capacity)
            if host and host.status == "approved"
            else None
        )


class SqlPets:
    def __init__(self, session: Session) -> None:
        self.session = session

    async def has_any(self, owner_id: UUID) -> bool:
        return (
            self.session.scalar(select(PetRow.id).where(PetRow.owner_id == str(owner_id)).limit(1))
            is not None
        )

    async def snapshot(self, owner_id: UUID, pet_id: UUID) -> PetSnapshot | None:
        pet = self.session.get(PetRow, str(pet_id))
        return pet_snapshot(pet) if pet and pet.owner_id == str(owner_id) else None


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def today(self) -> date:
        return date.today()


class DeferredNotifier:
    """Log notifications after the enclosing transaction commits (C-06)."""

    def __init__(self) -> None:
        self.events: list[BookingRequested] = []

    async def booking_requested(self, event: BookingRequested) -> None:
        self.events.append(event)

    def publish(self) -> None:
        for event in self.events:
            structlog.get_logger(__name__).info(
                "booking.requested", booking_id=str(event.booking_id), host_id=str(event.host_id)
            )

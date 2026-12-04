from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import asyncpg
import pytest

from booking.adapters.postgres_booking_repository import PostgresBookingRepository
from booking.domain.booking import (
    Booking,
    HostNotFoundError,
    PetNotFoundError,
    PetSnapshot,
    Species,
    StayPeriod,
)

OWNER_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")
HOST_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1")
PET_ID = UUID("cccccccc-cccc-cccc-cccc-ccccccccccc1")
PET = PetSnapshot(
    pet_id=PET_ID,
    species=Species.DOG,
    breed="Корги",
    weight_kg=Decimal("11.5"),
    vaccinated_on=date(2026, 6, 1),
    notes="Боится пылесоса",
)


def _booking(
    number: int,
    start_day: int = 1,
    nights: int = 3,
    host_id: UUID = HOST_ID,
) -> Booking:
    base = datetime(2026, 12, 1, tzinfo=UTC)
    starts_at = base + timedelta(days=start_day - 1)
    ends_at = starts_at + timedelta(days=nights)
    return Booking.request(
        booking_id=uuid4(),
        owner_id=OWNER_ID,
        host_id=host_id,
        pet=PET,
        period=StayPeriod(check_in=starts_at.date(), check_out=ends_at.date()),
        now=datetime(2026, 11, 1, tzinfo=UTC),
    )


async def test_booking_is_stored_and_read_back(seeded) -> None:
    repo = PostgresBookingRepository(seeded)
    booking = _booking(1)

    await repo.add(booking)
    found = await repo.get(booking.id)

    assert found is not None
    assert found.id == booking.id
    assert found.host_id == HOST_ID
    assert found.period == booking.period
    assert found.pet == booking.pet
    assert found.stored_status is booking.stored_status


async def test_touching_intervals_are_allowed(seeded) -> None:
    """Полуоткрытый интервал '[)' в базе совпадает с AC-04.3 и TimeRange.overlaps."""
    repo = PostgresBookingRepository(seeded)
    b1 = _booking(1, start_day=1, nights=3)
    b2 = _booking(2, start_day=4, nights=2)
    await repo.add(b1)
    await repo.add(b2)
    assert await repo.get(b1.id) is not None
    assert await repo.get(b2.id) is not None


async def test_overlapping_confirmed_bookings_are_allowed_by_the_database(seeded) -> None:
    """Capacity may be above 1 (seed host: 2), so the database does not forbid
    overlaps; the capacity rule belongs to the scenario (ADR-0005)."""
    repo = PostgresBookingRepository(seeded)
    first, second = _booking(1, start_day=1, nights=3), _booking(2, start_day=2, nights=2)
    await repo.add(first)
    await repo.add(second)
    await seeded.execute(
        "UPDATE bookings SET status = 'confirmed' WHERE id = ANY($1::uuid[])",
        [first.id, second.id],
    )

    periods = await repo.confirmed_periods(HOST_ID, first.period)

    assert sorted(periods, key=lambda p: p.check_in) == [first.period, second.period]


@pytest.mark.parametrize(
    ("host_id", "pet_owner_id", "expected"),
    [
        (UUID("bbbbbbbb-bbbb-bbbb-bbbb-000000000000"), OWNER_ID, HostNotFoundError),
        (HOST_ID, UUID("aaaaaaaa-aaaa-aaaa-aaaa-000000000000"), PetNotFoundError),
    ],
    ids=["missing host", "missing owner"],
)
async def test_database_error_does_not_leak_out(
    seeded, host_id: UUID, pet_owner_id: UUID, expected: type[Exception]
) -> None:
    """A foreign key violation becomes a domain error; asyncpg stays inside."""
    repo = PostgresBookingRepository(seeded)
    booking = Booking.request(
        booking_id=uuid4(),
        owner_id=pet_owner_id,
        host_id=host_id,
        pet=PET,
        period=StayPeriod(check_in=date(2026, 12, 1), check_out=date(2026, 12, 2)),
        now=datetime(2026, 11, 1, tzinfo=UTC),
    )

    with pytest.raises(expected) as raised:
        await repo.add(booking)

    assert not isinstance(raised.value.__cause__, asyncpg.PostgresError)
    assert raised.value.__suppress_context__


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE hosts SET price_per_night = 0",
        "UPDATE hosts SET district = '   '",
        "UPDATE hosts SET status = 'rejected', rejection_reason = NULL",
        "UPDATE pets SET breed = ''",
        "UPDATE users SET role = 'admin'",
    ],
    ids=[
        "price must be positive (И-6)",
        "district must not be blank (И-7)",
        "rejection needs a reason (И-8)",
        "breed must not be blank",
        "only user and moderator roles",
    ],
)
async def test_schema_rejects_invalid_data(seeded, statement: str) -> None:
    # The savepoint rolls back on the error; the outer test transaction survives.
    with pytest.raises(asyncpg.CheckViolationError):
        async with seeded.transaction():
            await seeded.execute(statement)


async def test_confirmed_periods_returns_only_confirmed(seeded) -> None:
    repo = PostgresBookingRepository(seeded)
    b1 = _booking(1, start_day=1, nights=3)
    b2 = _booking(2, start_day=5, nights=2)
    await repo.add(b1)
    await repo.add(b2)
    # Подтверждаем только первую
    await seeded.execute("UPDATE bookings SET status = 'confirmed' WHERE id = $1", b1.id)

    overlapping = StayPeriod(check_in=date(2026, 12, 1), check_out=date(2026, 12, 4))
    periods = await repo.confirmed_periods(HOST_ID, overlapping)

    assert len(periods) == 1
    assert periods[0] == b1.period


@pytest.mark.parametrize(
    ("start_day", "nights", "conflicts"),
    [
        (1, 3, 1),  # same
        (2, 2, 1),  # inside
        (0, 2, 1),  # overlaps start
        (3, 3, 1),  # overlaps end
        (-1, 10, 1),  # covers
        (-2, 2, 0),  # touches before
        (4, 2, 0),  # touches after
        (5, 1, 0),  # apart
    ],
    ids=[
        "same",
        "inside",
        "overlaps-start",
        "overlaps-end",
        "covers",
        "touches-before",
        "touches-after",
        "apart",
    ],
)
async def test_overlap_boundaries(seeded, start_day: int, nights: int, conflicts: int) -> None:
    """Eight cases of interval relation. The table is the point of this test.

    Base booking: 2026-12-01 .. 2026-12-04 (half-open, '[)').
    The probe interval is built from start_day/nights and is NOT inserted:
    we only ask which confirmed periods overlap it.
    """
    repo = PostgresBookingRepository(seeded)
    base = _booking(1, start_day=1, nights=3)  # 1-4
    await repo.add(base)
    await seeded.execute("UPDATE bookings SET status = 'confirmed' WHERE id = $1", base.id)

    probe = _booking(2, start_day=start_day, nights=nights)
    found = await repo.confirmed_periods(HOST_ID, probe.period)

    assert len(found) == conflicts, (
        f"probe {probe.period} vs base {base.period}: expected {conflicts}, got {found}"
    )


async def test_both_pairs_of_date_columns_are_written(seeded) -> None:
    """Expand-then-contract, release 0.9.1: a 0.9.0 instance still reads starts_at/ends_at."""
    repo = PostgresBookingRepository(seeded)
    booking = _booking(1, start_day=10, nights=2)

    await repo.add(booking)
    row = await seeded.fetchrow(
        "SELECT check_in, check_out, (starts_at AT TIME ZONE 'UTC')::date AS old_in,"
        " (ends_at AT TIME ZONE 'UTC')::date AS old_out FROM bookings WHERE id = $1",
        booking.id,
    )

    assert (row["check_in"], row["check_out"]) == (date(2026, 12, 10), date(2026, 12, 12))
    assert (row["old_in"], row["old_out"]) == (row["check_in"], row["check_out"])

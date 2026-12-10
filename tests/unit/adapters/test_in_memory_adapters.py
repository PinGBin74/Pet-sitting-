"""Adapters behind the ports: in-memory storage and directories, clock, notifier."""

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from structlog.testing import capture_logs

from booking.adapters.in_memory_booking_repository import InMemoryBookingRepository
from booking.adapters.in_memory_host_directory import InMemoryHostDirectory
from booking.adapters.in_memory_pet_catalog import InMemoryPetCatalog
from booking.adapters.logging_notifier import LoggingNotifier
from booking.adapters.system_clock import SystemClock
from booking.domain.booking import Booking, BookingRequested, PetSnapshot, Species, StayPeriod
from booking.ports import BookableHost

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
HOST = uuid4()


def pet() -> PetSnapshot:
    return PetSnapshot(
        pet_id=uuid4(),
        species=Species.CAT,
        breed="Сибирская",
        weight_kg=Decimal("4.2"),
        vaccinated_on=None,
    )


def booking(period: StayPeriod, *, host_id: UUID = HOST, confirmed: bool = True) -> Booking:
    result = Booking.request(
        booking_id=uuid4(),
        owner_id=uuid4(),
        host_id=host_id,
        pet=pet(),
        period=period,
        now=NOW,
    )
    if confirmed:
        result.confirm(NOW)
    return result


async def test_repository_returns_added_booking_by_id() -> None:
    repository = InMemoryBookingRepository()
    stored = booking(StayPeriod(date(2026, 12, 10), date(2026, 12, 12)))

    await repository.add(stored)

    assert await repository.get(stored.id) is stored
    assert await repository.get(uuid4()) is None


@pytest.mark.parametrize(
    ("period", "host_id", "confirmed", "counted"),
    [
        (StayPeriod(date(2026, 12, 11), date(2026, 12, 13)), HOST, True, True),
        (StayPeriod(date(2026, 12, 14), date(2026, 12, 16)), HOST, True, False),
        (StayPeriod(date(2026, 12, 11), date(2026, 12, 13)), uuid4(), True, False),
        (StayPeriod(date(2026, 12, 11), date(2026, 12, 13)), HOST, False, False),
    ],
    ids=[
        "confirmed overlapping booking of the host counts",
        "touching booking (check-out = check-in) does not count",
        "booking of another host does not count",
        "request without confirmation does not count (ADR-0005)",
    ],
)
async def test_confirmed_periods_selects_only_confirmed_overlaps_of_the_host(
    period: StayPeriod, host_id: UUID, confirmed: bool, counted: bool
) -> None:
    repository = InMemoryBookingRepository()
    await repository.add(booking(period, host_id=host_id, confirmed=confirmed))
    asked = StayPeriod(date(2026, 12, 12), date(2026, 12, 14))

    periods = await repository.confirmed_periods(HOST, asked)

    assert (period in periods) is counted


async def test_host_directory_knows_only_added_hosts() -> None:
    directory = InMemoryHostDirectory()
    host = BookableHost(host_id=HOST, capacity=2)
    directory.add(host)

    assert await directory.find_verified(HOST) == host
    assert await directory.find_verified(uuid4()) is None


async def test_pet_catalog_hides_pets_of_other_owners() -> None:
    catalog = InMemoryPetCatalog()
    owner, stranger, card = uuid4(), uuid4(), pet()
    catalog.add(owner, card)

    assert await catalog.has_any(owner)
    assert not await catalog.has_any(stranger)
    assert await catalog.snapshot(owner, card.pet_id) == card
    assert await catalog.snapshot(stranger, card.pet_id) is None


async def test_system_clock_gives_aware_now_and_today_in_its_time_zone() -> None:
    far_east = timezone(timedelta(hours=14))
    clock = SystemClock(far_east)

    now = clock.now()

    assert now.tzinfo is not None
    assert clock.today() == datetime.now(far_east).date()


async def test_logging_notifier_writes_identifiers_and_dates_only() -> None:
    event = booking(StayPeriod(date(2026, 12, 10), date(2026, 12, 12)), confirmed=False)
    requested = event.pull_events()[0]
    assert isinstance(requested, BookingRequested)

    with capture_logs() as records:
        await LoggingNotifier().booking_requested(requested)

    assert records == [
        {
            "event": "booking_requested_notified",
            "log_level": "info",
            "booking_id": str(event.id),
            "host_id": str(HOST),
            "check_in": "2026-12-10",
            "check_out": "2026-12-12",
        }
    ]

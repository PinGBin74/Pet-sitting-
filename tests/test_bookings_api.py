"""HTTP layer of bookings: status codes and body parsing (docs/api/resources.md, FR-05).

The scenario runs on real in-memory adapters; the composition root is replaced
through `dependency_overrides`, so every test starts with its own empty world.
"""

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from booking.adapters.in_memory_booking_repository import InMemoryBookingRepository
from booking.adapters.in_memory_host_directory import InMemoryHostDirectory
from booking.adapters.in_memory_pet_catalog import InMemoryPetCatalog
from booking.api.dependencies import get_create_booking
from booking.domain.booking import Booking, PetSnapshot, Species, StayPeriod
from booking.ports import BookableHost
from booking.services import CreateBooking
from tests.doubles import SpyNotifier, StubClock

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


@dataclass
class World:
    bookings: InMemoryBookingRepository
    hosts: InMemoryHostDirectory
    pets: InMemoryPetCatalog
    notifier: SpyNotifier
    owner_id: UUID
    host_id: UUID
    pet: PetSnapshot

    def body(self, **changes: Any) -> dict[str, str]:
        body = {
            "owner_id": str(self.owner_id),
            "host_id": str(self.host_id),
            "pet_id": str(self.pet.pet_id),
            "check_in": "2026-12-10",
            "check_out": "2026-12-12",
        }
        body.update({key: str(value) for key, value in changes.items()})
        return body


@pytest.fixture
def world(client: TestClient) -> Iterator[World]:
    world = World(
        bookings=InMemoryBookingRepository(),
        hosts=InMemoryHostDirectory(),
        pets=InMemoryPetCatalog(),
        notifier=SpyNotifier(),
        owner_id=uuid4(),
        host_id=uuid4(),
        pet=PetSnapshot(
            pet_id=uuid4(),
            species=Species.DOG,
            breed="Корги",
            weight_kg=Decimal("11.5"),
            vaccinated_on=date(2026, 5, 1),
        ),
    )
    world.hosts.add(BookableHost(host_id=world.host_id, capacity=1))
    world.pets.add(world.owner_id, world.pet)
    client.app.dependency_overrides[get_create_booking] = lambda: CreateBooking(  # type: ignore[attr-defined]
        bookings=world.bookings,
        hosts=world.hosts,
        pets=world.pets,
        notifier=world.notifier,
        clock=StubClock(NOW),
    )
    yield world
    client.app.dependency_overrides.pop(get_create_booking)  # type: ignore[attr-defined]


def test_valid_request_creates_booking_with_201(client: TestClient, world: World) -> None:
    response = client.post("/v1/bookings", json=world.body())

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "requested"
    assert body["pet_id"] == str(world.pet.pet_id)
    assert (body["check_in"], body["check_out"]) == ("2026-12-10", "2026-12-12")
    assert len(world.notifier.requested) == 1


def test_full_host_gives_409(client: TestClient, world: World) -> None:
    taken = Booking.request(
        booking_id=uuid4(),
        owner_id=uuid4(),
        host_id=world.host_id,
        pet=world.pet,
        period=StayPeriod(date(2026, 12, 11), date(2026, 12, 13)),
        now=NOW,
    )
    taken.confirm(NOW)
    asyncio.run(world.bookings.add(taken))

    response = client.post("/v1/bookings", json=world.body())

    assert response.status_code == 409


@pytest.mark.parametrize(
    ("changes", "status_code"),
    [
        ({"check_in": "2026-12-12", "check_out": "2026-12-12"}, 422),
        ({"check_in": "2026-11-30"}, 422),
        ({"owner_id": uuid4()}, 422),
        ({"pet_id": uuid4()}, 404),
        ({"host_id": uuid4()}, 404),
        ({"check_in": "not-a-date"}, 422),
    ],
    ids=[
        "zero nights is rejected (AC-05.4)",
        "check-in in the past is rejected (AC-04.5)",
        "owner without a pet card is rejected (AC-05.3)",
        "unknown or foreign pet looks missing (AC-05.6)",
        "unknown or unverified host looks missing (AC-05.6)",
        "malformed date is rejected by body parsing",
    ],
)
def test_rule_violation_maps_to_status_code(
    client: TestClient, world: World, changes: dict[str, Any], status_code: int
) -> None:
    response = client.post("/v1/bookings", json=world.body(**changes))

    assert response.status_code == status_code
    assert not world.notifier.requested


def test_real_composition_root_builds_the_scenario(client: TestClient) -> None:
    owner_without_pets = {
        "owner_id": str(uuid4()),
        "host_id": str(uuid4()),
        "pet_id": str(uuid4()),
        "check_in": "2999-01-01",
        "check_out": "2999-01-02",
    }

    response = client.post("/v1/bookings", json=owner_without_pets)

    assert response.status_code == 422

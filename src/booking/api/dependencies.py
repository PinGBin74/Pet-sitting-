"""Composition root: the only place where port implementations are chosen.

It belongs to the delivery layer because it wires FastAPI dependencies;
`domain/` and `services/` know nothing about the framework (ADR-0003).
Tests replace `get_create_booking` through `app.dependency_overrides`.
"""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from booking.adapters.in_memory_booking_repository import InMemoryBookingRepository
from booking.adapters.in_memory_host_directory import InMemoryHostDirectory
from booking.adapters.in_memory_pet_catalog import InMemoryPetCatalog
from booking.adapters.logging_notifier import LoggingNotifier
from booking.adapters.system_clock import SystemClock
from booking.config import Settings, get_settings
from booking.services import CreateBooking


# One instance per process: in-memory data must survive between requests.
@lru_cache(maxsize=1)
def _bookings() -> InMemoryBookingRepository:
    return InMemoryBookingRepository()


@lru_cache(maxsize=1)
def _hosts() -> InMemoryHostDirectory:
    return InMemoryHostDirectory()


@lru_cache(maxsize=1)
def _pets() -> InMemoryPetCatalog:
    return InMemoryPetCatalog()


def get_create_booking(
    settings: Annotated[Settings, Depends(get_settings)],
) -> CreateBooking:
    """Factory of the "create booking" scenario.

    `settings` is unused for now: in LR 4A the database connection comes from it
    and the in-memory repository is replaced by the PostgreSQL one here, and only here.
    """
    return CreateBooking(
        bookings=_bookings(),
        hosts=_hosts(),
        pets=_pets(),
        notifier=LoggingNotifier(),
        clock=SystemClock(),
    )

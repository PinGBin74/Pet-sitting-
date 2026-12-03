"""Composition root: the only place where port implementations are chosen.

It belongs to the delivery layer because it wires FastAPI dependencies;
`domain/` and `services/` know nothing about the framework (ADR-0003).
Tests replace `get_create_booking` through `app.dependency_overrides`.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request

from booking.adapters.db import UnitOfWork
from booking.adapters.logging_notifier import LoggingNotifier
from booking.adapters.postgres_booking_repository import PostgresBookingRepository
from booking.adapters.postgres_host_directory import PostgresHostDirectory
from booking.adapters.postgres_pet_catalog import PostgresPetCatalog
from booking.adapters.system_clock import SystemClock
from booking.config import Settings, get_settings
from booking.services.create_booking import CreateBooking


async def get_unit_of_work(request: Request) -> UnitOfWork:
    return UnitOfWork(request.app.state.pool)


async def get_create_booking(
    settings: Annotated[Settings, Depends(get_settings)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> AsyncIterator[CreateBooking]:
    """Build the scenario with a PostgreSQL-backed repository.

    The transaction is opened here, around the whole scenario:
    storage must not open transactions of its own.
    """
    async with uow.begin() as connection:
        yield CreateBooking(
            bookings=PostgresBookingRepository(connection),
            hosts=PostgresHostDirectory(connection),
            pets=PostgresPetCatalog(connection),
            notifier=LoggingNotifier(),
            clock=SystemClock(),
        )

"""Composition root: the only place where port implementations are chosen.

It belongs to the delivery layer because it wires FastAPI dependencies;
`domain/` and `services/` know nothing about the framework (ADR-0003).
Tests replace `get_create_booking` through `app.dependency_overrides`.
"""

from collections.abc import AsyncIterator
from typing import Annotated

import asyncpg
from fastapi import Depends, Request

from booking.adapters.db import UnitOfWork
from booking.adapters.logging_notifier import LoggingNotifier
from booking.adapters.postgres_booking_repository import PostgresBookingRepository
from booking.adapters.postgres_host_directory import PostgresHostDirectory
from booking.adapters.postgres_pet_catalog import PostgresPetCatalog
from booking.adapters.sql_booking import (
    DeferredNotifier as DeferredNotifier,
)
from booking.adapters.sql_booking import (
    SqlBookings as SqlBookings,
)
from booking.adapters.sql_booking import (
    SqlHosts as SqlHosts,
)
from booking.adapters.sql_booking import (
    SqlPets as SqlPets,
)
from booking.adapters.sql_booking import (
    restore as restore,
)
from booking.adapters.sql_booking import (
    save_state as save_state,
)
from booking.adapters.sql_booking import (
    snapshot_json as snapshot_json,
)
from booking.adapters.system_clock import SystemClock as SystemClock
from booking.config import Settings, get_settings
from booking.services.create_booking import CreateBooking


async def create_pool(settings: Settings) -> asyncpg.Pool:
    """Create the connection pool.

    command_timeout is mandatory: a query without a limit can occupy
    a pooled connection indefinitely, and a few such queries exhaust
    the pool while liveness checks still pass.
    """
    return await asyncpg.create_pool(
        dsn=str(settings.database_url),
        min_size=2,
        max_size=10,
        command_timeout=5.0,
    )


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

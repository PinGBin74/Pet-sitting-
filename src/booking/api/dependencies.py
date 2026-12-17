"""Composition root: the only place where port implementations are chosen.

It belongs to the delivery layer because it wires FastAPI dependencies;
`domain/` and `services/` know nothing about the framework (ADR-0003).
Tests replace `get_create_booking` through `app.dependency_overrides`.
"""

from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from typing import Annotated, cast

import asyncpg
import structlog
from fastapi import Depends, Request
from starlette.concurrency import run_in_threadpool

from booking.adapters.db import UnitOfWork
from booking.adapters.postgres_booking_repository import PostgresBookingRepository
from booking.adapters.postgres_host_directory import PostgresHostDirectory
from booking.adapters.postgres_pet_catalog import PostgresPetCatalog
from booking.adapters.rabbit_event_bus import RabbitEventBus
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
from booking.adapters.valkey_events import ValkeyCache, valkey_client
from booking.config import Settings, get_settings
from booking.ports.cache import Cache
from booking.ports.event_bus import Event, EventBus, TemporaryFailure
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


def get_event_bus(settings: Annotated[Settings, Depends(get_settings)]) -> EventBus:
    return RabbitEventBus(str(settings.broker_url))


def publish_committed(bus: EventBus, event: Event) -> None:
    try:
        bus.publish(event)
    except TemporaryFailure:
        # A broker outage cannot roll back an already committed booking.
        structlog.get_logger(__name__).warning(
            "event_publish_failed", event_id=str(event.id), event_kind=event.kind.value
        )
    else:
        # The same event_id appears in the worker's log: one event, end to end.
        structlog.get_logger(__name__).info(
            "event_published", event_id=str(event.id), event_kind=event.kind.value
        )


@contextmanager
def open_hosts_cache(settings: Settings) -> Iterator[Cache]:
    with valkey_client(str(settings.cache_url)) as client:
        yield ValkeyCache(client)


def get_hosts_cache(request: Request) -> Cache | None:
    return cast(Cache | None, getattr(request.app.state, "hosts_cache", None))


async def get_create_booking(
    bus: Annotated[EventBus, Depends(get_event_bus)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> AsyncIterator[CreateBooking]:
    """Build the scenario with a PostgreSQL-backed repository.

    The transaction is opened here, around the whole scenario:
    storage must not open transactions of its own.
    """
    notifier = DeferredNotifier()
    async with uow.begin() as connection:
        yield CreateBooking(
            bookings=PostgresBookingRepository(connection),
            hosts=PostgresHostDirectory(connection),
            pets=PostgresPetCatalog(connection),
            notifier=notifier,
            clock=SystemClock(),
        )
    for event in notifier.events:
        await run_in_threadpool(publish_committed, bus, Event.from_booking(event))

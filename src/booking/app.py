"""App factory"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from booking.api import bookings, system
from booking.api.dependencies import create_pool
from booking.api.middleware import RequestIdMiddleware
from booking.config import Settings, get_settings
from booking.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application; settings are read from the environment if not given"""
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.create_pool_on_startup:
            app.state.pool = await create_pool(settings)
            structlog.get_logger().info("database_pool_created", max_size=10)
        else:
            app.state.pool = None
        try:
            yield
        finally:
            if app.state.pool is not None:
                await app.state.pool.close()
                structlog.get_logger().info("database_pool_closed")

    app = FastAPI(title="Pet-sitting API", version=settings.app_version, lifespan=lifespan)
    app.dependency_overrides[get_settings] = lambda: settings
    app.add_middleware(RequestIdMiddleware)
    app.include_router(system.router)
    app.include_router(bookings.router)

    return app

"""Application factory and resource lifetimes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from sqlalchemy import Engine

from booking.api import auth, bookings, catalog, system
from booking.api.dependencies import create_pool, open_hosts_cache
from booking.api.errors import install_error_handlers
from booking.api.headers import register_security
from booking.api.middleware import RequestIdMiddleware
from booking.api.rate_limit import RateLimiter
from booking.config import Settings, get_settings
from booking.logging import configure_logging
from booking.storage import build_engine


def create_app(settings: Settings | None = None, *, engine: Engine | None = None) -> FastAPI:
    """Build the app; an injected engine is owned and closed by its caller."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    database_engine = engine if engine is not None else build_engine(str(settings.database_url))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.pool = None
        try:
            if settings.create_pool_on_startup and engine is None:
                app.state.pool = await create_pool(settings)
                structlog.get_logger().info("database_pool_created", max_size=10)
            with open_hosts_cache(settings) as cache:
                app.state.hosts_cache = cache
                yield
        finally:
            if app.state.pool is not None:
                await app.state.pool.close()
                structlog.get_logger().info("database_pool_closed")
            if engine is None:
                database_engine.dispose()

    in_development = settings.environment == "development"
    app = FastAPI(
        title="Pet-sitting API",
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/docs" if in_development else None,
        redoc_url="/redoc" if in_development else None,
        openapi_url="/openapi.json" if in_development else None,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.state.settings = settings
    app.state.engine = database_engine
    app.state.rate_limiter = RateLimiter()
    install_error_handlers(app)
    app.add_middleware(RequestIdMiddleware)
    register_security(app, settings)
    app.include_router(system.router)
    app.include_router(auth.router)
    app.include_router(catalog.router)
    app.include_router(bookings.router)
    return app

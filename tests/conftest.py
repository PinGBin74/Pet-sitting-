"""Shared fixtures: a valid environment and a clean logging setup for every test."""

import logging
import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Protocol

import asyncpg
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from testcontainers.community.postgres import PostgresContainer

from booking.app import create_app
from booking.config import Settings, get_settings

TEST_DATABASE_URL = "postgresql://test:test@localhost:5432/test"

# The level of a test is the folder it lives in (docs/testing/strategy.md).
_LEVELS = ("unit", "integration", "contract")
# A test needs PostgreSQL exactly when it asks for one of these fixtures.
_POSTGRES_FIXTURES = {
    "postgres_container",
    "migrated_database_url",
    "pool",
    "connection",
    "seeded",
    "postgres_engine",
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    root = Path(__file__).resolve().parent
    for item in items:
        level = item.path.resolve().relative_to(root).parts[0]
        assert level in _LEVELS, f"{item.nodeid}: a test belongs in tests/<level>/"
        item.add_marker(level)
        if _POSTGRES_FIXTURES.intersection(getattr(item, "fixturenames", ())):
            item.add_marker("postgres")


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment="test",
        log_level="warning",
        app_version="0.0.0-test",
        database_url=TEST_DATABASE_URL,
        create_pool_on_startup=False,
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings=settings)) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CREATE_POOL_ON_STARTUP", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
    root = logging.getLogger()
    for handler in [h for h in root.handlers if getattr(h, "_booking_json_handler", False)]:
        root.removeHandler(handler)


class TestDatabase(Protocol):
    def get_connection_url(self) -> str: ...


class ExistingDatabase:
    def __init__(self, url: str) -> None:
        self.url = url

    def get_connection_url(self) -> str:
        return self.url


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[TestDatabase]:
    """Один контейнер на весь прогон: запуск занимает секунды."""
    external_url = os.environ.get("PETSITTING_TEST_DATABASE_URL")
    if external_url:
        yield ExistingDatabase(external_url)
        return
    with PostgresContainer("postgres:17-alpine", driver=None) as container:
        yield container


@pytest.fixture(scope="session")
def migrated_database_url(postgres_container: TestDatabase) -> str:
    """Применяет миграции один раз; все тесты видят одну схему"""
    url = postgres_container.get_connection_url()
    project_root = Path(__file__).resolve().parent.parent
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("script_location", str(project_root / "migrations"))
    # Добавляем +asyncpg для Alembic
    config.set_main_option("sqlalchemy.url", url.replace("postgresql://", "postgresql+asyncpg://"))
    command.upgrade(config, "head")
    return url


@pytest_asyncio.fixture(scope="session")
async def pool(migrated_database_url: str) -> AsyncIterator[asyncpg.Pool]:
    created = await asyncpg.create_pool(migrated_database_url, min_size=1, max_size=4)
    try:
        yield created
    finally:
        await created.close()


@pytest_asyncio.fixture
async def connection(pool: asyncpg.Pool) -> AsyncIterator[asyncpg.Connection]:
    """Изоляция откатом"""
    async with pool.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            yield conn
        finally:
            await transaction.rollback()


@pytest_asyncio.fixture
async def seeded(connection: asyncpg.Connection) -> asyncpg.Connection:
    """Data the repository tests rely on, loaded from seeds/."""
    seeds = Path(__file__).resolve().parent.parent / "seeds"
    for name in ("01_users.sql", "02_hosts.sql", "03_pets.sql"):
        await connection.execute((seeds / name).read_text(encoding="utf-8"))
    return connection

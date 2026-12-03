"""Shared fixtures: a valid environment and a clean logging setup for every test."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from testcontainers.postgres import PostgresContainer

from booking.app import create_app
from booking.config import Settings

TEST_DATABASE_URL = "postgresql://test:test@localhost:5432/test"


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
def _clean_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.chdir(tmp_path)


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    """Один контейнер на весь прогон: запуск занимает секунды."""
    with PostgresContainer("postgres:17-alpine", driver=None) as container:
        yield container


@pytest.fixture(scope="session")
def migrated_database_url(postgres_container: PostgresContainer) -> str:
    """Применяет миграции один раз; все тесты видят одну схему"""
    url = postgres_container.get_connection_url()
    config = Config("alembic.ini")
    config.set_main_option("script_location", "migrations")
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

"""Shared fixtures: a valid environment and a clean logging setup for every test."""

import logging
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from testcontainers.community.postgres import PostgresContainer

from booking.app import create_app
from booking.config import Settings, get_settings

TEST_DATABASE_URL = "postgresql://test:test@localhost:5432/test"

# The level of a test is the folder it lives in (docs/testing/strategy.md).
_LEVELS = ("unit", "integration", "contract")
# A test needs PostgreSQL exactly when it asks for one of these fixtures.
_POSTGRES_FIXTURES = {
    "postgres_container",
    "empty_database_url",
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


# A fixture type, not a test class; set outside the body so it is not a protocol member.
TestDatabase.__test__ = False  # type: ignore[attr-defined]


class ExistingDatabase:
    def __init__(self, url: str) -> None:
        self.url = url

    def get_connection_url(self) -> str:
        return self.url


@contextmanager
def fresh_database(server_url: str) -> Iterator[str]:
    """A new, empty database on the same server; dropped afterwards.

    Extensions such as btree_gist belong to a whole database, not to a schema, so
    tests that share a database share them too: one test dropping the extension
    broke the others in a parallel run (docs/testing/flaky.md). A database of its
    own is the unit of isolation.
    """
    name = f"petsitting_test_{uuid4().hex[:12]}"
    server = make_url(server_url).set(drivername="postgresql+psycopg")
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
        yield server.set(drivername="postgresql", database=name).render_as_string(
            hide_password=False
        )
    finally:
        with admin.connect() as connection:
            connection.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.dispose()


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[TestDatabase]:
    """Один сервер на весь прогон, у каждого процесса прогона — своя база.

    With PETSITTING_TEST_DATABASE_URL (as in CI) every pytest-xdist worker would
    otherwise use the same database; a container of our own is private already.
    """
    external_url = os.environ.get("PETSITTING_TEST_DATABASE_URL")
    if external_url:
        with fresh_database(external_url) as url:
            yield ExistingDatabase(url)
        return
    with PostgresContainer("postgres:17-alpine", driver=None) as container:
        yield container


@pytest.fixture
def empty_database_url(postgres_container: TestDatabase) -> Iterator[str]:
    """An empty database for tests that change the whole schema, such as migrations."""
    with fresh_database(postgres_container.get_connection_url()) as url:
        yield url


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

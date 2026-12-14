"""Unit tests for PostgreSQL adapters using a fake connection.

These tests check the logic of adapters without a real database:
whether a missing row turns into None, and whether the SQL is passed correctly.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from booking.adapters.postgres_host_directory import PostgresHostDirectory
from booking.adapters.postgres_pet_catalog import PostgresPetCatalog
from booking.domain.booking import Species


@pytest.fixture
def fake_connection() -> MagicMock:
    """A fake asyncpg connection whose fetchrow is an AsyncMock."""
    connection = MagicMock()
    connection.fetchrow = AsyncMock()
    return connection


# --- PostgresHostDirectory ---


async def test_host_directory_returns_none_for_unknown_host(
    fake_connection: MagicMock,
) -> None:
    """If the database returns no row, the directory returns None."""
    fake_connection.fetchrow.return_value = None
    directory = PostgresHostDirectory(fake_connection)

    result = await directory.find_verified(uuid4())

    assert result is None
    fake_connection.fetchrow.assert_awaited_once()


async def test_host_directory_returns_bookable_host(
    fake_connection: MagicMock,
) -> None:
    """If the row exists, it is mapped to BookableHost."""
    host_id = uuid4()
    fake_connection.fetchrow.return_value = {
        "id": host_id,
        "capacity": 5,
    }
    directory = PostgresHostDirectory(fake_connection)

    result = await directory.find_verified(host_id)

    assert result is not None
    assert result.host_id == host_id
    assert result.capacity == 5


# --- PostgresPetCatalog ---


async def test_pet_catalog_has_any_returns_false_for_owner_without_pets(
    fake_connection: MagicMock,
) -> None:
    """If the owner has no pets, has_any returns False."""
    fake_connection.fetchrow.return_value = {"has_any": False}
    catalog = PostgresPetCatalog(fake_connection)

    result = await catalog.has_any(uuid4())

    assert result is False


async def test_pet_catalog_has_any_returns_true_for_owner_with_pets(
    fake_connection: MagicMock,
) -> None:
    """If the owner has pets, has_any returns True."""
    fake_connection.fetchrow.return_value = {"has_any": True}
    catalog = PostgresPetCatalog(fake_connection)

    result = await catalog.has_any(uuid4())

    assert result is True


async def test_pet_catalog_snapshot_returns_none_for_missing_pet(
    fake_connection: MagicMock,
) -> None:
    """If the pet is not found, snapshot returns None."""
    fake_connection.fetchrow.return_value = None
    catalog = PostgresPetCatalog(fake_connection)

    result = await catalog.snapshot(uuid4(), uuid4())

    assert result is None


async def test_pet_catalog_snapshot_returns_pet_snapshot(
    fake_connection: MagicMock,
) -> None:
    """If the pet is found, it is mapped to PetSnapshot."""
    pet_id = uuid4()
    owner_id = uuid4()
    fake_connection.fetchrow.return_value = {
        "id": pet_id,
        "species": "dog",
        "breed": "Corgi",
        "weight": 11,
        "vaccination_date": None,
        "notes": None,  # Проверяем, что None превращается в пустую строку
    }
    catalog = PostgresPetCatalog(fake_connection)

    result = await catalog.snapshot(owner_id, pet_id)

    assert result is not None
    assert result.pet_id == pet_id
    assert result.species == Species.DOG
    assert result.breed == "Corgi"
    assert result.weight_kg == 11
    assert result.notes == ""  # None -> ""

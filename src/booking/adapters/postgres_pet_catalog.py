from uuid import UUID

import asyncpg

from booking.domain.booking import PetSnapshot, Species

_HAS_ANY = """
    SELECT EXISTS (SELECT 1 FROM pets WHERE owner_id = $1) AS has_any
"""

_SNAPSHOT = """
    SELECT id, owner_id, species, breed, weight, vaccination_date, notes
      FROM pets
     WHERE owner_id = $1 AND id = $2
"""


class PostgresPetCatalog:
    """Implements PetCatalog over a PostgreSQL connection."""

    def __init__(self, connection: asyncpg.Connection) -> None:
        self._connection = connection

    async def has_any(self, owner_id: UUID) -> bool:
        row = await self._connection.fetchrow(_HAS_ANY, owner_id)
        return bool(row["has_any"])

    async def snapshot(self, owner_id: UUID, pet_id: UUID) -> PetSnapshot | None:
        row = await self._connection.fetchrow(_SNAPSHOT, owner_id, pet_id)
        if row is None:
            return None
        return PetSnapshot(
            pet_id=row["id"],
            species=Species(row["species"]),
            breed=row["breed"],
            weight_kg=row["weight"],
            vaccinated_on=row["vaccination_date"],
            notes=row["notes"] or "",
        )

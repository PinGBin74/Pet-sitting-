from uuid import UUID

import asyncpg

from booking.ports import BookableHost

_FIND_VERIFIED = """
    SELECT id, user_id, district, price_per_night, capacity
      FROM hosts
     WHERE id = $1 AND status = 'approved'
"""


class PostgresHostDirectory:
    """Implements HostDirectory over a PostgreSQL connection."""

    def __init__(self, connection: asyncpg.Connection) -> None:
        self._connection = connection

    async def find_verified(self, host_id: UUID) -> BookableHost | None:
        row = await self._connection.fetchrow(_FIND_VERIFIED, host_id)
        if row is None:
            return None
        return BookableHost(
            host_id=row["id"],
            capacity=row["capacity"],
        )

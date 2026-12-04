"""Query plans at 50 000 bookings: EXPLAIN ANALYZE with and without each index.

    uv run python scripts/query_plans.py              # own PostgreSQL in a container
    uv run python scripts/query_plans.py <dsn>        # an existing, migrated database

Everything runs in one transaction that is rolled back: the database is left
as it was. The output is Markdown for docs/architecture/data-notes.md.
"""

import asyncio
import hashlib
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from uuid import UUID

import asyncpg

from booking.adapters.postgres_booking_repository import _FIND_CONFIRMED_OVERLAPPING
from booking.adapters.postgres_pet_catalog import _HAS_ANY

BOOKINGS = 50_000
HOSTS = 500
OWNERS = 5_000

_FILL = f"""
    INSERT INTO users (id, email, display_name)
    SELECT md5('user' || n)::uuid, 'user' || n || '@example.com', 'User ' || n
      FROM generate_series(1, {OWNERS + HOSTS}) AS n;

    INSERT INTO hosts (id, user_id, district, price_per_night, capacity, status)
    SELECT md5('host' || n)::uuid, md5('user' || ({OWNERS} + n))::uuid,
           'District ' || (n % 20), 1000, 1 + n % 3, 'approved'
      FROM generate_series(1, {HOSTS}) AS n;

    INSERT INTO pets (id, owner_id, species, breed, weight)
    SELECT md5('pet' || n)::uuid, md5('user' || n)::uuid, 'cat', 'Сибирская', 4
      FROM generate_series(1, {OWNERS}) AS n;

    -- Two years of stays, 1-14 nights; a third confirmed, the rest spread over
    -- the other statuses, as in a working service.
    INSERT INTO bookings (id, host_id, owner_id, pet_id, check_in, check_out, status,
                          pet_snapshot, cancel_reason)
    SELECT md5('booking' || n)::uuid,
           md5('host' || (1 + n % {HOSTS}))::uuid,
           md5('user' || (1 + n % {OWNERS}))::uuid,
           md5('pet'  || (1 + n % {OWNERS}))::uuid,
           date '2025-01-01' + (n * 7919 % 730),
           date '2025-01-01' + (n * 7919 % 730) + 1 + n % 14,
           (ARRAY['confirmed', 'requested', 'declined', 'cancelled', 'expired'])[1 + n % 5],
           '{{}}'::jsonb,
           'plans'
      FROM generate_series(1, {BOOKINGS}) AS n;

    ANALYZE users, hosts, pets, bookings;
"""

_OWNER_RECENT = """
    SELECT id, host_id, check_in, check_out, status
      FROM bookings
     WHERE owner_id = $1
     ORDER BY check_in DESC
     LIMIT 20
"""


@dataclass(frozen=True)
class Probe:
    title: str
    query: str
    args: tuple[object, ...]
    index: str
    create_index: str  # how to build the index if the schema has none yet


# The same identifiers the fill builds with md5('host' || n) in SQL.
HOST = UUID(hashlib.md5(b"host1").hexdigest())
OWNER = UUID(hashlib.md5(b"user1").hexdigest())
# A host's user account: no pet cards, so EXISTS cannot stop early (AC-05.3 path).
OWNER_WITHOUT_PETS = UUID(hashlib.md5(f"user{OWNERS + 1}".encode()).hexdigest())

PROBES = [
    Probe(
        "Подтверждённые брони хоста, пересекающие период (сценарий «создать бронь», FR-05/FR-06)",
        _FIND_CONFIRMED_OVERLAPPING,
        (HOST, date(2026, 3, 10), date(2026, 3, 17)),
        "bookings_confirmed_stay_idx",
        "",
    ),
    Probe(
        "Мои брони, свежие сверху (GET /v1/bookings?as=owner, ЛР 4Б)",
        _OWNER_RECENT,
        (OWNER,),
        "bookings_owner_recent_idx",
        "",
    ),
    Probe(
        "Есть ли у владельца карточка питомца (AC-05.3)",
        _HAS_ANY,
        (OWNER_WITHOUT_PETS,),
        "pets_owner_idx",
        "CREATE INDEX pets_owner_idx ON pets (owner_id)",
    ),
]


async def _plan(connection: asyncpg.Connection, probe: Probe) -> str:
    rows = await connection.fetch(
        "EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, SUMMARY ON) " + probe.query, *probe.args
    )
    return "\n".join(row[0] for row in rows)


class _Undo(Exception):
    """Raised to roll a savepoint back."""


async def _plan_without(connection: asyncpg.Connection, probe: Probe) -> str:
    """Plan with the index dropped inside a savepoint that is then rolled back."""
    plan = ""
    try:
        async with connection.transaction():
            await connection.execute(f"DROP INDEX {probe.index}")
            plan = await _plan(connection, probe)
            raise _Undo
    except _Undo:
        pass
    return plan


async def _index_exists(connection: asyncpg.Connection, name: str) -> bool:
    return bool(await connection.fetchval("SELECT to_regclass($1) IS NOT NULL", name))


async def report(dsn: str) -> str:
    connection = await asyncpg.connect(dsn)
    out = [f"Объём: {BOOKINGS} броней, {HOSTS} хостов, {OWNERS} владельцев.\n"]
    try:
        transaction = connection.transaction()
        await transaction.start()
        try:
            await connection.execute(_FILL)
            for probe in PROBES:
                if not await _index_exists(connection, probe.index):
                    await connection.execute(probe.create_index)
                    out.append(f"*`{probe.index}` нет в схеме — создан для сравнения.*\n")
                with_index = await _plan(connection, probe)
                without_index = await _plan_without(connection, probe)
                out.append(f"### {probe.title}\n")
                out.append(f"Индекс `{probe.index}`.\n")
                out.append(f"**Без индекса:**\n\n```text\n{without_index}\n```\n")
                out.append(f"**С индексом:**\n\n```text\n{with_index}\n```\n")
        finally:
            await transaction.rollback()
    finally:
        await connection.close()
    return "\n".join(out)


def _container_dsn() -> tuple[object, str]:
    from alembic import command
    from alembic.config import Config
    from testcontainers.postgres import PostgresContainer

    container = PostgresContainer("postgres:17-alpine", driver=None)
    container.start()
    dsn = container.get_connection_url()
    root = Path(__file__).resolve().parent.parent
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    config.set_main_option("sqlalchemy.url", dsn.replace("postgresql://", "postgresql+asyncpg://"))
    command.upgrade(config, "head")
    return container, dsn


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    if len(sys.argv) > 1:
        print(asyncio.run(report(sys.argv[1])))
        return
    container, dsn = _container_dsn()
    try:
        print(asyncio.run(report(dsn)))
    finally:
        container.stop()  # type: ignore[attr-defined]


if __name__ == "__main__":
    main()

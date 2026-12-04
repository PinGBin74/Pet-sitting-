"""Optional PostgreSQL proof of migrations and locks; each test owns one schema.

Set PETSITTING_TEST_DATABASE_URL to a disposable PostgreSQL database. The suite
creates a unique schema and drops only that schema when the test finishes.
"""

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect, select, text
from sqlalchemy.orm import Session

from booking.migrate import migrate
from booking.storage import (
    Base,
    BookingRow,
    HostRow,
    PetRow,
    RefreshTokenRow,
    UserRow,
    build_engine,
)


def migration_head() -> str:
    root = Path(__file__).resolve().parent.parent
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    head = ScriptDirectory.from_config(config).get_current_head()
    assert head is not None
    return head


@pytest.fixture
def postgres_engine() -> Iterator[Engine]:
    url = os.environ.get("PETSITTING_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PETSITTING_TEST_DATABASE_URL is not configured")
    admin = build_engine(url)
    schema = f"petsitting_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = create_engine(admin.url, connect_args={"options": f"-csearch_path={schema},public"})
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()


def test_postgres_api_connection_retains_five_second_command_timeout(
    postgres_engine: Engine,
) -> None:
    engine = build_engine(postgres_engine.url.render_as_string(hide_password=False))
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SHOW statement_timeout")) == "5s"
            assert (
                connection.connection.driver_connection.info.get_parameters()["connect_timeout"]
                == "5"
            )
    finally:
        engine.dispose()


def test_postgres_migrations_serialize_and_are_repeatable(postgres_engine: Engine) -> None:
    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(migrate, [postgres_engine, postgres_engine]))
    migrate(postgres_engine)
    inspector = inspect(postgres_engine)
    assert set(Base.metadata.tables) <= set(inspector.get_table_names())
    for table in Base.metadata.sorted_tables:
        assert {column["name"] for column in inspector.get_columns(table.name)} == set(
            table.columns.keys()
        )
    with postgres_engine.connect() as connection:
        assert connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalars().all() == [migration_head()]


def test_postgres_migrations_do_not_reuse_a_fallback_schemas_version(
    postgres_engine: Engine,
) -> None:
    migrate(postgres_engine)
    with postgres_engine.connect() as connection:
        fallback_schema = connection.scalar(text("SELECT current_schema()"))
    target_schema = f"petsitting_target_{uuid4().hex}"
    with postgres_engine.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{target_schema}"')
    target = create_engine(
        postgres_engine.url,
        connect_args={"options": f"-csearch_path={target_schema},{fallback_schema},public"},
    )
    try:
        migrate(target)
        with target.connect() as connection:
            assert connection.scalar(text("SELECT current_schema()")) == target_schema
            assert (
                connection.scalar(
                    text("SELECT to_regclass(:table_name)"),
                    {"table_name": f"{target_schema}.users"},
                )
                is not None
            )
            assert (
                connection.scalar(
                    text(f'SELECT version_num FROM "{target_schema}".alembic_version')
                )
                == migration_head()
            )
    finally:
        target.dispose()
        with postgres_engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{target_schema}" CASCADE')


def test_postgres_round_trips_snapshot_and_utc_timestamps(postgres_engine: Engine) -> None:
    migrate(postgres_engine)
    owner_id, host_user_id, host_id, pet_id, booking_id = (str(uuid4()) for _ in range(5))
    requested_at = datetime.now(UTC)
    expiry = requested_at + timedelta(days=7)
    check_in = date.today() + timedelta(days=10)
    snapshot = {
        "pet_id": pet_id,
        "species": "cat",
        "breed": "Mixed",
        "weight_kg": "4.500",
        "vaccinated_on": None,
        "notes": "quiet",
    }
    with Session(postgres_engine) as session:
        session.add_all(
            UserRow(
                id=user_id,
                email=f"{user_id}@example.org",
                display_name="User",
                password_hash="$argon2id$persisted",
            )
            for user_id in (owner_id, host_user_id)
        )
        session.flush()
        session.add(
            HostRow(
                id=host_id,
                user_id=host_user_id,
                district="Central",
                price_per_night=800,
                capacity=1,
                status="approved",
            )
        )
        session.add(
            PetRow(
                id=pet_id,
                owner_id=owner_id,
                species="cat",
                breed="Mixed",
                weight_kg=Decimal("4.5"),
                vaccinated_on=None,
                notes="quiet",
            )
        )
        session.flush()
        session.add(
            BookingRow(
                id=booking_id,
                owner_id=owner_id,
                host_id=host_id,
                pet_snapshot=snapshot,
                check_in=check_in,
                check_out=check_in + timedelta(days=2),
                requested_at=requested_at,
            )
        )
        session.add(RefreshTokenRow(token_hash="digest", user_id=owner_id, expires_at=expiry))
        session.commit()
    with Session(postgres_engine) as session:
        booking = session.get(BookingRow, booking_id)
        refresh = session.get(RefreshTokenRow, "digest")
        assert booking is not None and booking.pet_snapshot == snapshot
        assert booking.requested_at == requested_at and booking.requested_at.tzinfo is UTC
        assert refresh is not None and refresh.expires_at == expiry
        assert session.scalar(select(PetRow.weight_kg).where(PetRow.id == pet_id)) == Decimal(
            "4.500"
        )

    decided_at = requested_at + timedelta(minutes=10)
    cancelled_at = requested_at + timedelta(minutes=20)
    with Session(postgres_engine) as session:
        booking = session.get(BookingRow, booking_id)
        assert booking is not None
        booking.status = "cancelled"
        booking.decided_at = decided_at
        booking.cancelled_at = cancelled_at
        booking.cancelled_by = owner_id
        booking.cancel_reason = "plans changed"
        pet = session.get(PetRow, pet_id)
        assert pet is not None
        pet.notes = None  # The upstream schema allows legacy empty notes as NULL.
        session.commit()
    with postgres_engine.connect() as connection:
        schema = connection.scalar(text("SELECT current_schema()"))

    # The existing asyncpg repository and new ORM must restore the same aggregate.
    import asyncio
    from uuid import UUID

    import asyncpg

    from booking.adapters.postgres_booking_repository import PostgresBookingRepository
    from booking.adapters.postgres_pet_catalog import PostgresPetCatalog

    async def read_existing_repository() -> None:
        dsn = postgres_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
        connection = await asyncpg.connect(dsn, server_settings={"search_path": schema})
        try:
            restored = await PostgresBookingRepository(connection).get(UUID(booking_id))
            assert restored is not None
            assert restored.decided_at == decided_at
            assert restored.cancellation is not None
            assert restored.cancellation.cancelled_at == cancelled_at
            assert restored.cancellation.reason == "plans changed"
            assert restored.pet.weight_kg == Decimal("4.500")
            pet = await PostgresPetCatalog(connection).snapshot(UUID(owner_id), UUID(pet_id))
            assert pet is not None and pet.notes == ""
        finally:
            await connection.close()

    asyncio.run(read_existing_repository())


def test_postgres_orm_reads_existing_accounts_without_inventing_passwords(
    postgres_engine: Engine,
) -> None:
    migrate(postgres_engine)
    user_id = str(uuid4())
    with postgres_engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO users (id, email, display_name, role)
                VALUES (CAST(:id AS uuid), :email, 'Existing user', 'user')
            """),
            {"id": user_id, "email": f"{user_id}@example.org"},
        )
    with Session(postgres_engine) as session:
        existing = session.get(UserRow, user_id)
        assert existing is not None
        assert existing.id == user_id
        assert existing.password_hash is None


def _booking_setup(engine: Engine) -> tuple[object, dict[str, str], dict[str, str]]:
    from booking.app import create_app
    from booking.security import create_access_token

    migrate(engine)
    owner_id, host_user_id, host_id, pet_id = (str(uuid4()) for _ in range(4))
    with Session(engine) as session:
        session.add_all(
            UserRow(
                id=user_id,
                email=f"{user_id}@example.org",
                display_name="User",
                password_hash="$argon2id$unused",
            )
            for user_id in (owner_id, host_user_id)
        )
        session.flush()
        session.add(
            HostRow(
                id=host_id,
                user_id=host_user_id,
                district="Central",
                price_per_night=800,
                capacity=1,
                status="approved",
            )
        )
        session.add(
            PetRow(
                id=pet_id,
                owner_id=owner_id,
                species="cat",
                breed="Mixed",
                weight_kg=Decimal("4.5"),
                vaccinated_on=date.today(),
                notes="quiet",
            )
        )
        session.commit()
    app = create_app(engine=engine)
    secret = app.state.settings.jwt_secret.get_secret_value()
    headers = {
        "owner": f"Bearer {create_access_token(owner_id, 'user', secret)}",
        "host": f"Bearer {create_access_token(host_user_id, 'user', secret)}",
    }
    body = {
        "host_id": host_id,
        "pet_id": pet_id,
        "check_in": str(date.today() + timedelta(days=10)),
        "check_out": str(date.today() + timedelta(days=12)),
    }
    return app, headers, body


def test_postgres_concurrent_booking_retries_create_one_booking(postgres_engine: Engine) -> None:
    from threading import Barrier

    from fastapi.testclient import TestClient
    from sqlalchemy import func

    from booking.storage import IdempotencyRow

    app, headers, body = _booking_setup(postgres_engine)
    barrier = Barrier(2)

    def create(_: int) -> tuple[int, dict]:
        with TestClient(app) as client:
            barrier.wait(timeout=10)
            response = client.post(
                "/v1/bookings",
                headers={"Authorization": headers["owner"], "Idempotency-Key": "same-request"},
                json=body,
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(create, range(2)))
    assert sorted(status for status, _ in results) == [200, 201], results
    assert results[0][1] == results[1][1]
    with Session(postgres_engine) as session:
        assert session.scalar(select(func.count()).select_from(BookingRow)) == 1
        assert session.scalar(select(func.count()).select_from(IdempotencyRow)) == 1


def test_postgres_concurrent_confirmations_respect_host_capacity(postgres_engine: Engine) -> None:
    from threading import Barrier

    from fastapi.testclient import TestClient
    from sqlalchemy import func

    app, headers, body = _booking_setup(postgres_engine)
    with TestClient(app) as client:
        booking_ids = []
        for key in ("first-key", "second-key"):
            response = client.post(
                "/v1/bookings",
                headers={"Authorization": headers["owner"], "Idempotency-Key": key},
                json=body,
            )
            assert response.status_code == 201, response.text
            booking_ids.append(response.json()["id"])
    barrier = Barrier(2)

    def confirm(booking_id: str) -> tuple[int, dict]:
        with TestClient(app) as client:
            barrier.wait(timeout=10)
            response = client.post(
                f"/v1/bookings/{booking_id}/decision",
                headers={"Authorization": headers["host"]},
                json={"result": "confirmed"},
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(confirm, booking_ids))
    assert sorted(status for status, _ in results) == [201, 409], results
    with Session(postgres_engine) as session:
        assert (
            session.scalar(
                select(func.count()).select_from(BookingRow).where(BookingRow.status == "confirmed")
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count()).select_from(BookingRow).where(BookingRow.status == "requested")
            )
            == 1
        )


def test_postgres_waiting_decision_refreshes_booking_state(postgres_engine: Engine) -> None:
    from threading import Barrier, Lock

    from fastapi.testclient import TestClient
    from sqlalchemy import event

    app, headers, body = _booking_setup(postgres_engine)
    with Session(postgres_engine) as session:
        host = session.get(HostRow, body["host_id"])
        assert host is not None
        # A stale second confirmation would fit capacity, so only a correct
        # state refresh after the host lock prevents the duplicate decision.
        host.capacity = 2
        session.commit()
    with TestClient(app) as client:
        created = client.post(
            "/v1/bookings",
            headers={"Authorization": headers["owner"], "Idempotency-Key": "decision-race"},
            json=body,
        )
        assert created.status_code == 201, created.text
        booking_id = created.json()["id"]
    barrier = Barrier(2)
    counter_lock = Lock()
    arrivals = 0

    def synchronize_host_reads(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        nonlocal arrivals
        if statement.lstrip().startswith("SELECT") and "FROM hosts" in statement:
            with counter_lock:
                arrivals += 1
                synchronize = arrivals <= 2
            if synchronize:
                # Both requests loaded the booking before either can obtain
                # its host lock; the loser must refresh that stale identity.
                barrier.wait(timeout=10)

    def confirm(_: int) -> tuple[int, dict]:
        with TestClient(app) as client:
            response = client.post(
                f"/v1/bookings/{booking_id}/decision",
                headers={"Authorization": headers["host"]},
                json={"result": "confirmed"},
            )
            return response.status_code, response.json()

    event.listen(postgres_engine, "before_cursor_execute", synchronize_host_reads)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(confirm, range(2)))
    finally:
        event.remove(postgres_engine, "before_cursor_execute", synchronize_host_reads)
    assert sorted(status for status, _ in results) == [201, 409], results
    conflict = next(body for status, body in results if status == 409)
    assert "Cannot confirm" in conflict["detail"] and "confirmed" in conflict["detail"]


def test_postgres_concurrent_key_with_different_bodies_rejects_one(postgres_engine: Engine) -> None:
    from threading import Barrier

    from fastapi.testclient import TestClient
    from sqlalchemy import func

    app, headers, body = _booking_setup(postgres_engine)
    barrier = Barrier(2)

    def create(index: int) -> tuple[int, dict]:
        payload = body | {
            "check_out": str(date.fromisoformat(body["check_out"]) + timedelta(days=index))
        }
        with TestClient(app) as client:
            barrier.wait(timeout=10)
            response = client.post(
                "/v1/bookings",
                headers={"Authorization": headers["owner"], "Idempotency-Key": "different-bodies"},
                json=payload,
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(create, range(2)))
    assert sorted(status for status, _ in results) == [201, 422], results
    with Session(postgres_engine) as session:
        assert session.scalar(select(func.count()).select_from(BookingRow)) == 1


def test_postgres_creation_and_cancellation_do_not_deadlock(postgres_engine: Engine) -> None:
    from threading import Event

    from fastapi.testclient import TestClient
    from sqlalchemy import event

    app, headers, body = _booking_setup(postgres_engine)
    with TestClient(app) as client:
        created = client.post(
            "/v1/bookings",
            headers={"Authorization": headers["owner"], "Idempotency-Key": "before-cancel"},
            json=body,
        )
        assert created.status_code == 201, created.text
        booking_id = created.json()["id"]
    cancellation_has_host = Event()
    creation_has_user = Event()

    def synchronize_lock_order(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        if not statement.lstrip().startswith("SELECT"):
            return
        if "FROM users" in statement and (
            "FOR UPDATE" in statement or "FOR NO KEY UPDATE" in statement
        ):
            creation_has_user.set()
        if (
            "FROM hosts" in statement
            and "FOR UPDATE" in statement
            and not cancellation_has_host.is_set()
        ):
            cancellation_has_host.set()
            assert creation_has_user.wait(timeout=10), "Creation did not acquire its user lock"

    def cancel() -> tuple[int, dict]:
        with TestClient(app) as client:
            response = client.post(
                f"/v1/bookings/{booking_id}/cancellation",
                headers={"Authorization": headers["owner"]},
                json={"reason": "plans changed"},
            )
            return response.status_code, response.json()

    def create() -> tuple[int, dict]:
        assert cancellation_has_host.wait(timeout=10), "Cancellation did not acquire its host lock"
        with TestClient(app) as client:
            response = client.post(
                "/v1/bookings",
                headers={"Authorization": headers["owner"], "Idempotency-Key": "during-cancel"},
                json=body,
            )
            return response.status_code, response.json()

    event.listen(postgres_engine, "after_cursor_execute", synchronize_lock_order)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            cancellation = executor.submit(cancel)
            creation = executor.submit(create)
            results = [cancellation.result(timeout=20), creation.result(timeout=20)]
    finally:
        event.remove(postgres_engine, "after_cursor_execute", synchronize_lock_order)
    assert [status for status, _ in results] == [201, 201], results
    with Session(postgres_engine) as session:
        assert session.get(BookingRow, booking_id).status == "cancelled"
        assert len(session.scalars(select(BookingRow)).all()) == 2


@pytest.mark.parametrize(
    ("path", "body", "who"),
    [
        # Past bigint: PostgreSQL refuses the number (schemathesis finding, was 500).
        ("/v1/hosts", {"district": "Central", "price_per_night": 2**63, "capacity": 2}, "owner"),
        # NUL in text: PostgreSQL refuses the character (schemathesis finding, was 500).
        (
            "/v1/users",
            {"email": "nul@example.org", "display_name": "a\x00b", "password": "eight123"},
            None,
        ),
    ],
)
def test_postgres_unstorable_values_are_422_not_500(
    postgres_engine: Engine, path: str, body: dict[str, object], who: str | None
) -> None:
    from fastapi.testclient import TestClient

    app, headers, _ = _booking_setup(postgres_engine)
    with TestClient(app, base_url="https://testserver") as client:
        response = client.post(
            path, json=body, headers={"Authorization": headers[who]} if who else {}
        )
    assert response.status_code == 422, response.text
    assert response.json()["errors"] == [{"field": "body", "message": "Value cannot be stored"}]

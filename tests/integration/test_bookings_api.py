"""Authenticated booking HTTP use cases with real persistence and access checks.

Includes the original HTTP body/domain-error checks and transaction regressions.
"""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from booking.api.dependencies import get_event_bus
from booking.app import create_app
from booking.config import Settings
from booking.ports.event_bus import Event, EventKind
from booking.security import create_access_token
from booking.storage import Base, BookingRow, HostRow, IdempotencyRow, PetRow, UserRow, build_engine
from tests.contract_helpers import validate_response


@pytest.fixture
def context(tmp_path: Path) -> Iterator[dict[str, Any]]:
    engine = build_engine(f"sqlite:///{tmp_path / 'bookings.sqlite3'}")
    Base.metadata.create_all(engine)
    settings = Settings(
        database_url="postgresql://test:test@localhost/test", create_pool_on_startup=False
    )
    app = create_app(settings, engine=engine)
    ids = {name: str(uuid4()) for name in ("owner", "host_user", "stranger", "host", "pet")}
    with Session(engine) as session:
        for name in ("owner", "host_user", "stranger"):
            session.add(
                UserRow(
                    id=ids[name],
                    email=f"{name}@example.org",
                    display_name=name,
                    password_hash="unused",
                    role="user",
                )
            )
        session.flush()
        session.add(
            HostRow(
                id=ids["host"],
                user_id=ids["host_user"],
                district="central",
                price_per_night=500,
                capacity=1,
                status="approved",
            )
        )
        session.add(
            PetRow(
                id=ids["pet"],
                owner_id=ids["owner"],
                species="cat",
                breed="mixed",
                weight_kg=4,
                vaccinated_on=date.today(),
                notes="gentle",
            )
        )
        session.commit()
    headers = {
        name: {
            "Authorization": "Bearer "
            + create_access_token(
                ids[name], "user", app.state.settings.jwt_secret.get_secret_value()
            )
        }
        for name in ("owner", "host_user", "stranger")
    }
    body = {
        "host_id": ids["host"],
        "pet_id": ids["pet"],
        "check_in": str(date.today() + timedelta(days=2)),
        "check_out": str(date.today() + timedelta(days=5)),
    }
    try:
        with TestClient(app) as client:
            yield {"client": client, "engine": engine, "ids": ids, "headers": headers, "body": body}
    finally:
        engine.dispose()


def create(context: dict[str, Any], key: str = "booking-1", **changes: Any) -> Any:
    return context["client"].post(
        "/v1/bookings",
        json=context["body"] | changes,
        headers=context["headers"]["owner"] | {"Idempotency-Key": key},
    )


def test_legacy_cancellation_keeps_its_actor_and_reason(context: dict[str, Any]) -> None:
    response = create(context)
    assert response.status_code == 201
    with Session(context["engine"]) as session:
        row = session.get(BookingRow, response.json()["id"])
        assert row
        row.status = "cancelled"
        row.cancelled_by = context["ids"]["owner"]
        row.cancel_reason = "Legacy cancellation"
        row.cancelled_at = None
        session.commit()
    restored = context["client"].get(
        response.headers["Location"], headers=context["headers"]["owner"]
    )
    assert restored.status_code == 200
    assert restored.json()["status"] == "cancelled"
    from booking.api.dependencies import restore

    with Session(context["engine"]) as session:
        row = session.get(BookingRow, response.json()["id"])
        assert row
        cancellation = restore(row).cancellation
        assert cancellation is not None
        assert str(cancellation.cancelled_by) == context["ids"]["owner"]
        assert cancellation.reason == "Legacy cancellation"
        assert cancellation.cancelled_at == row.requested_at


def test_valid_request_creates_booking_with_201(context: dict[str, Any]) -> None:
    response = create(context)
    assert response.status_code == 201
    validate_response(response, "post", "/v1/bookings")
    assert response.json()["status"] == "requested"
    assert response.json()["owner_id"] == context["ids"]["owner"]
    assert response.json()["pet"]["pet_id"] == context["ids"]["pet"]
    assert response.json()["check_in"] == context["body"]["check_in"]
    with Session(context["engine"]) as session:
        assert len(session.scalars(select(BookingRow)).all()) == 1


def test_create_and_replay_are_one_persisted_booking(context: dict[str, Any]) -> None:
    first, repeat = create(context), create(context)
    assert first.status_code == 201
    assert repeat.status_code == 200
    validate_response(repeat, "post", "/v1/bookings")
    assert first.json() == repeat.json()
    assert first.headers["Location"] == f"/v1/bookings/{first.json()['id']}"
    assert first.json()["counterpart_contact"] is None
    with Session(context["engine"]) as session:
        assert len(session.scalars(select(BookingRow)).all()) == 1


def test_committed_transitions_publish_once(context: dict[str, Any]) -> None:
    deliveries: list[tuple[EventKind, str]] = []

    class ObservingBus:
        def publish(self, event: Event) -> None:
            with Session(context["engine"]) as session:
                row = session.get(BookingRow, str(event.subject_id))
                assert row is not None
                deliveries.append((event.kind, row.status))

    client = context["client"]
    client.app.dependency_overrides[get_event_bus] = ObservingBus
    first = create(context)
    assert first.status_code == 201
    assert create(context).status_code == 200
    path = first.headers["Location"]
    assert (
        client.post(
            f"{path}/decision",
            headers=context["headers"]["host_user"],
            json={"result": "confirmed"},
        ).status_code
        == 201
    )
    assert (
        client.post(f"{path}/cancellation", headers=context["headers"]["owner"]).status_code == 201
    )
    assert (
        client.post(f"{path}/cancellation", headers=context["headers"]["owner"]).status_code == 200
    )
    assert deliveries == [
        (EventKind.BOOKING_REQUESTED, "requested"),
        (EventKind.BOOKING_CONFIRMED, "confirmed"),
        (EventKind.BOOKING_CANCELLED, "cancelled"),
    ]


def test_key_with_changed_payload_is_422(context: dict[str, Any]) -> None:
    assert create(context).status_code == 201
    response = create(context, check_out=str(date.today() + timedelta(days=6)))
    assert response.status_code == 422


@pytest.mark.parametrize("field", ["owner_id", "status", "role"])
def test_no_mass_assignment(context: dict[str, Any], field: str) -> None:
    response = create(context, **{field: context["ids"]["stranger"]})
    assert response.status_code == 422


IN_A_MONTH = date.today() + timedelta(days=30)


@pytest.mark.parametrize(
    ("changes", "status_code"),
    [
        # Relative to today: a fixed "2026-12-12" turned into a past check-in after that
        # day and kept passing for the wrong reason (docs/testing/flaky.md).
        ({"check_in": str(IN_A_MONTH), "check_out": str(IN_A_MONTH)}, 422),
        ({"check_in": "2000-01-01"}, 422),
        ({"owner_id": str(uuid4())}, 422),
        ({"pet_id": str(uuid4())}, 404),
        ({"host_id": str(uuid4())}, 404),
        ({"check_in": "not-a-date"}, 422),
    ],
    ids=[
        "zero nights",
        "past check-in",
        "owner injection",
        "unknown pet",
        "unknown host",
        "malformed date",
    ],
)
def test_rule_violation_maps_to_status_code(
    context: dict[str, Any], changes: dict[str, Any], status_code: int
) -> None:
    response = create(context, **changes)
    assert response.status_code == status_code
    with Session(context["engine"]) as session:
        assert not session.scalars(select(BookingRow)).all()


def test_missing_pet_card_is_422(context: dict[str, Any]) -> None:
    response = context["client"].post(
        "/v1/bookings",
        json=context["body"],
        headers=context["headers"]["stranger"] | {"Idempotency-Key": "no-card-1"},
    )
    assert response.status_code == 422


def test_foreign_pet_and_hidden_host(context: dict[str, Any]) -> None:
    with Session(context["engine"]) as session:
        session.add(
            PetRow(
                owner_id=context["ids"]["stranger"],
                species="dog",
                breed="mixed",
                weight_kg=10,
                notes="other owner's pet",
            )
        )
        session.commit()
    response = context["client"].post(
        "/v1/bookings",
        json=context["body"],
        headers=context["headers"]["stranger"] | {"Idempotency-Key": "foreign-1"},
    )
    assert response.status_code == 404
    with Session(context["engine"]) as session:
        host = session.get(HostRow, context["ids"]["host"])
        assert host
        host.status = "pending"
        session.commit()
    assert create(context).status_code == 404


def test_booking_access_list_and_host_decision(context: dict[str, Any]) -> None:
    client, headers = context["client"], context["headers"]
    response = create(context)
    assert response.status_code == 201
    location = response.headers["Location"]
    assert client.get(location).status_code == 401
    hidden = client.get(location, headers=headers["stranger"])
    missing = client.get(f"/v1/bookings/{uuid4()}", headers=headers["stranger"])
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json()["detail"] == missing.json()["detail"]
    assert (
        client.post(
            location + "/decision", json={"result": "confirmed"}, headers=headers["owner"]
        ).status_code
        == 404
    )
    confirmed = client.post(
        location + "/decision", json={"result": "confirmed"}, headers=headers["host_user"]
    )
    assert confirmed.status_code == 201
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["counterpart_contact"]["email"] == "owner@example.org"
    assert client.get("/v1/bookings?as=host", headers=headers["host_user"]).json()["items"]
    assert client.get("/v1/bookings?as=owner", headers=headers["stranger"]).json()["items"] == []
    assert client.get("/v1/bookings?limit=101", headers=headers["owner"]).status_code == 422
    assert (
        client.post(
            location + "/decision", json={"result": "declined"}, headers=headers["host_user"]
        ).status_code
        == 409
    )


def test_full_host_gives_409(context: dict[str, Any]) -> None:
    first = create(context)
    confirmed = context["client"].post(
        first.headers["Location"] + "/decision",
        json={"result": "confirmed"},
        headers=context["headers"]["host_user"],
    )
    assert confirmed.status_code == 201
    full = create(context, "another-booking")
    assert full.status_code == 409
    # The client tells "no place" from "the booking changed" by type, not by text
    assert full.json()["type"] == "https://petsitting.example/problems/capacity-exceeded"


def test_capacity_and_cancellation_release(context: dict[str, Any]) -> None:
    client, headers = context["client"], context["headers"]
    first, second = create(context), create(context, "booking-2")
    assert first.status_code == second.status_code == 201
    first_path, second_path = first.headers["Location"], second.headers["Location"]
    assert (
        client.post(
            first_path + "/decision", json={"result": "confirmed"}, headers=headers["host_user"]
        ).status_code
        == 201
    )
    assert (
        client.post(
            second_path + "/decision", json={"result": "confirmed"}, headers=headers["host_user"]
        ).status_code
        == 409
    )
    assert (
        client.post(first_path + "/cancellation", json={}, headers=headers["stranger"]).status_code
        == 404
    )
    cancelled = client.post(
        first_path + "/cancellation", json={"reason": "plans changed"}, headers=headers["owner"]
    )
    assert cancelled.status_code == 201
    repeated = client.post(first_path + "/cancellation", json={}, headers=headers["owner"])
    assert repeated.status_code == 200
    assert repeated.json() == cancelled.json()
    assert (
        client.post(
            second_path + "/decision", json={"result": "confirmed"}, headers=headers["host_user"]
        ).status_code
        == 201
    )


def test_pet_snapshot_and_expiry(context: dict[str, Any]) -> None:
    response = create(context)
    assert response.status_code == 201
    location = response.headers["Location"]
    with Session(context["engine"]) as session:
        pet = session.get(PetRow, context["ids"]["pet"])
        assert pet
        pet.notes = "changed later"
        row = session.get(BookingRow, response.json()["id"])
        assert row
        row.requested_at = datetime.now(UTC) - timedelta(hours=49)
        session.commit()
    fetched = context["client"].get(location, headers=context["headers"]["owner"])
    assert fetched.json()["pet"]["notes"] == "gentle"
    assert fetched.json()["status"] == "expired"
    assert (
        context["client"]
        .post(
            location + "/decision",
            json={"result": "confirmed"},
            headers=context["headers"]["host_user"],
        )
        .status_code
        == 409
    )


def test_day_of_arrival_cannot_cancel(context: dict[str, Any]) -> None:
    response = create(context, check_in=str(date.today()))
    assert response.status_code == 201
    cancelled = context["client"].post(
        response.headers["Location"] + "/cancellation", json={}, headers=context["headers"]["owner"]
    )
    assert cancelled.status_code == 409


@pytest.mark.parametrize("key", ["a" * 7, "a" * 129])
def test_idempotency_key_length_follows_contract(context: dict[str, Any], key: str) -> None:
    assert create(context, key).status_code == 422


def test_contract_booking_fields_and_counterpart_are_returned(context: dict[str, Any]) -> None:
    response = create(context)
    assert response.status_code == 201
    body = response.json()
    assert "counterpart_contact" in body
    assert body["counterpart_contact"] is None
    assert isinstance(body["pet"]["weight_kg"], int | float)
    assert body["host"]["district"] and body["host"]["display_name"] == "host_user"
    assert body["pet"]["vaccinated_on"] == str(date.today())
    location = response.headers["Location"]
    confirmed = context["client"].post(
        location + "/decision",
        json={"result": "confirmed"},
        headers=context["headers"]["host_user"],
    )
    assert confirmed.status_code == 201
    validate_response(confirmed, "post", "/v1/bookings/{booking_id}/decision")
    assert confirmed.json()["counterpart_contact"]["email"] == "owner@example.org"
    fetched = context["client"].get(location, headers=context["headers"]["owner"])
    validate_response(fetched, "get", "/v1/bookings/{booking_id}")
    assert fetched.json()["counterpart_contact"]["email"] == "host_user@example.org"


def test_cancellation_body_is_optional_but_reason_has_contract_limits(
    context: dict[str, Any],
) -> None:
    response = create(context)
    path = response.headers["Location"] + "/cancellation"
    client, headers = context["client"], context["headers"]["owner"]
    assert client.post(path, headers=headers, json={"reason": "x" * 1001}).status_code == 422
    assert client.post(path, headers=headers, json={"reason": None}).status_code == 422
    assert client.post(path, headers=headers).status_code == 201


def test_booking_pages_require_view_and_use_cursor_contract(context: dict[str, Any]) -> None:
    client, headers = context["client"], context["headers"]["owner"]
    assert client.get("/v1/bookings", headers=headers).status_code == 422
    first = create(context, "earlier-booking")
    second = create(context, "later-booking", check_in=str(date.today() + timedelta(days=3)))
    response = client.get("/v1/bookings?as=owner&limit=1", headers=headers)
    assert response.status_code == 200
    validate_response(response, "get", "/v1/bookings")
    assert response.json()["items"][0]["id"] == second.json()["id"]
    cursor = response.json()["next_cursor"]
    assert cursor
    next_page = client.get(
        "/v1/bookings", params={"as": "owner", "limit": 1, "cursor": cursor}, headers=headers
    )
    assert next_page.json()["items"][0]["id"] == first.json()["id"]
    assert next_page.json()["next_cursor"] is None
    assert client.get("/v1/bookings?as=owner&cursor=invalid", headers=headers).status_code == 422


def test_booking_status_filter_includes_computed_expiry(context: dict[str, Any]) -> None:
    response = create(context)
    with Session(context["engine"]) as session:
        booking = session.get(BookingRow, response.json()["id"])
        assert booking
        booking.requested_at = datetime.now(UTC) - timedelta(hours=49)
        session.commit()
    client, headers = context["client"], context["headers"]["owner"]
    expired = client.get("/v1/bookings?as=owner&status=expired", headers=headers)
    assert expired.status_code == 200
    assert [row["id"] for row in expired.json()["items"]] == [response.json()["id"]]
    assert (
        client.get("/v1/bookings?as=owner&status=requested", headers=headers).json()["items"] == []
    )
    assert client.get("/v1/bookings?as=owner&status=unknown", headers=headers).status_code == 422


def test_idempotency_key_expires_after_twenty_four_hours(context: dict[str, Any]) -> None:
    original = create(context)
    assert original.status_code == 201
    with Session(context["engine"]) as session:
        key = session.get(IdempotencyRow, (context["ids"]["owner"], "booking-1"))
        assert key
        key.created_at = datetime.now(UTC) - timedelta(hours=24)
        session.commit()
    replacement = create(context, check_out=str(date.today() + timedelta(days=6)))
    assert replacement.status_code == 201
    assert replacement.json()["id"] != original.json()["id"]
    assert create(context, check_out=str(date.today() + timedelta(days=6))).status_code == 200


def test_legacy_card_needs_a_vaccination_date_before_new_booking(context: dict[str, Any]) -> None:
    with Session(context["engine"]) as session:
        pet = session.get(PetRow, context["ids"]["pet"])
        assert pet
        pet.vaccinated_on = None
        session.commit()
    response = create(context)
    assert response.status_code == 422
    validate_response(response, "post", "/v1/bookings")
    with Session(context["engine"]) as session:
        assert not session.scalars(select(BookingRow)).all()


def test_legacy_cached_response_is_normalized_without_creating_a_duplicate(
    context: dict[str, Any],
) -> None:
    original = create(context)
    with Session(context["engine"]) as session:
        key = session.get(IdempotencyRow, (context["ids"]["owner"], "booking-1"))
        assert key
        legacy = dict(key.response)
        legacy.pop("counterpart_contact")
        legacy["contacts"] = {
            "owner": {"display_name": "Owner", "email": "owner@example.org"},
            "host": {"display_name": "Host", "email": "host_user@example.org"},
        }
        legacy["pet"] = dict(legacy["pet"]) | {"weight_kg": "4.000"}
        key.response = legacy
        session.commit()
    response = create(context)
    assert response.status_code == 200
    validate_response(response, "post", "/v1/bookings")
    assert response.json()["id"] == original.json()["id"]
    assert response.json()["counterpart_contact"] is None
    assert "contacts" not in response.json()
    with Session(context["engine"]) as session:
        assert len(session.scalars(select(BookingRow)).all()) == 1


@pytest.mark.parametrize("value", [4070908800, "4070908800", "2099-01-01T00:00:00Z"])
def test_booking_dates_are_iso_date_strings(context: dict[str, Any], value: Any) -> None:
    response = create(context, check_in=value, check_out="2099-01-03")
    assert response.status_code == 422
    validate_response(response, "post", "/v1/bookings")


def test_invalid_state_transitions_via_api(context: dict[str, Any]) -> None:
    """Нельзя подтвердить отмененную бронь."""
    client, headers = context["client"], context["headers"]

    # 1. Создаем бронь
    response = create(context)
    assert response.status_code == 201
    location = response.headers["Location"]

    # 2. Отменяем её владельцем
    cancelled = client.post(location + "/cancellation", json={}, headers=headers["owner"])
    assert cancelled.status_code == 201

    # 3. Пытаемся подтвердить отмененную бронь
    confirm_cancelled = client.post(
        location + "/decision", json={"result": "confirmed"}, headers=headers["host_user"]
    )
    assert confirm_cancelled.status_code == 409

    # 4. Пытаемся отменить её ещё раз
    second_cancel = client.post(location + "/cancellation", json={}, headers=headers["owner"])
    assert second_cancel.status_code in (200, 201)

    # 5. Пытаемся отклонить уже отмененную бронь
    decline_cancelled = client.post(
        location + "/decision", json={"result": "declined"}, headers=headers["host_user"]
    )
    assert decline_cancelled.status_code == 409

"""Catalog ownership, validation, and server-side moderation checks."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from booking.api.auth import CurrentUser, current_user, optional_current_user
from booking.app import create_app
from booking.storage import Base, BookingRow, HostRow, PetRow, UserRow, build_engine


@pytest.fixture
def catalog() -> Iterator[tuple[TestClient, FastAPI, dict[str, CurrentUser]]]:
    engine = build_engine("sqlite://")
    Base.metadata.create_all(engine)
    app = create_app(engine=engine)
    users = {
        name: CurrentUser(id=str(uuid4()), role=role)
        for name, role in [("owner", "user"), ("other", "user"), ("moderator", "moderator")]
    }
    with Session(engine) as session:
        session.add_all(
            UserRow(
                id=u.id,
                email=f"{name}@example.org",
                display_name=name,
                password_hash="unused",
                role=u.role,
            )
            for name, u in users.items()
        )
        session.commit()
    app.dependency_overrides[current_user] = lambda: users["owner"]
    app.dependency_overrides[optional_current_user] = lambda: users["owner"]
    with TestClient(app) as client:
        yield client, app, users
    engine.dispose()


def pet_body() -> dict[str, object]:
    return {
        "species": "cat",
        "breed": "Mixed",
        "weight_kg": 4.5,
        "vaccinated_on": date.today().isoformat(),
        "notes": "Quiet",
    }


def host_body() -> dict[str, object]:
    return {"district": "Central", "price_per_night": 800, "capacity": 1}


def search_params() -> dict[str, str]:
    return {
        "district": "Central",
        "check_in": str(date.today() + timedelta(days=1)),
        "check_out": str(date.today() + timedelta(days=3)),
    }


def test_pet_list_contains_only_current_users_cards(catalog: tuple) -> None:
    client, app, users = catalog
    created = client.post("/v1/pets", json=pet_body())
    assert created.status_code == 201
    assert created.headers["location"].endswith(created.json()["id"])
    assert "owner_id" not in created.json()
    assert client.get("/v1/pets").json()["items"][0]["id"] == created.json()["id"]
    app.dependency_overrides[current_user] = lambda: users["other"]
    assert client.get("/v1/pets").json()["items"] == []


def test_legacy_pet_without_notes_can_be_read(catalog: tuple) -> None:
    client, app, users = catalog
    with Session(app.state.engine) as session:
        session.add(
            PetRow(
                owner_id=users["owner"].id,
                species="cat",
                breed="Mixed",
                weight_kg=4,
                vaccinated_on=date.today(),
                notes=None,
            )
        )
        session.commit()
        session.execute(
            update(PetRow).where(PetRow.owner_id == users["owner"].id).values(notes=None)
        )
        session.commit()
    response = client.get("/v1/pets")
    assert response.status_code == 200
    assert response.json()["items"][0]["notes"] == ""


@pytest.mark.parametrize(
    "patch",
    [
        {"owner_id": "forged"},
        {"species": "bird"},
        {"weight_kg": "0"},
        {"vaccinated_on": (date.today() + timedelta(days=1)).isoformat()},
    ],
)
def test_pet_rejects_mass_assignment_and_invalid_data(catalog: tuple, patch: dict) -> None:
    client, _, _ = catalog
    assert client.post("/v1/pets", json=pet_body() | patch).status_code == 422
    assert client.get("/v1/pets").json()["items"] == []


def test_host_pending_visibility_and_unique_profile(catalog: tuple) -> None:
    client, app, users = catalog
    response = client.post("/v1/hosts", json=host_body())
    assert response.status_code == 201
    host_id = response.json()["id"]
    assert response.headers["location"] == f"/v1/hosts/{host_id}"
    assert response.json()["status"] == "pending"
    assert client.get("/v1/hosts", params=search_params()).json()["items"] == []
    assert client.get(f"/v1/hosts/{host_id}").status_code == 200
    app.dependency_overrides[optional_current_user] = lambda: users["other"]
    assert client.get(f"/v1/hosts/{host_id}").status_code == 404
    app.dependency_overrides[optional_current_user] = lambda: None
    assert client.get(f"/v1/hosts/{host_id}").status_code == 404
    assert client.post("/v1/hosts", json=host_body()).status_code == 409


@pytest.mark.parametrize(
    "patch",
    [
        {"district": " "},
        {"capacity": 0},
        {"price_per_night": 0},
        {"status": "approved"},
        {"user_id": "forged"},
    ],
)
def test_host_rejects_invalid_data_and_privilege_fields(catalog: tuple, patch: dict) -> None:
    client, _, _ = catalog
    assert client.post("/v1/hosts", json=host_body() | patch).status_code == 422


def test_only_server_moderator_can_approve_and_decision_is_final(catalog: tuple) -> None:
    client, app, users = catalog
    host_id = client.post("/v1/hosts", json=host_body()).json()["id"]
    assert client.get("/v1/host-verifications").status_code == 403
    assert (
        client.post(
            f"/v1/host-verifications/{host_id}/decision", json={"result": "approved"}
        ).status_code
        == 403
    )
    app.dependency_overrides[current_user] = lambda: users["moderator"]
    assert client.get("/v1/host-verifications").json()["items"][0]["id"] == host_id
    response = client.post(
        f"/v1/host-verifications/{host_id}/decision", json={"result": "approved"}
    )
    assert response.status_code == 201
    assert response.headers["location"].endswith("/decision")
    assert client.get("/v1/hosts", params=search_params()).json()["items"][0]["id"] == host_id
    assert (
        client.post(
            f"/v1/host-verifications/{host_id}/decision",
            json={"result": "rejected", "reason": "Changed"},
        ).status_code
        == 409
    )


def test_rejection_requires_reason_and_owner_can_read_it(catalog: tuple) -> None:
    client, app, users = catalog
    host_id = client.post("/v1/hosts", json=host_body()).json()["id"]
    app.dependency_overrides[current_user] = lambda: users["moderator"]
    assert (
        client.post(
            f"/v1/host-verifications/{host_id}/decision", json={"result": "rejected", "reason": " "}
        ).status_code
        == 422
    )
    response = client.post(
        f"/v1/host-verifications/{host_id}/decision",
        json={"result": "rejected", "reason": "Needs verification"},
    )
    assert response.status_code == 201
    assert client.get(f"/v1/hosts/{host_id}").json()["rejection_reason"] == "Needs verification"
    assert client.get("/v1/hosts", params=search_params()).json()["items"] == []


@pytest.mark.parametrize(
    "path",
    [
        "/v1/pets?limit=101",
        "/v1/hosts?limit=0",
        "/v1/pets?cursor=not-a-cursor",
        "/v1/hosts?check_in=2020-01-01",
        "/v1/hosts?check_out=2030-01-01",
    ],
)
def test_catalog_rejects_invalid_pagination_or_dates(catalog: tuple, path: str) -> None:
    client, _, _ = catalog
    assert client.get(path).status_code == 422


def test_public_search_counts_confirmed_nights_and_respects_touching_boundary(
    catalog: tuple,
) -> None:
    client, app, users = catalog
    host_id = client.post("/v1/hosts", json=host_body()).json()["id"]
    start = date.today() + timedelta(days=10)
    end = start + timedelta(days=2)
    with Session(app.state.engine) as session:
        host = session.get(HostRow, host_id)
        assert host is not None
        host.status = "approved"
        pet = PetRow(owner_id=users["other"].id, **(pet_body() | {"vaccinated_on": date.today()}))
        session.add(pet)
        session.flush()
        session.add(
            BookingRow(
                id=str(uuid4()),
                owner_id=users["other"].id,
                host_id=host_id,
                pet_id=pet.id,
                pet_snapshot={"pet_id": pet.id},
                check_in=start,
                check_out=end,
                status="confirmed",
                requested_at=datetime.now(UTC),
            )
        )
        session.commit()
    busy = client.get(
        "/v1/hosts", params={"district": "Central", "check_in": str(start), "check_out": str(end)}
    )
    assert busy.json()["items"] == []
    free = client.get(
        "/v1/hosts",
        params={
            "check_in": str(end),
            "check_out": str(end + timedelta(days=1)),
            "district": "Central",
        },
    )
    assert free.json()["items"][0]["id"] == host_id
    assert (
        client.get("/v1/hosts", params=search_params() | {"district": "Unknown"}).json()["items"]
        == []
    )
    app.dependency_overrides[optional_current_user] = lambda: None
    public = client.get(f"/v1/hosts/{host_id}")
    assert public.status_code == 200
    assert "user_id" not in public.json()
    assert "email" not in public.json()

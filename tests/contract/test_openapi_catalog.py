"""Pin catalog differences to the agreed OpenAPI schemas and operation shapes."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from booking.api.auth import current_user, optional_current_user
from booking.storage import HostRow
from tests.contract_helpers import validate_response
from tests.integration.test_catalog import catalog as catalog
from tests.integration.test_catalog import host_body, pet_body


def search_params() -> dict[str, str]:
    return {
        "district": "Central",
        "check_in": str(date.today() + timedelta(days=1)),
        "check_out": str(date.today() + timedelta(days=3)),
    }


def test_host_about_and_public_own_views_follow_contract(catalog: tuple) -> None:
    client, app, _ = catalog
    created = client.post("/v1/hosts", json=host_body() | {"about": "Enclosed garden"})
    assert created.status_code == 201
    validate_response(created, "post", "/v1/hosts")
    body = created.json()
    assert body["about"] == "Enclosed garden"
    assert body["photo_ids"] == []
    assert body["status"] == "pending"
    assert body["rejection_reason"] is None
    with Session(app.state.engine) as session:
        host = session.get(HostRow, body["id"])
        assert host
        host.status = "approved"
        session.commit()
    app.dependency_overrides[optional_current_user] = lambda: None
    public_response = client.get(created.headers["Location"])
    validate_response(public_response, "get", "/v1/hosts/{host_id}")
    public = public_response.json()
    assert public["photo_ids"] == []
    assert public["rating"] is None
    assert public["reviews_count"] == 0
    assert "status" not in public
    assert "rejection_reason" not in public
    page_response = client.get("/v1/hosts", params=search_params())
    validate_response(page_response, "get", "/v1/hosts")
    page = page_response.json()
    # A search result is the public profile plus the places free for the stay
    assert page == {"items": [public | {"free_places": 1}], "next_cursor": None}
    assert public["display_name"]


def test_host_search_requires_all_contract_filters(catalog: tuple) -> None:
    client, _, _ = catalog
    for missing in search_params():
        params = search_params()
        params.pop(missing)
        assert client.get("/v1/hosts", params=params).status_code == 422


@pytest.mark.parametrize("patch", [{"capacity": 11}, {"about": "a" * 2001}])
def test_host_create_rejects_contract_boundaries(catalog: tuple, patch: dict) -> None:
    client, _, _ = catalog
    assert client.post("/v1/hosts", json=host_body() | patch).status_code == 422


@pytest.mark.parametrize(
    "patch",
    [
        {"weight_kg": 120.01},
        {"weight_kg": "4.5"},
        {"vaccinated_on": None},
        {"vaccinated_on": 0},
        {"notes": "a" * 2001},
    ],
)
def test_pet_create_rejects_contract_boundaries(catalog: tuple, patch: dict) -> None:
    client, _, _ = catalog
    assert client.post("/v1/pets", json=pet_body() | patch).status_code == 422


def test_pet_vaccination_is_required_and_weight_is_a_json_number(catalog: tuple) -> None:
    client, _, _ = catalog
    body = pet_body()
    body.pop("vaccinated_on")
    assert client.post("/v1/pets", json=body).status_code == 422
    response = client.post("/v1/pets", json=pet_body())
    assert response.status_code == 201
    validate_response(response, "post", "/v1/pets")
    assert isinstance(response.json()["weight_kg"], (int, float))
    assert "owner_id" not in response.json()


def test_pet_page_uses_cursor_without_repeating_items(catalog: tuple) -> None:
    client, _, _ = catalog
    for _ in range(3):
        assert client.post("/v1/pets", json=pet_body()).status_code == 201
    first_response = client.get("/v1/pets?limit=2")
    validate_response(first_response, "get", "/v1/pets")
    first = first_response.json()
    assert set(first) == {"items", "next_cursor"}
    assert len(first["items"]) == 2
    assert first["next_cursor"]
    second = client.get("/v1/pets", params={"limit": 2, "cursor": first["next_cursor"]}).json()
    assert len(second["items"]) == 1
    assert second["next_cursor"] is None
    assert {p["id"] for p in first["items"]}.isdisjoint(p["id"] for p in second["items"])
    assert client.get("/v1/pets?cursor=not-a-cursor").status_code == 422


def test_pet_cursor_cannot_be_reused_for_another_user(catalog: tuple) -> None:
    client, app, users = catalog
    for _ in range(2):
        assert client.post("/v1/pets", json=pet_body()).status_code == 201
    cursor = client.get("/v1/pets?limit=1").json()["next_cursor"]
    assert cursor
    app.dependency_overrides[current_user] = lambda: users["other"]
    assert client.get("/v1/pets", params={"cursor": cursor}).status_code == 422
    assert client.get("/v1/pets").json() == {"items": [], "next_cursor": None}


def test_moderation_cursor_preserves_oldest_first_order(catalog: tuple) -> None:
    client, app, users = catalog
    first_id = client.post("/v1/hosts", json=host_body()).json()["id"]
    app.dependency_overrides[current_user] = lambda: users["other"]
    second_id = client.post("/v1/hosts", json=host_body()).json()["id"]
    with Session(app.state.engine) as session:
        second = session.get(HostRow, second_id)
        assert second
        second.created_at = datetime.now(UTC) - timedelta(days=1)
        session.commit()
    app.dependency_overrides[current_user] = lambda: users["moderator"]
    first_page = client.get("/v1/host-verifications?limit=1")
    validate_response(first_page, "get", "/v1/host-verifications")
    assert first_page.json()["items"][0]["id"] == second_id
    cursor = first_page.json()["next_cursor"]
    assert cursor
    last_page = client.get("/v1/host-verifications", params={"limit": 1, "cursor": cursor})
    validate_response(last_page, "get", "/v1/host-verifications")
    assert last_page.json()["items"][0]["id"] == first_id
    assert last_page.json()["next_cursor"] is None


def test_moderation_queue_and_decision_have_contract_shapes(catalog: tuple) -> None:
    client, app, users = catalog
    host_id = client.post("/v1/hosts", json=host_body()).json()["id"]
    app.dependency_overrides[current_user] = lambda: users["moderator"]
    queue_response = client.get("/v1/host-verifications")
    validate_response(queue_response, "get", "/v1/host-verifications")
    queued = queue_response.json()
    assert queued["next_cursor"] is None
    assert queued["items"][0]["id"] == host_id
    assert queued["items"][0]["host"]["id"] == host_id
    assert queued["items"][0]["submitted_at"]
    assert client.get("/v1/host-verifications?status=approved").status_code == 422
    decision = client.post(
        f"/v1/host-verifications/{host_id}/decision", json={"result": "approved"}
    )
    assert decision.status_code == 201
    validate_response(decision, "post", "/v1/host-verifications/{host_id}/decision")
    assert set(decision.json()) == {"host_id", "result", "reason", "decided_at"}
    assert decision.json()["host_id"] == host_id
    assert decision.json()["result"] == "approved"
    assert decision.json()["reason"] is None


@pytest.mark.parametrize("reason", [None, "x" * 1001])
def test_moderation_rejects_reason_outside_contract(catalog: tuple, reason: object) -> None:
    client, app, users = catalog
    host_id = client.post("/v1/hosts", json=host_body()).json()["id"]
    app.dependency_overrides[current_user] = lambda: users["moderator"]
    assert (
        client.post(
            f"/v1/host-verifications/{host_id}/decision",
            json={"result": "rejected", "reason": reason},
        ).status_code
        == 422
    )


def test_catalog_error_responses_follow_contract(catalog: tuple) -> None:
    client, app, _ = catalog
    invalid = client.post("/v1/pets", json=pet_body() | {"weight_kg": 0})
    validate_response(invalid, "post", "/v1/pets")
    forbidden = client.get("/v1/host-verifications")
    validate_response(forbidden, "get", "/v1/host-verifications")
    created = client.post("/v1/hosts", json=host_body())
    validate_response(created, "post", "/v1/hosts")
    duplicate = client.post("/v1/hosts", json=host_body())
    validate_response(duplicate, "post", "/v1/hosts")
    app.dependency_overrides.pop(current_user)
    app.dependency_overrides[optional_current_user] = lambda: None
    unsigned = client.get("/v1/pets")
    validate_response(unsigned, "get", "/v1/pets")
    hidden = client.get(created.headers["Location"])
    validate_response(hidden, "get", "/v1/hosts/{host_id}")

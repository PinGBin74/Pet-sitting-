"""The description and the code list the same operations, and every example is valid.

`docs/api/openapi.yaml` is written before the code (ЛР 4Б). These tests keep the
two in step: a handler without a description, a described operation without a
handler, or an example that contradicts its own schema turns the build red.
"""

from collections.abc import Iterator
from typing import Any

import pytest

from booking.app import create_app
from booking.config import Settings
from booking.storage import build_engine
from tests.conftest import TEST_BROKER_URL, TEST_CACHE_URL
from tests.contract_helpers import CONTRACT, resolve, validate_schema

METHODS = {"get", "post", "put", "patch", "delete"}
# Service endpoints stay outside the versioned API and outside its description.
SERVICE_PATHS = {"/health", "/version"}


def _described() -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (method, path): operation
        for path, item in CONTRACT["paths"].items()
        for method, operation in item.items()
        if method in METHODS
    }


DESCRIBED = _described()
PLANNED = {key for key, operation in DESCRIBED.items() if operation.get("x-planned")}


@pytest.fixture(scope="module")
def implemented() -> Iterator[set[tuple[str, str]]]:
    engine = build_engine("sqlite://")
    settings = Settings(
        database_url="postgresql://test:test@localhost/test",
        broker_url=TEST_BROKER_URL,
        cache_url=TEST_CACHE_URL,
        jwt_secret="test signing key of at least thirty-two characters",
        environment="development",
    )
    try:
        schema = create_app(settings, engine=engine).openapi()
        yield {
            (method, path)
            for path, item in schema["paths"].items()
            for method in item
            if method in METHODS and path not in SERVICE_PATHS
        }
    finally:
        engine.dispose()


def test_every_handler_is_described(implemented: set[tuple[str, str]]) -> None:
    assert sorted(implemented - DESCRIBED.keys()) == []


def test_every_described_operation_has_a_handler(implemented: set[tuple[str, str]]) -> None:
    missing = DESCRIBED.keys() - PLANNED - implemented
    assert sorted(missing) == []


def test_planned_operations_are_not_implemented_yet(implemented: set[tuple[str, str]]) -> None:
    """An implemented operation must lose its x-planned mark in the same change."""
    assert sorted(PLANNED & implemented) == []


def test_service_endpoints_stay_outside_the_description() -> None:
    assert SERVICE_PATHS.isdisjoint(CONTRACT["paths"])
    assert all(path.startswith("/v1/") for path in CONTRACT["paths"])


def test_protected_operations_describe_401() -> None:
    open_by_default = CONTRACT.get("security") == []
    for (method, path), operation in DESCRIBED.items():
        security = operation.get("security", None if open_by_default else CONTRACT["security"])
        if security and {} not in security:
            assert "401" in operation["responses"], (method, path)


def test_implemented_operations_describe_503() -> None:
    """Every implemented operation reads or writes the database, the one essential
    dependency: without it the service answers 503 (ЛР 6А), and the client must know."""
    for (method, path), operation in DESCRIBED.items():
        if (method, path) not in PLANNED:
            assert "503" in operation["responses"], (method, path)


def _examples(media: dict[str, Any]) -> list[Any]:
    found = [media["example"]] if "example" in media else []
    found += [resolve(example)["value"] for example in media.get("examples", {}).values()]
    return found


def _json_bodies() -> Iterator[tuple[str, dict[str, Any]]]:
    """Every JSON body the description defines: requests and responses alike."""
    for (method, path), operation in DESCRIBED.items():
        bodies = []
        if "requestBody" in operation:
            bodies.append(("request", resolve(operation["requestBody"])))
        bodies += [(code, resolve(response)) for code, response in operation["responses"].items()]
        for label, body in bodies:
            for media_type, media in body.get("content", {}).items():
                if media_type.endswith("json") and "schema" in media:
                    yield f"{method.upper()} {path} {label} {media_type}", media


JSON_BODIES = dict(_json_bodies())


@pytest.mark.parametrize("operation", sorted(f"{m.upper()} {p}" for m, p in DESCRIBED))
def test_request_and_success_have_examples(operation: str) -> None:
    method, path = operation.split(" ")
    described = DESCRIBED[(method.lower(), path)]
    if "requestBody" in described:
        content = resolve(described["requestBody"])["content"]
        assert any(_examples(media) for media in content.values()), "request example missing"
    successes = [
        resolve(response)
        for code, response in described["responses"].items()
        if code.startswith("2") and "content" in resolve(response)
    ]
    for response in successes:
        content = response["content"]
        if any(media_type.startswith("image/") for media_type in content):
            continue  # binary files have no JSON example
        assert any(_examples(media) for media in content.values()), "response example missing"


@pytest.mark.parametrize("body", sorted(JSON_BODIES))
def test_examples_match_their_schema(body: str) -> None:
    media = JSON_BODIES[body]
    for example in _examples(media):
        validate_schema(example, media["schema"])

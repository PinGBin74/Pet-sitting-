"""Validate actual HTTP responses against the unchanged, authored OpenAPI file."""

from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker

CONTRACT_PATH = Path(__file__).resolve().parent.parent / "docs" / "api" / "openapi.yaml"
CONTRACT = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))


def resolve(value: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in value:
        reference = value["$ref"]
        assert reference.startswith("#/")
        value = CONTRACT
        for component in reference[2:].split("/"):
            value = value[component]
    return value


def validate_schema(instance: Any, schema: dict[str, Any]) -> None:
    rooted = {"$id": "urn:pet-sitting:contract", "components": CONTRACT["components"], **schema}
    errors = list(
        Draft202012Validator(rooted, format_checker=FormatChecker()).iter_errors(instance)
    )
    assert not errors, [f"{list(error.absolute_path)}: {error.validator}" for error in errors]


def validate_response(response: Any, method: str, path: str) -> None:
    responses = CONTRACT["paths"][path][method.lower()]["responses"]
    assert str(response.status_code) in responses, (method, path, response.status_code)
    definition = resolve(responses[str(response.status_code)])
    for name in definition.get("headers", {}):
        assert name in response.headers, name
    if "content" not in definition:
        assert not response.content
        return
    content_type = response.headers["content-type"].split(";", 1)[0]
    assert content_type in definition["content"], content_type
    validate_schema(response.json(), definition["content"][content_type]["schema"])
    if response.status_code >= 400:
        assert response.json()["request_id"] == response.headers["X-Request-ID"]

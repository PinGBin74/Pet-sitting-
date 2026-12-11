"""Continuation cursors as rules: bound to their scope, bounded in size and position."""

import base64
import hashlib
import json

import pytest
from fastapi import HTTPException

from booking.api.pagination import decode_cursor, next_cursor

SCOPE = "pets:owner-1"


def _raw(data: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def _scoped(position: object, scope: str = SCOPE) -> str:
    return _raw({"position": position, "scope": hashlib.sha256(scope.encode()).hexdigest()})


def test_no_cursor_starts_from_the_first_item() -> None:
    assert decode_cursor(None, SCOPE) == 0


def test_last_page_has_no_next_cursor() -> None:
    assert next_cursor(40, 7, has_more=False, scope=SCOPE) is None


def test_next_cursor_points_past_the_returned_items() -> None:
    cursor = next_cursor(20, 20, has_more=True, scope=SCOPE)
    assert cursor is not None
    assert decode_cursor(cursor, SCOPE) == 40


def test_cursor_is_url_safe_without_padding() -> None:
    cursor = next_cursor(0, 3, has_more=True, scope=SCOPE)
    assert cursor is not None
    assert set(cursor) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")


def test_cursor_of_another_user_or_filter_is_refused() -> None:
    cursor = next_cursor(0, 20, has_more=True, scope=SCOPE)
    with pytest.raises(HTTPException) as refused:
        decode_cursor(cursor, "pets:owner-2")
    assert refused.value.status_code == 422


# Boundary: position from 0 to 2**31 - 1. Before, on and past each end.
@pytest.mark.parametrize(
    ("position", "accepted"),
    [(-1, False), (0, True), (1, True), (2**31 - 2, True), (2**31 - 1, True), (2**31, False)],
)
def test_position_boundary(position: int, accepted: bool) -> None:
    if accepted:
        assert decode_cursor(_scoped(position), SCOPE) == position
    else:
        with pytest.raises(HTTPException):
            decode_cursor(_scoped(position), SCOPE)


# Boundary: cursor length of 512 characters.
def test_cursor_longer_than_512_is_refused() -> None:
    with pytest.raises(HTTPException):
        decode_cursor("A" * 513, SCOPE)


@pytest.mark.parametrize(
    "cursor",
    [
        "",  # empty
        "fake_cursor_for_docs_only",  # not base64 JSON (the schemathesis case)
        "!!!!",  # not base64 at all
        _raw(["position", 1]),  # JSON, not an object
        _raw({"scope": "x"}),  # no position
        _scoped("5"),  # position is a string
        _scoped(True),  # bool is an int in Python, but not a position
        _scoped(1.0),  # float
    ],
)
def test_malformed_cursor_is_422_not_500(cursor: str) -> None:
    with pytest.raises(HTTPException) as refused:
        decode_cursor(cursor, SCOPE)
    assert refused.value.status_code == 422

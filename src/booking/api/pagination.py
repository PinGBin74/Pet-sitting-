"""Opaque continuation cursors, bound to the selected user and filters."""

import base64
import binascii
import hashlib
import json

from fastapi import HTTPException


def decode_cursor(cursor: str | None, scope: str) -> int:
    if cursor is None:
        return 0
    try:
        if not cursor or len(cursor) > 512:
            raise ValueError
        data = json.loads(
            base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
        )
        position = data["position"]
        if (
            type(position) is not int
            or not 0 <= position <= 2**31 - 1
            or data["scope"] != hashlib.sha256(scope.encode()).hexdigest()
        ):
            raise ValueError
        return position
    except (ValueError, KeyError, TypeError, binascii.Error, UnicodeError):
        raise HTTPException(422, "Invalid cursor") from None


def next_cursor(offset: int, returned_count: int, has_more: bool, scope: str) -> str | None:
    if not has_more:
        return None
    data = {
        "position": offset + returned_count,
        "scope": hashlib.sha256(scope.encode()).hexdigest(),
    }
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

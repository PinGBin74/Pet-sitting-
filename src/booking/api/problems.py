"""Problem types that docs/api/openapi.yaml promises (RFC 9457 `type`).

The client tells failures apart by `type`, not by `detail`: "no free place"
and "the booking has already changed" are both 409 and need different words.
A failure without a type of its own gets one by status; the rest keep the
generic `urn:pet-sitting:problem:<status>` (503 and 500 among them).
"""

from collections.abc import Mapping

from fastapi import HTTPException

BASE = "https://petsitting.example/problems/"

BY_STATUS = {
    401: "unauthorized",
    403: "forbidden",
    404: "not-found",
    422: "validation",
    429: "too-many-requests",
}


class ProblemError(HTTPException):
    """An HTTP error with its own problem type, e.g. `email-taken`."""

    def __init__(
        self,
        status_code: int,
        problem: str,
        detail: str,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(status_code, detail, dict(headers) if headers else None)
        self.problem = problem


def problem_type(status: int, problem: str | None = None) -> str:
    name = problem or BY_STATUS.get(status)
    return f"{BASE}{name}" if name else f"urn:pet-sitting:problem:{status}"

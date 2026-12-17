"""RFC 9457 responses. This table is the sole domain-to-HTTP mapping."""

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

import asyncpg
import psycopg
import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import DataError, OperationalError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from booking.api.problems import problem_type
from booking.domain.booking import errors

ERROR_STATUS: dict[type[errors.BookingError], int] = {
    errors.InvalidStayPeriodError: 422,
    errors.CheckInInPastError: 422,
    errors.PetCardRequiredError: 422,
    errors.PetNotFoundError: 404,
    errors.HostNotFoundError: 404,
    errors.HostUnavailableError: 409,
    errors.BookingStateError: 409,
}

# Domain errors whose problem type differs from the default for their status
ERROR_PROBLEM: dict[type[errors.BookingError], str] = {
    errors.HostUnavailableError: "capacity-exceeded",
    errors.BookingStateError: "booking-state",
}

# The database cannot be reached: refused, dropped or restarting connections. The
# database is the one essential dependency (ЛР 6А): without it the service must
# refuse clearly — 503 and when to retry — not answer 500 with a trace. The broker
# and the cache never get here.
CONNECTION_ERRORS: tuple[type[Exception], ...] = (
    asyncpg.PostgresConnectionError,  # includes CannotConnectNowError
    asyncpg.ConnectionDoesNotExistError,
    ConnectionError,  # refused or reset before the driver had a connection
)
# SQLSTATE of a server going away: admin, crash, immediate shutdown, still starting.
_SHUTDOWN_STATES = {"57P01", "57P02", "57P03"}
RETRY_AFTER_SECONDS = 5


def database_unreachable(error: Exception) -> bool:
    """True for a lost database, false for a fault of the query or the schema.

    SQLAlchemy's OperationalError also wraps serialization failures and, on
    SQLite, a missing table: those are not "come back later", and a 503 would hide
    a defect. Only connection faults of psycopg count: no SQLSTATE at all (the
    server never answered), class 08 (connection exception) or a shutdown.
    """
    if isinstance(error, CONNECTION_ERRORS):
        return True
    if isinstance(error, OperationalError) and isinstance(error.orig, psycopg.OperationalError):
        state = error.orig.sqlstate
        return state is None or state.startswith("08") or state in _SHUTDOWN_STATES
    return False


def problem_response(
    status: int,
    request_id: str,
    *,
    detail: str | None = None,
    headers: Mapping[str, str] | None = None,
    fields: list[dict[str, str]] | None = None,
    problem: str | None = None,
) -> JSONResponse:
    title = HTTPStatus(status).phrase
    body: dict[str, Any] = {
        "type": problem_type(status, problem),
        "title": title,
        "status": status,
        "detail": detail if detail and status < 500 else title,
        "request_id": request_id,
    }
    if fields is not None:
        body["errors"] = fields
    elif status == 422:
        body["errors"] = [{"field": "request", "message": detail or "Invalid value"}]
    return JSONResponse(
        body, status_code=status, media_type="application/problem+json", headers=headers
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 400:
            # The framework answers 400 when the body cannot be read as JSON at all;
            # the contract has one code for any unusable input (schemathesis finding).
            return problem_response(
                422,
                request.state.request_id,
                fields=[{"field": "body", "message": "Body is not valid JSON"}],
            )
        return problem_response(
            error.status_code,
            request.state.request_id,
            detail=str(error.detail),
            headers=error.headers,
            problem=getattr(error, "problem", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        # Do not echo rejected inputs or validator messages containing secrets.
        fields = [
            {
                "field": ".".join(map(str, item["loc"][1:])),
                "message": "Field is required" if item["type"] == "missing" else "Invalid value",
            }
            for item in error.errors()
        ]
        return problem_response(422, request.state.request_id, fields=fields)

    @app.exception_handler(errors.BookingError)
    async def domain_error(request: Request, error: errors.BookingError) -> JSONResponse:
        status = ERROR_STATUS.get(type(error), 500)
        detail = "Not Found" if status == 404 else str(error)
        return problem_response(
            status, request.state.request_id, detail=detail, problem=ERROR_PROBLEM.get(type(error))
        )

    async def database_unavailable(request: Request, error: Exception) -> JSONResponse:
        if not database_unreachable(error):
            raise error  # a defect, not an outage: the 500 path logs it with the trace
        # A warning without the trace: the cause is outside the service, and the
        # message of a driver error may carry the database address.
        structlog.get_logger(__name__).warning(
            "database.unavailable", path=request.url.path, error_type=type(error).__name__
        )
        return problem_response(
            503,
            request.state.request_id,
            headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
        )

    handled: tuple[type[Exception], ...] = (OperationalError, *CONNECTION_ERRORS)
    for error_type in handled:
        app.add_exception_handler(error_type, database_unavailable)

    @app.exception_handler(DataError)
    async def unstorable_value(request: Request, error: DataError) -> JSONResponse:
        # The value passed validation but the database cannot store it: a number past
        # bigint, a NUL character in text (schemathesis findings). Bad input, not a 500.
        return problem_response(
            422,
            request.state.request_id,
            fields=[{"field": "body", "message": "Value cannot be stored"}],
        )

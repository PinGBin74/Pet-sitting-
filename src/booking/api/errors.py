"""RFC 9457 responses. This table is the sole domain-to-HTTP mapping."""

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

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


def problem_response(
    status: int,
    request_id: str,
    *,
    detail: str | None = None,
    headers: Mapping[str, str] | None = None,
    fields: list[dict[str, str]] | None = None,
) -> JSONResponse:
    title = HTTPStatus(status).phrase
    body: dict[str, Any] = {
        "type": f"urn:pet-sitting:problem:{status}",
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
        return problem_response(status, request.state.request_id, detail=detail)

    @app.exception_handler(DataError)
    async def unstorable_value(request: Request, error: DataError) -> JSONResponse:
        # The value passed validation but the database cannot store it: a number past
        # bigint, a NUL character in text (schemathesis findings). Bad input, not a 500.
        return problem_response(
            422,
            request.state.request_id,
            fields=[{"field": "body", "message": "Value cannot be stored"}],
        )

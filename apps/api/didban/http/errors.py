"""Uniform error responses: ``{"error": {"code", "message", "field"}}``.

The web client maps ``code`` and ``field`` to Persian copy.
"""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from didban.access.service import (
    AccessError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
)


class ApiError(Exception):
    def __init__(
        self, status_code: int, code: str, message: str, *, field: str | None = None
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.field = field


def error_response(
    status_code: int, code: str, message: str, field: str | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "field": field}},
    )


_ACCESS_ERRORS: tuple[tuple[type[AccessError], int, str], ...] = (
    (NotFoundError, status.HTTP_404_NOT_FOUND, "not_found"),
    (PermissionDeniedError, status.HTTP_403_FORBIDDEN, "forbidden"),
    (ConflictError, status.HTTP_409_CONFLICT, "conflict"),
    (InvalidInputError, status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid_input"),
)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.field)

    @app.exception_handler(AccessError)
    async def _access_error(_request: Request, exc: AccessError) -> JSONResponse:
        field = exc.field_name
        for error_type, status_code, code in _ACCESS_ERRORS:
            if isinstance(exc, error_type):
                return error_response(status_code, code, str(exc), field)
        return error_response(status.HTTP_400_BAD_REQUEST, "bad_request", str(exc))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        location = [str(part) for part in first.get("loc", ()) if part not in ("body", "query")]
        return error_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "invalid_input",
            str(first.get("msg", "invalid request")),
            ".".join(location) or None,
        )

"""Application errors and the uniform JSON error envelope.

Every non-2xx response has the shape::

    {"error": {"code": "snake_code", "message": "English text", "details": {...} | null}, "request_id": "..."}

Raise :class:`AppError` (or one of the convenience constructors) anywhere in request handling; the handlers
installed by :func:`install_exception_handlers` render it. Unexpected exceptions become a generic 500 that
never leaks internals.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from verdictum.logging import get_request_id

logger = logging.getLogger("verdictum.errors")


class AppError(Exception):
    """An error with a machine-readable code that is safe to show to the client."""

    def __init__(
        self,
        code: str,
        status_code: int,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message
        self.details: dict[str, Any] | None = dict(details) if details is not None else None
        self.headers: dict[str, str] = dict(headers or {})

    def __repr__(self) -> str:
        return f"AppError(code={self.code!r}, status_code={self.status_code})"


# --------------------------------------------------------------------------- convenience constructors
def not_found(message: str = "Not found") -> AppError:
    return AppError("not_found", 404, message)


def forbidden(
    message: str = "You do not have permission to perform this action", code: str = "forbidden"
) -> AppError:
    return AppError(code, 403, message)


def conflict(
    code: str = "conflict", message: str = "Conflict", details: Mapping[str, Any] | None = None
) -> AppError:
    return AppError(code, 409, message, details)


def bad_request(code: str, message: str, details: Mapping[str, Any] | None = None) -> AppError:
    return AppError(code, 400, message, details)


def not_authenticated(code: str = "not_authenticated", message: str = "Authentication required") -> AppError:
    return AppError(code, 401, message)


def too_many_requests(
    retry_after: int, code: str = "rate_limited", message: str = "Too many requests, try again later"
) -> AppError:
    retry = max(1, int(retry_after))
    return AppError(code, 429, message, {"retry_after": retry}, headers={"Retry-After": str(retry)})


def validation_failed(fields: Mapping[str, list[str]], message: str = "Invalid request") -> AppError:
    return AppError("validation_error", 422, message, {"fields": dict(fields)})


def unprocessable(code: str, message: str, details: Mapping[str, Any] | None = None) -> AppError:
    return AppError(code, 422, message, details)


# --------------------------------------------------------------------------- rendering
def error_payload(code: str, message: str, details: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": dict(details) if details is not None else None,
        },
        "request_id": get_request_id(),
    }


def error_response(
    code: str,
    status_code: int,
    message: str,
    details: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        error_payload(code, message, details), status_code=status_code, headers=dict(headers or {})
    )


_HTTP_CODES: dict[int, tuple[str, str]] = {
    400: ("bad_request", "Bad request"),
    401: ("not_authenticated", "Authentication required"),
    403: ("forbidden", "Forbidden"),
    404: ("not_found", "Not found"),
    405: ("method_not_allowed", "Method not allowed"),
    406: ("not_acceptable", "Not acceptable"),
    409: ("conflict", "Conflict"),
    413: ("payload_too_large", "Request body too large"),
    415: ("unsupported_media_type", "Unsupported media type"),
    422: ("validation_error", "Invalid request"),
    429: ("rate_limited", "Too many requests"),
    503: ("service_unavailable", "Service unavailable"),
}


def _loc_to_field(loc: tuple[Any, ...] | list[Any]) -> str:
    parts = [str(p) for p in loc]
    if parts and parts[0] == "body":
        parts = parts[1:]
    return ".".join(parts) or "body"


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # registered for AppError only
        return await _unhandled_handler(_, exc)
    return error_response(exc.code, exc.status_code, exc.message, exc.details, exc.headers)


async def _validation_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # registered for RequestValidationError only
        return await _unhandled_handler(_, exc)
    fields: dict[str, list[str]] = {}
    errors: list[dict[str, str]] = []
    for err in exc.errors():
        field = _loc_to_field(err.get("loc", ()))
        # Never echo ``input``/``ctx`` back: inputs may contain passwords or document text.
        message = str(err.get("msg", "Invalid value"))[:300]
        fields.setdefault(field, []).append(message)
        errors.append({"field": field, "type": str(err.get("type", "value_error")), "msg": message})
    return error_response("validation_error", 422, "Invalid request", {"fields": fields, "errors": errors})


async def _http_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):  # registered for HTTPException only
        return await _unhandled_handler(_, exc)
    code, message = _HTTP_CODES.get(exc.status_code, ("http_error", "Request failed"))
    custom_code = getattr(exc, "error_code", None)
    if isinstance(custom_code, str) and custom_code:
        code = custom_code
    headers = dict(exc.headers or {})
    return error_response(code, exc.status_code, message, None, headers)


async def _unhandled_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled exception", exc_info=(type(exc), exc, exc.__traceback__))
    return error_response("internal_error", 500, "An internal error occurred")


def install_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(Exception, _unhandled_handler)

"""HTTP hardening middleware (pure ASGI, streaming-safe).

For every HTTP request:

1. **Request id** — accepts a well-formed incoming ``X-Request-ID`` or generates one; exposed via the logging
   context var and echoed in the ``X-Request-ID`` response header and every error envelope.
2. **Origin check** — unsafe methods (POST/PUT/PATCH/DELETE) must carry an ``Origin`` in the allow-list, or no
   Origin and a ``Referer`` whose origin is allowed; otherwise ``403 origin_rejected`` (cross-site request
   defence that also covers unauthenticated endpoints such as login).
3. **Body size limits** — JSON/other bodies are capped at ``max_json_body_bytes`` (``413 payload_too_large``);
   ``multipart/form-data`` (uploads) gets ``max_upload_bytes`` + 1 MiB (``413 file_too_large``). Enforced both
   on ``Content-Length`` and on the actual streamed bytes (chunked bodies cannot bypass it).
4. **Security headers** — CSP, nosniff, frame-ancestors/X-Frame-Options, Referrer-Policy, Permissions-Policy,
   COOP/CORP, HSTS (when cookies are Secure) and ``Cache-Control: no-store`` on ``/api`` (``private,
   no-store`` on the calendar subscription feed ``/api/calendar/…``).
5. **Last-resort 500** — unexpected exceptions produce the generic error envelope (no internals) *with*
   headers and request id, then are re-raised so the server still logs them.
6. **Access log** — one JSON line per request (method, redacted path, status, duration, user id).
   Invitation tokens and calendar subscription tokens in paths are redacted; query strings are never logged.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException

from verdictum.config import Settings
from verdictum.errors import error_response
from verdictum.logging import request_id_var

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

logger = logging.getLogger("verdictum.access")

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_INVITATION_PATH_RE = re.compile(r"^(/api/invitations/)[^/]+")
# The private calendar subscription feed (FU-48): ``/api/calendar/<token>.ics``.
CALENDAR_FEED_PREFIX = "/api/calendar/"
_CALENDAR_FEED_PATH_RE = re.compile(r"^(/api/calendar/)[^/]+")

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; "
    "object-src 'none'"
)
# Swagger UI (development only) loads its assets from jsdelivr.
DOCS_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
)
DOCS_PATHS = frozenset({"/api/docs", "/api/docs/oauth2-redirect", "/api/redoc"})

STATIC_SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
)


class PayloadTooLarge(HTTPException):
    """Raised from the wrapped ``receive`` when a streamed body exceeds its cap.

    It subclasses ``HTTPException`` so FastAPI's body parsing re-raises it unchanged and the error handler
    renders the right code (``error_code`` attribute).
    """

    def __init__(self, error_code: str) -> None:
        super().__init__(status_code=413, detail="Request body too large")
        self.error_code = error_code


def redact_path(path: str) -> str:
    path = _INVITATION_PATH_RE.sub(r"\1[redacted]", path)
    return _CALENDAR_FEED_PATH_RE.sub(r"\1[redacted]", path)


class SecurityMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.allowed_origins = frozenset(settings.allowed_origins)
        self.multipart_limit = settings.max_upload_bytes + 1024 * 1024

    # ------------------------------------------------------------------ helpers
    def origin_allowed(self, headers: Headers) -> bool:
        origin = headers.get("origin")
        if origin is not None:
            return origin.strip().rstrip("/").lower() in self.allowed_origins
        referer = headers.get("referer")
        if not referer:
            return False
        parts = urlsplit(referer)
        if not parts.scheme or not parts.netloc:
            return False
        return f"{parts.scheme}://{parts.netloc}".lower() in self.allowed_origins

    def body_limit(self, headers: Headers) -> tuple[int, str]:
        content_type = headers.get("content-type", "").lower()
        if content_type.startswith("multipart/form-data"):
            return self.multipart_limit, "file_too_large"
        return self.settings.max_json_body_bytes, "payload_too_large"

    def security_headers(self, path: str) -> list[tuple[str, str]]:
        docs = path in DOCS_PATHS and not self.settings.is_production
        headers = [
            ("Content-Security-Policy", DOCS_CONTENT_SECURITY_POLICY if docs else CONTENT_SECURITY_POLICY)
        ]
        headers.extend(STATIC_SECURITY_HEADERS)
        if self.settings.cookie_secure:
            headers.append(("Strict-Transport-Security", "max-age=63072000; includeSubDomains"))
        if path == "/api" or path.startswith("/api/"):
            # The calendar feed carries a user's hearings without a session: no shared cache may keep it.
            private = path.startswith(CALENDAR_FEED_PREFIX)
            headers.append(("Cache-Control", "private, no-store" if private else "no-store"))
            headers.append(("Pragma", "no-cache"))
        return headers

    # ------------------------------------------------------------------ ASGI
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        incoming_id = headers.get("x-request-id", "")
        request_id = incoming_id if _REQUEST_ID_RE.fullmatch(incoming_id) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        scope.setdefault("state", {})["request_id"] = request_id
        path: str = scope.get("path", "")
        method: str = scope.get("method", "GET")
        started = time.perf_counter()
        state: dict[str, Any] = {"started": False, "status": 500}
        extra_headers = self.security_headers(path)

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                state["started"] = True
                state["status"] = message.get("status", 500)
                response_headers = MutableHeaders(scope=message)
                for name, value in extra_headers:
                    response_headers[name] = value
                response_headers["X-Request-ID"] = request_id
            await send(message)

        try:
            if method in UNSAFE_METHODS and not self.origin_allowed(headers):
                await error_response("origin_rejected", 403, "Cross-origin request rejected")(
                    scope, receive, send_wrapper
                )
                return

            limit, too_large_code = self.body_limit(headers)
            declared = headers.get("content-length")
            if declared is not None:
                if not declared.strip().isdigit():
                    await error_response("bad_request", 400, "Invalid Content-Length")(
                        scope, receive, send_wrapper
                    )
                    return
                if int(declared) > limit:
                    await error_response(too_large_code, 413, "Request body too large")(
                        scope, receive, send_wrapper
                    )
                    return

            received = 0

            async def limited_receive() -> Message:
                nonlocal received
                message = await receive()
                if message["type"] == "http.request":
                    received += len(message.get("body", b""))
                    if received > limit:
                        raise PayloadTooLarge(too_large_code)
                return message

            try:
                await self.app(scope, limited_receive, send_wrapper)
            except PayloadTooLarge as exc:
                if state["started"]:
                    raise
                await error_response(exc.error_code, 413, "Request body too large")(
                    scope, receive, send_wrapper
                )
            except Exception:
                if state["started"]:
                    raise
                logger.exception("unhandled exception", extra={"method": method, "path": redact_path(path)})
                await error_response("internal_error", 500, "An internal error occurred")(
                    scope, receive, send_wrapper
                )
                raise
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 1)
            logger.info(
                "request",
                extra={
                    "method": method,
                    "path": redact_path(path),
                    "status": state["status"],
                    "duration_ms": duration_ms,
                    "user_id": scope.get("state", {}).get("user_id"),
                },
            )
            request_id_var.reset(token)

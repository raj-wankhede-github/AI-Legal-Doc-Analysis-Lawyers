"""Structured JSON logging with a per-request id.

Rules: log ids, codes and counts — never document text, passwords, tokens, MFA secrets or API keys. As a
safety net the formatter redacts any ``extra`` field whose name looks sensitive.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_var: ContextVar[str | None] = ContextVar("verdictum_request_id", default=None)

_STANDARD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)
# Sensitive words matched on ``_``/``-``/``.`` boundaries: ``session_token`` and ``new_password`` are
# redacted, ``input_tokens`` (a count) is not.
_SENSITIVE_RE = re.compile(
    r"(?:^|[_.-])(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|otp|otpauth|credentials?|"
    r"private[_-]?key)(?:[_.-]|$)"
)
# Keys whose values are document text or one-time codes by convention.
_SENSITIVE_EXACT = frozenset({"code", "text", "content", "document_text", "recovery_codes", "otpauth_uri"})
REDACTED = "[redacted]"


def is_sensitive_key(name: str) -> bool:
    lowered = name.lower()
    return lowered in _SENSITIVE_EXACT or _SENSITIVE_RE.search(lowered) is not None


def get_request_id() -> str | None:
    return request_id_var.get()


def _json_default(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


class JsonFormatter(logging.Formatter):
    """One JSON object per line: ts, level, logger, msg, request_id, extras, exception."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None) or request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        for key, value in record.__dict__.items():
            if key in _STANDARD_ATTRS or key.startswith("_") or key in payload:
                continue
            payload[key] = REDACTED if is_sensitive_key(key) else value
        if record.exc_info and record.exc_info[0] is not None:
            exc_type, exc_value, exc_tb = record.exc_info
            payload["exc_type"] = exc_type.__name__
            payload["exc"] = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))[-8000:]
        return json.dumps(payload, ensure_ascii=False, default=_json_default)


_configured = False


def configure_logging(level: str = "INFO", *, force: bool = False) -> None:
    """Install the JSON formatter on the root logger (idempotent unless ``force``)."""
    global _configured
    root = logging.getLogger()
    root.setLevel(level.upper())
    if _configured and not force:
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    handler.set_name("verdictum-json")
    for existing in list(root.handlers):
        if existing.get_name() == "verdictum-json":
            root.removeHandler(existing)
    root.addHandler(handler)
    # Uvicorn's access log would duplicate our request logging and may include query strings (invite tokens).
    logging.getLogger("uvicorn.access").disabled = True
    _configured = True

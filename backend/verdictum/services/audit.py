"""Append-only audit log.

:func:`record` is the only write API. It adds the event to the caller's session (the caller commits, so the
audit row is atomic with the change it describes). ``details`` must never contain document text or secrets; as
a safety net, sensitive-looking keys are redacted and long strings truncated.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.logging import REDACTED, is_sensitive_key
from verdictum.models import AuditEvent, User
from verdictum.security.request_info import client_ip, user_agent

MAX_STRING = 500
MAX_ITEMS = 50
MAX_DEPTH = 4


def sanitize_details(value: Any, *, depth: int = 0) -> Any:
    """Redact sensitive keys, truncate strings/lists and coerce to JSON-safe primitives."""
    if depth > MAX_DEPTH:
        return "[truncated]"
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for i, (key, item) in enumerate(value.items()):
            if i >= MAX_ITEMS:
                out["_truncated"] = True
                break
            name = str(key)[:100]
            out[name] = REDACTED if is_sensitive_key(name) else sanitize_details(item, depth=depth + 1)
        return out
    if isinstance(value, list | tuple | set | frozenset):
        return [sanitize_details(item, depth=depth + 1) for item in list(value)[:MAX_ITEMS]]
    if value is None or isinstance(value, bool | int | float):
        return value
    text = str(value)
    return text if len(text) <= MAX_STRING else text[:MAX_STRING] + "…"


def record(
    db: Session,
    *,
    action: str,
    actor: User | uuid.UUID | None,
    firm_id: uuid.UUID | None,
    target_type: str | None = None,
    target_id: uuid.UUID | str | None = None,
    case_id: uuid.UUID | None = None,
    request: Request | None = None,
    details: Mapping[str, Any] | None = None,
) -> AuditEvent:
    """Add an audit event to ``db`` (not committed). Returns the pending event."""
    actor_id = actor.id if isinstance(actor, User) else actor
    event = AuditEvent(
        id=uuid.uuid4(),
        firm_id=firm_id,
        actor_user_id=actor_id,
        action=action[:100],
        target_type=target_type[:50] if target_type else None,
        target_id=str(target_id)[:100] if target_id is not None else None,
        case_id=case_id,
        ip=client_ip(request)[:64] if request is not None else None,
        user_agent=user_agent(request) if request is not None else None,
        details=sanitize_details(details) if details else None,
    )
    db.add(event)
    return event

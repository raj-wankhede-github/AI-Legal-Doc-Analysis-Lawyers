"""Shared helpers for the ``test_admin_*`` modules (this module itself contains no tests).

``make_world`` builds two firms: ours (admin, lawyer, assistant) and another firm with its own admin.
Clients are logged in lazily with ``world.client(user)`` so tests only pay for the logins they use.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ApiClient
from tests.factories import login, make_firm, make_user
from verdictum import timeutils
from verdictum.models import AIUsage, AuditEvent, Case, Firm, Job, User


@dataclass
class World:
    db: Session
    make_client: Callable[..., ApiClient]
    firm: Firm
    admin: User
    lawyer: User
    assistant: User
    other_firm: Firm
    other_admin: User
    _clients: dict[uuid.UUID, ApiClient] = field(default_factory=dict)

    def client(self, user: User) -> ApiClient:
        """A client logged in as ``user`` (created and logged in on first use)."""
        if user.id not in self._clients:
            new_client = self.make_client()
            login(new_client, user)
            self._clients[user.id] = new_client
        return self._clients[user.id]

    @property
    def admin_client(self) -> ApiClient:
        return self.client(self.admin)


def make_world(db: Session, make_client: Callable[..., ApiClient]) -> World:
    firm = make_firm(db, name="Kovács & Társai Ügyvédi Iroda")
    other_firm = make_firm(db, name="Horváth Legal Kft.")
    return World(
        db=db,
        make_client=make_client,
        firm=firm,
        admin=make_user(db, firm, role="admin", full_name="Dr. Kovács Anna"),
        lawyer=make_user(db, firm, role="lawyer", full_name="Dr. Szabó Péter"),
        assistant=make_user(db, firm, role="assistant", full_name="Nagy Eszter"),
        other_firm=other_firm,
        other_admin=make_user(db, other_firm, role="admin", full_name="Horváth Gábor"),
    )


def error_code(response: Any) -> str:
    body = response.json()
    assert set(body) == {"error", "request_id"}, body
    code: str = body["error"]["code"]
    return code


def audit_events(db: Session, action: str | None = None, *, firm: Firm | None = None) -> list[AuditEvent]:
    db.expire_all()
    stmt = select(AuditEvent).order_by(AuditEvent.created_at, AuditEvent.id)
    if action is not None:
        stmt = stmt.where(AuditEvent.action == action)
    if firm is not None:
        stmt = stmt.where(AuditEvent.firm_id == firm.id)
    return list(db.scalars(stmt))


def make_usage(
    db: Session,
    firm: Firm,
    *,
    created_at: datetime,
    cost: str = "0.010000",
    user: User | None = None,
    case: Case | None = None,
    purpose: str = "qa",
    status: str = "ok",
    model: str = "claude-opus-5-5",
    input_tokens: int = 1000,
    output_tokens: int = 200,
    cache_read_input_tokens: int = 0,
    cache_creation_input_tokens: int = 0,
    error_code: str | None = None,
    latency_ms: int = 1500,
    commit: bool = True,
) -> AIUsage:
    row = AIUsage(
        id=uuid.uuid4(),
        firm_id=firm.id,
        user_id=user.id if user else None,
        case_id=case.id if case else None,
        purpose=purpose,
        provider="anthropic",
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_creation_input_tokens=cache_creation_input_tokens,
        cache_read_input_tokens=cache_read_input_tokens,
        cost_usd=Decimal(cost),
        latency_ms=latency_ms,
        status=status,
        error_code=error_code,
        created_at=timeutils.ensure_utc(created_at),
    )
    db.add(row)
    if commit:
        db.commit()
    return row


def make_job(
    db: Session,
    firm: Firm,
    *,
    kind: str,
    payload: dict[str, Any] | None = None,
    status: str = "failed",
    attempts: int = 3,
    max_attempts: int = 3,
    last_error: str | None = "internal_error: RuntimeError",
    case: Case | None = None,
    created_at: datetime | None = None,
) -> Job:
    now = timeutils.utcnow()
    job = Job(
        id=uuid.uuid4(),
        firm_id=firm.id,
        kind=kind,
        payload=payload or {},
        status=status,
        attempts=attempts,
        max_attempts=max_attempts,
        run_after=now,
        locked_at=None,
        locked_by=None,
        last_error=last_error if status == "failed" else None,
        case_id=case.id if case else None,
        created_at=created_at or now,
        finished_at=now if status in ("failed", "succeeded") else None,
    )
    db.add(job)
    db.commit()
    return job

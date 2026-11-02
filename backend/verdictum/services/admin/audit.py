"""The audit log: filters, the paginated list and the CSV export.

The export pages through the log with keyset pagination, one short transaction per batch, so a slow
download never holds a database transaction open; cells a spreadsheet would evaluate as a formula
are prefixed with ``'``.
"""

from __future__ import annotations

import csv
import io
import json
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from verdictum import timeutils
from verdictum.api.deps import AuthContext, Pagination
from verdictum.db import set_tenant
from verdictum.errors import validation_failed
from verdictum.models import AuditEvent
from verdictum.schemas.admin import AuditEntry
from verdictum.services import audit
from verdictum.services.admin.common import day_start, invalid_period, parse_date_param, user_ref, users_by_id

AUDIT_EXPORT_LIMIT = 30
AUDIT_EXPORT_WINDOW_S = 3600

EXPORT_MAX_ROWS = 100_000
EXPORT_BATCH_SIZE = 500
UTF8_BOM = chr(0xFEFF)  # byte order mark: lets Excel detect UTF-8 (Hungarian accents)
CSV_COLUMNS = (
    "created_at",
    "action",
    "actor_email",
    "target_type",
    "target_id",
    "case_id",
    "ip",
    "details_json",
)
# Spreadsheet applications evaluate cells starting with these characters as formulas (CSV injection).
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_ACTION_RE = re.compile(r"^[a-z0-9_.]{1,100}$")


# =========================================================================== audit log
@dataclass(frozen=True)
class AuditFilters:
    action: str | None = None
    actor_id: uuid.UUID | None = None
    start: date | None = None
    end: date | None = None

    def as_details(self) -> dict[str, str | None]:
        return {
            "action": self.action,
            "actor_id": str(self.actor_id) if self.actor_id else None,
            "from": self.start.isoformat() if self.start else None,
            "to": self.end.isoformat() if self.end else None,
        }


def parse_audit_filters(
    *, action: str | None, actor_id: uuid.UUID | None, raw_from: str | None, raw_to: str | None
) -> AuditFilters:
    """Validate audit filters: ``action`` is a prefix of dotted lowercase names; dates are inclusive UTC
    days."""
    prefix = (action or "").strip().lower() or None
    if prefix is not None and not _ACTION_RE.fullmatch(prefix):
        raise validation_failed({"action": ["invalid_action"]})
    start = parse_date_param("from", raw_from)
    end = parse_date_param("to", raw_to)
    if start is not None and end is not None and start > end:
        raise invalid_period("'from' must not be after 'to'", {"from": ["after_to"]})
    return AuditFilters(action=prefix, actor_id=actor_id, start=start, end=end)


def _audit_conditions(
    firm_id: uuid.UUID,
    filters: AuditFilters,
    *,
    until: datetime | None = None,
    exclude_id: uuid.UUID | None = None,
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [AuditEvent.firm_id == firm_id]
    if filters.action:
        conditions.append(AuditEvent.action.startswith(filters.action, autoescape=True))
    if filters.actor_id is not None:
        conditions.append(AuditEvent.actor_user_id == filters.actor_id)
    if filters.start is not None:
        conditions.append(AuditEvent.created_at >= day_start(filters.start))
    if filters.end is not None:
        conditions.append(AuditEvent.created_at < day_start(filters.end + timedelta(days=1)))
    if until is not None:
        conditions.append(AuditEvent.created_at <= until)
    if exclude_id is not None:
        conditions.append(AuditEvent.id != exclude_id)
    return conditions


def count_audit(
    db: Session, firm_id: uuid.UUID, filters: AuditFilters, *, until: datetime | None = None
) -> int:
    conditions = _audit_conditions(firm_id, filters, until=until)
    return int(db.scalar(select(func.count(AuditEvent.id)).where(*conditions)) or 0)


def list_audit(
    db: Session, firm_id: uuid.UUID, filters: AuditFilters, page: Pagination
) -> tuple[list[AuditEntry], int]:
    """A page of the firm's audit log, newest first, plus the total number of matches."""
    conditions = _audit_conditions(firm_id, filters)
    total = count_audit(db, firm_id, filters)
    rows = list(
        db.scalars(
            select(AuditEvent)
            .where(*conditions)
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .limit(page.limit)
            .offset(page.offset)
        )
    )
    actors = users_by_id(db, firm_id, (r.actor_user_id for r in rows))
    items = [
        AuditEntry(
            id=r.id,
            created_at=r.created_at,
            action=r.action,
            actor=user_ref(actors.get(r.actor_user_id)) if r.actor_user_id else None,
            target_type=r.target_type,
            target_id=r.target_id,
            case_id=r.case_id,
            ip=r.ip,
            details=r.details,
        )
        for r in rows
    ]
    return items, total


def record_audit_export(
    db: Session, auth: AuthContext, filters: AuditFilters, *, rows: int, request: Request | None = None
) -> uuid.UUID:
    """Audit an export (``audit.exported`` with the filters and row count). Commits; returns the event id."""
    event = audit.record(
        db,
        action="audit.exported",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="audit_log",
        request=request,
        details={"filters": filters.as_details(), "rows": rows},
    )
    db.commit()
    return event.id


def csv_safe(value: str) -> str:
    """Neutralize spreadsheet formulas: prefix ``'`` to cells starting with ``= + - @`` TAB or CR."""
    return "'" + value if value.startswith(CSV_FORMULA_PREFIXES) else value


def _csv_cells(event: AuditEvent, actor_email: str | None) -> list[str]:
    details = (
        json.dumps(event.details, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        if event.details
        else ""
    )
    return [
        timeutils.isoformat(event.created_at) or "",
        event.action,
        actor_email or "",
        event.target_type or "",
        event.target_id or "",
        str(event.case_id) if event.case_id else "",
        event.ip or "",
        details,
    ]


def iter_audit_csv(
    session_factory: sessionmaker[Session],
    firm_id: uuid.UUID,
    filters: AuditFilters,
    *,
    until: datetime | None = None,
    exclude_id: uuid.UUID | None = None,
    max_rows: int | None = None,
    batch_size: int | None = None,
) -> Iterator[str]:
    """Yield the CSV export (UTF-8 BOM first, CRLF rows, newest first) in batches read with keyset pagination.

    ``until`` snapshots the log at request time and ``exclude_id`` leaves out the export's own audit event.
    Each batch uses its own short-lived session, so the database is never held while the client downloads.
    """
    max_rows = EXPORT_MAX_ROWS if max_rows is None else max_rows
    batch_size = EXPORT_BATCH_SIZE if batch_size is None else batch_size
    if max_rows < 0 or batch_size < 1:
        raise ValueError("max_rows must be >= 0 and batch_size >= 1")
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")

    def drain() -> str:
        text = buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)
        return text

    writer.writerow(CSV_COLUMNS)
    yield UTF8_BOM + drain()

    conditions = _audit_conditions(firm_id, filters, until=until, exclude_id=exclude_id)
    emails: dict[uuid.UUID, str | None] = {}
    cursor: tuple[datetime, uuid.UUID] | None = None
    emitted = 0
    while emitted < max_rows:
        limit = min(batch_size, max_rows - emitted)
        with session_factory() as db:
            set_tenant(db, firm_id)
            stmt = select(AuditEvent).where(*conditions)
            if cursor is not None:
                created, event_id = cursor
                stmt = stmt.where(
                    or_(
                        AuditEvent.created_at < created,
                        and_(AuditEvent.created_at == created, AuditEvent.id < event_id),
                    )
                )
            rows = list(
                db.scalars(stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit))
            )
            missing = {r.actor_user_id for r in rows if r.actor_user_id and r.actor_user_id not in emails}
            if missing:
                found = users_by_id(db, firm_id, missing)
                for user_id in missing:
                    user = found.get(user_id)
                    emails[user_id] = user.email if user is not None else None
        if not rows:
            break
        for event in rows:
            email = emails.get(event.actor_user_id) if event.actor_user_id else None
            writer.writerow([csv_safe(cell) for cell in _csv_cells(event, email)])
        emitted += len(rows)
        cursor = (rows[-1].created_at, rows[-1].id)
        yield drain()
        if len(rows) < limit:
            break

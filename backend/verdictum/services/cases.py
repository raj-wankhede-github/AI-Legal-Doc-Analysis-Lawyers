"""Cases and case membership: listing, CRUD, members, and the purge that runs on deletion.

Authorization is decided by the API layer (``api/deps.get_case_for_user``). This module trusts that the
caller is allowed to act. Every query still filters on ``firm_id`` (defence in depth). Mutating functions add
an audit event to the session and leave committing to the caller. The exception is :func:`delete_case`, which
must commit before blobs are removed.

The case language (``content_language``) must be one of the output languages of the firm's legal profile
(``verdictum.languages``; Hungarian firms: ``hu`` only). Without one, a new case gets the firm's default
language. An update that resends the stored language is accepted even when the profile no longer allows it
(after a profile switch), so old cases stay editable.

The court details (``models.cases.COURT_FIELDS``) can be set only in firms whose legal profile keeps a
hearing diary (India): elsewhere a value is refused with ``422 {fields: {<field>: ["not_available"]}}``
(clearing one is accepted, so a case stays editable after a profile switch). A filing date after today (the
profile's timezone) is refused with ``in_future``.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import case as sql_case
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.errors import AppError, conflict, not_found, validation_failed
from verdictum.languages import profile_spec
from verdictum.models import (
    COURT_FIELDS,
    AnalysisRun,
    Case,
    CaseMember,
    Chunk,
    Document,
    DocumentPage,
    Draft,
    DraftVersion,
    Firm,
    Hearing,
    Job,
    QAExchange,
    TaxonomyItem,
    User,
)
from verdictum.services import audit, taxonomy
from verdictum.services.ingestion.pipeline import delete_blob
from verdictum.services.storage import StorageBackend
from verdictum.services.templates import default_output_language, local_today
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.cases")

MAX_SEARCH_LENGTH = 200
# Sort keys of the case list (``GET /api/cases?sort=``); ``next_hearing`` only in firms with a hearing diary.
CASE_SORTS: tuple[str, ...] = (
    "updated",
    "title",
    "reference_no",
    "client",
    "case_type",
    "stage",
    "next_hearing",
)
_TEXT_SORTS: dict[str, Any] = {
    "title": Case.title,
    "reference_no": Case.reference_no,
    "client": Case.client_name,
}
_TAXONOMY_SORTS: dict[str, tuple[Any, str]] = {
    "case_type": (Case.case_type, "case_type"),
    "stage": (Case.procedural_stage, "procedural_stage"),
}


# --------------------------------------------------------------------------- listing
@dataclass(frozen=True)
class CaseListing:
    cases: list[Case]
    total: int
    my_roles: dict[uuid.UUID, str]
    document_counts: dict[uuid.UUID, int]


def _matches(case_fields: Sequence[str | None], needle: str) -> bool:
    return any(value is not None and needle in value.casefold() for value in case_fields)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def default_order(sort: str) -> str:
    """The order a sort key starts with: newest first by last change, else ascending."""
    return "desc" if sort == "updated" else "asc"


def _order_by(sort: str, order: str, *, today: date | None = None) -> tuple[Any, ...]:
    """ORDER BY of the case list for ``sort`` (one of :data:`CASE_SORTS`) and ``order`` (``asc``/``desc``).

    Empty values (no case number, no client, no next hearing) come last in both orders; ties fall back to the
    default order (last change, newest first), then the id. Text columns compare lower-cased (the database's
    ``lower()``; SQLite folds ASCII letters only). Case type and stage sort by the administrator's order of
    the firm's categories (``taxonomy_items.sort_order``, deactivated items too), then by key.
    ``next_hearing`` sorts by the day of the case's first hearing from ``today`` on.
    """

    def directed(expression: Any) -> Any:
        return expression.desc() if order == "desc" else expression.asc()

    newest = (Case.updated_at.desc(), Case.created_at.desc())
    if sort == "updated":
        return (directed(Case.updated_at), directed(Case.created_at), Case.id)
    if sort in _TEXT_SORTS:
        column = _TEXT_SORTS[sort]
        return (
            sql_case((column.is_(None), 1), else_=0),
            directed(func.lower(column)),
            directed(column),
            *newest,
            Case.id,
        )
    if sort in _TAXONOMY_SORTS:
        column, kind = _TAXONOMY_SORTS[sort]
        rank = (
            select(TaxonomyItem.sort_order)
            .where(
                TaxonomyItem.firm_id == Case.firm_id, TaxonomyItem.kind == kind, TaxonomyItem.key == column
            )
            .correlate(Case)
            .scalar_subquery()
        )
        return (sql_case((rank.is_(None), 1), else_=0), directed(rank), directed(column), *newest, Case.id)
    if sort == "next_hearing":
        next_day = (
            select(func.min(Hearing.hearing_date))
            .where(Hearing.firm_id == Case.firm_id, Hearing.case_id == Case.id, Hearing.hearing_date >= today)
            .correlate(Case)
            .scalar_subquery()
        )
        return (sql_case((next_day.is_(None), 1), else_=0), directed(next_day), *newest, Case.id)
    raise ValueError(f"unknown case sort {sort!r}")


def list_cases(
    db: Session,
    *,
    firm_id: uuid.UUID,
    user_id: uuid.UUID,
    include_all: bool,
    status: str | None,
    q: str | None,
    limit: int,
    offset: int,
    case_type: str | None = None,
    stage: str | None = None,
    sort: str = "updated",
    order: str | None = None,
) -> CaseListing:
    """Cases visible to the user, by default newest activity first.

    Firm admins (``include_all``) see every case of the firm. Everybody else sees only the cases they are a
    member of. ``q`` is a case-insensitive substring match on title, reference number, client and opposing
    party (SQL ``ILIKE`` on PostgreSQL, Unicode casefolding in Python on SQLite). ``case_type`` and ``stage``
    filter by taxonomy key (a key no case has finds nothing). ``sort`` and ``order`` (default: the key's own
    order, :func:`default_order`) are described at :func:`_order_by`; ``next_hearing`` is for firms with a
    hearing diary only (the API checks).
    """
    conditions: list[Any] = [Case.firm_id == firm_id]
    if not include_all:
        member_cases = select(CaseMember.case_id).where(
            CaseMember.firm_id == firm_id, CaseMember.user_id == user_id
        )
        conditions.append(Case.id.in_(member_cases))
    if status:
        conditions.append(Case.status == status)
    if case_type:
        conditions.append(Case.case_type == case_type)
    if stage:
        conditions.append(Case.procedural_stage == stage)
    today = local_today(_firm(db, firm_id).legal_profile) if sort == "next_hearing" else None
    ordering = _order_by(sort, order or default_order(sort), today=today)
    needle = (q or "").strip()[:MAX_SEARCH_LENGTH]
    searchable = (Case.title, Case.reference_no, Case.client_name, Case.opposing_party)

    if needle and db.get_bind().dialect.name == "postgresql":
        pattern = f"%{_escape_like(needle)}%"
        conditions.append(or_(*(column.ilike(pattern, escape="\\") for column in searchable)))
        needle = ""
    if needle:
        folded = needle.casefold()
        rows = db.execute(select(Case.id, *searchable).where(*conditions).order_by(*ordering)).all()
        matching = [row[0] for row in rows if _matches(row[1:], folded)]
        total = len(matching)
        page_ids = matching[offset : offset + limit]
        by_id = {
            c.id: c for c in db.scalars(select(Case).where(Case.firm_id == firm_id, Case.id.in_(page_ids)))
        }
        cases = [by_id[i] for i in page_ids if i in by_id]
    else:
        total = db.scalar(select(func.count()).select_from(Case).where(*conditions)) or 0
        cases = list(
            db.scalars(select(Case).where(*conditions).order_by(*ordering).limit(limit).offset(offset))
        )

    ids = [c.id for c in cases]
    return CaseListing(
        cases=cases,
        total=int(total),
        my_roles=member_roles(db, firm_id=firm_id, user_id=user_id, case_ids=ids),
        document_counts=document_counts(db, firm_id=firm_id, case_ids=ids),
    )


def member_roles(
    db: Session, *, firm_id: uuid.UUID, user_id: uuid.UUID, case_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, str]:
    ids = list(case_ids)
    if not ids:
        return {}
    rows = db.execute(
        select(CaseMember.case_id, CaseMember.role).where(
            CaseMember.firm_id == firm_id, CaseMember.user_id == user_id, CaseMember.case_id.in_(ids)
        )
    )
    return {case_id: role for case_id, role in rows}


def document_counts(
    db: Session, *, firm_id: uuid.UUID, case_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, int]:
    ids = list(case_ids)
    if not ids:
        return {}
    rows = db.execute(
        select(Document.case_id, func.count(Document.id))
        .where(Document.firm_id == firm_id, Document.case_id.in_(ids))
        .group_by(Document.case_id)
    )
    return {case_id: int(count) for case_id, count in rows}


def _count(db: Session, model: Any, firm_id: uuid.UUID, case_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count()).select_from(model).where(model.firm_id == firm_id, model.case_id == case_id)
        )
        or 0
    )


def case_counts(db: Session, case: Case) -> dict[str, int]:
    return {
        "documents": _count(db, Document, case.firm_id, case.id),
        "analyses": _count(db, AnalysisRun, case.firm_id, case.id),
        "drafts": _count(db, Draft, case.firm_id, case.id),
        "questions": _count(db, QAExchange, case.firm_id, case.id),
    }


def case_members(db: Session, case: Case) -> list[tuple[CaseMember, User]]:
    """Members with their users, owners first, then by name."""
    rank = {"owner": 0, "editor": 1, "viewer": 2}
    rows = db.execute(
        select(CaseMember, User)
        .join(User, User.id == CaseMember.user_id)
        .where(
            CaseMember.case_id == case.id, CaseMember.firm_id == case.firm_id, User.firm_id == case.firm_id
        )
    ).all()
    pairs = [(member, user) for member, user in rows]
    pairs.sort(key=lambda pair: (rank.get(pair[0].role, 9), pair[1].full_name.casefold(), pair[1].email))
    return pairs


def users_by_id(db: Session, firm_id: uuid.UUID, user_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, User]:
    ids = {i for i in user_ids if i is not None}
    if not ids:
        return {}
    return {u.id: u for u in db.scalars(select(User).where(User.firm_id == firm_id, User.id.in_(ids)))}


# --------------------------------------------------------------------------- create / update
def _check_taxonomy(db: Session, firm_id: uuid.UUID, values: Mapping[str, str]) -> None:
    fields: dict[str, list[str]] = {}
    for field_name, kind in (("case_type", "case_type"), ("procedural_stage", "procedural_stage")):
        key = values.get(field_name)
        if key is not None and not taxonomy.is_valid_key(db, firm_id, kind, key):
            fields[field_name] = ["invalid_key"]
    if fields:
        raise AppError("validation_error", 422, "Invalid request", {"fields": fields})


def _firm(db: Session, firm_id: uuid.UUID) -> Firm:
    firm = db.get(Firm, firm_id)
    if firm is None:  # the firm of an authenticated user always exists
        raise not_found()
    return firm


def _check_language(firm: Firm, language: str, *, stored: str | None = None) -> None:
    """422 ``{fields: {content_language: ["invalid_language"]}}`` unless the profile allows ``language`` as an
    output language; the stored value of the case is always accepted unchanged."""
    if language == stored:
        return
    if language not in profile_spec(firm.legal_profile).output_languages:
        raise validation_failed({"content_language": ["invalid_language"]})


def _check_court_details(firm: Firm, values: Mapping[str, Any]) -> None:
    """422 when a court detail is set in a firm without a hearing diary, or the filing date is in the
    future."""
    given = [name for name in COURT_FIELDS if values.get(name) is not None]
    if not given:
        return
    if not profile_spec(firm.legal_profile).hearing_diary:
        raise validation_failed({name: ["not_available"] for name in given})
    filing_date = values.get("filing_date")
    if filing_date is not None and filing_date > local_today(firm.legal_profile):
        raise validation_failed({"filing_date": ["in_future"]})


def create_case(db: Session, *, actor: User, data: Mapping[str, Any], request: Request | None = None) -> Case:
    """Create a case with ``actor`` as owner (not committed)."""
    firm = _firm(db, actor.firm_id)
    language = data.get("content_language")
    if language is None:
        language = default_output_language(firm)
    _check_language(firm, language)
    _check_court_details(firm, data)
    _check_taxonomy(db, actor.firm_id, data)
    now = utcnow()
    case = Case(
        id=uuid.uuid4(),
        firm_id=actor.firm_id,
        title=data["title"],
        reference_no=data.get("reference_no"),
        case_type=data["case_type"],
        procedural_stage=data["procedural_stage"],
        client_name=data.get("client_name"),
        opposing_party=data.get("opposing_party"),
        description=data.get("description"),
        status="open",
        content_language=language,
        **{name: data.get(name) for name in COURT_FIELDS},
        created_by_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(case)
    db.flush()
    db.add(
        CaseMember(
            id=uuid.uuid4(),
            firm_id=actor.firm_id,
            case_id=case.id,
            user_id=actor.id,
            role="owner",
            added_by_id=actor.id,
            created_at=now,
        )
    )
    audit.record(
        db,
        action="case.created",
        actor=actor,
        firm_id=actor.firm_id,
        target_type="case",
        target_id=case.id,
        case_id=case.id,
        request=request,
        details={
            "title": case.title,
            "case_type": case.case_type,
            "procedural_stage": case.procedural_stage,
            "content_language": case.content_language,
        },
    )
    return case


def update_case(
    db: Session, *, case: Case, actor: User, changes: Mapping[str, Any], request: Request | None = None
) -> list[str]:
    """Apply ``changes`` (already validated field values). Returns the names of the fields that changed."""
    if "content_language" in changes:
        _check_language(_firm(db, case.firm_id), changes["content_language"], stored=case.content_language)
    court_changes = {
        name: value
        for name, value in changes.items()
        if name in COURT_FIELDS and value != getattr(case, name)
    }
    if court_changes:
        _check_court_details(_firm(db, case.firm_id), court_changes)
    taxonomy_changes = {
        name: value
        for name, value in changes.items()
        if name in {"case_type", "procedural_stage"} and value != getattr(case, name)
    }
    _check_taxonomy(db, case.firm_id, taxonomy_changes)
    changed: list[str] = []
    for name, value in changes.items():
        if getattr(case, name) != value:
            setattr(case, name, value)
            changed.append(name)
    if changed:
        case.updated_at = utcnow()
        audit.record(
            db,
            action="case.updated",
            actor=actor,
            firm_id=case.firm_id,
            target_type="case",
            target_id=case.id,
            case_id=case.id,
            request=request,
            details={
                "fields": sorted(changed),
                **({"status": case.status} if "status" in changed else {}),
                **({"content_language": case.content_language} if "content_language" in changed else {}),
            },
        )
    return changed


# --------------------------------------------------------------------------- members
def _owner_count(db: Session, case: Case) -> int:
    stmt = select(CaseMember.id).where(
        CaseMember.case_id == case.id, CaseMember.firm_id == case.firm_id, CaseMember.role == "owner"
    )
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()  # serialise concurrent "last owner" decisions
    return len(db.scalars(stmt).all())


def _get_member(db: Session, case: Case, user_id: uuid.UUID) -> CaseMember:
    member = db.scalar(
        select(CaseMember).where(
            CaseMember.case_id == case.id, CaseMember.firm_id == case.firm_id, CaseMember.user_id == user_id
        )
    )
    if member is None:
        raise not_found("Member not found")
    return member


def add_member(
    db: Session, *, case: Case, actor: User, user_id: uuid.UUID, role: str, request: Request | None = None
) -> tuple[CaseMember, User]:
    user = db.scalar(select(User).where(User.id == user_id, User.firm_id == case.firm_id))
    if user is None:
        raise AppError("validation_error", 422, "Invalid request", {"fields": {"user_id": ["unknown_user"]}})
    if not user.is_active:
        raise conflict("user_inactive", "The user is deactivated")
    existing = db.scalar(
        select(CaseMember.id).where(CaseMember.case_id == case.id, CaseMember.user_id == user.id)
    )
    if existing is not None:
        raise conflict("already_member", "The user is already a member of this case")
    member = CaseMember(
        id=uuid.uuid4(),
        firm_id=case.firm_id,
        case_id=case.id,
        user_id=user.id,
        role=role,
        added_by_id=actor.id,
        created_at=utcnow(),
    )
    db.add(member)
    audit.record(
        db,
        action="case.member.added",
        actor=actor,
        firm_id=case.firm_id,
        target_type="user",
        target_id=user.id,
        case_id=case.id,
        request=request,
        details={"role": role, "self_added": user.id == actor.id},
    )
    return member, user


def update_member(
    db: Session, *, case: Case, actor: User, user_id: uuid.UUID, role: str, request: Request | None = None
) -> tuple[CaseMember, User]:
    member = _get_member(db, case, user_id)
    user = db.scalar(select(User).where(User.id == member.user_id, User.firm_id == case.firm_id))
    if user is None:
        raise not_found("Member not found")
    if member.role == role:
        return member, user
    if member.role == "owner" and _owner_count(db, case) <= 1:
        raise conflict("last_owner", "A case must keep at least one owner")
    old_role = member.role
    member.role = role
    audit.record(
        db,
        action="case.member.updated",
        actor=actor,
        firm_id=case.firm_id,
        target_type="user",
        target_id=user.id,
        case_id=case.id,
        request=request,
        details={"old_role": old_role, "new_role": role},
    )
    return member, user


def remove_member(
    db: Session, *, case: Case, actor: User, user_id: uuid.UUID, request: Request | None = None
) -> None:
    member = _get_member(db, case, user_id)
    if member.role == "owner" and _owner_count(db, case) <= 1:
        raise conflict("last_owner", "A case must keep at least one owner")
    role = member.role
    db.delete(member)
    audit.record(
        db,
        action="case.member.removed",
        actor=actor,
        firm_id=case.firm_id,
        target_type="user",
        target_id=user_id,
        case_id=case.id,
        request=request,
        details={"role": role, "self_removed": user_id == actor.id},
    )


# --------------------------------------------------------------------------- deletion
def purge_case_rows(db: Session, case: Case) -> list[str]:
    """Delete every row that belongs to ``case`` (not the audit trail or AI usage). Returns the blob keys."""
    firm_id, case_id = case.firm_id, case.id
    storage_keys = list(
        db.scalars(
            select(Document.storage_key).where(Document.firm_id == firm_id, Document.case_id == case_id)
        )
    )
    document_ids = select(Document.id).where(Document.firm_id == firm_id, Document.case_id == case_id)
    draft_ids = select(Draft.id).where(Draft.firm_id == firm_id, Draft.case_id == case_id)
    statements = (
        delete(Chunk).where(Chunk.firm_id == firm_id, Chunk.case_id == case_id),
        delete(DocumentPage).where(
            DocumentPage.firm_id == firm_id, DocumentPage.document_id.in_(document_ids)
        ),
        delete(Document).where(Document.firm_id == firm_id, Document.case_id == case_id),
        delete(QAExchange).where(QAExchange.firm_id == firm_id, QAExchange.case_id == case_id),
        delete(AnalysisRun).where(AnalysisRun.firm_id == firm_id, AnalysisRun.case_id == case_id),
        delete(DraftVersion).where(DraftVersion.firm_id == firm_id, DraftVersion.draft_id.in_(draft_ids)),
        delete(Draft).where(Draft.firm_id == firm_id, Draft.case_id == case_id),
        delete(Job).where(Job.firm_id == firm_id, Job.case_id == case_id),
        delete(Hearing).where(Hearing.firm_id == firm_id, Hearing.case_id == case_id),
        delete(CaseMember).where(CaseMember.firm_id == firm_id, CaseMember.case_id == case_id),
        delete(Case).where(Case.firm_id == firm_id, Case.id == case_id),
    )
    for statement in statements:
        db.execute(statement.execution_options(synchronize_session=False))
    return storage_keys


def delete_case(
    db: Session, *, case: Case, actor: User, storage: StorageBackend, request: Request | None = None
) -> int:
    """Delete the case with all its content, commit, then remove the encrypted blobs. Returns the blob count.

    The ``case.deleted`` audit event is committed in the same transaction as the purge. Blobs are removed
    only after the commit, so a failed commit never leaves rows that point to missing files. A failed blob
    removal is logged (an orphaned encrypted blob is unreadable without its row's ids).
    """
    case_id, firm_id, title = case.id, case.firm_id, case.title
    keys = purge_case_rows(db, case)
    audit.record(
        db,
        action="case.deleted",
        actor=actor,
        firm_id=firm_id,
        target_type="case",
        target_id=case_id,
        case_id=case_id,
        request=request,
        details={"title": title, "documents_purged": len(keys)},
    )
    db.commit()
    for key in keys:
        delete_blob(storage, firm_id, key)
    logger.info("case deleted", extra={"case_id": str(case_id), "documents_purged": len(keys)})
    return len(keys)


__all__ = [
    "CaseListing",
    "add_member",
    "case_counts",
    "case_members",
    "create_case",
    "delete_case",
    "document_counts",
    "list_cases",
    "member_roles",
    "purge_case_rows",
    "remove_member",
    "update_case",
    "update_member",
    "users_by_id",
]

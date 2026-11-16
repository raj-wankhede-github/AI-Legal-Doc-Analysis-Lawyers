"""Background jobs: the list (with each job's case, subject and starting user) and the retry of a failed job
(with the reset of its domain row)."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.api.deps import AuthContext, Pagination
from verdictum.errors import AppError, conflict, not_found, validation_failed
from verdictum.models import AnalysisRun, Case, Document, Draft, Job
from verdictum.schemas.admin import AdminJob, AdminJobSubject, JobSubjectKind
from verdictum.services import audit, drafting
from verdictum.services.admin.common import rowcount, user_ref, users_by_id
from verdictum.timeutils import utcnow

_JOB_KIND_RE = re.compile(r"^[a-z][a-z0-9_.]{0,63}$")
ACTIVE_JOB_STATUSES = ("queued", "running")


# =========================================================================== jobs
def list_jobs(
    db: Session, firm_id: uuid.UUID, *, status: str | None, kind: str | None, page: Pagination
) -> tuple[list[Job], int]:
    """The firm's background jobs, newest first (``jobs`` has no RLS: the firm filter is mandatory)."""
    conditions: list[ColumnElement[bool]] = [Job.firm_id == firm_id]
    if status is not None:
        conditions.append(Job.status == status)
    if kind is not None:
        if not _JOB_KIND_RE.fullmatch(kind):
            raise validation_failed({"kind": ["invalid_kind"]})
        conditions.append(Job.kind == kind)
    total = int(db.scalar(select(func.count(Job.id)).where(*conditions)) or 0)
    rows = list(
        db.scalars(
            select(Job)
            .where(*conditions)
            .order_by(Job.created_at.desc(), Job.id.desc())
            .limit(page.limit)
            .offset(page.offset)
        )
    )
    return rows, total


# The subject of each job kind: its kind in ``AdminJob.subject`` and the payload key holding its id.
_SUBJECTS: dict[str, tuple[JobSubjectKind, str]] = {
    "document.ingest": ("document", "document_id"),
    "analysis.run": ("analysis", "analysis_id"),
    "draft.generate": ("draft", "draft_id"),
    "draft.revise": ("draft", "draft_id"),
    "draft.email": ("draft", "draft_id"),
}


def _wanted(ids: Iterable[uuid.UUID | None]) -> list[uuid.UUID]:
    return sorted({i for i in ids if i is not None})


def job_views(db: Session, firm_id: uuid.UUID, jobs: Sequence[Job]) -> list[AdminJob]:
    """``AdminJob`` rows with the case title, the subject and the starting user, looked up in ``firm_id`` only
    (a few queries for the whole page, never one per job).

    The subject comes from the job's payload: the document (file name), the analysis run (step) or the draft
    (title); one that no longer exists in the firm is ``deleted``. The starting user is the document's
    uploader (also when a language change processes it again), the analysis run's or the draft's creator, the
    user of a revision while the draft's pending request is this job's, and for a batch-draft e-mail the
    lawyer it is sent to; ``None`` otherwise (a budget alert, a finished revision, a user of another firm).
    """
    subject_ids: dict[uuid.UUID, uuid.UUID | None] = {}
    for job in jobs:
        spec = _SUBJECTS.get(job.kind)
        subject_ids[job.id] = _payload_uuid(job, spec[1]) if spec else None

    def ids_of(kind: JobSubjectKind) -> list[uuid.UUID]:
        return _wanted(subject_ids[j.id] for j in jobs if _SUBJECTS.get(j.kind, (None, ""))[0] == kind)

    documents: dict[uuid.UUID, tuple[str, uuid.UUID]] = {}
    if wanted := ids_of("document"):
        doc_rows = db.execute(
            select(Document.id, Document.filename, Document.uploaded_by_id).where(
                Document.firm_id == firm_id, Document.id.in_(wanted)
            )
        )
        documents = {doc_id: (filename, uploader) for doc_id, filename, uploader in doc_rows}
    runs: dict[uuid.UUID, tuple[str, uuid.UUID]] = {}
    if wanted := ids_of("analysis"):
        run_rows = db.execute(
            select(AnalysisRun.id, AnalysisRun.step, AnalysisRun.created_by_id).where(
                AnalysisRun.firm_id == firm_id, AnalysisRun.id.in_(wanted)
            )
        )
        runs = {run_id: (step, creator) for run_id, step, creator in run_rows}
    drafts: dict[uuid.UUID, tuple[str, uuid.UUID, Any]] = {}
    if wanted := ids_of("draft"):
        draft_rows = db.execute(
            select(Draft.id, Draft.title, Draft.created_by_id, Draft.generation_progress).where(
                Draft.firm_id == firm_id, Draft.id.in_(wanted)
            )
        )
        drafts = {draft_id: (title, creator, progress) for draft_id, title, creator, progress in draft_rows}
    cases: dict[uuid.UUID, str] = {}
    if wanted := _wanted(j.case_id for j in jobs):
        case_rows = db.execute(
            select(Case.id, Case.title).where(Case.firm_id == firm_id, Case.id.in_(wanted))
        )
        cases = {case_id: title for case_id, title in case_rows}

    def subject_and_starter(job: Job) -> tuple[AdminJobSubject | None, uuid.UUID | None]:
        spec = _SUBJECTS.get(job.kind)
        if spec is None:
            return None, None
        kind = spec[0]
        subject_id = subject_ids[job.id]
        label: str | None = None
        starter: uuid.UUID | None = None
        if subject_id is not None and kind == "document" and subject_id in documents:
            label, starter = documents[subject_id]
        elif subject_id is not None and kind == "analysis" and subject_id in runs:
            label, starter = runs[subject_id]
        elif subject_id is not None and kind == "draft" and subject_id in drafts:
            label, creator, progress = drafts[subject_id]
            if job.kind == "draft.generate":
                starter = creator
            elif job.kind == "draft.revise":
                pending = progress.get("request") if isinstance(progress, dict) else None
                payload = job.payload if isinstance(job.payload, dict) else {}
                if isinstance(pending, dict) and pending.get("id") == payload.get("request_id"):
                    starter = _uuid_or_none(pending.get("user_id"))
            else:  # draft.email: the lawyer who started the batch draft, to whom it is sent
                starter = _payload_uuid(job, "user_id")
        return AdminJobSubject(kind=kind, id=subject_id, label=label, deleted=label is None), starter

    resolved = {job.id: subject_and_starter(job) for job in jobs}
    users = users_by_id(db, firm_id, (starter for _, starter in resolved.values()))
    views: list[AdminJob] = []
    for job in jobs:
        subject, starter = resolved[job.id]
        views.append(
            AdminJob.model_validate(job).model_copy(
                update={
                    "case_title": cases.get(job.case_id) if job.case_id else None,
                    "subject": subject,
                    "started_by": user_ref(users.get(starter)) if starter else None,
                }
            )
        )
    return views


@dataclass(frozen=True)
class _DomainTarget:
    kinds: tuple[str, ...]
    payload_key: str
    target_type: str


_DOMAIN_TARGETS: dict[str, _DomainTarget] = {
    "document.ingest": _DomainTarget(("document.ingest",), "document_id", "document"),
    "analysis.run": _DomainTarget(("analysis.run",), "analysis_id", "analysis"),
    "draft.generate": _DomainTarget(("draft.generate", "draft.revise"), "draft_id", "draft"),
    "draft.revise": _DomainTarget(("draft.generate", "draft.revise"), "draft_id", "draft"),
}


@dataclass(frozen=True)
class _DomainReset:
    target_type: str
    target_id: uuid.UUID
    apply: Callable[[], None]


def _not_retryable(reason: str, message: str) -> AppError:
    return conflict("job_not_retryable", message, {"reason": reason})


def _uuid_or_none(raw: object) -> uuid.UUID | None:
    if not isinstance(raw, str):
        return None
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


def _payload_uuid(job: Job, key: str) -> uuid.UUID | None:
    payload = job.payload if isinstance(job.payload, dict) else {}
    return _uuid_or_none(payload.get(key))


def _has_active_sibling(db: Session, job: Job, target: _DomainTarget, target_id: uuid.UUID) -> bool:
    """Another queued/running job already works on the same domain object."""
    conditions: list[ColumnElement[bool]] = [
        Job.firm_id == job.firm_id,
        Job.id != job.id,
        Job.status.in_(ACTIVE_JOB_STATUSES),
        Job.kind.in_(target.kinds),
    ]
    if job.case_id is not None:
        conditions.append(Job.case_id == job.case_id)
    return any(
        _payload_uuid(other, target.payload_key) == target_id
        for other in db.scalars(select(Job).where(*conditions))
    )


def _plan_domain_reset(db: Session, job: Job) -> _DomainReset | None:
    """Validate that the job's domain object can be re-processed and return how to reset its status.

    Unknown job kinds are re-queued without touching any domain row. Raises 409 ``job_not_retryable`` when the
    object is gone (``target_missing``), already completed (``already_completed``), busy with another job
    (``busy``) or when a draft request was superseded / a revision's base version is outdated (``stale``).
    """
    target = _DOMAIN_TARGETS.get(job.kind)
    if target is None:
        return None
    target_id = _payload_uuid(job, target.payload_key)
    if target_id is None:
        raise _not_retryable("target_missing", "The job does not reference a valid object")
    if _has_active_sibling(db, job, target, target_id):
        raise _not_retryable("busy", "Another job is already processing this object")

    if target.target_type == "document":
        document = db.scalar(
            select(Document).where(Document.id == target_id, Document.firm_id == job.firm_id)
        )
        if document is None:
            raise _not_retryable("target_missing", "The document no longer exists")
        if document.status == "ready":
            raise _not_retryable("already_completed", "The document has already been processed")

        def reset_document() -> None:
            document.status = "processing"
            document.error_code = None
            document.processed_at = None

        return _DomainReset("document", target_id, reset_document)

    if target.target_type == "analysis":
        run = db.scalar(
            select(AnalysisRun).where(AnalysisRun.id == target_id, AnalysisRun.firm_id == job.firm_id)
        )
        if run is None:
            raise _not_retryable("target_missing", "The analysis no longer exists")
        if run.status == "succeeded":
            raise _not_retryable("already_completed", "The analysis has already completed")

        def reset_analysis() -> None:
            run.status = "queued"
            run.error_code = None
            run.error_message = None
            run.started_at = None
            run.completed_at = None

        return _DomainReset("analysis", target_id, reset_analysis)

    draft = db.scalar(select(Draft).where(Draft.id == target_id, Draft.firm_id == job.firm_id))
    if draft is None:
        raise _not_retryable("target_missing", "The draft no longer exists")
    if job.kind == "draft.generate" and draft.current_version_no > 0:
        raise _not_retryable("already_completed", "The draft has already been generated")
    # The drafting service keeps the pending request (id, kind, base version, feedback, partial results) in
    # ``Draft.generation_progress``; a job whose request was superseded would be skipped by its handler, so
    # flipping the draft to "running" for it would leave the draft stuck.
    pending = drafting.pending_request(draft)
    payload = job.payload if isinstance(job.payload, dict) else {}
    if pending is None or pending.get("id") != payload.get("request_id"):
        raise _not_retryable("stale", "The draft request of this job has been superseded or completed")
    base = pending.get("base_version_no")
    if job.kind == "draft.revise" and (not isinstance(base, int) or base != draft.current_version_no):
        raise _not_retryable("stale", "The draft has changed since this revision was requested")

    def reset_draft() -> None:
        # The partial results (and a pending batch) stay: the handler resumes after the last finished section.
        # The model, effort and batch mode the job pinned are dropped: a retry by an administrator takes the
        # firm's current choice (OB-7).
        drafting.forget_pinned_choices(draft)
        draft.generation_state = "running"
        draft.generation_error_code = None

    return _DomainReset("draft", target_id, reset_draft)


def retry_job(db: Session, auth: AuthContext, job_id: uuid.UUID, *, request: Request | None = None) -> Job:
    """Re-queue a failed job (attempts reset, due now) and put its domain object back into a pending state.

    Domain resets: document → ``processing`` (error cleared); analysis → ``queued`` (errors and timestamps
    cleared); draft → ``generation_state = running`` (error cleared; the pending request and partial results
    are kept, so generation resumes after the last finished section; the model, effort and batch mode the job
    had pinned are dropped, so it takes the firm's current ones). Commits; audited as ``job.retried``.
    """
    job = db.scalar(select(Job).where(Job.id == job_id, Job.firm_id == auth.firm_id))
    if job is None:
        raise not_found()
    if job.status != "failed":
        raise _not_retryable("not_failed", "Only failed jobs can be retried")
    reset = _plan_domain_reset(db, job)
    previous_error = (job.last_error or "").split(":", 1)[0].strip() or None
    claimed = db.execute(
        update(Job)
        .where(Job.id == job.id, Job.firm_id == auth.firm_id, Job.status == "failed")
        .values(
            status="queued",
            attempts=0,
            run_after=utcnow(),
            locked_at=None,
            locked_by=None,
            finished_at=None,
            last_error=None,
        )
        .execution_options(synchronize_session=False)
    )
    if rowcount(claimed) != 1:  # a concurrent retry won
        db.rollback()
        raise _not_retryable("not_failed", "Only failed jobs can be retried")
    if reset is not None:
        reset.apply()
    audit.record(
        db,
        action="job.retried",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="job",
        target_id=job.id,
        case_id=job.case_id,
        request=request,
        details={
            "kind": job.kind,
            "previous_error_code": previous_error,
            "reset_target_type": reset.target_type if reset else None,
            "reset_target_id": str(reset.target_id) if reset else None,
        },
    )
    db.commit()
    db.refresh(job)
    return job

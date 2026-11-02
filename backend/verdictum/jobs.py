"""Background jobs with PostgreSQL (or SQLite) as the queue — no Redis.

* :func:`enqueue` adds a job in the caller's transaction, so the job exists iff the domain row commits.
* Handlers register with ``@register_handler("document.ingest", on_failure=...)`` and receive ``(db, job)``;
  ``db`` is a fresh session already scoped to ``job.firm_id`` (RLS). Handlers may commit progress themselves.
* :func:`claim_next` uses ``SELECT … FOR UPDATE SKIP LOCKED`` on PostgreSQL and a conditional UPDATE on
  SQLite.
* Errors: :class:`RetryableJobError` (and ``verdictum.ai.provider.AIRetryableError``) are retried with backoff
  ``30 s * 2**attempts`` until ``max_attempts``; anything else fails the job. ``last_error`` stores an error
  code plus a short message only for Verdictum's own exception types (never third-party messages that could
  echo document text or secrets). When a job fails permanently the handler's ``on_failure(db, job, exc)`` hook
  runs in a fresh session so the domain row can be marked failed even though the handler's transaction rolled
  back.
* Running jobs whose lock is older than 15 minutes are re-queued (or failed if out of attempts). Handlers must
  therefore be idempotent, and a handler that can run longer refreshes its lock between its steps
  (:func:`refresh_lock`: analysis around its AI call, drafting after each section; the ingestion job has its
  own heartbeat during OCR).
* :func:`run_pending_jobs` processes due jobs synchronously (tests, embedded dev worker,
  ``verdictum.worker``).
"""

from __future__ import annotations

import importlib
import json
import logging
import os
import re
import threading
import uuid
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from verdictum.db import set_tenant
from verdictum.errors import AppError
from verdictum.models import Job
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.jobs")

STALE_AFTER = timedelta(minutes=15)
BACKOFF_BASE_SECONDS = 30
MAX_PAYLOAD_BYTES = 4096
HANDLER_MODULES: tuple[str, ...] = (
    "verdictum.services.ingestion.pipeline",
    "verdictum.services.analysis",
    "verdictum.services.drafting",
    "verdictum.services.budget_alerts",
)
_CODE_RE = re.compile(r"^[a-z][a-z0-9_.]{0,63}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")


class RetryableJobError(Exception):
    """Transient failure: the job is retried with exponential backoff."""

    code = "retryable_error"

    def __init__(self, message: str = "Temporary failure", *, code: str | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class JobFailure(Exception):
    """Permanent, expected failure with a machine-readable ``code`` (e.g. ``pdf_encrypted``)."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


JobHandler = Callable[[Session, Job], None]
FailureHook = Callable[[Session, Job, BaseException], None]


@dataclass(frozen=True)
class HandlerRegistration:
    kind: str
    handler: JobHandler
    on_failure: FailureHook | None = None


_REGISTRY: dict[str, HandlerRegistration] = {}


def register_handler(
    kind: str, *, on_failure: FailureHook | None = None
) -> Callable[[JobHandler], JobHandler]:
    """Decorator registering ``fn(db, job)`` for ``kind`` (re-registration replaces, so reloads are safe)."""
    if not _CODE_RE.fullmatch(kind):
        raise ValueError(f"invalid job kind {kind!r}")

    def decorator(fn: JobHandler) -> JobHandler:
        _REGISTRY[kind] = HandlerRegistration(kind=kind, handler=fn, on_failure=on_failure)
        return fn

    return decorator


def unregister_handler(kind: str) -> None:
    _REGISTRY.pop(kind, None)


def get_registration(kind: str) -> HandlerRegistration | None:
    return _REGISTRY.get(kind)


def registered_kinds() -> list[str]:
    return sorted(_REGISTRY)


def load_handlers(modules: Iterable[str] = HANDLER_MODULES) -> list[str]:
    """Import handler modules so their ``@register_handler`` decorators run.

    A module that does not exist yet is skipped; an ImportError *inside* an existing module is re-raised.
    """
    loaded: list[str] = []
    for name in modules:
        try:
            importlib.import_module(name)
        except ModuleNotFoundError as exc:
            missing = exc.name or ""
            if missing.startswith("verdictum") and (name == missing or name.startswith(missing + ".")):
                logger.debug("job handler module not available", extra={"module": name})
                continue
            raise
        loaded.append(name)
    return loaded


# --------------------------------------------------------------------------- enqueue / claim
def enqueue(
    db: Session,
    *,
    firm_id: uuid.UUID,
    kind: str,
    payload: dict[str, Any],
    case_id: uuid.UUID | None = None,
    max_attempts: int = 3,
    run_after: datetime | None = None,
) -> Job:
    """Add a job to ``db`` (caller commits). ``payload`` must be small JSON with ids only."""
    if not _CODE_RE.fullmatch(kind):
        raise ValueError(f"invalid job kind {kind!r}")
    encoded = json.dumps(payload, default=str)
    if len(encoded.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise ValueError("job payload too large: store ids, not content")
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    job = Job(
        id=uuid.uuid4(),
        firm_id=firm_id,
        kind=kind,
        payload=json.loads(encoded),
        status="queued",
        attempts=0,
        max_attempts=max_attempts,
        run_after=run_after or utcnow(),
        case_id=case_id,
    )
    db.add(job)
    return job


def claim_next(db: Session, worker_id: str, *, firm_ids: Collection[uuid.UUID] | None = None) -> Job | None:
    """Atomically move the next due job to ``running`` (commits). Returns it, or ``None`` if nothing is
    due. With ``firm_ids`` only jobs of those firms are considered (the demo seed never works on other
    firms' jobs)."""
    now = utcnow()
    due = [Job.status == "queued", Job.run_after <= now]
    if firm_ids is not None:
        due.append(Job.firm_id.in_(list(firm_ids)))
    order = (Job.run_after, Job.created_at)
    if db.get_bind().dialect.name == "postgresql":
        job = db.scalar(select(Job).where(*due).order_by(*order).limit(1).with_for_update(skip_locked=True))
        if job is None:
            db.rollback()
            return None
        job.status = "running"
        job.attempts += 1
        job.locked_at = now
        job.locked_by = worker_id[:100]
        db.commit()
        return job
    for job_id in list(db.scalars(select(Job.id).where(*due).order_by(*order).limit(20))):
        result = db.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == "queued")
            .values(status="running", attempts=Job.attempts + 1, locked_at=now, locked_by=worker_id[:100])
            .execution_options(synchronize_session=False)
        )
        if getattr(result, "rowcount", 0) == 1:
            db.commit()
            return db.get(Job, job_id, populate_existing=True)
    db.rollback()
    return None


def backoff_seconds(attempts: int) -> int:
    return int(BACKOFF_BASE_SECONDS * (2 ** min(max(attempts, 0), 12)))


# --------------------------------------------------------------------------- error handling
def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, RetryableJobError):
        return True
    try:
        from verdictum.ai.provider import AIRetryableError
    except ModuleNotFoundError as err:
        if (err.name or "").startswith("verdictum"):
            return False
        raise
    return isinstance(exc, AIRetryableError)


def error_code(exc: BaseException) -> str:
    code = getattr(exc, "code", None)
    if isinstance(code, str) and _CODE_RE.fullmatch(code):
        return code
    return "internal_error"


def _is_own_exception(exc: BaseException) -> bool:
    return isinstance(exc, RetryableJobError | JobFailure | AppError) or type(exc).__module__.startswith(
        "verdictum."
    )


def describe_error(exc: BaseException) -> str:
    """``code: short message`` safe for ``Job.last_error`` and the admin UI."""
    code = error_code(exc)
    own = _is_own_exception(exc)
    message = _CONTROL_RE.sub(" ", str(exc)).strip()[:200] if own else type(exc).__name__
    return f"{code}: {message}"[:500] if message else code


def _run_failure_hook(db: Session, job: Job, exc: BaseException) -> None:
    registration = _REGISTRY.get(job.kind)
    if registration is None or registration.on_failure is None:
        return
    try:
        registration.on_failure(db, job, exc)
    except Exception:
        logger.exception("job failure hook raised", extra={"job_id": str(job.id), "kind": job.kind})


# --------------------------------------------------------------------------- execution
def refresh_lock(db: Session, job: Job, *, commit: bool = True) -> None:
    """Record that the running ``job`` is still making progress: set ``locked_at`` to now.

    Every worker calls :func:`requeue_stale` before it claims a job, so a handler that runs longer than
    :data:`STALE_AFTER` in total calls this between its steps; a job that stops making progress (its worker
    died, or one step hangs for longer than ``STALE_AFTER``) is still re-queued. ``commit=False`` leaves the
    commit to the caller, who commits right after (for example together with the step's own result).
    """
    job.locked_at = utcnow()
    if commit:
        db.commit()


def requeue_stale(
    db: Session, *, stale_after: timedelta = STALE_AFTER, firm_ids: Collection[uuid.UUID] | None = None
) -> int:
    """Re-queue (or fail, when out of attempts) running jobs whose lock is older than ``stale_after``
    (only jobs of ``firm_ids`` when given). Commits."""
    cutoff = utcnow() - stale_after
    conditions = [Job.status == "running", Job.locked_at < cutoff]
    if firm_ids is not None:
        conditions.append(Job.firm_id.in_(list(firm_ids)))
    stale = list(db.scalars(select(Job).where(*conditions)))
    for job in stale:
        set_tenant(db, job.firm_id)
        job.locked_at = None
        job.locked_by = None
        if job.attempts >= job.max_attempts:
            job.status = "failed"
            job.finished_at = utcnow()
            job.last_error = "stale_lock: the worker did not finish the job"
            _run_failure_hook(db, job, JobFailure("stale_lock", "the worker did not finish the job"))
        else:
            job.status = "queued"
            job.run_after = utcnow()
            job.last_error = "stale_lock: re-queued"
        logger.warning(
            "stale job recovered", extra={"job_id": str(job.id), "kind": job.kind, "status": job.status}
        )
    if stale:
        db.commit()
    set_tenant(db, None)
    return len(stale)


def run_job(session_factory: sessionmaker[Session], job_id: uuid.UUID) -> str:
    """Execute a claimed (``running``) job. Returns the resulting status: succeeded / queued / failed."""
    failure: BaseException | None = None
    with session_factory() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != "running":
            return job.status if job is not None else "missing"
        firm_id = job.firm_id
        set_tenant(db, firm_id)
        registration = _REGISTRY.get(job.kind)
        if registration is None:
            failure = JobFailure("unknown_job_kind", f"no handler for {job.kind}")
        else:
            try:
                registration.handler(db, job)
                db.flush()
                job.status = "succeeded"
                job.finished_at = utcnow()
                job.locked_at = None
                job.locked_by = None
                job.last_error = None
                db.commit()
                logger.info("job succeeded", extra={"job_id": str(job_id), "kind": job.kind})
                return "succeeded"
            except Exception as exc:
                db.rollback()
                failure = exc

    if failure is None:  # unreachable: every non-success path above sets ``failure``
        failure = JobFailure("internal_error", "job ended without a result")
    with session_factory() as db:
        set_tenant(db, firm_id)
        job = db.get(Job, job_id)
        if job is None:
            return "missing"
        job.locked_at = None
        job.locked_by = None
        job.last_error = describe_error(failure)
        if _is_retryable(failure) and job.attempts < job.max_attempts:
            delay = backoff_seconds(job.attempts)
            job.status = "queued"
            job.run_after = utcnow() + timedelta(seconds=delay)
            db.commit()
            logger.warning(
                "job failed, will retry",
                extra={
                    "job_id": str(job_id),
                    "kind": job.kind,
                    "error_code": error_code(failure),
                    "delay_s": delay,
                },
            )
            return "queued"
        job.status = "failed"
        job.finished_at = utcnow()
        _run_failure_hook(db, job, failure)
        db.commit()
        logger.error(
            "job failed",
            extra={"job_id": str(job_id), "kind": job.kind, "error_code": error_code(failure)},
            exc_info=None if _is_own_exception(failure) else (type(failure), failure, failure.__traceback__),
        )
        return "failed"


def run_pending_jobs(
    session_factory: sessionmaker[Session],
    max_jobs: int = 100,
    *,
    worker_id: str | None = None,
    firm_ids: Collection[uuid.UUID] | None = None,
) -> int:
    """Process due jobs synchronously until none are due or ``max_jobs`` ran. Returns the number processed.
    With ``firm_ids`` only the jobs of those firms are recovered, claimed and run."""
    load_handlers()
    wid = worker_id or f"inline-{os.getpid()}-{threading.get_ident()}"
    with session_factory() as db:
        requeue_stale(db, firm_ids=firm_ids)
    processed = 0
    while processed < max_jobs:
        with session_factory() as db:
            job = claim_next(db, wid, firm_ids=firm_ids)
            job_id = job.id if job is not None else None
        if job_id is None:
            break
        run_job(session_factory, job_id)
        processed += 1
    return processed

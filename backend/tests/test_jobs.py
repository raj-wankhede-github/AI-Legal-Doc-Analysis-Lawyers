"""Background job queue: enqueue, claim, success, retry with backoff, permanent failure, stale locks."""

from __future__ import annotations

import sys
import types
import uuid
from datetime import timedelta

import pytest

from tests.factories import make_firm, run_jobs
from verdictum import jobs
from verdictum.models import Job

calls: list[dict] = []


@pytest.fixture(autouse=True)
def _test_handlers():
    calls.clear()

    def ok_handler(db, job):
        calls.append({"kind": job.kind, "tenant": db.info.get("firm_id"), "payload": dict(job.payload)})

    def retry_handler(db, job):
        calls.append({"kind": job.kind, "attempt": job.attempts})
        raise jobs.RetryableJobError("upstream busy", code="ai_unavailable")

    def crash_handler(db, job):
        raise ValueError("Leaked document text: the defendant owes 12 million HUF")

    def coded_handler(db, job):
        raise jobs.JobFailure("pdf_encrypted", "The PDF is password protected")

    def on_failure(db, job, exc):
        calls.append(
            {"failure_hook": job.kind, "error": type(exc).__name__, "tenant": db.info.get("firm_id")}
        )

    jobs.register_handler("test.ok")(ok_handler)
    jobs.register_handler("test.retry", on_failure=on_failure)(retry_handler)
    jobs.register_handler("test.crash", on_failure=on_failure)(crash_handler)
    jobs.register_handler("test.coded", on_failure=on_failure)(coded_handler)
    yield
    for kind in ("test.ok", "test.retry", "test.crash", "test.coded"):
        jobs.unregister_handler(kind)


def _enqueue(db, firm, kind, **kwargs):
    job = jobs.enqueue(db, firm_id=firm.id, kind=kind, payload={"thing_id": str(uuid.uuid4())}, **kwargs)
    db.commit()
    return job


def _reload(db, job):
    db.expire_all()
    return db.get(Job, job.id)


def test_enqueue_and_successful_run_with_tenant_scope(app, db, frozen_time):
    firm = make_firm(db)
    job = _enqueue(db, firm, "test.ok")
    assert job.status == "queued" and job.attempts == 0

    assert run_jobs(app) == 1
    stored = _reload(db, job)
    assert stored.status == "succeeded"
    assert stored.attempts == 1
    assert stored.finished_at == frozen_time.now
    assert stored.locked_at is None and stored.last_error is None
    assert calls == [{"kind": "test.ok", "tenant": str(firm.id), "payload": job.payload}]
    assert run_jobs(app) == 0


def test_retry_with_exponential_backoff_then_fail(app, db, frozen_time):
    firm = make_firm(db)
    job = _enqueue(db, firm, "test.retry")

    assert run_jobs(app) == 1
    stored = _reload(db, job)
    assert stored.status == "queued"
    assert stored.attempts == 1
    assert stored.run_after == frozen_time.now + timedelta(seconds=60)
    assert stored.last_error == "ai_unavailable: upstream busy"

    assert run_jobs(app) == 0  # not due yet
    frozen_time.advance(seconds=61)
    assert run_jobs(app) == 1
    stored = _reload(db, job)
    assert stored.attempts == 2
    assert stored.run_after == frozen_time.now + timedelta(seconds=120)

    frozen_time.advance(seconds=121)
    assert run_jobs(app) == 1
    stored = _reload(db, job)
    assert stored.status == "failed"
    assert stored.attempts == 3
    assert stored.finished_at is not None
    hooks = [c for c in calls if "failure_hook" in c]
    assert hooks == [{"failure_hook": "test.retry", "error": "RetryableJobError", "tenant": str(firm.id)}]


def test_non_retryable_failure_hides_third_party_messages(app, db):
    firm = make_firm(db)
    job = _enqueue(db, firm, "test.crash")
    run_jobs(app)
    stored = _reload(db, job)
    assert stored.status == "failed"
    assert stored.attempts == 1
    assert stored.last_error == "internal_error: ValueError"
    assert "defendant" not in stored.last_error
    assert [c for c in calls if "failure_hook" in c] == [
        {"failure_hook": "test.crash", "error": "ValueError", "tenant": str(firm.id)}
    ]


def test_job_failure_code_is_recorded(app, db):
    firm = make_firm(db)
    job = _enqueue(db, firm, "test.coded")
    run_jobs(app)
    stored = _reload(db, job)
    assert stored.status == "failed"
    assert stored.last_error == "pdf_encrypted: The PDF is password protected"


def test_unknown_kind_fails(app, db):
    firm = make_firm(db)
    job = _enqueue(db, firm, "test.nobody_handles_this")
    run_jobs(app)
    stored = _reload(db, job)
    assert stored.status == "failed"
    assert stored.last_error.startswith("unknown_job_kind")


def test_ai_retryable_error_is_retried(app, db, monkeypatch):
    fake = types.ModuleType("verdictum.ai.provider")

    class AIRetryableError(Exception):
        code = "ai_unavailable"

    fake.AIRetryableError = AIRetryableError
    monkeypatch.setitem(sys.modules, "verdictum.ai.provider", fake)

    def flaky(db, job):
        raise AIRetryableError("rate limited")

    jobs.register_handler("test.flaky")(flaky)
    try:
        firm = make_firm(db)
        job = _enqueue(db, firm, "test.flaky")
        run_jobs(app)
        stored = _reload(db, job)
        assert stored.status == "queued"
        assert stored.last_error == "ai_unavailable: AIRetryableError"
    finally:
        jobs.unregister_handler("test.flaky")


def test_claim_order_and_future_jobs(app, db, frozen_time):
    firm = make_firm(db)
    later = _enqueue(db, firm, "test.ok", run_after=frozen_time.now + timedelta(minutes=5))
    second = _enqueue(db, firm, "test.ok", run_after=frozen_time.now - timedelta(seconds=10))
    first = _enqueue(db, firm, "test.ok", run_after=frozen_time.now - timedelta(seconds=20))

    session = app.state.session_factory()
    try:
        claimed = jobs.claim_next(session, "w1")
        assert claimed.id == first.id and claimed.status == "running" and claimed.locked_by == "w1"
        assert jobs.claim_next(session, "w2").id == second.id
        assert jobs.claim_next(session, "w3") is None  # "later" is not due
    finally:
        session.close()
    assert _reload(db, later).status == "queued"


def test_a_job_is_claimed_only_once(app, db):
    firm = make_firm(db)
    _enqueue(db, firm, "test.ok")
    s1, s2 = app.state.session_factory(), app.state.session_factory()
    try:
        assert jobs.claim_next(s1, "w1") is not None
        assert jobs.claim_next(s2, "w2") is None
    finally:
        s1.close()
        s2.close()


def test_stale_running_jobs_are_requeued_or_failed(app, db, frozen_time):
    firm = make_firm(db)
    retryable = _enqueue(db, firm, "test.ok")
    exhausted = _enqueue(db, firm, "test.retry", max_attempts=1)
    for job, attempts in ((retryable, 1), (exhausted, 1)):
        job.status = "running"
        job.attempts = attempts
        job.locked_at = frozen_time.now - timedelta(minutes=16)
        job.locked_by = "dead-worker"
    fresh = _enqueue(db, firm, "test.ok")
    fresh.status = "running"
    fresh.locked_at = frozen_time.now - timedelta(minutes=5)
    db.commit()

    session = app.state.session_factory()
    try:
        assert jobs.requeue_stale(session) == 2
    finally:
        session.close()
    assert _reload(db, retryable).status == "queued"
    assert _reload(db, retryable).last_error == "stale_lock: re-queued"
    failed = _reload(db, exhausted)
    assert failed.status == "failed" and failed.last_error.startswith("stale_lock")
    assert any(c.get("failure_hook") == "test.retry" for c in calls)
    assert _reload(db, fresh).status == "running"

    assert run_jobs(app) == 1  # the re-queued job runs to completion
    assert _reload(db, retryable).status == "succeeded"


def test_enqueue_validation(db):
    firm = make_firm(db)
    with pytest.raises(ValueError, match="payload too large"):
        jobs.enqueue(db, firm_id=firm.id, kind="test.ok", payload={"text": "x" * 5000})
    with pytest.raises(ValueError, match="invalid job kind"):
        jobs.enqueue(db, firm_id=firm.id, kind="Bad Kind!", payload={})
    with pytest.raises(ValueError):
        jobs.enqueue(db, firm_id=firm.id, kind="test.ok", payload={}, max_attempts=0)
    with pytest.raises(ValueError):
        jobs.register_handler("Not Valid")


def test_backoff_schedule():
    assert [jobs.backoff_seconds(n) for n in (0, 1, 2, 3)] == [30, 60, 120, 240]
    assert jobs.backoff_seconds(100) == jobs.backoff_seconds(12)


def test_load_handlers_skips_only_missing_verdictum_modules():
    assert jobs.load_handlers(["verdictum.does_not_exist.pipeline"]) == []
    assert jobs.load_handlers(["json"]) == ["json"]
    with pytest.raises(ModuleNotFoundError):
        jobs.load_handlers(["definitely_not_an_installed_package_xyz"])


def test_describe_error_truncates_and_strips_control_characters():
    message = jobs.describe_error(jobs.JobFailure("bad_input", "line1\nline2\x00" + "z" * 500))
    assert "\n" not in message and "\x00" not in message
    assert len(message) <= len("bad_input: ") + 200
    assert jobs.error_code(RuntimeError("x")) == "internal_error"


def test_claiming_and_running_can_be_limited_to_some_firms(app, db, frozen_time):
    mine, other = make_firm(db), make_firm(db)
    foreign = _enqueue(db, other, "test.ok", run_after=frozen_time.now - timedelta(minutes=1))
    own = _enqueue(db, mine, "test.ok")
    stale = _enqueue(db, other, "test.ok")
    stale.status = "running"
    stale.attempts = 1
    stale.locked_at = frozen_time.now - timedelta(minutes=16)
    db.commit()

    session = app.state.session_factory()
    try:
        assert jobs.requeue_stale(session, firm_ids={mine.id}) == 0  # another firm's stale job is left alone
        assert jobs.claim_next(session, "seed", firm_ids={uuid.uuid4()}) is None
    finally:
        session.close()
    assert jobs.run_pending_jobs(app.state.session_factory, firm_ids={mine.id}) == 1
    assert _reload(db, own).status == "succeeded"
    assert _reload(db, foreign).status == "queued" and _reload(db, foreign).attempts == 0
    assert _reload(db, stale).status == "running"

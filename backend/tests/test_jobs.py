"""Background job queue: enqueue, claim, success, retry with backoff, permanent failure, stale locks, and the
lock heartbeat during one long step (FU-17)."""

from __future__ import annotations

import logging
import sys
import time
import types
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from tests.factories import make_firm, run_jobs
from tests.test_job_lock_helpers import (
    fast_heartbeat,
    job_locked_at,
    requeue_from_another_worker,
    wait_for_job_lock,
    wait_until,
)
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


# --------------------------------------------------------------------------- lock heartbeat (FU-17)
def _claimed(app, db, firm, worker_id="worker-1"):
    """A ``test.ok`` job claimed by ``worker_id`` (running, attempt 1), loaded in ``db``."""
    job = _enqueue(db, firm, "test.ok")
    with app.state.session_factory() as session:
        assert jobs.claim_next(session, worker_id).id == job.id
    return _reload(db, job)


def test_the_heartbeat_keeps_one_long_step_from_being_requeued(app, db, frozen_time, monkeypatch):
    """One step (an AI call) takes 30 minutes on the test clock, twice STALE_AFTER, and makes no other
    progress. The heartbeat keeps the lock fresh, so another worker never sees the job as stale."""
    fast_heartbeat(monkeypatch)
    factory = app.state.session_factory
    requeued, refreshed = [], []

    def long_step(db, job):
        with jobs.lock_heartbeat(db, job) as heartbeat:
            for _ in range(3):
                frozen_time.advance(minutes=10)
                refreshed.append(wait_for_job_lock(factory, job.id, frozen_time.now))
                requeued.append(requeue_from_another_worker(factory))
        calls.append({"beats": heartbeat.beats, "lost": heartbeat.lost, "running": heartbeat.running})

    jobs.register_handler("test.long")(long_step)
    try:
        job = _enqueue(db, make_firm(db), "test.long")
        assert run_jobs(app) == 1
    finally:
        jobs.unregister_handler("test.long")

    assert refreshed == [True, True, True]
    assert requeued == [0, 0, 0]
    [result] = calls
    assert result["beats"] >= 3 and result["lost"] is False and result["running"] is False
    stored = _reload(db, job)
    assert (stored.status, stored.attempts, stored.last_error) == ("succeeded", 1, None)


def test_the_heartbeat_stops_when_the_step_returns_or_raises(app, db, frozen_time, monkeypatch):
    fast_heartbeat(monkeypatch)
    factory = app.state.session_factory
    job = _claimed(app, db, make_firm(db))

    with jobs.lock_heartbeat(db, job) as returned:
        frozen_time.advance(minutes=1)
        assert wait_for_job_lock(factory, job.id, frozen_time.now)
    assert returned is not None and returned.running is False
    with pytest.raises(RuntimeError, match="provider call failed"), jobs.lock_heartbeat(db, job) as raised:
        assert raised is not None and raised.running is True
        raise RuntimeError("the provider call failed")
    assert raised.running is False

    # No beat after the step: the lock ages like that of a worker that died, and the job is re-queued.
    stopped_at = frozen_time.now
    frozen_time.advance(minutes=14)
    time.sleep(0.05)  # five heartbeat intervals of real time
    assert job_locked_at(factory, job.id) == stopped_at
    assert requeue_from_another_worker(factory) == 0  # still within STALE_AFTER
    frozen_time.advance(minutes=2)
    assert requeue_from_another_worker(factory) == 1
    stored = _reload(db, job)
    assert (stored.status, stored.last_error) == ("queued", "stale_lock: re-queued")


TAKEOVERS = {
    "succeeded": {"status": "succeeded", "locked_at": None, "locked_by": None},
    "failed": {"status": "failed", "locked_at": None, "locked_by": None},
    "requeued": {"status": "queued", "locked_at": None, "locked_by": None},
    "claimed_by_another_worker": {"locked_by": "worker-2", "attempts": 2},
    "claimed_again_by_the_same_worker": {"attempts": 2},
}


@pytest.mark.parametrize("takeover", sorted(TAKEOVERS))
def test_the_heartbeat_never_takes_back_a_job_someone_else_took_over(
    app, db, frozen_time, monkeypatch, takeover
):
    """Once the job is no longer this worker's running attempt (finished, failed, re-queued, or claimed by
    another run), the heartbeat stops by itself and leaves the row as the other party wrote it."""
    fast_heartbeat(monkeypatch)
    factory = app.state.session_factory
    job = _claimed(app, db, make_firm(db))
    changes = TAKEOVERS[takeover]

    with jobs.lock_heartbeat(db, job) as heartbeat:
        assert heartbeat is not None
        frozen_time.advance(minutes=1)
        assert wait_for_job_lock(factory, job.id, frozen_time.now)  # it beats while the job is its own
        taken_over_at = frozen_time.now
        with factory() as other:
            other.execute(update(Job).where(Job.id == job.id).values({"locked_at": taken_over_at, **changes}))
            other.commit()
        frozen_time.advance(minutes=1)
        assert wait_until(lambda: heartbeat.lost)
        assert wait_until(lambda: not heartbeat.running)  # stopped before the step ended
        beats = heartbeat.beats

    stored = _reload(db, job)
    expected = {"status": "running", "locked_by": "worker-1", "attempts": 1, "locked_at": taken_over_at}
    expected.update(changes)
    assert {key: getattr(stored, key) for key in expected} == expected
    assert heartbeat.beats == beats


def test_no_heartbeat_without_a_claimed_job_or_a_second_connection(app, db):
    firm = make_firm(db)
    with jobs.lock_heartbeat(db, None) as no_job:
        assert no_job is None
    unclaimed = _enqueue(db, firm, "test.ok")  # queued, never claimed: nothing to keep fresh
    with jobs.lock_heartbeat(db, unclaimed) as nothing_to_keep:
        assert nothing_to_keep is None

    claimed = Job(id=uuid.uuid4(), firm_id=firm.id, kind="test.ok", status="running", attempts=1)
    claimed.locked_by = "worker-1"
    memory = create_engine("sqlite://", poolclass=StaticPool)  # every session shares one connection
    try:
        with Session(memory) as session, jobs.lock_heartbeat(session, claimed) as shared:
            assert shared is None
    finally:
        memory.dispose()
    with (
        db.get_bind().connect() as connection,
        Session(bind=connection) as session,
        jobs.lock_heartbeat(session, claimed) as on_connection,
    ):
        assert on_connection is None
    with pytest.raises(ValueError, match="positive"):
        jobs.LockHeartbeat(db.get_bind(), claimed, interval_s=0)


def test_a_failed_heartbeat_is_logged_and_tried_again(app, db, frozen_time, monkeypatch, caplog):
    fast_heartbeat(monkeypatch)
    factory = app.state.session_factory
    job = _claimed(app, db, make_firm(db))
    real_update = jobs.update
    failures: list[int] = []

    def flaky_update(*args):
        if not failures:
            failures.append(1)
            raise OperationalError("UPDATE jobs", {}, Exception("database is locked"))
        return real_update(*args)

    monkeypatch.setattr(jobs, "update", flaky_update)
    with caplog.at_level(logging.WARNING, logger="verdictum.jobs"), jobs.lock_heartbeat(db, job) as heartbeat:
        frozen_time.advance(minutes=1)
        assert wait_for_job_lock(factory, job.id, frozen_time.now)  # the next beat went through
    assert failures == [1] and heartbeat.beats >= 1 and heartbeat.lost is False
    [record] = [r for r in caplog.records if r.getMessage() == "job lock heartbeat failed"]
    assert (record.job_id, record.kind, record.error_type) == (str(job.id), "test.ok", "OperationalError")


# --------------------------------------------------------------------------- a run that lost its job (OB-6)
OUTCOMES = {
    "succeeds": None,
    "fails_retryably": jobs.RetryableJobError("upstream busy", code="ai_unavailable"),
    "fails_permanently": jobs.JobFailure("pdf_encrypted", "The PDF is password protected"),
}


@pytest.mark.parametrize("outcome", sorted(OUTCOMES))
def test_a_run_that_lost_its_job_leaves_it_to_the_run_that_took_it_over(
    app, db, frozen_time, monkeypatch, caplog, outcome
):
    """While the first run is still going (it stalled for longer than STALE_AFTER, so its lock went stale),
    another worker re-queues the job and claims it again. When the first run ends, whatever the outcome, it
    leaves the job to the second run: it is neither marked succeeded or failed nor queued for a third run,
    and the failure hook does not touch the domain row the second run is working on."""
    factory = app.state.session_factory
    claimed_at: list = []

    def overtaken(db, job):
        calls.append({"kind": job.kind, "attempt": job.attempts})
        frozen_time.advance(minutes=16)
        assert requeue_from_another_worker(factory) == 1
        with factory() as other:
            assert jobs.claim_next(other, "worker-2").attempts == 2
        claimed_at.append(frozen_time.now)
        if OUTCOMES[outcome] is not None:
            raise OUTCOMES[outcome]

    def on_failure(db, job, exc):
        calls.append({"failure_hook": job.kind})

    jobs.register_handler("test.overtaken", on_failure=on_failure)(overtaken)
    try:
        job = _enqueue(db, make_firm(db), "test.overtaken")
        with caplog.at_level(logging.WARNING, logger="verdictum.jobs"):
            assert jobs.run_pending_jobs(factory, max_jobs=1, worker_id="worker-1") == 1
    finally:
        jobs.unregister_handler("test.overtaken")

    stored = _reload(db, job)
    assert (stored.status, stored.locked_by, stored.attempts, stored.locked_at) == (
        "running",
        "worker-2",
        2,
        claimed_at[0],
    )
    assert stored.finished_at is None and stored.last_error == "stale_lock: re-queued"
    assert calls == [{"kind": "test.overtaken", "attempt": 1}]  # no failure hook
    [record] = [r for r in caplog.records if r.getMessage().startswith("job lock lost: another run")]
    assert (record.job_id, record.kind) == (str(job.id), "test.overtaken")


# --------------------------------------------------------------------------- waiting (JobDeferred, FU-8)
def test_a_waiting_handler_commits_its_work_and_is_queued_again_without_using_an_attempt(
    app, db, frozen_time
):
    """A handler that waits (for a Message Batches result) raises JobDeferred: its changes are kept, the job
    is queued again at now + delay with no lock and no error, and the attempt does not count."""
    firm = make_firm(db)
    rounds: list[int] = []

    def waiting(db, job):
        rounds.append(job.attempts)
        job.payload = {**job.payload, "round": len(rounds)}  # the handler's own change, kept
        if len(rounds) < 4:
            raise jobs.JobDeferred(60, reason="ai_batch")

    jobs.register_handler("test.waiting")(waiting)
    try:
        job = jobs.enqueue(db, firm_id=firm.id, kind="test.waiting", payload={}, max_attempts=1)
        db.commit()
        for expected_round in (1, 2, 3):
            assert run_jobs(app) == 1
            stored = _reload(db, job)
            assert (stored.status, stored.attempts, stored.locked_at, stored.locked_by) == (
                "queued",
                0,
                None,
                None,
            )
            assert stored.last_error is None and stored.finished_at is None
            assert stored.run_after == frozen_time.now + timedelta(seconds=60)
            assert stored.payload == {"round": expected_round}
            assert run_jobs(app) == 0  # not due while it waits
            frozen_time.advance(seconds=61)
        assert run_jobs(app) == 1
    finally:
        jobs.unregister_handler("test.waiting")
    stored = _reload(db, job)
    assert (stored.status, stored.attempts, stored.payload) == ("succeeded", 1, {"round": 4})
    assert rounds == [1, 1, 1, 1]  # each run is its first attempt, even with max_attempts=1


def test_a_waiting_run_that_lost_its_job_leaves_it_to_the_other_run(app, db, frozen_time):
    factory = app.state.session_factory

    def overtaken(db, job):
        frozen_time.advance(minutes=16)
        assert requeue_from_another_worker(factory) == 1
        with factory() as other:
            assert jobs.claim_next(other, "worker-2") is not None
        raise jobs.JobDeferred(60)

    jobs.register_handler("test.waiting_lost")(overtaken)
    try:
        job = _enqueue(db, make_firm(db), "test.waiting_lost")
        assert jobs.run_pending_jobs(factory, max_jobs=1, worker_id="worker-1") == 1
    finally:
        jobs.unregister_handler("test.waiting_lost")
    stored = _reload(db, job)
    assert (stored.status, stored.locked_by, stored.attempts) == ("running", "worker-2", 2)


def test_a_negative_wait_is_rejected():
    with pytest.raises(ValueError):
        jobs.JobDeferred(-1)

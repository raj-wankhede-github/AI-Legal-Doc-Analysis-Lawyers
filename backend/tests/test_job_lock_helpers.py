"""Shared helpers for the tests of the job lock heartbeat (FU-17, FU-19; no tests in this module).

The heartbeat (:func:`verdictum.jobs.lock_heartbeat`) runs in a real thread and beats in real time, while
the tests move the frozen test clock. A test therefore makes the heartbeat fast (:func:`fast_heartbeat`),
moves the clock inside a long fake provider call, and waits (real time, a few milliseconds as a rule) until
the heartbeat has written the new time (:func:`wait_for_job_lock`) before another worker looks for stale
jobs. Nothing sleeps for minutes.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from verdictum import jobs
from verdictum.models import Job

FAST_HEARTBEAT_S = 0.01
WAIT_TIMEOUT_S = 10.0
_POLL_S = 0.005


def fast_heartbeat(monkeypatch: pytest.MonkeyPatch, interval_s: float = FAST_HEARTBEAT_S) -> None:
    """Let :func:`verdictum.jobs.lock_heartbeat` beat every ``interval_s`` seconds of real time."""
    monkeypatch.setattr(jobs, "LOCK_HEARTBEAT_INTERVAL_S", interval_s)


def wait_until(condition: Callable[[], bool], *, timeout_s: float = WAIT_TIMEOUT_S) -> bool:
    """Poll ``condition`` until it holds (``True``) or ``timeout_s`` seconds of real time pass (``False``)."""
    deadline = time.monotonic() + timeout_s
    while not condition():
        if time.monotonic() >= deadline:
            return False
        time.sleep(_POLL_S)
    return True


def job_locked_at(factory: sessionmaker[Session], job_id: uuid.UUID) -> datetime | None:
    """``locked_at`` of the job as stored (read in a session of its own)."""
    with factory() as session:
        return session.scalar(select(Job.locked_at).where(Job.id == job_id))


def wait_for_job_lock(
    factory: sessionmaker[Session],
    job_id: uuid.UUID,
    locked_at: datetime,
    *,
    timeout_s: float = WAIT_TIMEOUT_S,
) -> bool:
    """Wait until the stored ``locked_at`` of the job is ``locked_at`` (the test clock's time after it was
    moved): a heartbeat has refreshed the lock since. ``False`` when that does not happen in ``timeout_s``."""
    return wait_until(lambda: job_locked_at(factory, job_id) == locked_at, timeout_s=timeout_s)


def requeue_from_another_worker(factory: sessionmaker[Session]) -> int:
    """What a second worker's loop does before it claims a job: re-queue running jobs with a stale lock."""
    with factory() as session:
        return jobs.requeue_stale(session)

"""The job lock heartbeat (FU-17) on PostgreSQL, as the application role.

The sessions connect as the application role (NOSUPERUSER, NOBYPASSRLS; Row-Level Security applies), as the
worker does. The handler's session holds an open transaction under the firm's tenant (it has read a table with
Row-Level Security, as drafting does with its passage selection) while the heartbeat updates the job row from
a connection of its own:

* one step that outlasts ``STALE_AFTER`` keeps its lock, and another worker's ``requeue_stale`` re-queues
  nothing; the heartbeat's transactions are scoped to the job's firm (``app.firm_id``) like every job session;
* after the step no beat follows, so the lock of a worker that died ages and the job is re-queued;
* a job that another worker re-queued during the step is not taken back, and the heartbeat stops by itself.

Requires ``VERDICTUM_TEST_DATABASE_URL`` with a role allowed to CREATE DATABASE / CREATE ROLE.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from alembic import command
from sqlalchemy import create_engine, event, func, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from tests.test_job_lock_helpers import (
    fast_heartbeat,
    job_locked_at,
    requeue_from_another_worker,
    wait_for_job_lock,
    wait_until,
)
from tests.test_migrations import alembic_config, temporary_database, temporary_roles
from verdictum import jobs
from verdictum.db import make_session_factory, set_tenant
from verdictum.models import Case, Firm, Job

pytestmark = pytest.mark.postgres

KIND = "test.long_call"


@dataclass(frozen=True)
class HeartbeatEnv:
    owner_engine: Engine
    app_engine: Engine

    @property
    def factory(self) -> sessionmaker[Session]:
        return make_session_factory(self.app_engine)


@pytest.fixture(scope="module")
def heartbeat_env() -> Iterator[HeartbeatEnv]:
    with (
        temporary_roles("vd_beat_owner", "vd_beat_app") as (owner, app),
        temporary_database(owner=owner, connect_roles=(app,)) as admin_url,
    ):
        command.upgrade(alembic_config(owner.url_for(admin_url), app_role=app.name), "head")
        owner_engine = create_engine(owner.url_for(admin_url), poolclass=NullPool, hide_parameters=True)
        app_engine = create_engine(app.url_for(admin_url), poolclass=NullPool, hide_parameters=True)
        try:
            yield HeartbeatEnv(owner_engine, app_engine)
        finally:
            owner_engine.dispose()
            app_engine.dispose()


def _firm(env: HeartbeatEnv) -> uuid.UUID:
    with sessionmaker(bind=env.owner_engine)() as session:  # ``firms`` has no RLS
        firm = Firm(id=uuid.uuid4(), name="Kovács és Társa (test)", slug=f"kt-{uuid.uuid4().hex[:8]}")
        session.add(firm)
        session.commit()
        return firm.id


def _enqueue(env: HeartbeatEnv, firm_id: uuid.UUID) -> uuid.UUID:
    with env.factory() as session:
        set_tenant(session, firm_id)
        job = jobs.enqueue(session, firm_id=firm_id, kind=KIND, payload={})
        session.commit()
        return job.id


def _claimed(env: HeartbeatEnv, session: Session, firm_id: uuid.UUID) -> Job:
    """A job of ``firm_id`` claimed by ``worker-pg`` and loaded in ``session`` (scoped to the firm)."""
    job_id = _enqueue(env, firm_id)
    job = jobs.claim_next(session, "worker-pg", firm_ids=[firm_id])
    assert job is not None and job.id == job_id
    set_tenant(session, firm_id)
    return job


def _record_heartbeat_tenants(engine: Engine) -> tuple[list[str | None], Any]:
    """Record ``app.firm_id`` of every transaction in which a heartbeat thread updates a job."""
    tenants: list[str | None] = []

    def after_execute(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if threading.current_thread().name.startswith("job-lock-heartbeat-") and statement.startswith(
            "UPDATE jobs"
        ):
            raw = conn.connection.dbapi_connection.cursor()  # the same transaction, without ORM events
            try:
                raw.execute("SELECT current_setting('app.firm_id', true)")
                tenants.append(raw.fetchone()[0])
            finally:
                raw.close()

    event.listen(engine, "after_cursor_execute", after_execute)
    return tenants, after_execute


def test_one_long_step_keeps_its_lock_as_the_application_role(
    heartbeat_env: HeartbeatEnv, frozen_time, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = heartbeat_env
    fast_heartbeat(monkeypatch)
    firm_id = _firm(env)
    job_id = _enqueue(env, firm_id)
    refreshed: list[bool] = []
    requeued: list[int] = []
    beats: list[int] = []

    def long_step(db: Session, job: Job) -> None:
        assert db.scalar(select(func.count()).select_from(Case)) == 0  # an open transaction under RLS
        with jobs.lock_heartbeat(db, job) as heartbeat:
            assert heartbeat is not None
            for _ in range(3):
                frozen_time.advance(minutes=10)
                refreshed.append(wait_for_job_lock(env.factory, job.id, frozen_time.now))
                requeued.append(requeue_from_another_worker(env.factory))
        beats.append(heartbeat.beats)

    tenants, listener = _record_heartbeat_tenants(env.app_engine)
    jobs.register_handler(KIND)(long_step)
    try:
        assert jobs.run_pending_jobs(env.factory, firm_ids=[firm_id]) == 1
    finally:
        jobs.unregister_handler(KIND)
        event.remove(env.app_engine, "after_cursor_execute", listener)

    assert refreshed == [True, True, True]
    assert requeued == [0, 0, 0]
    assert beats[0] >= 3 and len(tenants) == beats[0] and set(tenants) == {str(firm_id)}
    with env.factory() as session:
        job = session.get(Job, job_id)
        assert job is not None
        assert (job.status, job.attempts, job.last_error) == ("succeeded", 1, None)


def test_after_the_step_the_lock_ages_and_a_dead_worker_is_requeued(
    heartbeat_env: HeartbeatEnv, frozen_time, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = heartbeat_env
    fast_heartbeat(monkeypatch)
    firm_id = _firm(env)
    with env.factory() as session:
        job = _claimed(env, session, firm_id)
        session.scalar(select(func.count()).select_from(Case))
        with pytest.raises(TimeoutError), jobs.lock_heartbeat(session, job) as heartbeat:
            frozen_time.advance(minutes=1)
            assert wait_for_job_lock(env.factory, job.id, frozen_time.now)
            raise TimeoutError("the provider call timed out")
        assert heartbeat is not None and heartbeat.running is False
        session.commit()  # the job's session is not blocked by the heartbeat
        stopped_at = frozen_time.now
        frozen_time.advance(minutes=16)
        assert job_locked_at(env.factory, job.id) == stopped_at
        assert requeue_from_another_worker(env.factory) == 1
        session.expire_all()
        stored = session.get(Job, job.id)
        assert stored is not None
        assert (stored.status, stored.locked_by) == ("queued", None)
        assert stored.last_error == "stale_lock: re-queued"


def test_a_job_requeued_by_another_worker_is_not_taken_back(
    heartbeat_env: HeartbeatEnv, frozen_time, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = heartbeat_env
    fast_heartbeat(monkeypatch)
    firm_id = _firm(env)
    with env.factory() as session:
        job = _claimed(env, session, firm_id)
        session.scalar(select(func.count()).select_from(Case))
        with jobs.lock_heartbeat(session, job) as heartbeat:
            assert heartbeat is not None
            frozen_time.advance(minutes=1)
            assert wait_for_job_lock(env.factory, job.id, frozen_time.now)
            with env.factory() as other:
                other.execute(
                    update(Job)
                    .where(Job.id == job.id)
                    .values(status="queued", locked_at=None, locked_by=None, last_error="stale_lock: test")
                )
                other.commit()
            frozen_time.advance(minutes=1)
            assert wait_until(lambda: heartbeat.lost)
            assert wait_until(lambda: not heartbeat.running)
        session.commit()
    with env.factory() as session:
        stored = session.get(Job, job.id)
        assert stored is not None
        assert (stored.status, stored.locked_at, stored.locked_by) == ("queued", None, None)

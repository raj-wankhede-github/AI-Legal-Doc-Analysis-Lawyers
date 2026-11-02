"""AI budget alerts (FU-2) on PostgreSQL: concurrent requests, Row-Level Security and the e-mail job.

The sessions connect as the application role (NOSUPERUSER, NOBYPASSRLS; Row-Level Security applies), as the
API and the worker do. ``record_usage`` locks the firm row (``FOR NO KEY UPDATE``) before it adds up the
month's spend, and claims an alert with ``INSERT … ON CONFLICT DO NOTHING``:

* two requests that reach the budget at the same time produce one alert, one audit entry and one job;
* a request that waits for the lock sees the cost of the request before it, so a threshold reached only by
  the two together is still recorded;
* two transactions claiming the same alert: the second waits for the first and gets nothing;
* another firm (or no tenant at all) sees none of the alerts, and the e-mail job works as the application
  role, including the commits it makes between messages.

Requires ``VERDICTUM_TEST_DATABASE_URL`` with a role allowed to CREATE DATABASE / CREATE ROLE.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from tests.conftest import build_test_settings
from tests.test_budget_alerts import SMTP, install_fake_smtp
from tests.test_migrations import alembic_config, temporary_database, temporary_roles
from verdictum import jobs, timeutils
from verdictum.ai.provider import LLMUsage
from verdictum.config import override_settings
from verdictum.db import make_session_factory, set_tenant
from verdictum.models import AIUsage, AuditEvent, Firm, FirmBudgetAlert, Job, User
from verdictum.services.usage import BUDGET_ALERT_ACTION, BUDGET_ALERT_JOB, claim_budget_alert, record_usage

pytestmark = pytest.mark.postgres

LOCK_WAIT_TIMEOUT_S = 10.0


@dataclass(frozen=True)
class AlertEnv:
    admin_url: URL
    app_url: URL
    owner_engine: Engine
    app_engine: Engine


@pytest.fixture(scope="module")
def alert_env() -> Iterator[AlertEnv]:
    with (
        temporary_roles("vd_alert_owner", "vd_alert_app") as (owner, app),
        temporary_database(owner=owner, connect_roles=(app,)) as admin_url,
    ):
        command.upgrade(alembic_config(owner.url_for(admin_url), app_role=app.name), "head")
        owner_engine = create_engine(owner.url_for(admin_url), poolclass=NullPool, hide_parameters=True)
        app_engine = create_engine(app.url_for(admin_url), poolclass=NullPool, hide_parameters=True)
        try:
            yield AlertEnv(admin_url, app.url_for(admin_url), owner_engine, app_engine)
        finally:
            owner_engine.dispose()
            app_engine.dispose()


def _firm(env: AlertEnv, budget: str = "10.00") -> uuid.UUID:
    """A firm with a monthly AI budget and one administrator (``firms`` and ``users`` have no RLS)."""
    with sessionmaker(bind=env.owner_engine)() as session:
        firm = Firm(
            id=uuid.uuid4(),
            name="Deshpande & Associates, Advocates (test)",
            slug=f"deshpande-{uuid.uuid4().hex[:8]}",
            legal_profile="in",
            default_content_language="en",
            monthly_ai_budget_usd=Decimal(budget),
        )
        session.add(firm)
        session.flush()
        session.add(
            User(
                id=uuid.uuid4(),
                firm_id=firm.id,
                email=f"meera-{uuid.uuid4().hex[:8]}@deshpande-advocates.example",
                full_name="Adv. Meera Deshpande",
                password_hash="not-a-real-hash",
                role="admin",
                locale="en",
            )
        )
        session.commit()
        return firm.id


def _app_session(env: AlertEnv, firm_id: uuid.UUID) -> Session:
    session = sessionmaker(bind=env.app_engine, expire_on_commit=False)()
    set_tenant(session, firm_id)
    return session


def _spend(session: Session, firm_id: uuid.UUID, dollars: str) -> AIUsage:
    """Record (not commit) one Claude Opus 5.5 call that costs ``dollars`` (US$4 per million input tokens)."""
    return record_usage(
        session,
        firm_id=firm_id,
        user_id=None,
        case_id=None,
        purpose="qa",
        usage=LLMUsage(
            provider="anthropic",
            model="claude-opus-5-5",
            input_tokens=int(Decimal(dollars) * 250_000),
            output_tokens=0,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
            latency_ms=1,
            request_id=None,
            stop_reason="end_turn",
        ),
        status="ok",
    )


def _wait_for_lock_waiter(env: AlertEnv) -> None:
    """Block until a backend of the test database waits on a lock (the second request)."""
    admin = create_engine(
        env.admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool, hide_parameters=True
    )
    deadline = time.monotonic() + LOCK_WAIT_TIMEOUT_S
    try:
        with admin.connect() as conn:
            while time.monotonic() < deadline:
                waiting = conn.execute(
                    text(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE datname = :db AND wait_event_type = 'Lock'"
                    ),
                    {"db": env.admin_url.database},
                ).scalar_one()
                if waiting:
                    return
                time.sleep(0.05)
    finally:
        admin.dispose()
    pytest.fail("the second request never waited for the first one's lock")


def _in_thread(work: Callable[[], object]) -> tuple[threading.Thread, dict[str, object]]:
    outcome: dict[str, object] = {}

    def run() -> None:
        try:
            outcome["result"] = work()
        except Exception as exc:  # reported by the caller's assertions
            outcome["error"] = exc

    thread = threading.Thread(target=run)
    thread.start()
    return thread, outcome


def _counts(env: AlertEnv, firm_id: uuid.UUID) -> tuple[int, int, int]:
    with _app_session(env, firm_id) as session:
        alerts = session.scalar(select(func.count()).select_from(FirmBudgetAlert))
        events = session.scalar(
            select(func.count()).select_from(AuditEvent).where(AuditEvent.action == BUDGET_ALERT_ACTION)
        )
        queued = session.scalar(
            select(func.count()).select_from(Job).where(Job.firm_id == firm_id, Job.kind == BUDGET_ALERT_JOB)
        )
        return int(alerts or 0), int(events or 0), int(queued or 0)


def test_two_requests_reaching_the_budget_together_record_it_once(alert_env: AlertEnv) -> None:
    env = alert_env
    firm_id = _firm(env)
    first, second = _app_session(env, firm_id), _app_session(env, firm_id)
    try:
        _spend(first, firm_id, "10")  # 100%: holds the firm lock and both new alerts until it commits

        def second_request() -> object:
            row = _spend(second, firm_id, "1")
            second.commit()
            return row.id

        thread, outcome = _in_thread(second_request)
        _wait_for_lock_waiter(env)
        first.commit()
        thread.join(LOCK_WAIT_TIMEOUT_S)
        assert not thread.is_alive()
    finally:
        first.close()
        second.close()
    assert "error" not in outcome, outcome
    assert _counts(env, firm_id) == (2, 2, 2)  # 90% and 100%, each once
    with _app_session(env, firm_id) as session:
        spent = {a.threshold: a.spent_usd for a in session.scalars(select(FirmBudgetAlert))}
        assert spent == {90: Decimal("10.000000"), 100: Decimal("10.000000")}  # recorded by the first request
        assert session.scalar(select(func.sum(AIUsage.cost_usd))) == Decimal("11.000000")  # both calls kept


def test_a_waiting_request_counts_the_cost_of_the_one_before_it(alert_env: AlertEnv) -> None:
    env = alert_env
    firm_id = _firm(env)
    with _app_session(env, firm_id) as session:
        _spend(session, firm_id, "8.5")
        session.commit()
    first, second = _app_session(env, firm_id), _app_session(env, firm_id)
    try:
        _spend(first, firm_id, "0.30")  # 8.80 of 10: no threshold yet

        def second_request() -> object:
            row = _spend(second, firm_id, "0.30")  # 9.10 together with the first request
            second.commit()
            return row.id

        thread, outcome = _in_thread(second_request)
        _wait_for_lock_waiter(env)
        first.commit()
        thread.join(LOCK_WAIT_TIMEOUT_S)
        assert not thread.is_alive()
    finally:
        first.close()
        second.close()
    assert "error" not in outcome, outcome
    with _app_session(env, firm_id) as session:
        [alert] = session.scalars(select(FirmBudgetAlert))
        assert (alert.threshold, alert.spent_usd) == (90, Decimal("9.100000"))
        [event] = session.scalars(select(AuditEvent).where(AuditEvent.action == BUDGET_ALERT_ACTION))
        assert event.details is not None and event.details["usage_id"] == str(outcome["result"])


def test_two_transactions_claiming_the_same_alert_get_it_once(alert_env: AlertEnv) -> None:
    env = alert_env
    firm_id = _firm(env)
    values = {
        "firm_id": firm_id,
        "month": date(2026, 11, 1),
        "threshold": 100,
        "budget": Decimal("10.00"),
        "spent": Decimal("10.5"),
    }
    first, second = _app_session(env, firm_id), _app_session(env, firm_id)
    try:
        created = claim_budget_alert(first, **values)  # type: ignore[arg-type]
        assert created is not None
        thread, outcome = _in_thread(lambda: claim_budget_alert(second, **values))  # type: ignore[arg-type]
        _wait_for_lock_waiter(env)  # the second INSERT waits on the first one's unique key
        first.commit()
        thread.join(LOCK_WAIT_TIMEOUT_S)
        assert not thread.is_alive()
        second.commit()
    finally:
        first.close()
        second.close()
    assert outcome == {"result": None}
    with _app_session(env, firm_id) as session:
        assert list(session.scalars(select(FirmBudgetAlert.id))) == [created]


def test_other_tenants_cannot_see_the_alerts(alert_env: AlertEnv) -> None:
    env = alert_env
    firm_id, other_id = _firm(env), _firm(env)
    with _app_session(env, firm_id) as session:
        _spend(session, firm_id, "9.5")
        session.commit()
    assert _counts(env, firm_id) == (1, 1, 1)
    with _app_session(env, other_id) as session:
        assert session.scalar(select(func.count()).select_from(FirmBudgetAlert)) == 0
        # even when the query names the other firm explicitly
        assert (
            session.scalar(
                select(func.count()).select_from(FirmBudgetAlert).where(FirmBudgetAlert.firm_id == firm_id)
            )
            == 0
        )
    with sessionmaker(bind=env.app_engine)() as session:  # no tenant at all
        assert session.scalar(select(func.count()).select_from(FirmBudgetAlert)) == 0


def test_the_email_job_runs_as_the_application_role(
    alert_env: AlertEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = alert_env
    firm_id = _firm(env)
    with _app_session(env, firm_id) as session:
        second_admin = User(
            id=uuid.uuid4(),
            firm_id=firm_id,
            email=f"arjun-{uuid.uuid4().hex[:8]}@deshpande-advocates.example",
            full_name="Adv. Arjun Patil",
            password_hash="not-a-real-hash",
            role="admin",
            locale="mr",
        )
        session.add(second_admin)
        _spend(session, firm_id, "9")
        session.commit()
    server = install_fake_smtp(monkeypatch)
    override_settings(
        build_test_settings(tmp_path, database_url=env.app_url.render_as_string(hide_password=False), **SMTP)
    )
    assert jobs.run_pending_jobs(make_session_factory(env.app_engine), firm_ids=[firm_id]) == 1
    assert len(server.sent) == 2  # one commit per message, both under RLS
    with _app_session(env, firm_id) as session:
        [alert] = session.scalars(select(FirmBudgetAlert))
        assert alert.email_status == "sent"
        assert alert.emailed_at is not None and alert.emailed_at <= timeutils.utcnow()
        assert len(alert.emailed_user_ids or []) == 2
        [job] = session.scalars(select(Job).where(Job.firm_id == firm_id, Job.kind == BUDGET_ALERT_JOB))
        assert job.status == "succeeded"

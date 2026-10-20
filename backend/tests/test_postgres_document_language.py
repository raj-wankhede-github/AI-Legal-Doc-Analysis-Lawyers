"""``PATCH /api/documents/{id}`` (change the content language) under concurrency, on PostgreSQL.

Two sessions connect as the application role (NOSUPERUSER, NOBYPASSRLS; Row-Level Security applies), load the
same ``ready`` document and change its language at the same time. The language change is one conditional
``UPDATE … WHERE status IN ('ready', 'failed')``: the second ``UPDATE`` waits for the first transaction's row
lock, then re-checks the condition against the committed row and matches nothing. Exactly one change wins,
exactly one ``document.ingest`` job is queued, and the loser gets 409 ``conflict`` (no IntegrityError, no
duplicate job).

Requires ``VERDICTUM_TEST_DATABASE_URL`` with a role allowed to CREATE DATABASE / CREATE ROLE.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from alembic import command
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from tests.test_migrations import alembic_config, temporary_database, temporary_roles
from verdictum.db import set_tenant
from verdictum.errors import AppError
from verdictum.models import AuditEvent, Case, Document, Firm, Job, User
from verdictum.services.ingestion import pipeline

pytestmark = pytest.mark.postgres

LOCK_WAIT_TIMEOUT_S = 10.0


@dataclass(frozen=True)
class LanguageEnv:
    admin_url: URL
    app_engine: Engine
    firm_id: uuid.UUID
    user_id: uuid.UUID
    case_id: uuid.UUID


def _seed(session: Session) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """An Indian firm with one user and one case (written through the owner role, tenant set)."""
    firm = Firm(
        id=uuid.uuid4(),
        name="Deshpande & Associates, Advocates (test)",
        slug=f"deshpande-{uuid.uuid4().hex[:8]}",
        legal_profile="in",
        default_content_language="en",
    )
    session.add(firm)
    session.flush()
    set_tenant(session, firm.id)
    user = User(
        id=uuid.uuid4(),
        firm_id=firm.id,
        email=f"meera-{uuid.uuid4().hex[:8]}@deshpande-advocates.example",
        full_name="Adv. Meera Deshpande",
        password_hash="not-a-real-hash",
        role="lawyer",
    )
    session.add(user)
    session.flush()
    case = Case(
        id=uuid.uuid4(),
        firm_id=firm.id,
        title="Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)",
        case_type="cheque_dishonour",
        procedural_stage="pre_litigation",
        content_language="en",
        created_by_id=user.id,
    )
    session.add(case)
    session.commit()
    ids = firm.id, user.id, case.id
    set_tenant(session, None)
    return ids


@pytest.fixture(scope="module")
def language_env() -> Iterator[LanguageEnv]:
    with (
        temporary_roles("vd_lang_owner", "vd_lang_app") as (owner, app),
        temporary_database(owner=owner, connect_roles=(app,)) as admin_url,
    ):
        command.upgrade(alembic_config(owner.url_for(admin_url), app_role=app.name), "head")
        owner_engine = create_engine(owner.url_for(admin_url), poolclass=NullPool, hide_parameters=True)
        app_engine = create_engine(app.url_for(admin_url), poolclass=NullPool, hide_parameters=True)
        try:
            with sessionmaker(bind=owner_engine, expire_on_commit=False)() as session:
                firm_id, user_id, case_id = _seed(session)
            yield LanguageEnv(admin_url, app_engine, firm_id, user_id, case_id)
        finally:
            owner_engine.dispose()
            app_engine.dispose()


def _app_session(env: LanguageEnv) -> Session:
    session = sessionmaker(bind=env.app_engine, expire_on_commit=False)()
    set_tenant(session, env.firm_id)
    return session


def _ready_document(env: LanguageEnv, *, with_failed_job: bool = False) -> uuid.UUID:
    """A processed Marathi reply document of the case (written as the application role)."""
    with _app_session(env) as session:
        document = Document(
            id=uuid.uuid4(),
            firm_id=env.firm_id,
            case_id=env.case_id,
            filename="04_reply_notice_mr.docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            size_bytes=10,
            sha256="0" * 64,
            storage_key="0" * 32,
            status="ready",
            content_language="hi",  # uploaded with the wrong language
            language="mr",
            warnings=["language_mismatch"],
            uploaded_by_id=env.user_id,
        )
        session.add(document)
        if with_failed_job:
            session.flush()
            session.add(
                Job(
                    id=uuid.uuid4(),
                    firm_id=env.firm_id,
                    case_id=env.case_id,
                    kind=pipeline.INGEST_JOB_KIND,
                    payload={"document_id": str(document.id)},
                    status="failed",
                    attempts=3,
                    max_attempts=3,
                )
            )
        session.commit()
        return document.id


def _wait_for_lock_waiter(env: LanguageEnv) -> None:
    """Block until a backend of the test database waits on a lock (the second UPDATE)."""
    database = env.admin_url.database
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
                    {"db": database},
                ).scalar_one()
                if waiting:
                    return
                time.sleep(0.05)
    finally:
        admin.dispose()
    pytest.fail("the second language change never waited for the first one's row lock")


def _jobs_of(session: Session, document_id: uuid.UUID) -> list[Job]:
    return [
        job
        for job in session.scalars(select(Job).where(Job.kind == pipeline.INGEST_JOB_KIND))
        if (job.payload or {}).get("document_id") == str(document_id)
    ]


def test_concurrent_language_changes_enqueue_exactly_one_job(language_env: LanguageEnv) -> None:
    env = language_env
    document_id = _ready_document(env, with_failed_job=True)
    first, second = _app_session(env), _app_session(env)
    outcome: dict[str, object] = {}
    try:
        first_document = first.get(Document, document_id)
        second_document = second.get(Document, document_id)
        assert first_document is not None and second_document is not None
        # Both requests see a ready document, so both pass the status pre-check.
        assert first_document.status == second_document.status == "ready"
        first_actor, second_actor = first.get(User, env.user_id), second.get(User, env.user_id)
        assert first_actor is not None and second_actor is not None

        # The first request's UPDATE holds the row lock until it commits.
        assert pipeline.change_content_language(
            first, document=first_document, actor=first_actor, content_language="mr"
        )

        def second_request() -> None:
            try:
                outcome["changed"] = pipeline.change_content_language(
                    second, document=second_document, actor=second_actor, content_language="mr"
                )
                second.commit()
            except AppError as exc:
                outcome["error"] = exc
                second.rollback()
            except Exception as exc:  # reported by the assertion below
                outcome["unexpected"] = exc
                second.rollback()

        thread = threading.Thread(target=second_request)
        thread.start()
        _wait_for_lock_waiter(env)
        first.commit()
        thread.join(LOCK_WAIT_TIMEOUT_S)
        assert not thread.is_alive()
    finally:
        first.close()
        second.close()

    assert "unexpected" not in outcome, outcome
    assert "changed" not in outcome
    error = outcome["error"]
    assert isinstance(error, AppError)
    assert (error.status_code, error.code) == (409, "conflict")

    with _app_session(env) as session:
        document = session.get(Document, document_id)
        assert document is not None
        assert (document.status, document.content_language, document.error_code) == ("uploaded", "mr", None)
        jobs = _jobs_of(session, document_id)
        assert [(job.status, job.payload) for job in jobs] == [("queued", {"document_id": str(document_id)})]
        changes = session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.action == "document.language_changed", AuditEvent.target_id == str(document_id))
        )
        assert changes == 1


def test_language_change_is_tenant_scoped_on_postgres(language_env: LanguageEnv) -> None:
    """Under RLS a session of another tenant cannot see (or change) the document at all."""
    env = language_env
    document_id = _ready_document(env)
    with sessionmaker(bind=env.app_engine)() as session:
        set_tenant(session, uuid.uuid4())
        assert session.get(Document, document_id) is None
    with _app_session(env) as session:
        document = session.get(Document, document_id)
        actor = session.get(User, env.user_id)
        assert document is not None and actor is not None
        assert pipeline.change_content_language(
            session, document=document, actor=actor, content_language="en"
        )
        session.commit()
        assert [job.status for job in _jobs_of(session, document_id)] == ["queued"]

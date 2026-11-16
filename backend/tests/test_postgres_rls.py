"""PostgreSQL Row-Level Security, grants and the append-only audit log, exercised as the real roles.

Setup (once per module, in a temporary database — never the shared test database):

* a schema-owner role (NOSUPERUSER, NOBYPASSRLS) owns the database and runs ``alembic upgrade head``;
* an application role (LOGIN, NOSUPERUSER, NOBYPASSRLS, owns nothing) receives the migration's grants;
* two firms with one row in every tenant table are inserted **through the owner role with the tenant set** —
  FORCE ROW LEVEL SECURITY applies to the owner too, so this also proves the owner cannot skip the policies.

The tests then connect as the application role (as the API and the worker do in production) and check
isolation, fail-closed behaviour without a tenant, cross-tenant write rejection, the audit-log rules, the
full-text search plans per search profile (hungarian, english, deva) on the statement the search service
builds, the ``verdictum.db`` ``after_begin`` hook, an end-to-end API + worker flow on the RLS database, and
the testing aids ``expire-invitation`` and ``expire-lock`` of the CLI.

Requires ``VERDICTUM_TEST_DATABASE_URL`` with a role allowed to CREATE DATABASE / CREATE ROLE.
"""

from __future__ import annotations

import io
import re
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import docx
import pytest
from alembic import command
from sqlalchemy import create_engine, func, literal_column, select, text
from sqlalchemy.engine import URL, Connection, Engine
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, QueuePool

from tests.conftest import ApiClient, build_test_settings
from tests.factories import make_invitation, make_user, run_jobs
from tests.test_admin_support import make_usage
from tests.test_migrations import (
    RLS_EXEMPT_TABLES,
    RLS_TABLES,
    PgRole,
    alembic_config,
    temporary_database,
    temporary_roles,
)
from verdictum import cli, timeutils
from verdictum.config import override_settings
from verdictum.db import make_engine, make_session_factory, set_tenant
from verdictum.languages import page_label
from verdictum.main import create_app
from verdictum.models import (
    AIUsage,
    AnalysisRun,
    AuditEvent,
    Case,
    CaseMember,
    Chunk,
    Document,
    DocumentPage,
    Draft,
    DraftVersion,
    Firm,
    FirmBudgetAlert,
    Hearing,
    Invitation,
    Job,
    QAExchange,
    TaxonomyItem,
    Template,
    User,
)
from verdictum.services.search import search_all_statement, search_statement
from verdictum.text.scripts import SEARCH_FOLD_FROM, SEARCH_FOLD_TO, sql_unicode_literal
from verdictum.worker import run_maintenance

pytestmark = pytest.mark.postgres

ADMIN_PASSWORD = "Rls-Admin-Passphrase-2026!"
RLS_VIOLATION = "row-level security"
# One ready document per non-Hungarian content language and firm (the Hungarian one is seeded below).
SEARCH_TEXTS: dict[str, str] = {
    "en": "The cheque No. 004512 was dishonoured and the statutory notice was served ({label}).",
    "hi": "चेक संख्या ००४५१२ अपर्याप्त निधि के कारण अनादरित हुआ ({label})।",
    "mr": "धनादेश क्रमांक ००४५१२ अपुऱ्या निधीमुळे न्यायालयात परत आला ({label}).",
}
# Per search profile: the content languages of a case, the query, and the chunk languages it must find.
SEARCH_PROFILES: dict[str, tuple[set[str], str, set[str]]] = {
    "hungarian": ({"hu"}, "vállalkozási díj", {"hu"}),
    "english": ({"en"}, "dishonoured notice", {"en"}),
    "deva": ({"hi", "mr"}, "००४५१२", {"hi", "mr"}),
}
FTS_INDEX_OF = {"hungarian": "ix_chunks_fts", "english": "ix_chunks_fts_en", "deva": "ix_chunks_fts_deva"}


# --------------------------------------------------------------------------- fixtures
@dataclass(frozen=True)
class SeededFirm:
    firm_id: uuid.UUID
    user_id: uuid.UUID
    case_id: uuid.UUID
    rows: dict[str, set[uuid.UUID]]  # table -> ids of this firm's rows
    chunks_by_language: dict[str, set[uuid.UUID]]  # content language -> chunk ids


@dataclass(frozen=True)
class RlsEnv:
    owner: PgRole
    app: PgRole
    owner_url: URL
    app_url: URL
    admin_engine: Engine
    owner_engine: Engine
    app_engine: Engine
    firm_a: SeededFirm
    firm_b: SeededFirm


def _seed_firm(session: Session, label: str) -> SeededFirm:
    """One row in every tenant table for a new firm. Tenant tables are written with the tenant set."""
    firm = Firm(id=uuid.uuid4(), name=f"RLS Iroda {label}", slug=f"rls-{label}-{uuid.uuid4().hex[:8]}")
    session.add(firm)
    session.flush()
    set_tenant(session, firm.id)  # after the firm exists; applies to the current transaction immediately
    user = User(
        id=uuid.uuid4(),
        firm_id=firm.id,
        email=f"rls-{label}-{uuid.uuid4().hex[:8]}@example.hu",
        full_name=f"Dr. RLS {label}",
        password_hash="not-a-real-hash",
        role="admin",
    )
    session.add(user)
    session.flush()
    case = Case(
        id=uuid.uuid4(),
        firm_id=firm.id,
        title=f"Ügy {label}",
        case_type="polgari",
        procedural_stage="elsofoku",
        created_by_id=user.id,
    )
    session.add(case)
    session.flush()
    document = Document(
        id=uuid.uuid4(),
        firm_id=firm.id,
        case_id=case.id,
        filename="szerzodes.pdf",
        mime_type="application/pdf",
        size_bytes=10,
        sha256="0" * 64,
        storage_key="0" * 32,
        status="ready",
        uploaded_by_id=user.id,
    )
    session.add(document)
    session.flush()
    page_text = f"A vállalkozási díj megfizetése iránti igény ({label})."
    page = DocumentPage(
        id=uuid.uuid4(),
        firm_id=firm.id,
        document_id=document.id,
        page_no=1,
        label="1. oldal",
        text=page_text,
        method="text",
    )
    session.add(page)
    session.flush()
    usage = AIUsage(id=uuid.uuid4(), firm_id=firm.id, purpose="qa", provider="demo", model="demo-offline")
    template = Template(id=uuid.uuid4(), firm_id=firm.id, name=f"Sablon {label}")
    session.add_all([usage, template])
    session.flush()
    draft = Draft(
        id=uuid.uuid4(),
        firm_id=firm.id,
        case_id=case.id,
        template_id=template.id,
        template_version=1,
        title=f"Tervezet {label}",
        created_by_id=user.id,
    )
    session.add(draft)
    session.flush()
    rows: list[Any] = [
        TaxonomyItem(
            id=uuid.uuid4(),
            firm_id=firm.id,
            kind="case_type",
            key="polgari",
            label_hu="Polgári",
            label_en="Civil",
        ),
        CaseMember(id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, user_id=user.id, role="owner"),
        Chunk(
            id=uuid.uuid4(),
            firm_id=firm.id,
            case_id=case.id,
            document_id=document.id,
            page_id=page.id,
            page_no=1,
            chunk_index=0,
            text=page_text,
            char_start=0,
            char_end=len(page_text),
        ),
        AnalysisRun(id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, step="facts", created_by_id=user.id),
        QAExchange(
            id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, question="Mennyi?", created_by_id=user.id
        ),
        DraftVersion(
            id=uuid.uuid4(),
            firm_id=firm.id,
            draft_id=draft.id,
            version_no=1,
            source="ai_generate",
            created_by_id=user.id,
        ),
        AuditEvent(id=uuid.uuid4(), firm_id=firm.id, action="case.created", case_id=case.id),
        Job(id=uuid.uuid4(), firm_id=firm.id, kind="noop.test", status="succeeded", case_id=case.id),
        FirmBudgetAlert(
            id=uuid.uuid4(),
            firm_id=firm.id,
            month=date(2026, 11, 1),
            threshold=90,
            budget_usd=Decimal("100.00"),
            spent_usd=Decimal("90.5"),
        ),
        Hearing(
            id=uuid.uuid4(),
            firm_id=firm.id,
            case_id=case.id,
            hearing_date=date(2026, 12, 12),
            purpose="Evidence",
            created_by_id=user.id,
        ),
    ]
    session.add_all(rows)
    session.flush()
    chunks_by_language = {"hu": {obj.id for obj in rows if isinstance(obj, Chunk)}}
    for language, template_text in SEARCH_TEXTS.items():
        text_value = template_text.format(label=label)
        language_document = Document(
            id=uuid.uuid4(),
            firm_id=firm.id,
            case_id=case.id,
            filename=f"notice_{language}.pdf",
            mime_type="application/pdf",
            size_bytes=10,
            sha256=uuid.uuid4().hex * 2,
            storage_key=uuid.uuid4().hex,
            status="ready",
            content_language=language,
            uploaded_by_id=user.id,
        )
        session.add(language_document)
        session.flush()
        language_page = DocumentPage(
            id=uuid.uuid4(),
            firm_id=firm.id,
            document_id=language_document.id,
            page_no=1,
            label=page_label(language, 1),
            text=text_value,
            method="text",
        )
        session.add(language_page)
        session.flush()
        language_chunk = Chunk(
            id=uuid.uuid4(),
            firm_id=firm.id,
            case_id=case.id,
            document_id=language_document.id,
            page_id=language_page.id,
            page_no=1,
            chunk_index=0,
            text=text_value,
            char_start=0,
            char_end=len(text_value),
            language=language,
        )
        session.add(language_chunk)
        session.flush()
        rows.extend([language_document, language_page, language_chunk])
        chunks_by_language[language] = {language_chunk.id}
    by_table: dict[str, set[uuid.UUID]] = {}
    for obj in [user, case, document, page, usage, template, draft, *rows]:
        by_table.setdefault(obj.__table__.name, set()).add(obj.id)
    session.commit()
    set_tenant(session, None)
    return SeededFirm(
        firm_id=firm.id,
        user_id=user.id,
        case_id=case.id,
        rows=by_table,
        chunks_by_language=chunks_by_language,
    )


@pytest.fixture(scope="module")
def rls_env() -> Iterator[RlsEnv]:
    with (
        temporary_roles("vd_rls_owner", "vd_rls_app") as (owner, app),
        temporary_database(owner=owner, connect_roles=(app,)) as admin_db_url,
    ):
        owner_url = owner.url_for(admin_db_url)
        app_url = app.url_for(admin_db_url)
        command.upgrade(alembic_config(owner_url, app_role=app.name), "head")
        admin_engine = create_engine(admin_db_url, poolclass=NullPool, hide_parameters=True)
        owner_engine = create_engine(owner_url, poolclass=NullPool, hide_parameters=True)
        app_engine = create_engine(app_url, poolclass=NullPool, hide_parameters=True)
        try:
            with sessionmaker(bind=owner_engine, expire_on_commit=False)() as session:
                firm_a = _seed_firm(session, "a")
                firm_b = _seed_firm(session, "b")
                # An audit row without firm (e.g. failed login with an unknown e-mail).
                session.add(AuditEvent(id=uuid.uuid4(), firm_id=None, action="auth.login.failure"))
                session.commit()
            yield RlsEnv(
                owner, app, owner_url, app_url, admin_engine, owner_engine, app_engine, firm_a, firm_b
            )
        finally:
            admin_engine.dispose()
            owner_engine.dispose()
            app_engine.dispose()


def _set_tenant_sql(conn: Connection, firm_id: uuid.UUID | str) -> None:
    conn.execute(text("SELECT set_config('app.firm_id', :fid, true)"), {"fid": str(firm_id)})


def _ids(conn: Connection, table: str) -> set[uuid.UUID]:
    # ``table`` comes from the fixed RLS_TABLES constant.
    return set(conn.execute(text(f"SELECT id FROM {table}")).scalars())  # noqa: S608


def _assert_rejected(fn: Callable[[], object], fragment: str) -> None:
    with pytest.raises(DBAPIError) as info:
        fn()
    assert fragment in str(info.value.orig), str(info.value.orig)


# --------------------------------------------------------------------------- roles
def test_roles_are_not_privileged(rls_env: RlsEnv) -> None:
    with rls_env.app_engine.connect() as conn:
        flags = conn.execute(
            text(
                "SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles "
                "WHERE rolname IN (:o, :a)"
            ),
            {"o": rls_env.owner.name, "a": rls_env.app.name},
        ).all()
    assert {row.rolname: tuple(row[1:]) for row in flags} == {
        rls_env.owner.name: (False, False, False, False),
        rls_env.app.name: (False, False, False, False),
    }


# --------------------------------------------------------------------------- isolation
@pytest.mark.parametrize("which", ["firm_a", "firm_b"])
def test_tenant_sees_only_its_own_rows(rls_env: RlsEnv, which: str) -> None:
    firm: SeededFirm = getattr(rls_env, which)
    other: SeededFirm = rls_env.firm_b if which == "firm_a" else rls_env.firm_a
    with rls_env.app_engine.connect() as conn, conn.begin():
        _set_tenant_sql(conn, firm.firm_id)
        for table in sorted(RLS_TABLES):
            visible = _ids(conn, table)
            assert visible == firm.rows[table], table
            assert not visible & other.rows[table], table
        # Spec focus tables, also via a firm filter that names the OTHER firm explicitly: still nothing.
        for model in (Case, Document, Chunk, AnalysisRun, Draft, AuditEvent):
            assert conn.execute(select(func.count()).where(model.firm_id == other.firm_id)).scalar_one() == 0


def test_no_tenant_means_zero_rows(rls_env: RlsEnv) -> None:
    with rls_env.app_engine.connect() as conn:
        for table in sorted(RLS_TABLES):
            assert _ids(conn, table) == set(), table
        # The pre-authentication tables stay readable (login, session resolution, job claiming).
        for table in sorted(RLS_EXEMPT_TABLES - {"rate_limit_buckets", "auth_sessions", "invitations"}):
            assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() >= 2, table  # noqa: S608


def test_empty_or_invalid_tenant_fails_closed(rls_env: RlsEnv) -> None:
    with rls_env.app_engine.connect() as conn:
        with conn.begin():
            _set_tenant_sql(conn, "")
            assert _ids(conn, "cases") == set()
        with conn.begin():
            _set_tenant_sql(conn, "not-a-uuid")
            _assert_rejected(lambda: _ids(conn, "cases"), "invalid input syntax for type uuid")


def test_row_security_cannot_be_switched_off(rls_env: RlsEnv) -> None:
    with rls_env.app_engine.connect() as conn, conn.begin():
        conn.execute(text("SET LOCAL row_security = off"))
        _assert_rejected(lambda: _ids(conn, "cases"), "row-level security")


# --------------------------------------------------------------------------- writes
def test_cross_tenant_writes_are_rejected(rls_env: RlsEnv) -> None:
    a, b = rls_env.firm_a, rls_env.firm_b
    insert_case = text(
        "INSERT INTO cases (id, firm_id, title, case_type, procedural_stage, status, created_by_id, "
        "created_at, updated_at) VALUES (:id, :firm, 'x', 'polgari', 'elsofoku', 'open', :user, now(), now())"
    )
    with rls_env.app_engine.connect() as conn:
        # tenant A writing a firm-B row
        with conn.begin():
            _set_tenant_sql(conn, a.firm_id)
            _assert_rejected(
                lambda: conn.execute(insert_case, {"id": uuid.uuid4(), "firm": b.firm_id, "user": b.user_id}),
                RLS_VIOLATION,
            )
        # no tenant at all
        with conn.begin():
            _assert_rejected(
                lambda: conn.execute(insert_case, {"id": uuid.uuid4(), "firm": a.firm_id, "user": a.user_id}),
                RLS_VIOLATION,
            )
        # moving an own row to another firm
        with conn.begin():
            _set_tenant_sql(conn, a.firm_id)
            _assert_rejected(
                lambda: conn.execute(
                    text("UPDATE cases SET firm_id = :b WHERE id = :id"), {"b": b.firm_id, "id": a.case_id}
                ),
                RLS_VIOLATION,
            )
        # touching the other firm's rows silently affects nothing
        with conn.begin() as tx:
            _set_tenant_sql(conn, a.firm_id)
            updated = conn.execute(text("UPDATE cases SET title = 'pwned' WHERE id = :id"), {"id": b.case_id})
            deleted = conn.execute(text("DELETE FROM documents WHERE firm_id = :b"), {"b": b.firm_id})
            assert (updated.rowcount, deleted.rowcount) == (0, 0)
            tx.rollback()
        # an own-tenant write works (and is rolled back)
        with conn.begin() as tx:
            _set_tenant_sql(conn, a.firm_id)
            conn.execute(insert_case, {"id": uuid.uuid4(), "firm": a.firm_id, "user": a.user_id})
            tx.rollback()


def test_owner_role_is_also_subject_to_rls(rls_env: RlsEnv) -> None:
    with rls_env.owner_engine.connect() as conn:
        assert _ids(conn, "cases") == set()
        conn.rollback()
        with conn.begin():
            _set_tenant_sql(conn, rls_env.firm_b.firm_id)
            assert _ids(conn, "cases") == rls_env.firm_b.rows["cases"]


# --------------------------------------------------------------------------- audit log
def test_audit_events_insert_rules(rls_env: RlsEnv) -> None:
    a, b = rls_env.firm_a, rls_env.firm_b
    insert = text(
        "INSERT INTO audit_events (id, firm_id, action, created_at) VALUES (:id, :firm, 'test.event', now())"
    )
    with rls_env.app_engine.connect() as conn:
        with conn.begin() as tx:
            _set_tenant_sql(conn, a.firm_id)
            conn.execute(insert, {"id": uuid.uuid4(), "firm": a.firm_id})  # own firm
            conn.execute(insert, {"id": uuid.uuid4(), "firm": None})  # unknown firm (failed login)
            # visible: own firm only, never the NULL-firm rows
            firms = set(conn.execute(text("SELECT DISTINCT firm_id FROM audit_events")).scalars())
            assert firms == {a.firm_id}
            tx.rollback()
        with conn.begin():
            _set_tenant_sql(conn, a.firm_id)
            _assert_rejected(
                lambda: conn.execute(insert, {"id": uuid.uuid4(), "firm": b.firm_id}), RLS_VIOLATION
            )
        # Pre-authentication paths (login, invitation acceptance, CLI) have no tenant yet.
        with conn.begin() as tx:
            conn.execute(insert, {"id": uuid.uuid4(), "firm": b.firm_id})
            conn.execute(insert, {"id": uuid.uuid4(), "firm": None})
            assert _ids(conn, "audit_events") == set()  # ... but cannot read anything back
            tx.rollback()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_events SET action = 'tampered'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events",
    ],
)
def test_audit_events_are_append_only_for_the_app_role(rls_env: RlsEnv, statement: str) -> None:
    with rls_env.app_engine.connect() as conn, conn.begin():
        _set_tenant_sql(conn, rls_env.firm_a.firm_id)
        _assert_rejected(lambda: conn.execute(text(statement)), "permission denied")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_events SET action = 'tampered'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events",
    ],
)
def test_audit_events_are_append_only_even_for_the_owner(rls_env: RlsEnv, statement: str) -> None:
    with rls_env.owner_engine.connect() as conn, conn.begin():
        _set_tenant_sql(conn, rls_env.firm_a.firm_id)
        _assert_rejected(lambda: conn.execute(text(statement)), "append-only")


# --------------------------------------------------------------------------- privileges
@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        ("CREATE TABLE evil (id int)", "permission denied"),
        ("ALTER TABLE cases DISABLE ROW LEVEL SECURITY", "must be owner"),
        ("DROP POLICY tenant_isolation ON cases", "must be owner"),
        ("SELECT * FROM alembic_version", "permission denied"),
        ("TRUNCATE cases", "permission denied"),
        ("CREATE TEMP TABLE scratch (id int)", "permission denied"),
    ],
)
def test_app_role_has_no_ddl_or_bypass_privileges(rls_env: RlsEnv, statement: str, fragment: str) -> None:
    with rls_env.app_engine.connect() as conn, conn.begin():
        _assert_rejected(lambda: conn.execute(text(statement)), fragment)


def test_app_role_cannot_assume_the_owner_role(rls_env: RlsEnv) -> None:
    with rls_env.app_engine.connect() as conn, conn.begin():
        _assert_rejected(lambda: conn.execute(text(f'SET ROLE "{rls_env.owner.name}"')), "permission denied")


def _fts_query(profile: str, firm: SeededFirm | None) -> Any:
    """The search service's statement for ``profile``'s query: scoped to ``firm``'s case, or unscoped."""
    languages, query, _ = SEARCH_PROFILES[profile]
    statement = search_statement(
        query,
        languages,
        firm_id=firm.firm_id if firm is not None else None,
        case_id=firm.case_id if firm is not None else None,
    )
    assert statement is not None
    return statement


def _expected_chunks(profile: str, *firms: SeededFirm) -> set[uuid.UUID]:
    _, _, languages = SEARCH_PROFILES[profile]
    return {chunk for firm in firms for language in languages for chunk in firm.chunks_by_language[language]}


def _plan(conn: Connection, query: Any) -> str:
    compiled = query.compile(conn)
    conn.execute(text("SET LOCAL enable_seqscan = off"))
    return "\n".join(conn.exec_driver_sql(f"EXPLAIN {compiled}", dict(compiled.params)).scalars())


def _generic_plan(conn: Connection, query: Any) -> str:
    """``EXPLAIN (GENERIC_PLAN)`` (PostgreSQL 16+): the plan without parameter values, as a prepared statement
    gets it after psycopg's automatic prepare. Literal SQL predicates still prove the partial indexes then."""
    names: list[str] = []

    def positional(match: re.Match[str]) -> str:
        if match.group(1) not in names:
            names.append(match.group(1))
        return f"${names.index(match.group(1)) + 1}"

    sql = re.sub(r"%\((\w+)\)s", positional, str(query.compile(conn)))
    conn.execute(text("SET LOCAL enable_seqscan = off"))
    return "\n".join(conn.exec_driver_sql(f"EXPLAIN (GENERIC_PLAN) {sql}").scalars())


def _uses_index(plan: str, index: str) -> bool:
    return re.search(rf"\b{index}\b", plan) is not None  # ix_chunks_fts must not match ix_chunks_fts_en


@pytest.mark.parametrize("profile", sorted(SEARCH_PROFILES))
def test_fts_search_under_rls_uses_an_index(rls_env: RlsEnv, profile: str) -> None:
    """Search works under RLS for every search profile and never needs a sequential scan.

    The GIN expression indexes (``ix_chunks_fts`` and the partial ``ix_chunks_fts_en``/``_deva``) are usable
    only where RLS does not apply: ``@@`` (``ts_match_vq``) is not LEAKPROOF, so PostgreSQL will not evaluate
    it inside an index scan ahead of the policy qual. Case-scoped search (the only kind the API offers) is
    served by a btree index on the scope (``uuid_eq`` is leakproof): ``ix_chunks_case_id``, or
    ``ix_chunks_firm_id`` since the service's statement filters on both (the planner picks either on these
    few rows), with the language predicate and the text match as a filter.
    """
    a, b = rls_env.firm_a, rls_env.firm_b
    with rls_env.app_engine.connect() as conn, conn.begin():
        _set_tenant_sql(conn, a.firm_id)
        assert {row.id for row in conn.execute(_fts_query(profile, a))} == _expected_chunks(profile, a)
        assert list(conn.execute(_fts_query(profile, b))) == []  # the other firm's case: invisible
        plan = _plan(conn, _fts_query(profile, a))
    assert "Seq Scan" not in plan, plan
    assert re.search(
        r"Index Scan (?:using|on) ix_chunks_(?:case_id|firm_id) on chunks|"
        r"Bitmap Index Scan on ix_chunks_(?:case_id|firm_id)\b",
        plan,
    ), plan
    assert not any(_uses_index(plan, index) for index in FTS_INDEX_OF.values()), plan

    leak = rls_env.app_engine.connect()
    try:
        assert (
            leak.execute(text("SELECT proleakproof FROM pg_proc WHERE proname = 'ts_match_vq'")).scalar_one()
            is False
        )  # documents WHY the GIN index is bypassed under RLS
    finally:
        leak.close()


@pytest.mark.parametrize("profile", sorted(SEARCH_PROFILES))
def test_search_across_cases_under_rls_finds_the_member_cases_of_the_tenant_only(
    rls_env: RlsEnv, profile: str
) -> None:
    """``GET /api/search`` (FU-35): the statement over the user's member cases finds the chunks of the
    tenant's case of each profile; another firm's user and firm ids find nothing under this tenant (the
    application's firm filter and RLS both)."""
    languages, query, _ = SEARCH_PROFILES[profile]
    a, b = rls_env.firm_a, rls_env.firm_b
    with rls_env.app_engine.connect() as conn, conn.begin():
        _set_tenant_sql(conn, a.firm_id)
        statement = search_all_statement(query, languages, firm_id=a.firm_id, user_id=a.user_id)
        assert statement is not None
        rows = list(conn.execute(statement))
        assert {row.id for row in rows} == _expected_chunks(profile, a)
        assert {row.case_id for row in rows} == {a.case_id}
        other = search_all_statement(query, languages, firm_id=b.firm_id, user_id=b.user_id)
        assert list(conn.execute(other)) == []


@pytest.mark.parametrize("profile", sorted(SEARCH_PROFILES))
def test_fts_gin_index_serves_queries_outside_rls(rls_env: RlsEnv, profile: str) -> None:
    """Outside RLS each profile's query is served by its own GIN index (:data:`FTS_INDEX_OF`).

    Checked on the statement the search service compiles, also once psycopg has prepared it (after 5
    executions) and in the generic plan, where only the literal language predicates can prove the partial
    indexes. The hungarian and english statements OR the Snowball match with the prefix arm on the simple
    vector (2026-10-27), so they reach the chunks through a ``BitmapOr`` of their own index and
    ``ix_chunks_fts_simple``. (On these few rows the planner may prefer a nested loop from ``documents``, so
    nested loops are switched off, as for the mixed-language statement.)
    """
    statement = _fts_query(profile, None)
    with rls_env.admin_engine.connect() as conn, conn.begin():  # superuser: RLS does not apply
        results = [{row.id for row in conn.execute(statement)} for _ in range(6)]
        prepared = conn.execute(
            text("SELECT count(*) FROM pg_prepared_statements WHERE statement LIKE :pattern"),
            {"pattern": "%to_tsvector%"},
        ).scalar_one()
        conn.execute(text("SET LOCAL enable_nestloop = off"))
        plan = _plan(conn, statement)
        generic = _generic_plan(conn, statement)
    assert all(found == results[0] for found in results)
    assert _expected_chunks(profile, rls_env.firm_a, rls_env.firm_b) <= results[0]
    assert prepared >= 1  # psycopg's automatic prepare kicked in
    assert _uses_index(plan, FTS_INDEX_OF[profile]), plan
    assert _uses_index(generic, FTS_INDEX_OF[profile]), generic
    if profile != "deva":
        assert _uses_index(plan, "ix_chunks_fts_simple") and "Seq Scan" not in plan, plan
        assert _uses_index(generic, "ix_chunks_fts_simple"), generic


@pytest.mark.parametrize(
    ("profile", "query"),
    [("hungarian", "vállalkozási díj -९९९९"), ("english", "dishonoured ००४५१२")],
)
def test_fts_gin_index_serves_a_devanagari_digit_query_outside_rls(
    rls_env: RlsEnv, profile: str, query: str
) -> None:
    """A query with Devanagari digits matches ``websearch_to_tsquery(q) || websearch_to_tsquery(q_latin)``
    in the Hungarian and English branches (2026-10-26). That is still a constant ``tsquery``, so the
    unchanged GIN expression index serves it, also in the generic plan: no migration was needed. (On these
    few rows the planner may prefer a nested loop from ``documents``, so nested loops are switched off, as
    for the mixed-language statement.)"""
    languages, _, _ = SEARCH_PROFILES[profile]
    statement = search_statement(query, languages, firm_id=None, case_id=None)
    assert statement is not None
    with rls_env.admin_engine.connect() as conn, conn.begin():
        assert " || websearch_to_tsquery(" in str(statement.compile(conn))
        found = {row.id for row in conn.execute(statement)}
        conn.execute(text("SET LOCAL enable_nestloop = off"))
        plan = _plan(conn, statement)
        generic = _generic_plan(conn, statement)
    assert _expected_chunks(profile, rls_env.firm_a, rls_env.firm_b) <= found
    assert _uses_index(plan, FTS_INDEX_OF[profile]), plan
    assert _uses_index(generic, FTS_INDEX_OF[profile]), generic


def test_bound_language_predicate_would_lose_the_partial_index(rls_env: RlsEnv) -> None:
    """Negative control (critic A-N1): the same English arm with the language as a bound parameter cannot use
    ``ix_chunks_fts_en`` in a generic plan, because ``language = $1`` does not prove ``language = 'en'``."""
    config = literal_column("'english'::regconfig")  # as in the service; only the language is bound
    vector = func.to_tsvector(config, Chunk.text)
    bound = select(Chunk.id).where(
        Chunk.language == "en", vector.op("@@")(func.websearch_to_tsquery(config, "dishonoured"))
    )
    with rls_env.admin_engine.connect() as conn, conn.begin():
        literal = _generic_plan(conn, _fts_query("english", None))
        plan = _generic_plan(conn, bound)
    assert _uses_index(literal, "ix_chunks_fts_en"), literal
    assert not _uses_index(plan, "ix_chunks_fts_en"), plan


def test_fts_mixed_language_statement_is_index_served_outside_rls(rls_env: RlsEnv) -> None:
    """Each OR branch is indexable on its own (``language = 'en'`` proves ``ix_chunks_fts_en``, ``language IN
    ('hi', 'mr')`` proves ``ix_chunks_fts_deva``), so a case with every language needs no sequential scan.

    On these few rows the planner prefers a nested loop from ``documents``; with nested loops switched off it
    must reach the chunks through a ``BitmapOr`` of the three GIN indexes, in the generic plan too.
    """
    statement = search_statement(
        "vállalkozási or dishonoured or ००४५१२", {"hu", "en", "hi", "mr"}, firm_id=None, case_id=None
    )
    with rls_env.admin_engine.connect() as conn, conn.begin():
        found = {row.id for row in conn.execute(statement)}
        plan = _generic_plan(conn, statement)
        conn.execute(text("SET LOCAL enable_nestloop = off"))
        bitmap_or = _generic_plan(conn, statement)
    every_language = {
        chunk
        for firm in (rls_env.firm_a, rls_env.firm_b)
        for chunks in firm.chunks_by_language.values()
        for chunk in chunks
    }
    assert every_language <= found
    assert "Seq Scan" not in plan, plan
    assert "BitmapOr" in bitmap_or and "Seq Scan" not in bitmap_or, bitmap_or
    assert all(_uses_index(bitmap_or, index) for index in FTS_INDEX_OF.values()), bitmap_or


def test_simple_parser_keeps_devanagari_words_whole(rls_env: RlsEnv) -> None:
    """The arbiter for the database locale (design Q2): the ``simple`` parser keeps virama, nukta and matra
    words whole and treats the danda as a blank; the search fold turns Devanagari digits into ASCII ones."""
    value = unicodedata.normalize("NFC", "न्यायालयात धारा १३८ नहीं। क़ानून")
    fold = (
        f"translate(:value, {sql_unicode_literal(SEARCH_FOLD_FROM)}, {sql_unicode_literal(SEARCH_FOLD_TO)})"
    )
    with rls_env.app_engine.connect() as conn:
        tokens = conn.execute(
            text("SELECT token FROM ts_debug('simple', :value) WHERE alias <> 'blank'"), {"value": value}
        ).scalars()
        folded = conn.execute(
            text(f"SELECT tsvector_to_array(to_tsvector('simple', {fold}))"), {"value": value}
        ).scalar_one()
    assert list(tokens) == ["न्यायालयात", "धारा", "१३८", "नहीं", "क़ानून"]
    assert set(folded) == {"न्यायालयात", "धारा", "138", "नहीं", "कानून"}


# --------------------------------------------------------------------------- the application's hook
def test_db_after_begin_hook_scopes_every_transaction(rls_env: RlsEnv, tmp_path: Path) -> None:
    settings = build_test_settings(
        tmp_path, database_url=rls_env.app_url.render_as_string(hide_password=False)
    )
    engine = make_engine(settings)
    factory = make_session_factory(engine)
    a = rls_env.firm_a
    try:
        with factory() as db:
            db.info["firm_id"] = str(a.firm_id)  # what get_auth()/set_tenant() store
            assert set(db.scalars(select(Case.id))) == a.rows["cases"]
            assert db.scalar(text("SELECT current_setting('app.firm_id', true)")) == str(a.firm_id)
            db.commit()
            # a NEW transaction on the same session is scoped again by the after_begin hook
            assert set(db.scalars(select(Document.id))) == a.rows["documents"]
            db.rollback()
            set_tenant(db, None)
            assert list(db.scalars(select(Case.id))) == []
        with factory() as db:
            set_tenant(db, rls_env.firm_b.firm_id)
            assert set(db.scalars(select(AuditEvent.id))) == rls_env.firm_b.rows["audit_events"]
    finally:
        engine.dispose()


def test_tenant_setting_does_not_leak_through_the_connection_pool(rls_env: RlsEnv) -> None:
    engine = create_engine(rls_env.app_url, poolclass=QueuePool, pool_size=1, max_overflow=0)
    factory = make_session_factory(engine)
    try:
        with factory() as first:
            set_tenant(first, rls_env.firm_a.firm_id)
            assert first.scalars(select(Case.id)).all()
            first.commit()
        with factory() as second:  # same physical connection, no tenant
            backend_pids = {second.scalar(text("SELECT pg_backend_pid()"))}
            assert second.scalar(text("SELECT NULLIF(current_setting('app.firm_id', true), '')")) is None
            assert second.scalars(select(Case.id)).all() == []
        with factory() as third:
            backend_pids.add(third.scalar(text("SELECT pg_backend_pid()")))
        assert len(backend_pids) == 1  # the connection really was reused
    finally:
        engine.dispose()


# --------------------------------------------------------------------------- end to end
def _docx_bytes(*paragraphs: str) -> bytes:
    document = docx.Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _login(client: ApiClient, email: str) -> None:
    response = client.post("/api/auth/login", json={"email": email, "password": ADMIN_PASSWORD})
    assert response.status_code == 200, response.text


def test_api_and_worker_flow_on_rls_database(rls_env: RlsEnv, tmp_path: Path) -> None:
    """The real application, connected as the application role, works end to end with RLS enforced."""
    settings = build_test_settings(
        tmp_path, database_url=rls_env.app_url.render_as_string(hide_password=False)
    )
    override_settings(settings)
    app = create_app(settings)
    factory: sessionmaker[Session] = app.state.session_factory
    try:
        # CLI bootstrap as the app role: firm + user + audit row written before any tenant exists.
        firm_c, admin_c = cli.create_admin(
            factory,
            firm_name="Kovács RLS Iroda",
            firm_slug=f"kovacs-rls-{uuid.uuid4().hex[:6]}",
            email=f"admin-{uuid.uuid4().hex[:6]}@kovacs-rls.example.hu",
            full_name="Dr. Kovács Anna",
            password=ADMIN_PASSWORD,
        )
        firm_d, admin_d = cli.create_admin(
            factory,
            firm_name="Horváth RLS Kft.",
            firm_slug=f"horvath-rls-{uuid.uuid4().hex[:6]}",
            email=f"admin-{uuid.uuid4().hex[:6]}@horvath-rls.example.hu",
            full_name="Horváth Béla",
            password=ADMIN_PASSWORD,
        )

        client = ApiClient(app)
        # failed login for an unknown address -> NULL-firm audit row, inserted without a tenant
        bad = client.post("/api/auth/login", json={"email": "nobody@example.hu", "password": "x" * 12})
        assert bad.status_code == 401
        _login(client, admin_c.email)  # success audit row for firm C, inserted without a tenant
        for kind, key in (("case_type", "polgari"), ("procedural_stage", "elsofoku")):
            response = client.post(
                "/api/admin/taxonomy", json={"kind": kind, "key": key, "label_hu": key, "label_en": key}
            )
            assert response.status_code == 201, response.text
        response = client.post(
            "/api/cases",
            json={"title": "Vállalkozási díj", "case_type": "polgari", "procedural_stage": "elsofoku"},
        )
        assert response.status_code == 201, response.text
        case_id = response.json()["id"]
        upload = client.post(
            f"/api/cases/{case_id}/documents",
            files={
                "file": (
                    "szerzodes.docx",
                    _docx_bytes(
                        "A vállalkozási díj összege bruttó 61 595 000 Ft.",
                        "A Megrendelő a díjat nem fizette meg.",
                    ),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert upload.status_code == 201, upload.text
        document_id = upload.json()["id"]

        # Worker path: claim across firms (jobs has no RLS), run the handler scoped to the job's firm.
        assert run_jobs(app) >= 1
        detail = client.get(f"/api/documents/{document_id}")
        assert detail.status_code == 200
        assert detail.json()["status"] == "ready", detail.json()

        hits = client.get(f"/api/cases/{case_id}/search", params={"q": "vállalkozási díj"})
        assert hits.status_code == 200
        assert hits.json()["items"], hits.json()

        audit = client.get("/api/admin/audit", params={"limit": 200})
        assert audit.status_code == 200
        actions = {item["action"] for item in audit.json()["items"]}
        assert {"user.created", "auth.login.success", "case.created", "document.uploaded"} <= actions
        assert "auth.login.failure" not in actions  # the NULL-firm row is invisible to every tenant

        # The other firm sees none of it.
        other = ApiClient(app)
        _login(other, admin_d.email)
        assert other.get(f"/api/cases/{case_id}").status_code == 404
        assert other.get(f"/api/documents/{document_id}").status_code == 404
        assert other.get("/api/cases").json()["total"] == 0
        other_actions = {item["action"] for item in other.get("/api/admin/audit").json()["items"]}
        assert "case.created" not in other_actions

        # Worker housekeeping touches only RLS-exempt tables and works as the app role.
        assert set(run_maintenance(factory)) == {"rate_limit_buckets", "sessions"}

        # Ground truth from the database, per firm.
        with factory() as db:
            set_tenant(db, firm_c.id)
            assert db.scalar(select(func.count()).select_from(Document)) == 1
            set_tenant(db, firm_d.id)
            db.rollback()
            assert db.scalar(select(func.count()).select_from(Document)) == 0
        client.close()
        other.close()
    finally:
        app.state.engine.dispose()
        override_settings(None)


def test_api_rejects_cross_tenant_write_even_if_app_filter_were_missing(rls_env: RlsEnv) -> None:
    """Defence in depth: an ORM write for another firm in a tenant-scoped session fails in the database."""
    factory = make_session_factory(rls_env.app_engine)
    with factory() as db:
        set_tenant(db, rls_env.firm_a.firm_id)
        db.add(
            Case(
                id=uuid.uuid4(),
                firm_id=rls_env.firm_b.firm_id,
                title="cross-tenant",
                case_type="polgari",
                procedural_stage="elsofoku",
                created_by_id=rls_env.firm_b.user_id,
            )
        )
        with pytest.raises(ProgrammingError) as info:
            db.flush()
        assert RLS_VIOLATION in str(info.value.orig)
        db.rollback()


def test_ai_available_reads_the_firms_own_usage_under_rls(rls_env: RlsEnv, tmp_path: Path) -> None:
    """``firm.ai_available`` (FU-1) adds up the firm's AI usage as the application role.

    The sign-in response is built before any auth dependency has set the tenant; unscoped, RLS would hide
    every usage row and the flag would wrongly say that AI is available.
    """
    settings = build_test_settings(
        tmp_path, database_url=rls_env.app_url.render_as_string(hide_password=False)
    )
    override_settings(settings)
    app = create_app(settings)
    factory: sessionmaker[Session] = app.state.session_factory
    try:
        admins: dict[str, tuple[Firm, User]] = {}
        for label in ("used", "other"):
            admins[label] = cli.create_admin(
                factory,
                firm_name=f"Budget RLS Iroda {label}",
                firm_slug=f"budget-rls-{label}-{uuid.uuid4().hex[:6]}",
                email=f"admin-{uuid.uuid4().hex[:6]}@budget-rls.example.hu",
                full_name=f"Dr. Budget {label}",
                password=ADMIN_PASSWORD,
            )
        for label, (firm, admin) in admins.items():
            setup = ApiClient(app)
            _login(setup, admin.email)
            response = setup.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 1})
            assert response.status_code == 200, response.text
            setup.close()
            with factory() as db:
                set_tenant(db, firm.id)
                # The used firm reaches its US$ 1 budget, the other one stays below it.
                cost = "1.00" if label == "used" else "0.40"
                make_usage(db, firm, created_at=timeutils.utcnow(), cost=cost)

        for label, expected in (("used", False), ("other", True)):
            client = ApiClient(app)
            response = client.post(
                "/api/auth/login", json={"email": admins[label][1].email, "password": ADMIN_PASSWORD}
            )
            assert response.status_code == 200, response.text
            assert response.json()["user"]["firm"]["ai_available"] is expected
            assert client.get("/api/auth/me").json()["firm"]["ai_available"] is expected
            client.close()
    finally:
        app.state.engine.dispose()
        override_settings(None)


# --------------------------------------------------------------------------- expire-invitation (testing aid)
def test_cli_expire_invitation_runs_as_the_app_role(rls_env: RlsEnv, tmp_path: Path) -> None:
    """``expire-invitation`` connected as the application role (as ``docker compose exec api`` runs it):
    the invitation (no RLS) expires, and its audit row is written in the invitation's firm, visible only
    there."""
    settings = build_test_settings(
        tmp_path, database_url=rls_env.app_url.render_as_string(hide_password=False)
    )
    a, b = rls_env.firm_a, rls_env.firm_b
    factory = make_session_factory(rls_env.app_engine)
    with factory() as db:
        firm = db.get(Firm, a.firm_id)
        assert firm is not None
        email = f"invitee-{uuid.uuid4().hex[:8]}@rls.example.hu"
        invitation, token = make_invitation(db, firm, email=email)
        slug = firm.slug

    def run(*args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(["expire-invitation", *args], settings=settings, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    code, out, err = run("--firm-slug", slug, "--email", email)
    assert code == 0, err
    assert f"Expired invitation {invitation.id} for {email} in firm {slug}" in out
    assert token not in out + err
    with factory() as db:
        stored = db.get(Invitation, invitation.id)
        assert stored is not None and timeutils.ensure_utc(stored.expires_at) <= timeutils.utcnow()
        assert stored.accepted_at is None and stored.revoked_at is None
        expired = select(AuditEvent).where(
            AuditEvent.action == "invitation.expired", AuditEvent.target_id == str(invitation.id)
        )
        assert db.scalars(expired).all() == []  # no tenant: no audit row is visible
        set_tenant(db, b.firm_id)
        assert db.scalars(expired).all() == []
        db.rollback()
        set_tenant(db, a.firm_id)
        (event,) = db.scalars(expired).all()
        assert (event.firm_id, event.actor_user_id) == (a.firm_id, None)
        assert event.details == {"email": email, "role": "lawyer", "via": "cli"}

    code, out, err = run("--invitation-id", str(invitation.id))
    assert (code, out) == (2, "") and "no pending invitation matches" in err


# --------------------------------------------------------------------------- expire-lock (testing aid, FU-29)
def test_cli_expire_lock_runs_as_the_app_role(rls_env: RlsEnv, tmp_path: Path) -> None:
    """``expire-lock`` connected as the application role: the user's lock (no RLS on ``users``) ends now with
    its failure count kept, and the audit row is written in the user's firm, visible only there."""
    settings = build_test_settings(
        tmp_path, database_url=rls_env.app_url.render_as_string(hide_password=False)
    )
    a, b = rls_env.firm_a, rls_env.firm_b
    factory = make_session_factory(rls_env.app_engine)
    with factory() as db:
        firm = db.get(Firm, a.firm_id)
        assert firm is not None
        user = make_user(db, firm, email=f"locked-{uuid.uuid4().hex[:8]}@rls.example.hu")
        user.failed_login_count = 6
        user.locked_until = timeutils.utcnow() + timedelta(minutes=30)
        db.commit()
        slug, email, user_id = firm.slug, user.email, user.id

    def run(*args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(["expire-lock", *args], settings=settings, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    code, out, err = run("--email", email)
    assert code == 0, err
    assert f"Ended the sign-in lock of {email} in firm {slug}" in out
    assert "failed_login_count 6 kept" in out
    with factory() as db:
        stored = db.get(User, user_id)
        assert stored is not None and stored.locked_until is not None
        assert timeutils.ensure_utc(stored.locked_until) <= timeutils.utcnow()
        assert stored.failed_login_count == 6
        ended = select(AuditEvent).where(
            AuditEvent.action == "user.lock_expired", AuditEvent.target_id == str(user_id)
        )
        assert db.scalars(ended).all() == []  # no tenant: no audit row is visible
        set_tenant(db, b.firm_id)
        assert db.scalars(ended).all() == []
        db.rollback()
        set_tenant(db, a.firm_id)
        (event,) = db.scalars(ended).all()
        assert (event.firm_id, event.actor_user_id) == (a.firm_id, None)
        assert event.details == {"failed_count": 6, "via": "cli"}

    code, out, err = run("--email", email)
    assert (code, out) == (2, "") and "the account is not locked" in err


# --------------------------------------------------------------------------- permanent template delete
FK_VIOLATION = "violates foreign key constraint"


def test_template_permanent_delete_as_the_app_role(rls_env: RlsEnv, tmp_path: Path) -> None:
    """The permanent delete of a template (FU-25) as the application role.

    In the database: the grants allow ``DELETE`` on ``templates``, RLS hides another firm's template (the
    delete affects nothing), an own unused template can be deleted, and the foreign key ``drafts.template_id``
    refuses the delete of a template a draft refers to. Through the API: an unused template is deleted and
    audited, one a draft uses gets ``409 template_in_use``, another firm's admin gets ``404``.
    """
    a, b = rls_env.firm_a, rls_env.firm_b
    (a_template,) = a.rows["templates"]
    (b_template,) = b.rows["templates"]
    delete = text("DELETE FROM templates WHERE id = :id")
    with rls_env.app_engine.connect() as conn:
        privilege = text("SELECT has_table_privilege(current_user, 'templates', 'DELETE')")
        assert conn.execute(privilege).scalar() is True
        conn.rollback()
        with conn.begin() as tx:
            _set_tenant_sql(conn, a.firm_id)
            assert conn.execute(delete, {"id": b_template}).rowcount == 0  # invisible under RLS
            spare = uuid.uuid4()
            conn.execute(
                text(
                    "INSERT INTO templates (id, firm_id, name, language, sections, is_active, "
                    "is_starter, version, created_at, updated_at) VALUES (:id, :firm, 'Tartalék', 'hu', "
                    "'[]', true, false, 1, now(), now())"
                ),
                {"id": spare, "firm": a.firm_id},
            )
            assert conn.execute(delete, {"id": spare}).rowcount == 1  # an own unused template
            tx.rollback()
        with conn.begin():
            _set_tenant_sql(conn, a.firm_id)
            _assert_rejected(lambda: conn.execute(delete, {"id": a_template}), FK_VIOLATION)
        with conn.begin():
            _set_tenant_sql(conn, b.firm_id)
            assert b_template in _ids(conn, "templates")
            _set_tenant_sql(conn, a.firm_id)
            assert a_template in _ids(conn, "templates")

    settings = build_test_settings(
        tmp_path, database_url=rls_env.app_url.render_as_string(hide_password=False)
    )
    override_settings(settings)
    app = create_app(settings)
    factory: sessionmaker[Session] = app.state.session_factory
    try:
        firm_c, admin_c = cli.create_admin(
            factory,
            firm_name="Sablon RLS Iroda",
            firm_slug=f"sablon-rls-{uuid.uuid4().hex[:6]}",
            email=f"admin-{uuid.uuid4().hex[:6]}@sablon-rls.example.hu",
            full_name="Dr. Sablon Sára",
            password=ADMIN_PASSWORD,
        )
        _, admin_d = cli.create_admin(
            factory,
            firm_name="Másik RLS Iroda",
            firm_slug=f"masik-rls-{uuid.uuid4().hex[:6]}",
            email=f"admin-{uuid.uuid4().hex[:6]}@masik-rls.example.hu",
            full_name="Dr. Másik Márton",
            password=ADMIN_PASSWORD,
        )
        client = ApiClient(app)
        _login(client, admin_c.email)
        section = {"key": "fejlec", "title": "Fejléc", "kind": "fixed", "fixed_text": "{{firm.name}}"}
        ids: list[str] = []
        for name in ("Nem használt sablon", "Használt sablon"):
            response = client.post("/api/templates", json={"name": name, "sections": [section]})
            assert response.status_code == 201, response.text
            ids.append(response.json()["id"])
        unused, used = ids
        with factory() as db:
            set_tenant(db, firm_c.id)
            case = Case(
                id=uuid.uuid4(),
                firm_id=firm_c.id,
                title="Ügy sablonnal",
                case_type="polgari",
                procedural_stage="elsofoku",
                created_by_id=admin_c.id,
            )
            db.add(case)
            db.flush()
            db.add(
                Draft(
                    id=uuid.uuid4(),
                    firm_id=firm_c.id,
                    case_id=case.id,
                    template_id=uuid.UUID(used),
                    template_version=1,
                    title="Tervezet",
                    created_by_id=admin_c.id,
                )
            )
            db.commit()
        assert client.get(f"/api/templates/{used}").json()["draft_count"] == 1

        other = ApiClient(app)
        _login(other, admin_d.email)
        for template_id in (unused, used):
            refused = other.delete(f"/api/templates/{template_id}", params={"permanent": "true"})
            assert refused.status_code == 404
            assert other.get(f"/api/templates/{template_id}").status_code == 404

        refused = client.delete(f"/api/templates/{used}", params={"permanent": "true"})
        assert refused.status_code == 409, refused.text
        assert refused.json()["error"]["code"] == "template_in_use"
        assert client.get(f"/api/templates/{used}").status_code == 200

        deleted = client.delete(f"/api/templates/{unused}", params={"permanent": "true"})
        assert deleted.status_code == 204, deleted.text
        assert client.get(f"/api/templates/{unused}").status_code == 404
        audit = client.get("/api/admin/audit", params={"action": "template.deleted"}).json()["items"]
        assert [(item["target_id"], item["details"]["name"]) for item in audit] == [
            (unused, "Nem használt sablon")
        ]
        assert other.get("/api/admin/audit", params={"action": "template."}).json()["items"] == []
        with factory() as db:
            set_tenant(db, firm_c.id)
            remaining = set(db.scalars(select(Template.id).where(Template.firm_id == firm_c.id)))
            assert remaining == {uuid.UUID(used)}
        client.close()
        other.close()
    finally:
        app.state.engine.dispose()
        override_settings(None)


def _wait_for_a_lock_wait(rls_env: RlsEnv, worker: threading.Thread, timeout_s: float = 20.0) -> bool:
    """Wait until a session of the test database waits for a lock (``True``) or ``worker`` ends (``False``).

    Every check runs in a transaction of its own: ``pg_stat_activity`` is read once per transaction.
    """
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    deadline = time.monotonic() + timeout_s
    with rls_env.admin_engine.connect() as conn:
        while worker.is_alive() and time.monotonic() < deadline:
            seen = conn.execute(waiting).scalar_one()
            conn.rollback()
            if seen:
                return True
            time.sleep(0.05)
    return False


def test_template_permanent_delete_races_as_the_app_role(rls_env: RlsEnv, tmp_path: Path) -> None:
    """Requests that run while another transaction deletes the template for good (FU-25), on PostgreSQL.

    The other transaction (standing in for a concurrent permanent delete) has deleted the template but not
    committed yet; the request waits for its row lock. Once it commits, a second permanent delete answers
    ``404`` and audits nothing (its ``DELETE`` finds no row), and a draft started from the template answers
    ``422 invalid_template`` (the foreign key ``drafts.template_id`` refuses it) instead of a 500.
    """
    settings = build_test_settings(
        tmp_path, database_url=rls_env.app_url.render_as_string(hide_password=False)
    )
    override_settings(settings)
    app = create_app(settings)
    factory: sessionmaker[Session] = app.state.session_factory
    try:
        firm, admin = cli.create_admin(
            factory,
            firm_name="Verseny RLS Iroda",
            firm_slug=f"verseny-rls-{uuid.uuid4().hex[:6]}",
            email=f"admin-{uuid.uuid4().hex[:6]}@verseny-rls.example.hu",
            full_name="Dr. Verseny Vera",
            password=ADMIN_PASSWORD,
        )
        client = ApiClient(app)
        _login(client, admin.email)
        section = {"key": "fejlec", "title": "Fejléc", "kind": "fixed", "fixed_text": "{{firm.name}}"}
        ids: list[uuid.UUID] = []
        for name in ("Elsőként törölt sablon", "Tervezet közben törölt sablon"):
            response = client.post("/api/templates", json={"name": name, "sections": [section]})
            assert response.status_code == 201, response.text
            ids.append(uuid.UUID(response.json()["id"]))
        deleted_twice, deleted_under_draft = ids
        case_id = uuid.uuid4()
        with factory() as db:
            set_tenant(db, firm.id)
            db.add(
                Case(
                    id=case_id,
                    firm_id=firm.id,
                    title="Versenyhelyzet",
                    case_type="polgari",
                    procedural_stage="elsofoku",
                    created_by_id=admin.id,
                )
            )
            db.flush()
            db.add_all(
                [
                    CaseMember(firm_id=firm.id, case_id=case_id, user_id=admin.id, role="owner"),
                    Document(
                        id=uuid.uuid4(),
                        firm_id=firm.id,
                        case_id=case_id,
                        filename="szerzodes.pdf",
                        mime_type="application/pdf",
                        size_bytes=10,
                        sha256="1" * 64,
                        storage_key="1" * 32,
                        status="ready",
                        uploaded_by_id=admin.id,
                    ),
                ]
            )
            db.commit()

        def while_deleted_elsewhere(template_id: uuid.UUID, call: Callable[[], Any]) -> Any:
            """Run ``call`` in a thread while another transaction holds an uncommitted delete of the
            template; commit that delete once the request waits for it, and return the response."""
            responses: list[Any] = []
            worker = threading.Thread(target=lambda: responses.append(call()))
            with rls_env.app_engine.connect() as holder, holder.begin():
                _set_tenant_sql(holder, firm.id)
                gone = holder.execute(text("DELETE FROM templates WHERE id = :id"), {"id": template_id})
                assert gone.rowcount == 1
                worker.start()
                assert _wait_for_a_lock_wait(rls_env, worker), "the request did not wait for the delete"
            worker.join(timeout=30)
            assert not worker.is_alive()
            (response,) = responses
            return response

        second = while_deleted_elsewhere(
            deleted_twice,
            lambda: client.delete(f"/api/templates/{deleted_twice}", params={"permanent": "true"}),
        )
        assert second.status_code == 404, second.text
        assert second.json()["error"]["code"] == "not_found"
        audit = client.get("/api/admin/audit", params={"action": "template.deleted"}).json()["items"]
        assert audit == []  # the transaction that deleted it would audit it; the request did not

        draft_body = {"template_id": str(deleted_under_draft)}
        refused = while_deleted_elsewhere(
            deleted_under_draft, lambda: client.post(f"/api/cases/{case_id}/drafts", json=draft_body)
        )
        assert refused.status_code == 422, refused.text
        assert refused.json()["error"]["code"] == "invalid_template"
        assert refused.json()["error"]["details"] == {"fields": {"template_id": ["unknown_template"]}}
        with factory() as db:
            set_tenant(db, firm.id)
            assert db.scalar(select(func.count(Draft.id)).where(Draft.firm_id == firm.id)) == 0
            assert db.scalar(select(func.count(Job.id)).where(Job.firm_id == firm.id)) == 0
            assert set(db.scalars(select(Template.id).where(Template.id.in_(ids)))) == set()
        assert client.get("/api/admin/audit", params={"action": "draft.created"}).json()["items"] == []
        client.close()
    finally:
        app.state.engine.dispose()
        override_settings(None)


def test_hearing_reminders_are_queued_per_firm_as_the_app_role(rls_env: RlsEnv, tmp_path: Path) -> None:
    """The worker's reminder pass (``services/hearing_reminders.py``) as the application role.

    ``firms`` has no RLS, so the pass lists every firm without a tenant; it then claims and queues the
    hearings of each India firm under that firm's tenant. Hungarian firms (A and B) are left alone, and a
    second pass queues nothing (the claim is ``reminder_queued_at``).
    """
    from verdictum.services.hearing_reminders import HEARING_REMINDER_JOB, queue_due_reminders

    settings = build_test_settings(
        tmp_path,
        database_url=rls_env.app_url.render_as_string(hide_password=False),
        smtp_host="mail.example.invalid",
        smtp_from="verdictum@example.invalid",
    )
    engine = make_engine(settings)
    factory = make_session_factory(engine)
    tomorrow = date(2026, 11, 17)
    now = datetime(2026, 11, 16, 13, 0, tzinfo=UTC)  # 18:30 in Kolkata
    try:
        with factory() as session:
            firm = Firm(
                id=uuid.uuid4(),
                name="Deshmukh RLS Associates",
                slug=f"deshmukh-rls-{uuid.uuid4().hex[:6]}",
                legal_profile="in",
                default_content_language="en",
            )
            session.add(firm)
            session.commit()
            set_tenant(session, firm.id)
            user = make_user(session, firm, role="lawyer", full_name="Adv. Priya Deshmukh")
            case = Case(
                id=uuid.uuid4(),
                firm_id=firm.id,
                title="Patil v. Kulkarni",
                case_type="civil",
                procedural_stage="evidence",
                content_language="en",
                created_by_id=user.id,
            )
            session.add(case)
            session.flush()
            session.add(
                CaseMember(
                    id=uuid.uuid4(),
                    firm_id=firm.id,
                    case_id=case.id,
                    user_id=user.id,
                    role="owner",
                    in_calendar=True,  # the user's own calendar holds the case (FU-50)
                )
            )
            hearing = Hearing(
                id=uuid.uuid4(),
                firm_id=firm.id,
                case_id=case.id,
                hearing_date=tomorrow,
                created_by_id=user.id,
            )
            session.add(hearing)
            session.commit()
        assert queue_due_reminders(factory, settings, now=now) == 1
        assert queue_due_reminders(factory, settings, now=now) == 0  # claimed once
        with factory() as session:
            set_tenant(session, firm.id)
            stored = session.get(Hearing, hearing.id)
            assert stored is not None and stored.reminder_queued_at is not None
            queued = session.scalars(select(Job).where(Job.kind == HEARING_REMINDER_JOB)).all()
            assert [job.firm_id for job in queued] == [firm.id]
            assert queued[0].payload["hearing_ids"] == [str(hearing.id)]
            # the Hungarian firms' hearings were not touched
            set_tenant(session, rls_env.firm_a.firm_id)
            assert session.scalars(select(Hearing.reminder_queued_at)).all() == [None]
    finally:
        engine.dispose()


def test_morning_hearing_reminders_are_queued_per_firm_as_the_app_role(
    rls_env: RlsEnv, tmp_path: Path
) -> None:
    """The morning pass (FU-51) as the application role: from the firm's own morning hour (here 07:00) it
    claims today's hearings that have not started (``morning_reminder_queued_at``) under the firm's tenant; a
    hearing that has started is left alone, and so are the Hungarian firms."""
    from datetime import time as clock  # ``time`` is the module here

    from verdictum.services.hearing_reminders import HEARING_REMINDER_JOB, queue_due_reminders

    settings = build_test_settings(
        tmp_path,
        database_url=rls_env.app_url.render_as_string(hide_password=False),
        smtp_host="mail.example.invalid",
        smtp_from="verdictum@example.invalid",
    )
    engine = make_engine(settings)
    factory = make_session_factory(engine)
    today = date(2026, 11, 17)
    now = datetime(2026, 11, 17, 2, 0, tzinfo=UTC)  # 07:30 in Kolkata
    try:
        with factory() as session:
            firm = Firm(
                id=uuid.uuid4(),
                name="Joshi RLS Morning Associates",
                slug=f"joshi-rls-{uuid.uuid4().hex[:6]}",
                legal_profile="in",
                default_content_language="en",
                hearing_morning_reminder_hour=7,
            )
            session.add(firm)
            session.commit()
            set_tenant(session, firm.id)
            user = make_user(session, firm, role="lawyer", full_name="Adv. Leela Joshi")
            case = Case(
                id=uuid.uuid4(),
                firm_id=firm.id,
                title="Joshi v. Pawar",
                case_type="civil",
                procedural_stage="evidence",
                content_language="en",
                created_by_id=user.id,
            )
            session.add(case)
            session.flush()
            session.add(
                CaseMember(
                    id=uuid.uuid4(),
                    firm_id=firm.id,
                    case_id=case.id,
                    user_id=user.id,
                    role="owner",
                    in_calendar=True,
                )
            )
            ahead = Hearing(
                id=uuid.uuid4(),
                firm_id=firm.id,
                case_id=case.id,
                hearing_date=today,
                hearing_time=clock(11, 0),
                created_by_id=user.id,
            )
            started = Hearing(
                id=uuid.uuid4(),
                firm_id=firm.id,
                case_id=case.id,
                hearing_date=today,
                hearing_time=clock(7, 0),
                created_by_id=user.id,
            )
            session.add_all([ahead, started])
            session.commit()
        assert queue_due_reminders(factory, settings, now=now) == 1
        assert queue_due_reminders(factory, settings, now=now) == 0  # claimed once
        with factory() as session:
            set_tenant(session, firm.id)
            claimed = session.get(Hearing, ahead.id)
            left = session.get(Hearing, started.id)
            assert claimed is not None and claimed.morning_reminder_queued_at is not None
            assert claimed.reminder_queued_at is None  # the evening claim is its own
            assert left is not None and left.morning_reminder_queued_at is None
            queued = session.scalars(
                select(Job).where(Job.kind == HEARING_REMINDER_JOB, Job.firm_id == firm.id)
            ).all()
            assert [(job.payload["reminder"], job.payload["hearing_ids"]) for job in queued] == [
                ("morning", [str(ahead.id)])
            ]
            set_tenant(session, rls_env.firm_a.firm_id)
            assert session.scalars(select(Hearing.morning_reminder_queued_at)).all() == [None]
    finally:
        engine.dispose()


# --------------------------------------------------------------------------- calendar subscription (FU-48)
def test_the_calendar_feed_finds_its_user_and_serves_only_that_firm_as_the_app_role(
    rls_env: RlsEnv, tmp_path: Path
) -> None:
    """``GET /api/calendar/<token>.ics`` as the application role: no session, so no auth dependency sets the
    tenant. ``users`` has no RLS, so the token's hash finds the user; the endpoint then scopes the session to
    the user's firm, so their hearings are found (unscoped, RLS would hide them and the feed would be empty)
    and no other firm's hearing can appear."""
    from verdictum.services import hearing_feed

    settings = build_test_settings(
        tmp_path, database_url=rls_env.app_url.render_as_string(hide_password=False)
    )
    override_settings(settings)
    app = create_app(settings)
    factory: sessionmaker[Session] = app.state.session_factory
    day = timeutils.utcnow().date() + timedelta(days=30)
    try:
        with factory() as session:
            firm = Firm(
                id=uuid.uuid4(),
                name="Kale RLS Associates",
                slug=f"kale-rls-{uuid.uuid4().hex[:6]}",
                legal_profile="in",
                default_content_language="en",
            )
            session.add(firm)
            session.commit()
            set_tenant(session, firm.id)
            user = make_user(session, firm, role="lawyer", full_name="Adv. Neha Kale")
            case = Case(
                id=uuid.uuid4(),
                firm_id=firm.id,
                title="Kale v. Shirke Feed Case",
                case_type="civil",
                procedural_stage="evidence",
                content_language="en",
                created_by_id=user.id,
            )
            session.add(case)
            session.flush()
            session.add(
                CaseMember(
                    id=uuid.uuid4(),
                    firm_id=firm.id,
                    case_id=case.id,
                    user_id=user.id,
                    role="owner",
                    in_calendar=True,  # the user's own calendar holds the case (FU-50)
                )
            )
            session.add(
                Hearing(
                    id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, hearing_date=day, created_by_id=user.id
                )
            )
            token, _created = hearing_feed.create_feed(session, user=user)
            session.commit()
        client = ApiClient(app)  # no sign-in, no cookies
        response = client.get(f"/api/calendar/{token}.ics")
        assert response.status_code == 200, response.text
        assert response.text.count("BEGIN:VEVENT") == 1
        assert "Kale v. Shirke Feed Case" in response.text
        assert client.get(f"/api/calendar/{token[:-1]}x.ics").status_code == 404
        client.close()
        with factory() as session:
            stored = session.get(User, user.id)
            assert stored is not None and stored.calendar_feed_used_at is not None
            set_tenant(session, firm.id)
            assert session.scalars(select(AuditEvent.action).where(AuditEvent.firm_id == firm.id)).all() == [
                "hearing.feed_created"
            ]
    finally:
        app.state.engine.dispose()
        override_settings(None)


# --------------------------------------------------------------------------- queue-hearing-reminders (FU-45)
def test_cli_queue_hearing_reminders_runs_as_the_app_role(rls_env: RlsEnv, tmp_path: Path) -> None:
    """The testing aid ``queue-hearing-reminders`` connected as the application role: it finds the firm
    (``firms`` has no RLS), then claims and queues tomorrow's hearings under that firm's tenant, whatever the
    hour; the Hungarian firms (A and B) are refused and their hearings left alone."""
    from zoneinfo import ZoneInfo

    from verdictum.services.hearing_reminders import HEARING_REMINDER_JOB

    settings = build_test_settings(
        tmp_path,
        database_url=rls_env.app_url.render_as_string(hide_password=False),
        smtp_host="mail.example.invalid",
        smtp_from="verdictum@example.invalid",
    )
    tomorrow = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
    factory = make_session_factory(rls_env.app_engine)
    with factory() as session:
        firm = Firm(
            id=uuid.uuid4(),
            name="Gokhale RLS Associates",
            slug=f"gokhale-rls-{uuid.uuid4().hex[:6]}",
            legal_profile="in",
            default_content_language="en",
        )
        session.add(firm)
        session.commit()
        set_tenant(session, firm.id)
        user = make_user(session, firm, role="lawyer", full_name="Adv. Asha Gokhale")
        case = Case(
            id=uuid.uuid4(),
            firm_id=firm.id,
            title="Gokhale v. Bhide",
            case_type="civil",
            procedural_stage="evidence",
            content_language="en",
            created_by_id=user.id,
        )
        session.add(case)
        session.flush()
        session.add(
            CaseMember(
                id=uuid.uuid4(),
                firm_id=firm.id,
                case_id=case.id,
                user_id=user.id,
                role="owner",
                in_calendar=True,  # the user's own calendar holds the case (FU-50)
            )
        )
        hearing = Hearing(
            id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, hearing_date=tomorrow, created_by_id=user.id
        )
        session.add(hearing)
        session.commit()
        slug, firm_id, hearing_id = firm.slug, firm.id, hearing.id

    def run(firm_slug: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(
            ["queue-hearing-reminders", "--firm-slug", firm_slug], settings=settings, stdout=out, stderr=err
        )
        return code, out.getvalue(), err.getvalue()

    code, out, err = run(slug)
    assert code == 0, err
    assert out.startswith(f"Queued the reminders of 1 hearing(s) on {tomorrow.isoformat()} in firm {slug}")
    with factory() as session:
        set_tenant(session, firm_id)
        stored = session.get(Hearing, hearing_id)
        assert stored is not None and stored.reminder_queued_at is not None
        # ``jobs`` has no RLS: other tests' reminder jobs of other firms share the database
        queued = session.scalars(
            select(Job).where(Job.kind == HEARING_REMINDER_JOB, Job.firm_id == firm_id)
        ).all()
        assert [job.payload["hearing_ids"] for job in queued] == [[str(hearing_id)]]
        set_tenant(session, rls_env.firm_a.firm_id)
        assert session.scalars(select(Hearing.reminder_queued_at)).all() == [None]
    with factory() as session:
        hungarian = session.get(Firm, rls_env.firm_a.firm_id)
        assert hungarian is not None
        hungarian_slug = hungarian.slug
    assert run(hungarian_slug)[0] == 2

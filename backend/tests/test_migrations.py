"""Alembic migrations: schema parity with the ORM, PostgreSQL hardening objects, complete downgrade.

* SQLite + offline (``--sql``) tests always run.
* ``@pytest.mark.postgres`` tests need ``VERDICTUM_TEST_DATABASE_URL`` pointing at a role that may
  ``CREATE DATABASE`` / ``CREATE ROLE`` (e.g. the ``postgres`` superuser of a throwaway container). Each test
  works in its own temporary database (dropped afterwards), so it never touches the shared test database.

Revision 0002 (languages and legal profile) is covered both ways: existing rows are backfilled to today's
Hungarian behaviour, and a downgrade to 0001 leaves exactly the 0001 schema. Revision 0003 adds one GIN index
(``ix_chunks_fts_simple``, the prefix arm of the Hungarian and English search) and nothing else. Revision 0004
adds the nullable JSON column ``firms.ai_model_settings`` (model and effort per AI feature) and nothing else;
``firms`` stays RLS-exempt. Revision 0005 adds the tenant table ``firm_budget_alerts`` (AI budget alerts,
FU-2) with RLS, its policy and grants, and a downgrade to 0004 leaves exactly the 0004 schema. Revision 0006
adds the boolean columns ``firms.ai_batch_drafting`` and ``ai_usage.batch`` (batch drafting, FU-8), both ``NOT
NULL DEFAULT false``, and nothing else (no table, policy or grant). Revision 0007 adds the court details of a
case and the tenant table ``hearings`` with RLS, its policy and grants. Revision 0008 adds the boolean column
``users.hearing_reminders`` (FU-46), ``NOT NULL DEFAULT true``, and nothing else; ``users`` stays RLS-exempt.
Revision 0009 adds the nullable columns of the calendar subscription link (``users.calendar_feed_token_hash``
with its unique constraint, ``calendar_feed_created_at`` and ``calendar_feed_used_at``, FU-48), and nothing
else. Revision 0010 adds the boolean column ``case_members.in_calendar`` (each user's own calendar, FU-50),
``NOT NULL DEFAULT false``, backfilled true for the members who added a hearing of the case; on PostgreSQL the
backfill goes through the RLS policies one firm at a time, so it works for a schema owner without
``BYPASSRLS``. Revision 0011 adds the hearing reminder times (FU-51): the nullable integers
``firms.hearing_reminder_hour`` and ``hearing_morning_reminder_hour``, the booleans
``firms.hearing_morning_reminders`` and ``users.hearing_reminders_morning`` (``NOT NULL DEFAULT true``) and
the nullable ``hearings.morning_reminder_queued_at``, and nothing else. Revision 0012 adds the nullable JSON
column ``users.advocate_profile`` (the advocate's own details for court papers; JSONB on PostgreSQL), and
nothing else.

The helpers here are also used by ``test_postgres_rls.py``.
"""

from __future__ import annotations

import io
import os
import secrets
import subprocess
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import DateTime, Uuid, bindparam, create_engine, inspect, text
from sqlalchemy.engine import URL, Connection, Engine, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

import verdictum.models  # noqa: F401 - registers every table
from verdictum.db import Base, JSONType
from verdictum.text.scripts import SEARCH_FOLD_FROM, SEARCH_FOLD_TO, fold_search, sql_unicode_literal

BACKEND_DIR = Path(__file__).resolve().parents[1]
PG_URL_ENV = "VERDICTUM_TEST_DATABASE_URL"
HEAD = "0012"

# Must mirror alembic/versions/0001_initial.py (asserted against the live catalog below).
RLS_TABLES = frozenset(
    {
        "taxonomy_items",
        "cases",
        "case_members",
        "documents",
        "document_pages",
        "chunks",
        "analysis_runs",
        "qa_exchanges",
        "templates",
        "drafts",
        "draft_versions",
        "ai_usage",
        "audit_events",
        "firm_budget_alerts",
        "hearings",
    }
)
RLS_EXEMPT_TABLES = frozenset(
    {"firms", "users", "auth_sessions", "invitations", "rate_limit_buckets", "jobs"}
)
APP_TABLES = RLS_TABLES | RLS_EXEMPT_TABLES
BUDGET_ALERTS = "firm_budget_alerts"  # revision 0005
HEARINGS = "hearings"  # revision 0007
# The court details that revision 0007 adds to ``cases``, with their PostgreSQL types.
COURT_COLUMNS = {
    "court_name": "VARCHAR(300)",
    "court_case_number": "VARCHAR(100)",
    "cnr_number": "VARCHAR(16)",
    "judge_name": "VARCHAR(300)",
    "court_hall": "VARCHAR(100)",
    "filing_date": "DATE",
    "opposing_advocate": "VARCHAR(300)",
}
# The calendar subscription link that revision 0009 adds to ``users`` (FU-48), with its PostgreSQL types.
FEED_COLUMNS = {
    "calendar_feed_token_hash": "VARCHAR(64)",
    "calendar_feed_created_at": "TIMESTAMP WITH TIME ZONE",
    "calendar_feed_used_at": "TIMESTAMP WITH TIME ZONE",
}
FEED_UNIQUE = "uq_users_calendar_feed_token_hash"
# The personal calendar flag that revision 0010 adds to ``case_members`` (FU-50).
CALENDAR_COLUMN = "in_calendar"
# The hearing reminder times that revision 0011 adds (FU-51): (table, column) -> the PostgreSQL DDL fragment.
REMINDER_COLUMNS = {
    ("firms", "hearing_reminder_hour"): "INTEGER",
    ("firms", "hearing_morning_reminder_hour"): "INTEGER",
    ("firms", "hearing_morning_reminders"): "BOOLEAN DEFAULT true NOT NULL",
    ("hearings", "morning_reminder_queued_at"): "TIMESTAMP WITH TIME ZONE",
    ("users", "hearing_reminders_morning"): "BOOLEAN DEFAULT true NOT NULL",
}
# The advocate's own details that revision 0012 adds to ``users`` (court-paper templates).
ADVOCATE_COLUMN = "advocate_profile"
FTS_INDEX = "ix_chunks_fts"
FTS_EN = "ix_chunks_fts_en"
FTS_DEVA = "ix_chunks_fts_deva"
FTS_SIMPLE = "ix_chunks_fts_simple"
FTS_SIMPLE_DDL = f"CREATE INDEX {FTS_SIMPLE} ON chunks USING GIN (to_tsvector('simple', text))"
# Expected DDL of revision 0002 (PostgreSQL). The translate() arguments are the application's fold constants.
FTS_EN_DDL = f"CREATE INDEX {FTS_EN} ON chunks USING GIN (to_tsvector('english', text)) WHERE language = 'en'"
FTS_DEVA_DDL = (
    f"CREATE INDEX {FTS_DEVA} ON chunks USING GIN (to_tsvector('simple', translate(text, "
    f"{sql_unicode_literal(SEARCH_FOLD_FROM)}, {sql_unicode_literal(SEARCH_FOLD_TO)}))) "
    "WHERE language IN ('hi', 'mr')"
)
LANGS = "('hu', 'en', 'hi', 'mr')"
CHECKS_0002 = (
    "ALTER TABLE firms ADD CONSTRAINT ck_firms_legal_profile CHECK (legal_profile IN ('hu', 'in'))",
    "ALTER TABLE firms ADD CONSTRAINT ck_firms_default_content_language "
    f"CHECK (default_content_language IN {LANGS})",
    f"ALTER TABLE users ADD CONSTRAINT ck_users_locale CHECK (locale IN {LANGS})",
    f"ALTER TABLE cases ADD CONSTRAINT ck_cases_content_language CHECK (content_language IN {LANGS})",
    f"ALTER TABLE documents ADD CONSTRAINT ck_documents_content_language CHECK (content_language IN {LANGS})",
    f"ALTER TABLE chunks ADD CONSTRAINT ck_chunks_language CHECK (language IN {LANGS})",
    f"ALTER TABLE templates ADD CONSTRAINT ck_templates_language CHECK (language IN {LANGS})",
)


# --------------------------------------------------------------------------- helpers (shared)
def alembic_config(url: str | URL, *, app_role: str | None = None) -> Config:
    """Alembic config bound to ``url`` (never via ini interpolation: passwords may contain ``%``)."""
    cfg = Config(str(BACKEND_DIR / "alembic.ini"), stdout=io.StringIO(), output_buffer=io.StringIO())
    cfg.attributes["database_url"] = (
        url.render_as_string(hide_password=False) if isinstance(url, URL) else url
    )
    cfg.attributes["configure_logger"] = False
    if app_role is not None:
        cfg.attributes["app_role"] = app_role
    return cfg


def offline_sql(cfg: Config) -> str:
    """SQL emitted by an offline (``sql=True``) command run with :func:`alembic_config`."""
    buffer = cfg.output_buffer
    assert isinstance(buffer, io.StringIO)
    return buffer.getvalue()


def pg_admin_url() -> URL:
    raw = os.environ.get(PG_URL_ENV, "")
    if not raw.startswith("postgresql"):
        pytest.skip(f"requires PostgreSQL ({PG_URL_ENV})")
    return make_url(raw)


def _admin_engine(url: URL) -> Engine:
    return create_engine(url, isolation_level="AUTOCOMMIT", poolclass=NullPool, hide_parameters=True)


@dataclass(frozen=True)
class PgRole:
    name: str
    password: str

    def url_for(self, database_url: URL) -> URL:
        return database_url.set(username=self.name, password=self.password)


@contextmanager
def temporary_roles(*prefixes: str) -> Iterator[list[PgRole]]:
    """Create LOGIN roles (NOSUPERUSER, NOBYPASSRLS) with random names/passwords; drop them afterwards.

    Drop the databases they own or have privileges in first (``temporary_database`` nested inside).
    """
    admin = pg_admin_url()
    engine = _admin_engine(admin)
    roles = [PgRole(f"{prefix}_{secrets.token_hex(5)}", secrets.token_hex(24)) for prefix in prefixes]
    created: list[PgRole] = []
    try:
        with engine.connect() as conn:
            for role in roles:
                try:
                    # Names/passwords are generated hex above, never external input.
                    conn.execute(
                        text(
                            f'CREATE ROLE "{role.name}" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
                            f"NOBYPASSRLS PASSWORD '{role.password}'"
                        )
                    )
                except DBAPIError as exc:
                    pytest.skip(f"test database role cannot CREATE ROLE: {type(exc.orig).__name__}")
                created.append(role)
        yield roles
    finally:
        with engine.connect() as conn:
            for role in reversed(created):
                conn.execute(text(f'DROP ROLE IF EXISTS "{role.name}"'))
        engine.dispose()


@contextmanager
def temporary_database(
    *, owner: PgRole | None = None, connect_roles: tuple[PgRole, ...] = (), encoding: str | None = None
) -> Iterator[URL]:
    """Create an empty database (optionally owned by ``owner``); yield its admin URL; drop it afterwards.

    ``encoding`` (e.g. ``"LATIN2"``) creates it from ``template0`` with that encoding and the C locale.
    """
    admin = pg_admin_url()
    name = f"vdtest_{uuid.uuid4().hex[:16]}"
    engine = _admin_engine(admin)
    try:
        with engine.connect() as conn:
            try:
                owner_clause = f' OWNER "{owner.name}"' if owner else ""
                if encoding is not None:
                    # Fixed test values only (never external input).
                    owner_clause += f" ENCODING '{encoding}' LC_COLLATE 'C' LC_CTYPE 'C' TEMPLATE template0"
                conn.execute(text(f'CREATE DATABASE "{name}"{owner_clause}'))
            except DBAPIError as exc:
                pytest.skip(f"test database role cannot CREATE DATABASE: {type(exc.orig).__name__}")
        db_url = admin.set(database=name)
        if owner or connect_roles:
            # Mirror deploy/postgres/init/01-roles.sh: only listed roles connect, only the owner creates.
            setup = _admin_engine(db_url)
            with setup.connect() as conn:
                conn.execute(text(f'REVOKE ALL ON DATABASE "{name}" FROM PUBLIC'))
                conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
                if owner:
                    conn.execute(text(f'ALTER SCHEMA public OWNER TO "{owner.name}"'))
                for role in connect_roles:
                    conn.execute(text(f'GRANT CONNECT ON DATABASE "{name}" TO "{role.name}"'))
                    conn.execute(text(f'GRANT USAGE ON SCHEMA public TO "{role.name}"'))
            setup.dispose()
        yield db_url
    finally:
        with engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        engine.dispose()


def metadata_diffs(connection: Connection) -> list[Any]:
    """Raw autogenerate diff between the live schema and the ORM metadata (no include_object filtering)."""
    context = MigrationContext.configure(connection, opts={"compare_type": True})
    return list(compare_metadata(context, Base.metadata))


def _flatten(diffs: list[Any]) -> list[tuple[Any, ...]]:
    flat: list[tuple[Any, ...]] = []
    for diff in diffs:
        if isinstance(diff, list):  # column modifications are grouped
            flat.extend(tuple(item) for item in diff)
        else:
            flat.append(tuple(diff))
    return flat


def user_tables(connection: Connection) -> set[str]:
    return set(inspect(connection).get_table_names())


def schema_snapshot(connection: Connection) -> dict[str, Any]:
    """Columns, keys, constraints and indexes of every application table, as the inspector reflects them."""
    insp = inspect(connection)
    snapshot: dict[str, Any] = {}
    for table in sorted(insp.get_table_names()):
        if table == "alembic_version":
            continue
        snapshot[table] = {
            "columns": [
                (col["name"], str(col["type"]), col["nullable"], col.get("default"))
                for col in insp.get_columns(table)
            ],
            "pk": insp.get_pk_constraint(table)["constrained_columns"],
            "fks": sorted(
                (
                    fk["name"],
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    tuple(fk["referred_columns"]),
                    tuple(sorted((fk.get("options") or {}).items())),
                )
                for fk in insp.get_foreign_keys(table)
            ),
            "uniques": sorted(
                (u["name"], tuple(u["column_names"])) for u in insp.get_unique_constraints(table)
            ),
            "checks": sorted((c["name"], c["sqltext"]) for c in insp.get_check_constraints(table)),
            "indexes": sorted(
                (
                    ix["name"],
                    tuple(str(c) for c in ix["column_names"]),
                    bool(ix["unique"]),
                    tuple(ix.get("expressions") or ()),
                )
                for ix in insp.get_indexes(table)
            ),
        }
    return snapshot


def pg_catalog_snapshot(connection: Connection, role: str) -> dict[str, Any]:
    """PostgreSQL objects the inspector does not cover: index DDL, RLS flags, policies, triggers, grants."""
    queries = {
        "indexdefs": "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY 1",
        "rls": (
            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r' "
            "ORDER BY 1"
        ),
        "policies": "SELECT tablename, policyname, cmd, qual, with_check FROM pg_policies ORDER BY 1, 2",
        "triggers": "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal ORDER BY 1",
        "grants": (
            "SELECT table_name, privilege_type FROM information_schema.role_table_grants "
            "WHERE grantee = :role ORDER BY 1, 2"
        ),
    }
    return {
        key: [tuple(row) for row in connection.execute(text(sql), {"role": role} if ":role" in sql else {})]
        for key, sql in queries.items()
    }


# Tenant tables added after revision 0004 (0005: budget alerts, 0007: hearings).
LATER_TABLES = frozenset({BUDGET_ALERTS, HEARINGS})


def without_later_tables(catalog: dict[str, Any]) -> dict[str, Any]:
    """``catalog`` without the objects of the tables added after revision 0004 (:data:`LATER_TABLES`), for
    cycles that re-upgrade past 0004 and compare with a snapshot taken before."""
    return {
        "indexdefs": [
            row for row in catalog["indexdefs"] if not any(f" ON public.{t} " in row[1] for t in LATER_TABLES)
        ],
        "rls": [row for row in catalog["rls"] if row[0] not in LATER_TABLES],
        "policies": [row for row in catalog["policies"] if row[0] not in LATER_TABLES],
        "triggers": catalog["triggers"],
        "grants": [row for row in catalog["grants"] if row[0] not in LATER_TABLES],
    }


# Rows of a database at revision 0001, written with plain SQL (the ORM already has the 0002 columns).
SEED_IDS = {
    name: uuid.uuid4() for name in ("firm", "user", "item", "case", "document", "page", "chunk", "tpl")
}
_SEED_SQL = (
    "INSERT INTO firms (id, name, slug, mfa_required, created_at) "
    "VALUES (:firm, 'Kovács & Társai', 'kovacs', false, :now)",
    "INSERT INTO users (id, firm_id, email, full_name, password_hash, role, locale, is_active, mfa_enabled, "
    "failed_login_count, created_at) VALUES (:user, :firm, 'anna@kovacs.example.hu', 'Dr. Kovács Anna', "
    "'x', 'admin', 'hu', true, false, 0, :now)",
    "INSERT INTO taxonomy_items (id, firm_id, kind, key, label_hu, label_en, sort_order, is_active) "
    "VALUES (:item, :firm, 'case_type', 'polgari', 'Polgári jog', 'Civil law', 0, true)",
    "INSERT INTO cases (id, firm_id, title, case_type, procedural_stage, status, created_by_id, created_at, "
    "updated_at) VALUES (:case, :firm, 'Építő-Mester Kft. kontra Lakóház Zrt.', 'polgari', 'elsofoku', "
    "'open', :user, :now, :now)",
    "INSERT INTO documents (id, firm_id, case_id, filename, mime_type, size_bytes, sha256, storage_key, "
    "status, warnings, page_count, ocr_used, language, uploaded_by_id, created_at) "
    "VALUES (:document, :firm, :case, 'szerzodes.pdf', 'application/pdf', 10, 'ab', 'cd', 'ready', "
    ":warnings, 1, false, 'hu', :user, :now)",
    "INSERT INTO document_pages (id, firm_id, document_id, page_no, label, text, method) "
    "VALUES (:page, :firm, :document, 1, '1. oldal', 'A vállalkozási díj 5 000 000 Ft.', 'text')",
    "INSERT INTO chunks (id, firm_id, case_id, document_id, page_id, page_no, chunk_index, text, char_start, "
    "char_end, token_estimate) VALUES (:chunk, :firm, :case, :document, :page, 1, 0, "
    "'A vállalkozási díj 5 000 000 Ft.', 0, 32, 11)",
    "INSERT INTO templates (id, firm_id, name, language, sections, is_active, version, created_at, "
    "updated_at) VALUES (:tpl, :firm, 'Fizetési felszólítás', 'hu', :sections, true, 1, :now, :now)",
)


def seed_0001_rows(connection: Connection) -> None:
    params: dict[str, Any] = {**SEED_IDS, "now": datetime(2026, 10, 1, 9, tzinfo=UTC), "warnings": []}
    params["sections"] = [
        {"key": "fejlec", "title": "Fejléc", "kind": "fixed", "fixed_text": "{{firm.name}}"}
    ]
    for sql in _SEED_SQL:
        names = {name for name in params if f":{name}" in sql}
        binds = [bindparam(name, type_=Uuid()) for name in names if name in SEED_IDS]
        binds += [bindparam("now", type_=DateTime(timezone=True))] if "now" in names else []
        binds += [bindparam(name, type_=JSONType) for name in ("warnings", "sections") if name in names]
        connection.execute(text(sql).bindparams(*binds), {name: params[name] for name in names})


def assert_backfilled(connection: Connection) -> None:
    """Every pre-0002 row behaves as before: Hungarian profile, content and chunks; vision unchanged."""

    def one(sql: str) -> tuple[Any, ...]:
        return tuple(connection.execute(text(sql)).one())

    assert one("SELECT legal_profile, default_content_language, ocr_vision_fallback FROM firms") == (
        "hu",
        "hu",
        True,
    )
    assert one("SELECT content_language FROM cases") == ("hu",)
    assert one("SELECT content_language, language FROM documents") == ("hu", "hu")
    assert one("SELECT language, text FROM chunks") == ("hu", "A vállalkozási díj 5 000 000 Ft.")
    assert one("SELECT is_starter, language FROM templates") == (False, "hu")
    assert one("SELECT label_hu, label_en, label_hi, label_mr FROM taxonomy_items") == (
        "Polgári jog",
        "Civil law",
        None,
        None,
    )
    assert one("SELECT locale FROM users") == ("hu",)
    assert one("SELECT label FROM document_pages") == ("1. oldal",)


# --------------------------------------------------------------------------- always-on tests
def test_offline_sql_contains_postgres_hardening() -> None:
    cfg = alembic_config(
        "postgresql+psycopg://user:Pw-9f3kQz-never-logged@db.invalid:5432/verdictum", app_role="app_role_x"
    )
    command.upgrade(cfg, "head", sql=True)
    sql = offline_sql(cfg)

    assert f"CREATE INDEX {FTS_INDEX} ON chunks USING GIN (to_tsvector('hungarian', text))" in sql
    for table in RLS_TABLES:
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in sql
        assert f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in sql
        assert f"CREATE POLICY tenant_isolation ON {table} " in sql
    for table in RLS_EXEMPT_TABLES:
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" not in sql
    assert "NULLIF(current_setting('app.firm_id', true), '')::uuid" in sql
    assert "CREATE POLICY audit_insert_untenanted ON audit_events FOR INSERT" in sql
    assert "BEFORE UPDATE OR DELETE ON audit_events" in sql
    assert "BEFORE TRUNCATE ON audit_events" in sql
    # Grants are conditional on the role existing and never touch alembic_version / audit UPDATE/DELETE.
    assert "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_role_x')" in sql
    assert "GRANT SELECT, INSERT ON TABLE audit_events TO app_role_x" in sql
    rw_grant = next(line for line in sql.splitlines() if "GRANT SELECT, INSERT, UPDATE, DELETE" in line)
    assert "audit_events" not in rw_grant and "alembic_version" not in rw_grant
    assert "Pw-9f3kQz-never-logged" not in sql  # the URL/password never ends up in generated SQL
    # 0002, 0003 and 0004 add objects only: no new table, policy or grant; 0005 adds one tenant table with
    # its policy (both counted through RLS_TABLES)
    assert f"{FTS_SIMPLE_DDL};" in sql
    assert sql.count("CREATE TABLE") == len(APP_TABLES) + 1  # + alembic_version
    assert sql.count("CREATE POLICY tenant_isolation") == len(RLS_TABLES)


def test_offline_sql_of_0002() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x")
    command.upgrade(cfg, "0001:0002", sql=True)
    sql = offline_sql(cfg)

    # The UTF-8 guard is a DO block (works offline) and the first statement of the revision.
    guard = sql.index("IF current_setting('server_encoding') <> 'UTF8' THEN")
    assert "DO $$" in sql[:guard]
    assert "RAISE EXCEPTION 'Verdictum migration 0002 needs a UTF8 database" in sql
    assert guard < sql.index("ALTER TABLE")
    assert f"{FTS_EN_DDL};" in sql
    assert f"{FTS_DEVA_DDL};" in sql
    for check in CHECKS_0002:
        assert f"{check};" in sql
    assert "ALTER TABLE users DROP CONSTRAINT ck_users_locale" in sql
    for column in (
        "firms ADD COLUMN legal_profile VARCHAR(8) DEFAULT 'hu' NOT NULL",
        "firms ADD COLUMN default_content_language VARCHAR(5) DEFAULT 'hu' NOT NULL",
        "firms ADD COLUMN ocr_vision_fallback BOOLEAN DEFAULT true NOT NULL",  # existing firms: as today
        "cases ADD COLUMN content_language VARCHAR(5) DEFAULT 'hu' NOT NULL",
        "documents ADD COLUMN content_language VARCHAR(5) DEFAULT 'hu' NOT NULL",
        "chunks ADD COLUMN language VARCHAR(5) DEFAULT 'hu' NOT NULL",
        "templates ADD COLUMN is_starter BOOLEAN DEFAULT false NOT NULL",
        "taxonomy_items ADD COLUMN label_hi VARCHAR(200)",
        "taxonomy_items ADD COLUMN label_mr VARCHAR(200)",
    ):
        assert f"ALTER TABLE {column};" in sql
    # ix_chunks_fts and the RLS/grant setup of 0001 are untouched
    assert FTS_INDEX + " " not in sql
    assert "POLICY" not in sql and "GRANT" not in sql and "CREATE TABLE" not in sql
    assert "UPDATE alembic_version SET version_num='0002'" in sql
    assert FTS_SIMPLE not in sql


def test_offline_sql_of_0003_adds_only_the_prefix_index() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x")
    command.upgrade(cfg, "0002:0003", sql=True)
    sql = offline_sql(cfg)
    assert f"{FTS_SIMPLE_DDL};" in sql
    assert sql.count("CREATE ") == 1  # the index; no table, policy, function or trigger
    assert "ALTER TABLE" not in sql and "GRANT" not in sql and "POLICY" not in sql
    assert "UPDATE alembic_version SET version_num='0003'" in sql
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x")
    command.downgrade(cfg, "0003:0002", sql=True)
    assert f"DROP INDEX IF EXISTS {FTS_SIMPLE};" in offline_sql(cfg)


def test_offline_sql_of_0004_adds_only_the_ai_model_settings_column() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.upgrade(cfg, "0003:0004", sql=True)
    sql = offline_sql(cfg)
    assert "ALTER TABLE firms ADD COLUMN ai_model_settings JSONB;" in sql
    assert sql.count("ALTER TABLE") == 1
    for word in ("CREATE ", "GRANT", "POLICY", "ROW LEVEL SECURITY", "UPDATE firms"):
        assert word not in sql
    assert "UPDATE alembic_version SET version_num='0004'" in sql
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x")
    command.downgrade(cfg, "0004:0003", sql=True)
    sql = offline_sql(cfg)
    assert "ALTER TABLE firms DROP COLUMN ai_model_settings;" in sql
    assert sql.count("ALTER TABLE") == 1
    assert "UPDATE alembic_version SET version_num='0003'" in sql


def test_offline_sql_of_0005_adds_the_budget_alert_table_with_rls_and_grants() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.upgrade(cfg, "0004:0005", sql=True)
    sql = offline_sql(cfg)
    assert sql.count("CREATE TABLE") == 1
    assert f"CREATE TABLE {BUDGET_ALERTS} (" in sql
    for fragment in (
        "month DATE NOT NULL",
        "threshold SMALLINT NOT NULL",
        "budget_usd NUMERIC(10, 2) NOT NULL",
        "spent_usd NUMERIC(12, 6) NOT NULL",
        "email_status VARCHAR(30) NOT NULL",
        "emailed_at TIMESTAMP WITH TIME ZONE",
        "emailed_user_ids JSONB",
        "CONSTRAINT uq_firm_budget_alerts_firm_id_month_threshold UNIQUE (firm_id, month, threshold)",
        "CONSTRAINT ck_firm_budget_alerts_threshold CHECK (threshold IN (90, 100))",
        "CONSTRAINT fk_firm_budget_alerts_firm_id_firms FOREIGN KEY(firm_id) REFERENCES firms (id) "
        "ON DELETE CASCADE",
    ):
        assert fragment in sql, fragment
    assert f"ALTER TABLE {BUDGET_ALERTS} ENABLE ROW LEVEL SECURITY" in sql
    assert f"ALTER TABLE {BUDGET_ALERTS} FORCE ROW LEVEL SECURITY" in sql
    assert (
        f"CREATE POLICY tenant_isolation ON {BUDGET_ALERTS} "
        "USING (firm_id = NULLIF(current_setting('app.firm_id', true), '')::uuid) "
        "WITH CHECK (firm_id = NULLIF(current_setting('app.firm_id', true), '')::uuid)"
    ) in sql
    assert sql.count("CREATE POLICY") == 1
    # The grant is conditional on the role, covers DML on the new table only and never TRUNCATE or DDL.
    assert "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_role_x')" in sql
    assert f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {BUDGET_ALERTS} TO app_role_x;" in sql
    assert sql.count("GRANT ") == 1
    assert "UPDATE alembic_version SET version_num='0005'" in sql

    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.downgrade(cfg, "0005:0004", sql=True)
    sql = offline_sql(cfg)
    assert f"REVOKE ALL ON TABLE {BUDGET_ALERTS} FROM app_role_x;" in sql
    assert f"DROP POLICY IF EXISTS tenant_isolation ON {BUDGET_ALERTS}" in sql
    assert f"ALTER TABLE {BUDGET_ALERTS} DISABLE ROW LEVEL SECURITY" in sql
    assert f"DROP TABLE {BUDGET_ALERTS};" in sql
    assert sql.count("DROP TABLE") == 1
    assert "UPDATE alembic_version SET version_num='0004'" in sql


def test_offline_sql_of_0006_adds_only_the_two_batch_columns() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.upgrade(cfg, "0005:0006", sql=True)
    sql = offline_sql(cfg)
    assert "ALTER TABLE firms ADD COLUMN ai_batch_drafting BOOLEAN DEFAULT false NOT NULL;" in sql
    assert "ALTER TABLE ai_usage ADD COLUMN batch BOOLEAN DEFAULT false NOT NULL;" in sql
    assert sql.count("ALTER TABLE") == 2
    for word in ("CREATE ", "GRANT", "POLICY", "ROW LEVEL SECURITY", "UPDATE firms", "UPDATE ai_usage"):
        assert word not in sql
    assert "UPDATE alembic_version SET version_num='0006'" in sql
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.downgrade(cfg, "0006:0005", sql=True)
    sql = offline_sql(cfg)
    assert "ALTER TABLE ai_usage DROP COLUMN batch;" in sql
    assert "ALTER TABLE firms DROP COLUMN ai_batch_drafting;" in sql
    assert sql.count("ALTER TABLE") == 2 and "REVOKE" not in sql and "DROP TABLE" not in sql
    assert "UPDATE alembic_version SET version_num='0005'" in sql


def test_offline_sql_of_0007_adds_the_court_columns_and_the_hearing_table_with_rls_and_grants() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.upgrade(cfg, "0006:0007", sql=True)
    sql = offline_sql(cfg)
    for column, sql_type in COURT_COLUMNS.items():
        assert f"ALTER TABLE cases ADD COLUMN {column} {sql_type};" in sql, column
    assert sql.count("ALTER TABLE cases ADD COLUMN") == len(COURT_COLUMNS)
    assert sql.count("CREATE TABLE") == 1
    assert f"CREATE TABLE {HEARINGS} (" in sql
    for fragment in (
        "hearing_date DATE NOT NULL",
        "hearing_time TIME WITHOUT TIME ZONE",
        "purpose VARCHAR(300)",
        "outcome TEXT",
        "reminder_queued_at TIMESTAMP WITH TIME ZONE",
        "created_by_id UUID NOT NULL",
        "CONSTRAINT fk_hearings_firm_id_firms FOREIGN KEY(firm_id) REFERENCES firms (id) ON DELETE CASCADE",
        "CONSTRAINT fk_hearings_case_id_cases FOREIGN KEY(case_id) REFERENCES cases (id) ON DELETE CASCADE",
        "CONSTRAINT fk_hearings_created_by_id_users FOREIGN KEY(created_by_id) REFERENCES users (id)",
        f"CREATE INDEX ix_hearings_firm_date ON {HEARINGS} (firm_id, hearing_date)",
        f"CREATE INDEX ix_hearings_case_id ON {HEARINGS} (case_id)",
        f"CREATE INDEX ix_hearings_firm_id ON {HEARINGS} (firm_id)",
        f"ALTER TABLE {HEARINGS} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {HEARINGS} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON {HEARINGS} "
        "USING (firm_id = NULLIF(current_setting('app.firm_id', true), '')::uuid) "
        "WITH CHECK (firm_id = NULLIF(current_setting('app.firm_id', true), '')::uuid)",
        "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_role_x')",
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {HEARINGS} TO app_role_x;",
    ):
        assert fragment in sql, fragment
    # One policy and one DML grant, on the new table only; ``cases`` keeps its policy and grants of 0001.
    assert sql.count("CREATE POLICY") == 1 and sql.count("GRANT ") == 1
    assert "TRUNCATE" not in sql and "UPDATE cases" not in sql
    assert "UPDATE alembic_version SET version_num='0007'" in sql

    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.downgrade(cfg, "0007:0006", sql=True)
    sql = offline_sql(cfg)
    assert f"REVOKE ALL ON TABLE {HEARINGS} FROM app_role_x;" in sql
    assert f"DROP POLICY IF EXISTS tenant_isolation ON {HEARINGS}" in sql
    assert f"ALTER TABLE {HEARINGS} DISABLE ROW LEVEL SECURITY" in sql
    assert f"DROP TABLE {HEARINGS};" in sql and sql.count("DROP TABLE") == 1
    for column in COURT_COLUMNS:
        assert f"ALTER TABLE cases DROP COLUMN {column};" in sql, column
    assert sql.index(f"DROP TABLE {HEARINGS}") < sql.index("ALTER TABLE cases DROP COLUMN")
    assert "UPDATE alembic_version SET version_num='0006'" in sql


def test_offline_sql_of_0008_adds_only_the_hearing_reminders_column() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.upgrade(cfg, "0007:0008", sql=True)
    sql = offline_sql(cfg)
    assert "ALTER TABLE users ADD COLUMN hearing_reminders BOOLEAN DEFAULT true NOT NULL;" in sql
    assert sql.count("ALTER TABLE") == 1
    for word in ("CREATE ", "GRANT", "POLICY", "ROW LEVEL SECURITY", "UPDATE users"):
        assert word not in sql
    assert "UPDATE alembic_version SET version_num='0008'" in sql
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.downgrade(cfg, "0008:0007", sql=True)
    sql = offline_sql(cfg)
    assert "ALTER TABLE users DROP COLUMN hearing_reminders;" in sql
    assert sql.count("ALTER TABLE") == 1 and "REVOKE" not in sql and "DROP TABLE" not in sql
    assert "UPDATE alembic_version SET version_num='0007'" in sql


def test_offline_sql_of_0009_adds_only_the_calendar_feed_columns() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.upgrade(cfg, "0008:0009", sql=True)
    sql = offline_sql(cfg)
    for column, sql_type in FEED_COLUMNS.items():
        assert f"ALTER TABLE users ADD COLUMN {column} {sql_type};" in sql, column
    assert f"ALTER TABLE users ADD CONSTRAINT {FEED_UNIQUE} UNIQUE (calendar_feed_token_hash);" in sql
    assert sql.count("ALTER TABLE") == len(FEED_COLUMNS) + 1
    for word in ("CREATE ", "GRANT", "POLICY", "ROW LEVEL SECURITY", "UPDATE users", "NOT NULL"):
        assert word not in sql
    assert "UPDATE alembic_version SET version_num='0009'" in sql
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.downgrade(cfg, "0009:0008", sql=True)
    sql = offline_sql(cfg)
    assert f"ALTER TABLE users DROP CONSTRAINT {FEED_UNIQUE};" in sql
    for column in FEED_COLUMNS:
        assert f"ALTER TABLE users DROP COLUMN {column};" in sql, column
    assert sql.index("DROP CONSTRAINT") < sql.index("DROP COLUMN")
    assert "REVOKE" not in sql and "DROP TABLE" not in sql
    assert "UPDATE alembic_version SET version_num='0008'" in sql


def test_offline_sql_of_0010_adds_the_calendar_flag_and_backfills_it_per_firm_under_rls() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.upgrade(cfg, "0009:0010", sql=True)
    sql = offline_sql(cfg)
    assert f"ALTER TABLE case_members ADD COLUMN {CALENDAR_COLUMN} BOOLEAN DEFAULT false NOT NULL;" in sql
    assert sql.count("ALTER TABLE") == 1
    # the backfill: one firm at a time under its own tenant, the tenant cleared at the end
    backfill = sql[sql.index("DO $backfill$") :]
    for fragment in (
        "FOR firm IN SELECT id FROM firms LOOP",
        "PERFORM set_config('app.firm_id', firm::text, true);",
        "UPDATE case_members SET in_calendar = true",
        "WHERE case_members.firm_id = firm AND EXISTS (SELECT 1 FROM hearings h WHERE h.firm_id = "
        "case_members.firm_id AND h.case_id = case_members.case_id "
        "AND h.created_by_id = case_members.user_id)",
        "PERFORM set_config('app.firm_id', '', true);",
    ):
        assert fragment in backfill, fragment
    assert sql.index("ADD COLUMN") < sql.index("DO $backfill$")
    for word in ("CREATE ", "GRANT", "POLICY", "ROW LEVEL SECURITY", "UPDATE hearings", "UPDATE users"):
        assert word not in sql
    assert "UPDATE alembic_version SET version_num='0010'" in sql
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.downgrade(cfg, "0010:0009", sql=True)
    sql = offline_sql(cfg)
    assert f"ALTER TABLE case_members DROP COLUMN {CALENDAR_COLUMN};" in sql
    assert sql.count("ALTER TABLE") == 1 and "REVOKE" not in sql and "UPDATE case_members" not in sql
    assert "UPDATE alembic_version SET version_num='0009'" in sql


def test_offline_sql_of_0011_adds_only_the_reminder_time_columns() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.upgrade(cfg, "0010:0011", sql=True)
    sql = offline_sql(cfg)
    for (table, column), ddl in REMINDER_COLUMNS.items():
        assert f"ALTER TABLE {table} ADD COLUMN {column} {ddl};" in sql, column
    assert sql.count("ALTER TABLE") == len(REMINDER_COLUMNS)
    for word in ("CREATE ", "GRANT", "POLICY", "ROW LEVEL SECURITY", "UPDATE firms", "UPDATE users", "CHECK"):
        assert word not in sql
    assert "UPDATE alembic_version SET version_num='0011'" in sql
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.downgrade(cfg, "0011:0010", sql=True)
    sql = offline_sql(cfg)
    for table, column in REMINDER_COLUMNS:
        assert f"ALTER TABLE {table} DROP COLUMN {column};" in sql, column
    assert (
        sql.count("ALTER TABLE") == len(REMINDER_COLUMNS) and "REVOKE" not in sql and "DROP TABLE" not in sql
    )
    assert "UPDATE alembic_version SET version_num='0010'" in sql


def test_offline_sql_of_0012_adds_only_the_advocate_profile_column() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.upgrade(cfg, "0011:0012", sql=True)
    sql = offline_sql(cfg)
    assert f"ALTER TABLE users ADD COLUMN {ADVOCATE_COLUMN} JSONB;" in sql
    assert sql.count("ALTER TABLE") == 1
    for word in ("CREATE ", "GRANT", "POLICY", "ROW LEVEL SECURITY", "UPDATE users", "CHECK"):
        assert word not in sql
    assert "UPDATE alembic_version SET version_num='0012'" in sql
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x", app_role="app_role_x")
    command.downgrade(cfg, "0012:0011", sql=True)
    sql = offline_sql(cfg)
    assert f"ALTER TABLE users DROP COLUMN {ADVOCATE_COLUMN};" in sql
    assert sql.count("ALTER TABLE") == 1 and "REVOKE" not in sql and "DROP TABLE" not in sql
    assert "UPDATE alembic_version SET version_num='0011'" in sql


def test_offline_sql_downgrade_reverses_everything() -> None:
    cfg = alembic_config("postgresql+psycopg://user:pw@db.invalid/verdictum", app_role="app_role_x")
    command.downgrade(cfg, "head:base", sql=True)
    sql = offline_sql(cfg)
    assert "REVOKE ALL ON TABLE" in sql
    assert "DROP TRIGGER IF EXISTS audit_events_append_only ON audit_events" in sql
    assert "DROP FUNCTION IF EXISTS audit_events_reject_change()" in sql
    for index in (FTS_INDEX, FTS_EN, FTS_DEVA, FTS_SIMPLE):
        assert f"DROP INDEX IF EXISTS {index}" in sql
    for table in RLS_TABLES:
        assert f"DROP POLICY IF EXISTS tenant_isolation ON {table}" in sql
        assert f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY" in sql
    for table in APP_TABLES:
        assert f"DROP TABLE {table}" in sql


def test_offline_sql_downgrade_of_0002() -> None:
    cfg = alembic_config("postgresql+psycopg://x:y@localhost/x")
    command.downgrade(cfg, "0002:0001", sql=True)
    sql = offline_sql(cfg)
    assert sql.index(f"DROP INDEX IF EXISTS {FTS_DEVA}") < sql.index("ALTER TABLE")
    # Hindi/Marathi users fall back to English before the old CHECK comes back.
    update = sql.index("UPDATE users SET locale = 'en' WHERE locale IN ('hi', 'mr')")
    assert update < sql.index(
        "ALTER TABLE users ADD CONSTRAINT ck_users_locale CHECK (locale IN ('hu', 'en'))"
    )
    for table, column in (
        ("firms", "legal_profile"),
        ("firms", "default_content_language"),
        ("firms", "ocr_vision_fallback"),
        ("cases", "content_language"),
        ("documents", "content_language"),
        ("chunks", "language"),
        ("templates", "is_starter"),
        ("taxonomy_items", "label_hi"),
        ("taxonomy_items", "label_mr"),
    ):
        assert f"ALTER TABLE {table} DROP COLUMN {column};" in sql
    assert "DROP TABLE" not in sql and f"DROP INDEX IF EXISTS {FTS_INDEX};" not in sql
    assert "UPDATE alembic_version SET version_num='0001'" in sql


@pytest.mark.parametrize("role", ["public", "pg_monitor", "Robert'); DROP TABLE x;--", "current_user", ""])
def test_unsafe_app_role_names_are_rejected(role: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERDICTUM_DB_APP_ROLE", role)
    cfg = alembic_config("postgresql+psycopg://user:pw@db.invalid/verdictum")
    if role == "":
        # empty -> default role name, which is valid
        command.upgrade(cfg, "head", sql=True)
        assert "TO verdictum_app" in offline_sql(cfg)
        return
    with pytest.raises(ValueError, match="VERDICTUM_DB_APP_ROLE"):
        command.upgrade(cfg, "head", sql=True)


def test_sqlite_upgrade_matches_models_and_downgrades(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'migrations.db').as_posix()}"
    cfg = alembic_config(url)
    command.upgrade(cfg, "head")
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as conn:
            assert user_tables(conn) == APP_TABLES | {"alembic_version"}
            assert _flatten(metadata_diffs(conn)) == []
        command.check(cfg)  # env.py's autogenerate configuration sees no pending changes either
        command.downgrade(cfg, "base")
        with engine.connect() as conn:
            assert user_tables(conn) == {"alembic_version"}
            assert conn.execute(text("SELECT count(*) FROM alembic_version")).scalar_one() == 0
    finally:
        engine.dispose()


def _sqlite(tmp_path: Path, name: str) -> tuple[Config, Engine]:
    url = f"sqlite:///{(tmp_path / name).as_posix()}"
    return alembic_config(url), create_engine(url, poolclass=NullPool)


def test_sqlite_0002_adds_no_table_and_downgrades_to_the_exact_0001_schema(tmp_path: Path) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0001.db")
    cfg, engine = _sqlite(tmp_path, "round_trip.db")
    try:
        command.upgrade(reference_cfg, "0001")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            # 0002 to 0004 and 0006 add no table; 0005 adds the budget alerts and 0007 the hearings (tested on
            # their own below)
            assert user_tables(conn) - {"alembic_version"} == set(expected) | {BUDGET_ALERTS, HEARINGS}
            upgraded = schema_snapshot(conn)
        assert upgraded["firms"]["checks"] == [
            ("ck_firms_default_content_language", f"default_content_language IN {LANGS}"),
            ("ck_firms_legal_profile", "legal_profile IN ('hu', 'in')"),
        ]
        # the batch rebuild of users keeps its other named CHECK
        assert upgraded["users"]["checks"] == [
            ("ck_users_locale", f"locale IN {LANGS}"),
            ("ck_users_role", "role IN ('admin', 'lawyer', 'assistant')"),
        ]
        command.downgrade(cfg, "0001")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0001"
        command.upgrade(cfg, "head")  # and the cycle works again
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
    finally:
        reference.dispose()
        engine.dispose()


def test_sqlite_existing_rows_are_backfilled_and_survive_the_round_trip(tmp_path: Path) -> None:
    cfg, engine = _sqlite(tmp_path, "seeded.db")
    try:
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "head")
        with engine.begin() as conn:
            assert_backfilled(conn)
            conn.execute(text("UPDATE users SET locale = 'mr'"))
            conn.execute(text("UPDATE firms SET legal_profile = 'in', default_content_language = 'mr'"))
        command.downgrade(cfg, "0001")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT locale FROM users")).scalar_one() == "en"  # documented data loss
            # the table rebuilds (SQLite batch mode) cascade into no child row
            for table in (
                "firms",
                "users",
                "taxonomy_items",
                "cases",
                "documents",
                "document_pages",
                "chunks",
            ):
                assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1, table  # noqa: S608
            assert conn.execute(text("SELECT count(*) FROM templates")).scalar_one() == 1
    finally:
        engine.dispose()


def test_sqlite_0004_round_trip_keeps_firms_and_restores_the_0003_schema(tmp_path: Path) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0003.db")
    cfg, engine = _sqlite(tmp_path, "round_trip_0004.db")
    try:
        command.upgrade(reference_cfg, "0003")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "0004")  # 0004 itself; 0005 adds a table (its own tests below)
        with engine.begin() as conn:
            assert user_tables(conn) - {"alembic_version"} == set(expected)  # no new table
            assert conn.execute(text("SELECT ai_model_settings FROM firms")).scalar_one() is None  # default
            conn.execute(
                text("UPDATE firms SET ai_model_settings = :value"),
                {"value": '{"qa": {"model": "claude-haiku-5-5", "effort": "low"}}'},
            )
        command.downgrade(cfg, "0003")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            for table in ("firms", "users", "cases", "documents", "chunks"):
                assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1, table  # noqa: S608
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
            assert conn.execute(text("SELECT ai_model_settings FROM firms")).scalar_one() is None  # lost
    finally:
        reference.dispose()
        engine.dispose()


# Fixed test SQL; the table name is the constant above.
_ALERT_SQL = (
    f"INSERT INTO {BUDGET_ALERTS} (id, firm_id, month, threshold, budget_usd, spent_usd, email_status, "  # noqa: S608
    "created_at) VALUES (:id, :firm, '2026-11-01', :threshold, 100, 90.5, 'pending', '2026-11-02 09:00:00')"
)


def _insert_alert(conn: Connection, threshold: int) -> None:
    conn.execute(
        text(_ALERT_SQL).bindparams(bindparam("id", type_=Uuid()), bindparam("firm", type_=Uuid())),
        {"id": uuid.uuid4(), "firm": SEED_IDS["firm"], "threshold": threshold},
    )


def test_sqlite_0005_round_trip_adds_the_alert_table_and_restores_the_0004_schema(tmp_path: Path) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0004.db")
    cfg, engine = _sqlite(tmp_path, "round_trip_0005.db")
    try:
        command.upgrade(reference_cfg, "0004")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "0005")
        with engine.begin() as conn:
            assert user_tables(conn) - {"alembic_version"} == set(expected) | {BUDGET_ALERTS}
            snapshot = schema_snapshot(conn)[BUDGET_ALERTS]
            assert snapshot["uniques"] == [
                ("uq_firm_budget_alerts_firm_id_month_threshold", ("firm_id", "month", "threshold"))
            ]
            assert [name for name, _ in snapshot["checks"]] == [
                "ck_firm_budget_alerts_email_status",
                "ck_firm_budget_alerts_threshold",
            ]
            _insert_alert(conn, 90)
            _insert_alert(conn, 100)
        # one row per firm, month and threshold; only 90 and 100
        for threshold in (90, 75):
            with pytest.raises(DBAPIError), engine.begin() as conn:
                _insert_alert(conn, threshold)
        with pytest.raises(DBAPIError), engine.begin() as conn:
            conn.execute(text(f"UPDATE {BUDGET_ALERTS} SET email_status = 'bounced'"))  # noqa: S608
        command.downgrade(cfg, "0004")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            for table in ("firms", "users", "cases", "documents", "chunks"):
                assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1, table  # noqa: S608
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
            assert conn.execute(text(f"SELECT count(*) FROM {BUDGET_ALERTS}")).scalar_one() == 0  # noqa: S608
    finally:
        reference.dispose()
        engine.dispose()


_USAGE_SQL = (
    "INSERT INTO ai_usage (id, firm_id, purpose, provider, model, input_tokens, output_tokens, "
    "cache_creation_input_tokens, cache_read_input_tokens, cost_usd, latency_ms, status, created_at) "
    "VALUES (:id, :firm, 'draft.generate', 'anthropic', 'claude-opus-5-5', 1, 1, 0, 0, 0.000012, 5, 'ok', "
    "'2026-11-03 09:00:00')"
)


def _insert_usage(conn: Connection) -> None:
    conn.execute(
        text(_USAGE_SQL).bindparams(bindparam("id", type_=Uuid()), bindparam("firm", type_=Uuid())),
        {"id": uuid.uuid4(), "firm": SEED_IDS["firm"]},
    )


def test_sqlite_0006_round_trip_adds_the_batch_columns_and_restores_the_0005_schema(tmp_path: Path) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0005.db")
    cfg, engine = _sqlite(tmp_path, "round_trip_0006.db")
    try:
        command.upgrade(reference_cfg, "0005")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "0005")
        with engine.begin() as conn:
            _insert_usage(conn)  # a usage row from before the upgrade
        command.upgrade(cfg, "0006")
        with engine.begin() as conn:
            assert user_tables(conn) - {"alembic_version"} == set(expected)  # no new table
            # existing rows: the firm keeps drafting the normal way, the usage row was no batch call
            assert conn.execute(text("SELECT ai_batch_drafting FROM firms")).scalar_one() in (0, False)
            assert conn.execute(text("SELECT batch FROM ai_usage")).scalar_one() in (0, False)
            conn.execute(text("UPDATE firms SET ai_batch_drafting = 1"))
            conn.execute(text("UPDATE ai_usage SET batch = 1"))
        with pytest.raises(DBAPIError), engine.begin() as conn:
            conn.execute(text("UPDATE firms SET ai_batch_drafting = NULL"))
        command.downgrade(cfg, "0005")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            for table in ("firms", "users", "cases", "documents", "chunks", "ai_usage"):
                assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1, table  # noqa: S608
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
            assert conn.execute(text("SELECT ai_batch_drafting FROM firms")).scalar_one() in (
                0,
                False,
            )  # lost
    finally:
        reference.dispose()
        engine.dispose()


_HEARING_SQL = (
    f"INSERT INTO {HEARINGS} (id, firm_id, case_id, hearing_date, hearing_time, purpose, outcome, "  # noqa: S608
    "created_by_id, created_at, updated_at) VALUES (:id, :firm, :case, '2026-12-12', '10:30:00', 'Evidence', "
    "NULL, :user, '2026-11-16 09:00:00', '2026-11-16 09:00:00')"
)


def _insert_hearing(conn: Connection) -> None:
    conn.execute(
        text(_HEARING_SQL).bindparams(
            bindparam("id", type_=Uuid()),
            bindparam("firm", type_=Uuid()),
            bindparam("case", type_=Uuid()),
            bindparam("user", type_=Uuid()),
        ),
        {"id": uuid.uuid4(), "firm": SEED_IDS["firm"], "case": SEED_IDS["case"], "user": SEED_IDS["user"]},
    )


def test_sqlite_0007_round_trip_adds_court_details_and_hearings_and_restores_the_0006_schema(
    tmp_path: Path,
) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0006.db")
    cfg, engine = _sqlite(tmp_path, "round_trip_0007.db")
    try:
        command.upgrade(reference_cfg, "0006")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "0007")
        with engine.begin() as conn:
            assert user_tables(conn) - {"alembic_version"} == set(expected) | {HEARINGS}
            # the existing case keeps everything it had and has no court details
            row = conn.execute(text(f"SELECT {', '.join(COURT_COLUMNS)} FROM cases")).one()  # noqa: S608
            assert tuple(row) == (None,) * len(COURT_COLUMNS)
            conn.execute(
                text("UPDATE cases SET court_name = 'Civil Judge Senior Division, Pune', cnr_number = :cnr"),
                {"cnr": "MHPU010012342026"},
            )
            _insert_hearing(conn)
        with pytest.raises(DBAPIError), engine.begin() as conn:  # a hearing needs a day
            conn.execute(text(f"UPDATE {HEARINGS} SET hearing_date = NULL"))  # noqa: S608
        command.downgrade(cfg, "0006")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            for table in ("firms", "users", "cases", "documents", "chunks"):
                assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1, table  # noqa: S608
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
            assert conn.execute(text(f"SELECT count(*) FROM {HEARINGS}")).scalar_one() == 0  # noqa: S608
            assert conn.execute(text("SELECT court_name FROM cases")).scalar_one() is None  # lost
    finally:
        reference.dispose()
        engine.dispose()


def test_sqlite_0008_round_trip_adds_the_reminder_choice_and_restores_the_0007_schema(tmp_path: Path) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0007.db")
    cfg, engine = _sqlite(tmp_path, "round_trip_0008.db")
    try:
        command.upgrade(reference_cfg, "0007")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "0008")
        with engine.begin() as conn:
            assert user_tables(conn) - {"alembic_version"} == set(expected)  # no new table
            # the existing user is reminded as before, until they switch the e-mails off
            assert conn.execute(text("SELECT hearing_reminders FROM users")).scalar_one() in (1, True)
            conn.execute(text("UPDATE users SET hearing_reminders = 0"))
        with pytest.raises(DBAPIError), engine.begin() as conn:
            conn.execute(text("UPDATE users SET hearing_reminders = NULL"))
        command.downgrade(cfg, "0007")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 1
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
            assert conn.execute(text("SELECT hearing_reminders FROM users")).scalar_one() in (1, True)  # lost
    finally:
        reference.dispose()
        engine.dispose()


_SECOND_USER_SQL = (
    "INSERT INTO users (id, firm_id, email, full_name, password_hash, role, locale, is_active, mfa_enabled, "
    "failed_login_count, created_at, hearing_reminders, calendar_feed_token_hash) VALUES (:id, :firm, "
    "'second@kovacs.example.hu', 'Second', 'x', 'lawyer', 'en', 1, 0, 0, '2026-11-16 09:00:00', 1, :h)"
)


def test_sqlite_0009_round_trip_adds_the_calendar_feed_and_restores_the_0008_schema(tmp_path: Path) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0008.db")
    cfg, engine = _sqlite(tmp_path, "round_trip_0009.db")
    try:
        command.upgrade(reference_cfg, "0008")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "0009")
        with engine.begin() as conn:
            assert user_tables(conn) - {"alembic_version"} == set(expected)  # no new table
            # the existing user has no link
            row = conn.execute(text(f"SELECT {', '.join(FEED_COLUMNS)} FROM users")).one()  # noqa: S608
            assert tuple(row) == (None, None, None)
            users = schema_snapshot(conn)["users"]
            assert (FEED_UNIQUE, ("calendar_feed_token_hash",)) in users["uniques"]
            # the batch rebuild of users keeps its named CHECKs
            assert [name for name, _ in users["checks"]] == ["ck_users_locale", "ck_users_role"]
            conn.execute(text("UPDATE users SET calendar_feed_token_hash = :h"), {"h": "a" * 64})
        with pytest.raises(DBAPIError), engine.begin() as conn:  # a hash belongs to one user only
            conn.execute(
                text(_SECOND_USER_SQL).bindparams(
                    bindparam("id", type_=Uuid()), bindparam("firm", type_=Uuid())
                ),
                {"id": uuid.uuid4(), "firm": SEED_IDS["firm"], "h": "a" * 64},
            )
        command.downgrade(cfg, "0008")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 1
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
            assert (
                conn.execute(text("SELECT calendar_feed_token_hash FROM users")).scalar_one() is None
            )  # lost
    finally:
        reference.dispose()
        engine.dispose()


# Rows of the personal calendar test (revision 0010): a second user, two memberships of the seeded case, and a
# hearing of it added by the seeded user (``_insert_hearing``). ``true``/``false`` read on both databases.
_CALENDAR_USER_SQL = (
    "INSERT INTO users (id, firm_id, email, full_name, password_hash, role, locale, is_active, mfa_enabled, "
    "failed_login_count, created_at, hearing_reminders) VALUES (:id, :firm, :email, 'Calendar member', 'x', "
    "'lawyer', 'en', true, false, 0, '2026-11-16 09:00:00', true)"
)
_MEMBER_SQL = (
    "INSERT INTO case_members (id, firm_id, case_id, user_id, role, created_at) "
    "VALUES (:id, :firm, :case, :user, :role, '2026-11-16 09:00:00')"
)


def _uuid_binds(sql: str, *names: str) -> Any:
    return text(sql).bindparams(*(bindparam(name, type_=Uuid()) for name in names))


def _seed_calendar_rows(conn: Connection) -> uuid.UUID:
    """Memberships of the seeded case for the seeded user (who adds a hearing) and a second user (who does
    not); returns the second user's id."""
    second = uuid.uuid4()
    conn.execute(
        _uuid_binds(_CALENDAR_USER_SQL, "id", "firm"),
        {"id": second, "firm": SEED_IDS["firm"], "email": f"member-{second.hex[:8]}@kovacs.example.hu"},
    )
    for user, role in ((SEED_IDS["user"], "owner"), (second, "viewer")):
        conn.execute(
            _uuid_binds(_MEMBER_SQL, "id", "firm", "case", "user"),
            {
                "id": uuid.uuid4(),
                "firm": SEED_IDS["firm"],
                "case": SEED_IDS["case"],
                "user": user,
                "role": role,
            },
        )
    _insert_hearing(conn)
    return second


def _calendar_flags(conn: Connection) -> dict[uuid.UUID, bool]:
    rows = conn.execute(text(f"SELECT user_id, {CALENDAR_COLUMN} FROM case_members")).all()  # noqa: S608
    return {uuid.UUID(str(user_id)): bool(flag) for user_id, flag in rows}


def test_sqlite_0010_round_trip_backfills_the_calendar_flag_and_restores_the_0009_schema(
    tmp_path: Path,
) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0009.db")
    cfg, engine = _sqlite(tmp_path, "round_trip_0010.db")
    try:
        command.upgrade(reference_cfg, "0009")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "0009")
        with engine.begin() as conn:
            second = _seed_calendar_rows(conn)
        command.upgrade(cfg, "0010")
        with engine.begin() as conn:
            assert user_tables(conn) - {"alembic_version"} == set(expected)  # no new table
            # whoever added a hearing keeps the case in their calendar; the other member starts without it
            assert _calendar_flags(conn) == {SEED_IDS["user"]: True, second: False}
            members = schema_snapshot(conn)["case_members"]
            assert [name for name, _ in members["checks"]] == ["ck_case_members_role"]  # kept
            conn.execute(text(f"UPDATE case_members SET {CALENDAR_COLUMN} = true"))  # noqa: S608
        with pytest.raises(DBAPIError), engine.begin() as conn:
            conn.execute(text(f"UPDATE case_members SET {CALENDAR_COLUMN} = NULL"))  # noqa: S608
        command.downgrade(cfg, "0009")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            assert conn.execute(text("SELECT count(*) FROM case_members")).scalar_one() == 2
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
            # the choices are lost; the backfill sets the hearing's author again
            assert _calendar_flags(conn) == {SEED_IDS["user"]: True, second: False}
    finally:
        reference.dispose()
        engine.dispose()


def test_sqlite_0011_round_trip_adds_the_reminder_times_and_restores_the_0010_schema(tmp_path: Path) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0010.db")
    cfg, engine = _sqlite(tmp_path, "round_trip_0011.db")
    try:
        command.upgrade(reference_cfg, "0010")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "0010")
        with engine.begin() as conn:
            _insert_hearing(conn)
        command.upgrade(cfg, "0011")
        with engine.begin() as conn:
            assert user_tables(conn) - {"alembic_version"} == set(expected)  # no new table
            # the existing firm keeps the deployment's hours and gains the morning reminder; so does the user
            row = conn.execute(
                text(
                    "SELECT hearing_reminder_hour, hearing_morning_reminder_hour, hearing_morning_reminders "
                    "FROM firms"
                )
            ).one()
            assert (row[0], row[1], bool(row[2])) == (None, None, True)
            assert conn.execute(text("SELECT hearing_reminders_morning FROM users")).scalar_one() in (1, True)
            assert conn.execute(text("SELECT morning_reminder_queued_at FROM hearings")).scalar_one() is None
            snapshot = schema_snapshot(conn)
            # the batch rebuilds keep the named CHECKs
            assert [name for name, _ in snapshot["firms"]["checks"]] == [
                "ck_firms_default_content_language",
                "ck_firms_legal_profile",
            ]
            assert [name for name, _ in snapshot["users"]["checks"]] == ["ck_users_locale", "ck_users_role"]
            conn.execute(text("UPDATE firms SET hearing_reminder_hour = 20, hearing_morning_reminders = 0"))
        with pytest.raises(DBAPIError), engine.begin() as conn:
            conn.execute(text("UPDATE users SET hearing_reminders_morning = NULL"))
        command.downgrade(cfg, "0010")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            for table in ("firms", "users", "hearings"):
                assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1, table  # noqa: S608
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
            assert conn.execute(text("SELECT hearing_reminder_hour FROM firms")).scalar_one() is None  # lost
    finally:
        reference.dispose()
        engine.dispose()


def test_sqlite_0012_round_trip_adds_the_advocate_profile_and_restores_0011(tmp_path: Path) -> None:
    reference_cfg, reference = _sqlite(tmp_path, "at_0011.db")
    cfg, engine = _sqlite(tmp_path, "round_trip_0012.db")
    try:
        command.upgrade(reference_cfg, "0011")
        with reference.connect() as conn:
            expected = schema_snapshot(conn)
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "0012")
        with engine.begin() as conn:
            assert user_tables(conn) - {"alembic_version"} == set(expected)  # no new table
            assert conn.execute(text("SELECT advocate_profile FROM users")).scalar_one() is None  # default
            snapshot = schema_snapshot(conn)
            # the batch rebuild keeps the named CHECKs of users
            assert [name for name, _ in snapshot["users"]["checks"]] == ["ck_users_locale", "ck_users_role"]
            conn.execute(
                text("UPDATE users SET advocate_profile = :value"),
                {"value": '{"name": "Adv. A. Example", "designation": "Advocate, High Court"}'},
            )
        command.downgrade(cfg, "0011")
        with engine.connect() as conn:
            assert schema_snapshot(conn) == expected
            assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 1
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _flatten(metadata_diffs(conn)) == []
            assert conn.execute(text("SELECT advocate_profile FROM users")).scalar_one() is None  # lost
    finally:
        reference.dispose()
        engine.dispose()


def test_sqlite_check_constraints_reject_unknown_codes(tmp_path: Path) -> None:
    cfg, engine = _sqlite(tmp_path, "checks.db")
    try:
        command.upgrade(cfg, "0001")
        with engine.begin() as conn:
            seed_0001_rows(conn)
        command.upgrade(cfg, "head")
        for statement in (
            "UPDATE firms SET legal_profile = 'de'",
            "UPDATE firms SET default_content_language = 'de'",
            "UPDATE users SET locale = 'de'",
            "UPDATE cases SET content_language = 'de'",
            "UPDATE documents SET content_language = 'de'",
            "UPDATE chunks SET language = 'de'",
            "UPDATE templates SET language = 'de'",
        ):
            with pytest.raises(DBAPIError), engine.begin() as conn:
                conn.execute(text(statement))
        with engine.begin() as conn:
            conn.execute(text("UPDATE users SET locale = 'hi'"))
            conn.execute(text("UPDATE chunks SET language = 'mr'"))
    finally:
        engine.dispose()


# --------------------------------------------------------------------------- PostgreSQL
@pytest.mark.postgres
def test_postgres_upgrade_head_matches_models_except_fts_index() -> None:
    with temporary_database() as db_url:
        cfg = alembic_config(db_url)
        command.upgrade(cfg, "head")
        engine = create_engine(db_url, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                assert user_tables(conn) == APP_TABLES | {"alembic_version"}
                diffs = _flatten(metadata_diffs(conn))
            # The only differences to the ORM are the migration-only expression indexes ...
            assert sorted((d[0], d[1].name) for d in diffs) == [
                ("remove_index", FTS_INDEX),
                ("remove_index", FTS_DEVA),
                ("remove_index", FTS_EN),
                ("remove_index", FTS_SIMPLE),
            ], diffs
            # ... which alembic/env.py hides from autogenerate, so `alembic check` is clean.
            command.check(cfg)
        finally:
            engine.dispose()


@pytest.mark.postgres
def test_postgres_hardening_objects_exist() -> None:
    with temporary_roles("vd_mig_app") as (app,), temporary_database(connect_roles=(app,)) as db_url:
        command.upgrade(alembic_config(db_url, app_role=app.name), "head")
        engine = create_engine(db_url, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                rls = {
                    row.relname: (row.relrowsecurity, row.relforcerowsecurity)
                    for row in conn.execute(
                        text(
                            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
                            "JOIN pg_namespace n ON n.oid = c.relnamespace "
                            "WHERE n.nspname = 'public' AND c.relkind = 'r'"
                        )
                    )
                }
                assert {t for t, flags in rls.items() if flags == (True, True)} == RLS_TABLES
                assert {t for t, flags in rls.items() if flags == (False, False)} == RLS_EXEMPT_TABLES | {
                    "alembic_version"
                }

                policies = {
                    (row.tablename, row.policyname): (row.cmd, row.qual, row.with_check)
                    for row in conn.execute(
                        text("SELECT tablename, policyname, cmd, qual, with_check FROM pg_policies")
                    )
                }
                assert {t for t, _ in policies} == RLS_TABLES
                for table in RLS_TABLES:
                    cmd, qual, check = policies[(table, "tenant_isolation")]
                    assert cmd == "ALL"
                    assert "current_setting('app.firm_id'::text, true)" in qual
                    assert qual == check
                cmd, qual, check = policies[("audit_events", "audit_insert_untenanted")]
                assert (cmd, qual) == ("INSERT", None)
                assert "firm_id IS NULL" in check

                triggers = {
                    row.tgname
                    for row in conn.execute(
                        text(
                            "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal "
                            "AND tgrelid = 'audit_events'::regclass"
                        )
                    )
                }
                assert triggers == {"audit_events_append_only", "audit_events_no_truncate"}

                indexdefs = dict(
                    conn.execute(
                        text(
                            "SELECT indexname, indexdef FROM pg_indexes WHERE indexname LIKE 'ix_chunks_fts%'"
                        )
                    ).all()
                )
                assert set(indexdefs) == {FTS_INDEX, FTS_EN, FTS_DEVA, FTS_SIMPLE}
                assert indexdefs[FTS_INDEX].endswith("USING gin (to_tsvector('hungarian'::regconfig, text))")
                assert indexdefs[FTS_SIMPLE].endswith("USING gin (to_tsvector('simple'::regconfig, text))")
                assert indexdefs[FTS_EN].endswith(
                    "USING gin (to_tsvector('english'::regconfig, text)) "
                    "WHERE ((language)::text = 'en'::text)"
                )
                deva = indexdefs[FTS_DEVA]
                assert "USING gin (to_tsvector('simple'::regconfig, translate(text, " in deva
                assert (
                    "WHERE ((language)::text = ANY ((ARRAY['hi'::character varying, 'mr'::character" in deva
                )
                # translate() in the index expression folds exactly like text.scripts.fold_search
                qa = "\N{DEVANAGARI LETTER KA}\N{DEVANAGARI SIGN NUKTA}"  # QA after NFC (decomposed)
                eyelash_ra = "\N{DEVANAGARI LETTER RRA}\N{DEVANAGARI VOWEL SIGN AA}"
                # A mixed probe; the danda ends a Hindi word (Marathi ends sentences with the full stop).
                sample = f"धनादेश क्रमांक ००४५१२ {qa}ानून हा\N{DEVANAGARI SIGN CANDRABINDU} {eyelash_ra} नहीं।"
                folded = conn.execute(
                    text(
                        f"SELECT translate(:t, {sql_unicode_literal(SEARCH_FOLD_FROM)}, "
                        f"{sql_unicode_literal(SEARCH_FOLD_TO)})"
                    ),
                    {"t": sample},
                ).scalar_one()
                assert folded == fold_search(sample) == "धनादेश क्रमांक 004512 कानून हां रा नहीं "

                grants: dict[str, set[str]] = {}
                for row in conn.execute(
                    text(
                        "SELECT table_name, privilege_type FROM information_schema.role_table_grants "
                        "WHERE grantee = :r"
                    ),
                    {"r": app.name},
                ):
                    grants.setdefault(row.table_name, set()).add(row.privilege_type)
                dml = {"SELECT", "INSERT", "UPDATE", "DELETE"}
                assert grants == {t: dml for t in APP_TABLES - {"audit_events"}} | {
                    "audit_events": {"SELECT", "INSERT"}
                }
        finally:
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_base_is_complete_and_repeatable() -> None:
    with temporary_roles("vd_mig_app") as (app,), temporary_database(connect_roles=(app,)) as db_url:
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        engine = create_engine(db_url, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                assert user_tables(conn) == {"alembic_version"}
                leftovers = conn.execute(
                    text(
                        "SELECT (SELECT count(*) FROM pg_policies) AS policies, "
                        "(SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal) AS triggers, "
                        "(SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                        " WHERE n.nspname = 'public') AS functions, "
                        "(SELECT count(*) FROM pg_indexes WHERE schemaname = 'public' "
                        " AND tablename <> 'alembic_version') AS indexes, "
                        "(SELECT count(*) FROM information_schema.role_table_grants WHERE grantee = :r) "
                        " AS grants"
                    ),
                    {"r": app.name},
                ).one()
                assert tuple(leftovers) == (0, 0, 0, 0, 0)
            # The full cycle works again (no leftover object blocks a re-upgrade).
            command.upgrade(cfg, "head")
            with engine.connect() as conn:
                assert user_tables(conn) == APP_TABLES | {"alembic_version"}
            command.downgrade(cfg, "base")
        finally:
            engine.dispose()


@pytest.mark.postgres
def test_postgres_upgrade_without_app_role_skips_grants() -> None:
    with temporary_database() as db_url:
        missing = f"vd_missing_{secrets.token_hex(4)}"
        command.upgrade(alembic_config(db_url, app_role=missing), "head")
        engine = create_engine(db_url, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                assert user_tables(conn) == APP_TABLES | {"alembic_version"}
        finally:
            engine.dispose()
        command.downgrade(alembic_config(db_url, app_role=missing), "base")


@pytest.mark.postgres
def test_postgres_concurrent_upgrades_serialise() -> None:
    """Two `alembic upgrade head` processes racing on one database: the advisory lock serialises them."""
    with temporary_database() as db_url:
        env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("VERDICTUM_")},
            "VERDICTUM_MIGRATION_DATABASE_URL": db_url.render_as_string(hide_password=False),
        }
        argv = [sys.executable, "-m", "alembic", "-c", str(BACKEND_DIR / "alembic.ini"), "upgrade", "head"]
        procs = [
            subprocess.Popen(  # noqa: S603 - fixed argv, test-only
                argv, cwd=BACKEND_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )
            for _ in range(2)
        ]
        outputs = [proc.communicate(timeout=180)[0].decode("utf-8", "replace") for proc in procs]
        assert [proc.returncode for proc in procs] == [0, 0], outputs
        # Exactly one process applied the revisions; the other found them already applied.
        assert sum("Running upgrade  -> 0001" in out for out in outputs) == 1, outputs
        assert sum("Running upgrade 0001 -> 0002" in out for out in outputs) == 1, outputs
        assert str(db_url.password) not in "".join(outputs)  # the URL/password is never logged
        engine = create_engine(db_url, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        finally:
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0002_restores_the_exact_0001_schema() -> None:
    with (
        temporary_roles("vd_mig_app") as (app,),
        temporary_database(connect_roles=(app,)) as reference_url,
        temporary_database(connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(reference_url, app_role=app.name), "0001")
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "0001")
        reference = create_engine(reference_url, poolclass=NullPool)
        engine = create_engine(db_url, poolclass=NullPool)
        try:
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
                assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0001"
            command.upgrade(cfg, "head")  # the cycle works again, grants and policies included
            with engine.connect() as conn:
                catalog = without_later_tables(pg_catalog_snapshot(conn, app.name))
                assert catalog["policies"] == expected[1]["policies"]
                assert catalog["grants"] == expected[1]["grants"]
                assert {name for name, _ in catalog["indexdefs"]} - {
                    name for name, _ in expected[1]["indexdefs"]
                } == {
                    FTS_EN,
                    FTS_DEVA,
                    FTS_SIMPLE,
                    FEED_UNIQUE,  # revision 0009: the unique index of users.calendar_feed_token_hash
                }
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0004_restores_the_exact_0003_schema() -> None:
    with (
        temporary_roles("vd_mig_app") as (app,),
        temporary_database(connect_roles=(app,)) as reference_url,
        temporary_database(connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(reference_url, app_role=app.name), "0003")
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "head")
        engine = create_engine(db_url, poolclass=NullPool)
        reference = create_engine(reference_url, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                columns = {col["name"]: col for col in inspect(conn).get_columns("firms")}
                assert columns["ai_model_settings"]["nullable"] is True
                assert type(columns["ai_model_settings"]["type"]).__name__ == "JSONB"
            command.downgrade(cfg, "0003")
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
            command.upgrade(cfg, "head")  # the cycle works again; grants and policies are unchanged
            with engine.connect() as conn:
                catalog = without_later_tables(pg_catalog_snapshot(conn, app.name))
                assert catalog["policies"] == expected[1]["policies"]
                assert catalog["grants"] == expected[1]["grants"]
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0005_restores_the_exact_0004_schema() -> None:
    with (
        temporary_roles("vd_mig_app") as (app,),
        temporary_database(connect_roles=(app,)) as reference_url,
        temporary_database(connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(reference_url, app_role=app.name), "0004")
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "0001")
        engine = create_engine(db_url, poolclass=NullPool)
        reference = create_engine(reference_url, poolclass=NullPool)
        try:
            with engine.begin() as conn:
                seed_0001_rows(conn)
            command.upgrade(cfg, "head")
            with engine.begin() as conn:
                catalog = pg_catalog_snapshot(conn, app.name)
                assert (BUDGET_ALERTS, True, True) in catalog["rls"]  # ENABLE + FORCE
                policies = [p for p in catalog["policies"] if p[0] == BUDGET_ALERTS]
                assert [(p[1], p[2]) for p in policies] == [("tenant_isolation", "ALL")]
                assert "current_setting('app.firm_id'::text, true)" in policies[0][3]
                assert policies[0][3] == policies[0][4]  # USING == WITH CHECK
                assert sorted(g[1] for g in catalog["grants"] if g[0] == BUDGET_ALERTS) == [
                    "DELETE",
                    "INSERT",
                    "SELECT",
                    "UPDATE",
                ]
                _insert_alert(conn, 100)  # a row that the downgrade drops with the table
            command.downgrade(cfg, "0004")
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
                assert conn.execute(text("SELECT count(*) FROM firms")).scalar_one() == 1
            command.upgrade(cfg, "head")  # the cycle works again, and the schema matches the models
            with engine.connect() as conn:
                assert BUDGET_ALERTS in user_tables(conn)
            command.check(cfg)
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0006_restores_the_exact_0005_schema() -> None:
    with (
        temporary_roles("vd_mig_app") as (app,),
        temporary_database(connect_roles=(app,)) as reference_url,
        temporary_database(connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(reference_url, app_role=app.name), "0005")
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "0001")
        engine = create_engine(db_url, poolclass=NullPool)
        reference = create_engine(reference_url, poolclass=NullPool)
        try:
            with engine.begin() as conn:
                seed_0001_rows(conn)
            command.upgrade(cfg, "0005")
            with engine.begin() as conn:
                _insert_usage(conn)
            command.upgrade(cfg, "head")
            with engine.begin() as conn:
                for table, column in (("firms", "ai_batch_drafting"), ("ai_usage", "batch")):
                    columns = {col["name"]: col for col in inspect(conn).get_columns(table)}
                    assert columns[column]["nullable"] is False
                    assert type(columns[column]["type"]).__name__ == "BOOLEAN"
                    assert columns[column]["default"] == "false"
                assert conn.execute(text("SELECT ai_batch_drafting FROM firms")).scalar_one() is False
                assert conn.execute(text("SELECT batch FROM ai_usage")).scalar_one() is False
                catalog = pg_catalog_snapshot(conn, app.name)
                assert ("ai_usage", True, True) in catalog["rls"]  # still ENABLE + FORCE
                assert ("firms", False, False) in catalog["rls"]  # still RLS-exempt by design
            command.downgrade(cfg, "0005")
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
                assert conn.execute(text("SELECT count(*) FROM ai_usage")).scalar_one() == 1
            command.upgrade(cfg, "head")  # the cycle works again, and the schema matches the models
            command.check(cfg)
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0007_restores_the_exact_0006_schema() -> None:
    with (
        temporary_roles("vd_mig_app") as (app,),
        temporary_database(connect_roles=(app,)) as reference_url,
        temporary_database(connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(reference_url, app_role=app.name), "0006")
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "0001")
        engine = create_engine(db_url, poolclass=NullPool)
        reference = create_engine(reference_url, poolclass=NullPool)
        try:
            with engine.begin() as conn:
                seed_0001_rows(conn)
            command.upgrade(cfg, "head")
            with engine.begin() as conn:
                columns = {col["name"]: col for col in inspect(conn).get_columns("cases")}
                for column in COURT_COLUMNS:
                    assert columns[column]["nullable"] is True, column
                assert conn.execute(text("SELECT court_name, filing_date FROM cases")).one() == (None, None)
                _insert_hearing(conn)
                catalog = pg_catalog_snapshot(conn, app.name)
                assert (HEARINGS, True, True) in catalog["rls"]  # ENABLE + FORCE
                assert ("cases", True, True) in catalog["rls"]  # unchanged
            command.downgrade(cfg, "0006")
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
                assert conn.execute(text("SELECT count(*) FROM cases")).scalar_one() == 1
            command.upgrade(cfg, "head")  # the cycle works again, and the schema matches the models
            command.check(cfg)
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0008_restores_the_exact_0007_schema() -> None:
    with (
        temporary_roles("vd_mig_app") as (app,),
        temporary_database(connect_roles=(app,)) as reference_url,
        temporary_database(connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(reference_url, app_role=app.name), "0007")
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "0001")
        engine = create_engine(db_url, poolclass=NullPool)
        reference = create_engine(reference_url, poolclass=NullPool)
        try:
            with engine.begin() as conn:
                seed_0001_rows(conn)
            command.upgrade(cfg, "0008")
            with engine.begin() as conn:
                columns = {col["name"]: col for col in inspect(conn).get_columns("users")}
                assert columns["hearing_reminders"]["nullable"] is False
                assert type(columns["hearing_reminders"]["type"]).__name__ == "BOOLEAN"
                assert columns["hearing_reminders"]["default"] == "true"
                assert conn.execute(text("SELECT hearing_reminders FROM users")).scalar_one() is True
                catalog = pg_catalog_snapshot(conn, app.name)
                assert ("users", False, False) in catalog["rls"]  # still RLS-exempt by design
            command.downgrade(cfg, "0007")
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
                assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 1
            command.upgrade(cfg, "head")  # the cycle works again, and the schema matches the models
            command.check(cfg)
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0009_restores_the_exact_0008_schema() -> None:
    with (
        temporary_roles("vd_mig_app") as (app,),
        temporary_database(connect_roles=(app,)) as reference_url,
        temporary_database(connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(reference_url, app_role=app.name), "0008")
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "0001")
        engine = create_engine(db_url, poolclass=NullPool)
        reference = create_engine(reference_url, poolclass=NullPool)
        try:
            with engine.begin() as conn:
                seed_0001_rows(conn)
            command.upgrade(cfg, "0009")
            with engine.begin() as conn:
                columns = {col["name"]: col for col in inspect(conn).get_columns("users")}
                for column in FEED_COLUMNS:
                    assert columns[column]["nullable"] is True, column
                uniques = {
                    u["name"]: u["column_names"] for u in inspect(conn).get_unique_constraints("users")
                }
                assert uniques[FEED_UNIQUE] == ["calendar_feed_token_hash"]
                assert conn.execute(text("SELECT calendar_feed_token_hash FROM users")).scalar_one() is None
                catalog = pg_catalog_snapshot(conn, app.name)
                assert ("users", False, False) in catalog["rls"]  # still RLS-exempt by design
            command.downgrade(cfg, "0008")
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
                assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 1
            command.upgrade(cfg, "head")  # the cycle works again, and the schema matches the models
            command.check(cfg)
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0010_restores_the_exact_0009_schema_and_the_backfill_works_under_rls() -> None:
    """Run as the schema owner without ``BYPASSRLS`` (as in production, ``deploy/postgres/init``), whom the
    ``FORCE`` policies of ``case_members`` and ``hearings`` bind: the backfill finds the rows only because it
    sets each firm's tenant, and leaves no tenant set behind."""
    with (
        temporary_roles("vd_mig_owner", "vd_mig_app") as (owner, app),
        temporary_database(owner=owner, connect_roles=(app,)) as reference_url,
        temporary_database(owner=owner, connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(owner.url_for(reference_url), app_role=app.name), "0009")
        cfg = alembic_config(owner.url_for(db_url), app_role=app.name)
        command.upgrade(cfg, "0001")
        engine = create_engine(db_url, poolclass=NullPool)  # the superuser: writes past RLS
        reference = create_engine(reference_url, poolclass=NullPool)
        try:
            with engine.begin() as conn:
                seed_0001_rows(conn)
            command.upgrade(cfg, "0009")
            with engine.begin() as conn:
                second = _seed_calendar_rows(conn)
                catalog = pg_catalog_snapshot(conn, app.name)
                assert ("case_members", True, True) in catalog["rls"]
                assert (HEARINGS, True, True) in catalog["rls"]
            command.upgrade(cfg, "0010")
            with engine.begin() as conn:
                columns = {col["name"]: col for col in inspect(conn).get_columns("case_members")}
                assert columns[CALENDAR_COLUMN]["nullable"] is False
                assert type(columns[CALENDAR_COLUMN]["type"]).__name__ == "BOOLEAN"
                assert columns[CALENDAR_COLUMN]["default"] == "false"
                assert _calendar_flags(conn) == {SEED_IDS["user"]: True, second: False}
                catalog = pg_catalog_snapshot(conn, app.name)
                assert ("case_members", True, True) in catalog["rls"]  # unchanged: ENABLE + FORCE
            command.downgrade(cfg, "0009")
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
                assert conn.execute(text("SELECT count(*) FROM case_members")).scalar_one() == 2
            command.upgrade(cfg, "head")  # the cycle works again, and the schema matches the models
            command.check(cfg)
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0011_restores_the_exact_0010_schema() -> None:
    with (
        temporary_roles("vd_mig_app") as (app,),
        temporary_database(connect_roles=(app,)) as reference_url,
        temporary_database(connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(reference_url, app_role=app.name), "0010")
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "0001")
        engine = create_engine(db_url, poolclass=NullPool)
        reference = create_engine(reference_url, poolclass=NullPool)
        try:
            with engine.begin() as conn:
                seed_0001_rows(conn)
            command.upgrade(cfg, "0011")
            with engine.begin() as conn:
                inspector = inspect(conn)
                columns = {
                    (table, col["name"]): col
                    for table in ("firms", "hearings", "users")
                    for col in inspector.get_columns(table)
                }
                for key in (("firms", "hearing_reminder_hour"), ("firms", "hearing_morning_reminder_hour")):
                    assert columns[key]["nullable"] is True, key
                    assert type(columns[key]["type"]).__name__ == "INTEGER", key
                assert columns[("hearings", "morning_reminder_queued_at")]["nullable"] is True
                for key in (("firms", "hearing_morning_reminders"), ("users", "hearing_reminders_morning")):
                    assert columns[key]["nullable"] is False, key
                    assert columns[key]["default"] == "true", key
                assert conn.execute(text("SELECT hearing_morning_reminders FROM firms")).scalar_one() is True
                assert conn.execute(text("SELECT hearing_reminders_morning FROM users")).scalar_one() is True
                catalog = pg_catalog_snapshot(conn, app.name)
                assert ("users", False, False) in catalog["rls"] and ("firms", False, False) in catalog["rls"]
                assert (HEARINGS, True, True) in catalog["rls"]  # unchanged
            command.downgrade(cfg, "0010")
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
                assert conn.execute(text("SELECT count(*) FROM firms")).scalar_one() == 1
            command.upgrade(cfg, "head")  # the cycle works again, and the schema matches the models
            command.check(cfg)
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_downgrade_0012_restores_the_exact_0011_schema() -> None:
    with (
        temporary_roles("vd_mig_app") as (app,),
        temporary_database(connect_roles=(app,)) as reference_url,
        temporary_database(connect_roles=(app,)) as db_url,
    ):
        command.upgrade(alembic_config(reference_url, app_role=app.name), "0011")
        cfg = alembic_config(db_url, app_role=app.name)
        command.upgrade(cfg, "0001")
        engine = create_engine(db_url, poolclass=NullPool)
        reference = create_engine(reference_url, poolclass=NullPool)
        try:
            with engine.begin() as conn:
                seed_0001_rows(conn)
            command.upgrade(cfg, "0012")
            with engine.begin() as conn:
                columns = {col["name"]: col for col in inspect(conn).get_columns("users")}
                assert columns[ADVOCATE_COLUMN]["nullable"] is True
                assert type(columns[ADVOCATE_COLUMN]["type"]).__name__ == "JSONB"
                assert conn.execute(text("SELECT advocate_profile FROM users")).scalar_one() is None
                catalog = pg_catalog_snapshot(conn, app.name)
                assert ("users", False, False) in catalog["rls"]  # still RLS-exempt
            command.downgrade(cfg, "0011")
            with reference.connect() as conn:
                expected = (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name))
            with engine.connect() as conn:
                assert (schema_snapshot(conn), pg_catalog_snapshot(conn, app.name)) == expected
                assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 1
            command.upgrade(cfg, "head")  # the cycle works again, and the schema matches the models
            command.check(cfg)
        finally:
            reference.dispose()
            engine.dispose()


@pytest.mark.postgres
def test_postgres_existing_rows_are_backfilled_and_locales_fall_back_on_downgrade() -> None:
    with temporary_database() as db_url:
        cfg = alembic_config(db_url)
        command.upgrade(cfg, "0001")
        engine = create_engine(db_url, poolclass=NullPool)
        try:
            with engine.begin() as conn:
                seed_0001_rows(conn)
            command.upgrade(cfg, "head")
            with engine.begin() as conn:
                assert_backfilled(conn)
                conn.execute(text("UPDATE users SET locale = 'hi'"))
                conn.execute(text("UPDATE chunks SET language = 'mr', text = 'धनादेश क्रमांक ००४५१२ परत आला.'"))
                for statement in ("UPDATE users SET locale = 'de'", "UPDATE firms SET legal_profile = 'xx'"):
                    with pytest.raises(DBAPIError), conn.begin_nested():
                        conn.execute(text(statement))
            command.downgrade(cfg, "0001")
            with engine.connect() as conn:
                assert conn.execute(text("SELECT locale FROM users")).scalar_one() == "en"
                assert (
                    conn.execute(text("SELECT text FROM chunks")).scalar_one()
                    == "धनादेश क्रमांक ००४५१२ परत आला."
                )
        finally:
            engine.dispose()


@pytest.mark.postgres
def test_postgres_migration_0002_requires_a_utf8_database() -> None:
    with temporary_database(encoding="LATIN2") as db_url:
        cfg = alembic_config(db_url)
        command.upgrade(cfg, "0001")
        with pytest.raises(DBAPIError, match="needs a UTF8 database \\(server_encoding is LATIN2\\)"):
            command.upgrade(cfg, "head")
        engine = create_engine(db_url, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                # the migration transaction rolled back: still exactly at 0001
                assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0001"
                columns = {col["name"] for col in inspect(conn).get_columns("firms")}
                assert "legal_profile" not in columns and "ocr_vision_fallback" not in columns
        finally:
            engine.dispose()

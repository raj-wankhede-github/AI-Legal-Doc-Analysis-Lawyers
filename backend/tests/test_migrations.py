"""Alembic migrations: schema parity with the ORM, PostgreSQL hardening objects, complete downgrade.

* SQLite + offline (``--sql``) tests always run.
* ``@pytest.mark.postgres`` tests need ``VERDICTUM_TEST_DATABASE_URL`` pointing at a role that may
  ``CREATE DATABASE`` / ``CREATE ROLE`` (e.g. the ``postgres`` superuser of a throwaway container). Each test
  works in its own temporary database (dropped afterwards), so it never touches the shared test database.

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
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, Connection, Engine, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

import verdictum.models  # noqa: F401 - registers every table
from verdictum.db import Base

BACKEND_DIR = Path(__file__).resolve().parents[1]
PG_URL_ENV = "VERDICTUM_TEST_DATABASE_URL"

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
    }
)
RLS_EXEMPT_TABLES = frozenset(
    {"firms", "users", "auth_sessions", "invitations", "rate_limit_buckets", "jobs"}
)
APP_TABLES = RLS_TABLES | RLS_EXEMPT_TABLES
FTS_INDEX = "ix_chunks_fts"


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
    *, owner: PgRole | None = None, connect_roles: tuple[PgRole, ...] = ()
) -> Iterator[URL]:
    """Create an empty database (optionally owned by ``owner``); yield its admin URL; drop it afterwards."""
    admin = pg_admin_url()
    name = f"vdtest_{uuid.uuid4().hex[:16]}"
    engine = _admin_engine(admin)
    try:
        with engine.connect() as conn:
            try:
                owner_clause = f' OWNER "{owner.name}"' if owner else ""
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


def test_offline_sql_downgrade_reverses_everything() -> None:
    cfg = alembic_config("postgresql+psycopg://user:pw@db.invalid/verdictum", app_role="app_role_x")
    command.downgrade(cfg, "head:base", sql=True)
    sql = offline_sql(cfg)
    assert "REVOKE ALL ON TABLE" in sql
    assert "DROP TRIGGER IF EXISTS audit_events_append_only ON audit_events" in sql
    assert "DROP FUNCTION IF EXISTS audit_events_reject_change()" in sql
    assert f"DROP INDEX IF EXISTS {FTS_INDEX}" in sql
    for table in RLS_TABLES:
        assert f"DROP POLICY IF EXISTS tenant_isolation ON {table}" in sql
        assert f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY" in sql
    for table in APP_TABLES:
        assert f"DROP TABLE {table}" in sql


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
            # The only difference to the ORM is the migration-only expression index ...
            assert [(d[0], d[1].name) for d in diffs] == [("remove_index", FTS_INDEX)], diffs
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

                indexdef = conn.execute(
                    text("SELECT indexdef FROM pg_indexes WHERE indexname = :n"), {"n": FTS_INDEX}
                ).scalar_one()
                assert "USING gin (to_tsvector('hungarian'::regconfig, text))" in indexdef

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
        # Exactly one process applied the revision; the other found it already applied.
        assert sum("Running upgrade  -> 0001" in out for out in outputs) == 1, outputs
        assert str(db_url.password) not in "".join(outputs)  # the URL/password is never logged
        engine = create_engine(db_url, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0001"
        finally:
            engine.dispose()

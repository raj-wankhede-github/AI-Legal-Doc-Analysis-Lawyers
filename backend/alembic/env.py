"""Alembic environment for Verdictum.

Database URL (first match wins):

1. ``config.attributes["database_url"]`` or an open ``config.attributes["connection"]`` (programmatic use,
   e.g. tests);
2. ``VERDICTUM_MIGRATION_DATABASE_URL`` — the schema-owner role (owns the tables, runs DDL);
3. ``VERDICTUM_DATABASE_URL`` — fallback for single-role development setups;
4. the application default (``sqlite:///./data/verdictum.db``).

Never put a URL (it contains a password) into ``alembic.ini``. The application role that receives grants is
named by ``VERDICTUM_DB_APP_ROLE`` (default ``verdictum_app``, see ``versions/0001_initial.py``).

On PostgreSQL all pending migrations run in ONE transaction guarded by a transaction-level advisory lock, so
concurrent ``alembic upgrade`` runs (two ``migrate`` containers, a deploy racing a developer) serialise
instead of interleaving DDL, and a failed upgrade leaves the schema untouched.
"""

from __future__ import annotations

import os
from logging.config import fileConfig
from typing import Any

from alembic import context
from sqlalchemy import create_engine, pool, text
from sqlalchemy.engine import Connection

import verdictum.models  # noqa: F401 - registers every table on Base.metadata
from verdictum.config import Settings
from verdictum.db import Base

config = context.config
target_metadata = Base.metadata

MIGRATION_URL_ENV = "VERDICTUM_MIGRATION_DATABASE_URL"
DATABASE_URL_ENV = "VERDICTUM_DATABASE_URL"
# Arbitrary constant identifying "Verdictum schema migration" in pg_locks (fits a signed 64-bit integer).
MIGRATION_LOCK_KEY = 7_265_100_418_001
# Objects that exist only in the migration (PostgreSQL-specific) and are not mapped in the ORM. Autogenerate
# must not propose dropping them.
MIGRATION_ONLY_INDEXES = frozenset(
    {"ix_chunks_fts", "ix_chunks_fts_en", "ix_chunks_fts_deva", "ix_chunks_fts_simple"}
)

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    # disable_existing_loggers=False: running migrations programmatically must not silence app loggers.
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def database_url() -> str:
    explicit = config.attributes.get("database_url")
    if explicit:
        return str(explicit)
    for name in (MIGRATION_URL_ENV, DATABASE_URL_ENV):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    default = Settings.model_fields["database_url"].default
    return str(default)


def include_object(obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any | None) -> bool:
    """Hide migration-only objects from autogenerate (they are intentionally absent from the ORM)."""
    return not (type_ == "index" and reflected and compare_to is None and name in MIGRATION_ONLY_INDEXES)


def _configure(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_object=include_object,
        compare_type=True,
        render_as_batch=connection.dialect.name == "sqlite",
    )


def run_migrations_offline() -> None:
    """Emit SQL to stdout (``alembic upgrade head --sql``) without connecting."""
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run_with_connection(connection: Connection) -> None:
    _configure(connection)
    with context.begin_transaction():
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
        context.run_migrations()


def run_migrations_online() -> None:
    existing = config.attributes.get("connection")
    if existing is not None:
        _run_with_connection(existing)
        return
    engine = create_engine(database_url(), poolclass=pool.NullPool, hide_parameters=True)
    try:
        with engine.connect() as connection:
            _run_with_connection(connection)
            connection.commit()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

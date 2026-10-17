"""Database engine/session factory, declarative ``Base``, column types and the tenant (RLS) hook.

* SQLite (dev/tests) and PostgreSQL 16+ (production) are both supported.
* Datetimes are always timezone-aware UTC (:class:`UTCDateTime` fixes SQLite returning naive values).
* Tenant context: put the firm id in ``session.info["firm_id"]`` (use :func:`set_tenant`). On PostgreSQL an
  ``after_begin`` hook then runs ``SELECT set_config('app.firm_id', :fid, true)`` at the start of every
  transaction so Row-Level Security policies can enforce isolation as a second line of defence.
  On SQLite this is a no-op; application-level ``firm_id`` filters remain the primary control everywhere.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, DateTime, MetaData, Uuid, create_engine, event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Dialect, Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session, SessionTransaction, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator
from starlette.requests import Request

from verdictum import timeutils

if TYPE_CHECKING:
    from verdictum.config import Settings

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class UTCDateTime(TypeDecorator[datetime]):
    """``DateTime(timezone=True)`` that always round-trips aware UTC datetimes (also on SQLite)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        value = timeutils.ensure_utc(value)
        if dialect.name == "sqlite":
            # SQLite stores naive ISO strings; keep them in UTC so lexical comparison == temporal comparison.
            return value.replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return timeutils.ensure_utc(value)


JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow_default() -> datetime:
    """Column default that honours the test clock (``verdictum.timeutils``)."""
    return timeutils.utcnow()


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {  # noqa: RUF012 - SQLAlchemy reads this class attribute
        datetime: UTCDateTime(),
        uuid.UUID: Uuid(),
    }


# --------------------------------------------------------------------------- engine / sessions
def _sqlite_on_connect(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
    finally:
        cursor.close()


def make_engine(settings: Settings) -> Engine:
    """Create the SQLAlchemy engine. Bound parameters are hidden from error messages and logs."""
    url = make_url(settings.database_url)
    kwargs: dict[str, Any] = {"pool_pre_ping": True, "hide_parameters": True}
    if url.get_backend_name() == "sqlite":
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        database = url.database
        if not database or database == ":memory:":
            kwargs["poolclass"] = StaticPool
        else:
            Path(database).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, **kwargs)
        event.listen(engine, "connect", _sqlite_on_connect)
        return engine
    kwargs.update(pool_size=10, max_overflow=10, pool_recycle=1800)
    return create_engine(url, **kwargs)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


# Process-wide factory for scripts (seed, CLI). Unbound until :func:`init_engine` is called. The API uses its
# own factory stored on ``app.state.session_factory`` so tests can run isolated apps side by side.
SessionLocal: sessionmaker[Session] = sessionmaker(autoflush=False, expire_on_commit=False, class_=Session)


def init_engine(settings: Settings) -> Engine:
    """Create an engine from ``settings`` and bind the global :data:`SessionLocal` to it."""
    engine = make_engine(settings)
    SessionLocal.configure(bind=engine)
    return engine


def create_dev_schema(engine: Engine, settings: Settings) -> None:
    """Create all tables directly from the ORM metadata — development/test only (production uses Alembic)."""
    if settings.is_production:
        return
    import verdictum.models  # noqa: F401 - registers every model on Base.metadata

    Base.metadata.create_all(engine)


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency: a session per request, rolled back on error and always closed."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    db = factory()
    try:
        yield db
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


# --------------------------------------------------------------------------- tenant context (RLS)
TENANT_KEY = "firm_id"


def _apply_tenant(connection: Connection, firm_id: str) -> None:
    connection.execute(text("SELECT set_config('app.firm_id', :fid, true)"), {"fid": firm_id})


@event.listens_for(Session, "after_begin")
def _set_tenant_on_begin(session: Session, _transaction: SessionTransaction, connection: Connection) -> None:
    firm_id = session.info.get(TENANT_KEY)
    if firm_id and connection.dialect.name == "postgresql":
        _apply_tenant(connection, str(firm_id))


def set_tenant(db: Session, firm_id: uuid.UUID | str | None) -> None:
    """Scope ``db`` to ``firm_id`` for PostgreSQL RLS (current and all following transactions).

    Passing ``None`` clears the tenant for subsequent transactions.
    """
    if firm_id is None:
        db.info.pop(TENANT_KEY, None)
        return
    fid = str(uuid.UUID(str(firm_id)))
    db.info[TENANT_KEY] = fid
    if db.in_transaction():
        connection = db.connection()
        if connection.dialect.name == "postgresql":
            _apply_tenant(connection, fid)

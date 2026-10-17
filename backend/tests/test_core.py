"""Core infrastructure: clock, JSON logging, database types, constraints and tenant context."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.factories import make_firm, make_user
from verdictum import timeutils
from verdictum.db import UTCDateTime, set_tenant
from verdictum.logging import JsonFormatter, request_id_var
from verdictum.models import Base, CaseMember, Firm, User
from verdictum.security import rate_limit


# --------------------------------------------------------------------------- clock
def test_utcnow_is_aware_and_overridable():
    now = timeutils.utcnow()
    assert now.tzinfo is not None and now.utcoffset() == timedelta(0)
    fixed = datetime(2030, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=2)))
    timeutils.set_clock(lambda: fixed)
    assert timeutils.utcnow() == datetime(2030, 1, 1, 10, 0, tzinfo=UTC)
    timeutils.set_clock(None)
    assert timeutils.utcnow().year >= 2026


def test_ensure_utc_and_isoformat():
    assert timeutils.ensure_utc(datetime(2026, 1, 1, 8, 0)) == datetime(2026, 1, 1, 8, 0, tzinfo=UTC)
    assert timeutils.isoformat(datetime(2026, 1, 1, 8, 0, tzinfo=UTC)) == "2026-01-01T08:00:00Z"
    assert timeutils.isoformat(None) is None


def test_frozen_time_fixture(frozen_time):
    start = timeutils.utcnow()
    frozen_time.advance(minutes=5)
    assert timeutils.utcnow() - start == timedelta(minutes=5)


# --------------------------------------------------------------------------- logging
def _format(record_kwargs: dict, **extra) -> dict:
    record = logging.LogRecord("verdictum.test", logging.INFO, __file__, 1, "hello %s", ("world",), None)
    for key, value in {**record_kwargs, **extra}.items():
        setattr(record, key, value)
    return json.loads(JsonFormatter().format(record))


def test_json_formatter_includes_request_id_and_redacts_secrets():
    token = request_id_var.set("req-123456")
    try:
        payload = _format({}, password="hunter2", session_token="abc", case_id="c1", status=200)
    finally:
        request_id_var.reset(token)
    assert payload["msg"] == "hello world"
    assert payload["level"] == "INFO"
    assert payload["request_id"] == "req-123456"
    assert payload["password"] == "[redacted]"
    assert payload["session_token"] == "[redacted]"
    assert payload["case_id"] == "c1" and payload["status"] == 200
    assert payload["ts"].endswith("Z")


@pytest.mark.parametrize(
    ("key", "sensitive"),
    [
        ("password", True),
        ("new_password", True),
        ("session_token", True),
        ("token_hash", True),
        ("otpauth_uri", True),
        ("x-api-key", True),
        ("apiKey", True),
        ("mfa_secret", True),
        ("code", True),
        ("text", True),
        ("input_tokens", False),
        ("cache_read_input_tokens", False),
        ("error_code", False),
        ("key", False),
        ("case_id", False),
    ],
)
def test_sensitive_key_detection(key, sensitive):
    from verdictum.logging import is_sensitive_key

    assert is_sensitive_key(key) is sensitive


def test_json_formatter_renders_exceptions():
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    payload = json.loads(JsonFormatter().format(record))
    assert payload["exc_type"] == "ValueError"
    assert "Traceback" in payload["exc"]


# --------------------------------------------------------------------------- database
def test_utc_datetime_type_normalises_values():
    from sqlalchemy.dialects import postgresql, sqlite

    t = UTCDateTime()
    aware = datetime(2026, 5, 1, 12, 0, tzinfo=timezone(timedelta(hours=2)))
    assert t.process_bind_param(aware, sqlite.dialect()) == datetime(2026, 5, 1, 10, 0)
    assert t.process_bind_param(aware, postgresql.dialect()) == datetime(2026, 5, 1, 10, 0, tzinfo=UTC)
    assert t.process_bind_param(datetime(2026, 5, 1, 10, 0), sqlite.dialect()) == datetime(2026, 5, 1, 10, 0)
    assert t.process_result_value(datetime(2026, 5, 1, 10, 0), sqlite.dialect()).tzinfo == UTC
    assert t.process_bind_param(None, sqlite.dialect()) is None


def test_datetimes_round_trip_as_aware_utc(db):
    firm = make_firm(db)
    user = make_user(db, firm)
    user.locked_until = datetime(2026, 5, 1, 14, 0, tzinfo=timezone(timedelta(hours=2)))
    db.commit()
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.locked_until == datetime(2026, 5, 1, 12, 0, tzinfo=UTC)
    assert stored.created_at.tzinfo is not None


def test_sqlite_enforces_foreign_keys_and_check_constraints(db):
    db.add(
        User(
            id=uuid.uuid4(),
            firm_id=uuid.uuid4(),
            email="orphan@x.hu",
            full_name="X",
            password_hash="h",
            role="lawyer",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    firm = make_firm(db)
    db.add(
        User(
            id=uuid.uuid4(), firm_id=firm.id, email="bad@x.hu", full_name="X", password_hash="h", role="root"
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_unique_case_membership(db):
    from tests.factories import make_case

    firm = make_firm(db)
    owner = make_user(db, firm)
    case = make_case(db, firm, owner)
    db.add(CaseMember(id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, user_id=owner.id, role="viewer"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_case_deletion_cascades_to_members(db):
    from tests.factories import make_case, make_document
    from verdictum.models import Case, Chunk, Document

    firm = make_firm(db)
    owner = make_user(db, firm)
    case = make_case(db, firm, owner)
    make_document(db, case, owner, pages=["a\n\nb", "c"])
    db.delete(db.get(Case, case.id))
    db.commit()
    assert db.query(CaseMember).count() == 0
    assert db.query(Document).count() == 0
    assert db.query(Chunk).count() == 0


def test_all_spec_tables_exist():
    expected = {
        "firms",
        "users",
        "taxonomy_items",
        "auth_sessions",
        "invitations",
        "rate_limit_buckets",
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
        "jobs",
        "ai_usage",
        "audit_events",
    }
    assert expected <= set(Base.metadata.tables)
    assert "mfa_last_step" in Base.metadata.tables["users"].c


def test_set_tenant_records_and_clears_firm(db):
    firm_id = uuid.uuid4()
    set_tenant(db, firm_id)
    assert db.info["firm_id"] == str(firm_id)
    db.execute(text("SELECT 1"))  # after_begin hook is a no-op on SQLite
    set_tenant(db, None)
    assert "firm_id" not in db.info
    with pytest.raises(ValueError):
        set_tenant(db, "not-a-uuid")


def test_make_document_factory_offsets(db):
    from tests.factories import make_case, make_document
    from verdictum.models import Chunk, DocumentPage

    firm = make_firm(db)
    owner = make_user(db, firm)
    case = make_case(db, firm, owner)
    doc = make_document(db, case, owner, pages=["Első bekezdés.\n\n  Második bekezdés.  ", "Harmadik."])
    chunks = db.query(Chunk).filter(Chunk.document_id == doc.id).order_by(Chunk.chunk_index).all()
    assert [c.text for c in chunks] == ["Első bekezdés.", "Második bekezdés.", "Harmadik."]
    page1 = db.query(DocumentPage).filter(DocumentPage.document_id == doc.id, DocumentPage.page_no == 1).one()
    for chunk in chunks[:2]:
        assert page1.text[chunk.char_start : chunk.char_end] == chunk.text
    assert [c.page_no for c in chunks] == [1, 1, 2]


def test_rate_limit_counter_is_atomic_and_windowed(db, frozen_time):
    results = [rate_limit.check_and_increment(db, "k", 3, 60) for _ in range(4)]
    db.commit()
    assert [r.count for r in results] == [1, 2, 3, 4]
    assert [r.allowed for r in results] == [True, True, True, False]
    assert results[-1].retry_after == 60
    assert rate_limit.peek(db, "k", 3, 60).allowed is False
    frozen_time.advance(seconds=61)
    assert rate_limit.peek(db, "k", 3, 60).count == 0
    fresh = rate_limit.check_and_increment(db, "k", 3, 60)
    assert fresh.count == 1 and fresh.allowed
    rate_limit.reset(db, "k")
    assert rate_limit.peek(db, "k", 3, 60).count == 0
    long_key = "x" * 500
    assert len(rate_limit.bucket_key(long_key)) <= 200
    assert rate_limit.bucket_key(long_key) == rate_limit.bucket_key(long_key)


@pytest.mark.postgres
def test_postgres_tenant_setting_is_applied_per_transaction(db):
    firm = make_firm(db)
    set_tenant(db, firm.id)
    db.commit()
    assert db.execute(text("SELECT current_setting('app.firm_id', true)")).scalar() == str(firm.id)
    db.commit()
    # a new transaction re-applies the tenant via the after_begin hook
    assert db.execute(text("SELECT current_setting('app.firm_id', true)")).scalar() == str(firm.id)
    assert db.get(Firm, firm.id) is not None

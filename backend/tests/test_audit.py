"""Audit log: records, metadata and redaction of sensitive details."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from starlette.requests import Request

from tests.factories import make_firm, make_user
from verdictum.models import AuditEvent
from verdictum.services import audit


def _request(app, ip="203.0.113.7", user_agent="Mozilla/5.0\x00 evil"):
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/x",
        "headers": [(b"user-agent", user_agent.encode())],
        "client": (ip, 5000),
        "app": app,
    }
    return Request(scope)


def test_record_persists_event_with_request_metadata(app, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    case_id = uuid.uuid4()
    event = audit.record(
        db,
        action="case.created",
        actor=user,
        firm_id=firm.id,
        target_type="case",
        target_id=case_id,
        case_id=case_id,
        request=_request(app),
        details={"title_length": 12, "fields": ["title", "case_type"]},
    )
    db.commit()
    db.expire_all()
    stored = db.get(AuditEvent, event.id)
    assert stored.action == "case.created"
    assert stored.actor_user_id == user.id
    assert stored.target_id == str(case_id)
    assert stored.case_id == case_id
    assert stored.ip == "203.0.113.7"
    assert stored.user_agent == "Mozilla/5.0 evil"  # control characters stripped
    assert stored.details == {"title_length": 12, "fields": ["title", "case_type"]}
    assert stored.created_at is not None


def test_record_accepts_actor_id_and_no_request(db):
    firm = make_firm(db)
    actor_id = make_user(db, firm).id
    audit.record(db, action="job.retried", actor=actor_id, firm_id=firm.id)
    audit.record(
        db, action="auth.login.failure", actor=None, firm_id=None, details={"reason": "unknown_account"}
    )
    db.commit()
    events = db.scalars(select(AuditEvent).order_by(AuditEvent.action)).all()
    assert [e.action for e in events] == ["auth.login.failure", "job.retried"]
    assert events[1].actor_user_id == actor_id
    assert events[0].ip is None and events[0].firm_id is None


def test_sensitive_details_are_redacted_and_truncated():
    details = audit.sanitize_details(
        {
            "password": "hunter2",
            "new_password": "x",
            "session_token": "abc",
            "code": "123456",
            "text": "document body",
            "error_code": "pdf_encrypted",
            "nested": {"api_key": "sk-123", "count": 3, "deeper": {"a": {"b": {"c": {"d": 1}}}}},
            "long": "y" * 2000,
            "items": list(range(100)),
            "obj": uuid.UUID(int=1),
        }
    )
    assert details["password"] == "[redacted]"
    assert details["new_password"] == "[redacted]"
    assert details["session_token"] == "[redacted]"
    assert details["code"] == "[redacted]"
    assert details["text"] == "[redacted]"
    assert details["error_code"] == "pdf_encrypted"
    assert details["nested"]["api_key"] == "[redacted]"
    assert details["nested"]["count"] == 3
    assert details["nested"]["deeper"]["a"]["b"]["c"] == "[truncated]"
    assert len(details["long"]) == 501
    assert len(details["items"]) == 50
    assert details["obj"] == str(uuid.UUID(int=1))


def test_login_flow_produces_audit_trail(client, db):
    from tests.factories import login

    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user, "Wrong-Password-11", expect_status=401)
    login(client, user)
    client.post("/api/auth/logout")
    db.expire_all()
    events = db.scalars(select(AuditEvent).order_by(AuditEvent.created_at, AuditEvent.action)).all()
    actions = [e.action for e in events]
    assert actions.count("auth.login.failure") == 1
    assert "auth.login.success" in actions and "auth.logout" in actions
    for e in events:
        assert e.firm_id == firm.id
        assert e.ip  # testclient address recorded
        assert e.user_agent == "pytest-verdictum"
        assert "password" not in str(e.details or {}).lower() or e.details.get("reason") == "bad_password"

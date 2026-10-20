"""Admin audit log: filters, pagination, tenant isolation and the CSV export (injection-safe, UTF-8 BOM)."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests.factories import make_user
from tests.test_admin_support import World, audit_events, error_code, make_world
from verdictum.models import AuditEvent, Firm, User
from verdictum.services import admin as admin_service

NOW = datetime(2026, 3, 20, 12, 0, tzinfo=UTC)
BOM = chr(0xFEFF)


@pytest.fixture
def world(frozen_time, db, make_client) -> World:
    frozen_time.set(NOW)
    return make_world(db, make_client)


def _event(
    db,
    firm: Firm | None,
    action: str,
    *,
    created_at: datetime,
    actor: User | None = None,
    target_type: str | None = "user",
    target_id: str | None = None,
    case_id: uuid.UUID | None = None,
    ip: str | None = "203.0.113.7",
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        id=uuid.uuid4(),
        firm_id=firm.id if firm else None,
        actor_user_id=actor.id if actor else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        case_id=case_id,
        ip=ip,
        user_agent="pytest",
        details=details,
        created_at=created_at,
    )
    db.add(event)
    db.commit()
    return event


@pytest.fixture
def events(world: World) -> dict[str, AuditEvent]:
    db = world.db
    day = timedelta(days=1)
    return {
        "old": _event(db, world.firm, "auth.login.success", created_at=NOW - 10 * day, actor=world.lawyer),
        "invited": _event(
            db,
            world.firm,
            "user.invited",
            created_at=NOW - 2 * day,
            actor=world.admin,
            details={"email": "uj@example.hu", "role": "lawyer"},
        ),
        "updated": _event(db, world.firm, "user.updated", created_at=NOW - day, actor=world.admin),
        "underscore": _event(db, world.firm, "user_custom.event", created_at=NOW - day, actor=world.admin),
        "lookalike": _event(db, world.firm, "userx.created", created_at=NOW - day, actor=world.admin),
        "case": _event(
            db,
            world.firm,
            "case.created",
            created_at=NOW - timedelta(hours=1),
            actor=world.lawyer,
            target_type="case",
            case_id=uuid.uuid4(),
        ),
        "system": _event(db, world.firm, "job.retried", created_at=NOW - timedelta(minutes=5), actor=None),
        "foreign": _event(db, world.other_firm, "user.invited", created_at=NOW, actor=world.other_admin),
        "anonymous": _event(db, None, "auth.login.failure", created_at=NOW, actor=None),
    }


def _list(world: World, query: str = "") -> dict[str, Any]:
    response = world.admin_client.get(f"/api/admin/audit{query}")
    assert response.status_code == 200, response.text
    return response.json()


def _ids(body: dict[str, Any]) -> list[str]:
    return [item["id"] for item in body["items"]]


def _seeded(events: dict[str, AuditEvent], *names: str) -> list[str]:
    return [str(events[n].id) for n in names]


def _newest_first(*rows: AuditEvent) -> list[AuditEvent]:
    """The API order: created_at descending, ties broken by id descending."""
    return sorted(rows, key=lambda e: (e.created_at, e.id.hex), reverse=True)


# --------------------------------------------------------------------------- listing
def test_list_is_firm_scoped_newest_first_with_actor_refs(world, events):
    # only seeded events exist (the admin client logs in lazily below, adding a login event)
    body = _list(world, "?action=user")
    assert body["total"] == 4
    expected = _newest_first(events["updated"], events["underscore"], events["lookalike"], events["invited"])
    assert _ids(body) == [str(e.id) for e in expected]
    full = _list(world)
    ids = _ids(full)
    assert str(events["foreign"].id) not in ids and str(events["anonymous"].id) not in ids
    created = [item["created_at"] for item in full["items"]]
    assert created == sorted(created, reverse=True)
    invited = next(i for i in full["items"] if i["id"] == str(events["invited"].id))
    assert invited == {
        "id": str(events["invited"].id),
        "created_at": "2026-03-18T12:00:00Z",
        "action": "user.invited",
        "actor": {"id": str(world.admin.id), "full_name": world.admin.full_name, "email": world.admin.email},
        "target_type": "user",
        "target_id": None,
        "case_id": None,
        "ip": "203.0.113.7",
        "details": {"email": "uj@example.hu", "role": "lawyer"},
    }
    system = next(i for i in full["items"] if i["id"] == str(events["system"].id))
    assert system["actor"] is None


def test_action_prefix_filter_escapes_like_wildcards(world, events):
    assert set(_ids(_list(world, "?action=user."))) == set(_seeded(events, "invited", "updated"))
    # "_" must be literal, not the LIKE single-character wildcard
    assert _ids(_list(world, "?action=user_")) == _seeded(events, "underscore")
    assert _ids(_list(world, "?action=USER.INVITED")) == _seeded(events, "invited")
    assert _list(world, "?action=nothing.here")["total"] == 0
    # whitespace-only = no filter
    assert _list(world, "?action=%20%20")["total"] == _list(world)["total"]


@pytest.mark.parametrize("action", ["user%", "user*", "auth login", "a" * 101, "user'--"])
def test_invalid_action_filter(world, action):
    response = world.admin_client.get("/api/admin/audit", params={"action": action})
    assert response.status_code == 422
    assert error_code(response) == "validation_error"


def test_actor_and_date_filters(world, events):
    by_lawyer = _list(world, f"?actor_id={world.lawyer.id}")
    assert set(_ids(by_lawyer)) == set(_seeded(events, "old", "case"))
    # inclusive UTC days: 2026-03-18 .. 2026-03-19
    window = _list(world, "?from=2026-03-18&to=2026-03-19")
    assert set(_ids(window)) == set(_seeded(events, "invited", "updated", "underscore", "lookalike"))
    since = _list(world, "?from=2026-03-20&action=case.")
    assert _ids(since) == _seeded(events, "case")
    until = _list(world, "?to=2026-03-10")
    assert _ids(until) == _seeded(events, "old")
    assert _list(world, f"?actor_id={uuid.uuid4()}")["total"] == 0
    # another firm's actor id finds nothing in my firm
    assert _list(world, f"?actor_id={world.other_admin.id}")["total"] == 0


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("?actor_id=not-a-uuid", "validation_error"),
        ("?from=2026-03-20&to=2026-03-01", "invalid_period"),
        ("?from=yesterday", "invalid_period"),
        ("?to=2026-02-31", "invalid_period"),
        ("?limit=201", "validation_error"),
        ("?limit=0", "validation_error"),
        ("?offset=-1", "validation_error"),
    ],
)
def test_invalid_audit_queries(world, query, code):
    response = world.admin_client.get(f"/api/admin/audit{query}")
    assert response.status_code == 422, response.text
    assert error_code(response) == code


def test_pagination(world, events):
    everything = _ids(_list(world, "?limit=200"))
    total = _list(world)["total"]
    assert total == len(everything)
    page = _list(world, "?limit=2&offset=1")
    assert page["total"] == total
    assert _ids(page) == everything[1:3]
    assert _list(world, f"?limit=5&offset={total}")["items"] == []


def test_actor_of_another_firm_is_not_revealed(world):
    _event(world.db, world.firm, "user.updated", created_at=NOW, actor=world.other_admin)
    item = _list(world, "?action=user.updated")["items"][0]
    assert item["actor"] is None


# --------------------------------------------------------------------------- CSV export
def _export(world: World, query: str = "") -> tuple[Any, list[list[str]]]:
    response = world.admin_client.get(f"/api/admin/audit/export.csv{query}")
    assert response.status_code == 200, response.text
    raw = response.content
    assert raw.startswith(BOM.encode("utf-8"))
    text = raw.decode("utf-8")[1:]
    assert "\r\n" in text
    rows = list(csv.reader(io.StringIO(text, newline="")))
    assert rows[0] == list(admin_service.CSV_COLUMNS)
    return response, rows[1:]


def test_csv_export_columns_order_and_headers(world, events):
    response, rows = _export(world, "?action=user.invited")
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="verdictum-audit-') and disposition.endswith('.csv"')
    assert response.headers["x-total-count"] == "1"
    assert response.headers["x-export-truncated"] == "false"
    assert response.headers["cache-control"] == "no-store"
    assert rows == [
        [
            "2026-03-18T12:00:00Z",
            "user.invited",
            world.admin.email,
            "user",
            "",
            "",
            "203.0.113.7",
            '{"email":"uj@example.hu","role":"lawyer"}',
        ]
    ]


def test_csv_export_is_newest_first_firm_scoped_and_filtered(world, events):
    _, rows = _export(world, "?from=2026-03-18&to=2026-03-19")
    expected = _newest_first(events["updated"], events["underscore"], events["lookalike"], events["invited"])
    assert [r[1] for r in rows] == [e.action for e in expected]
    _, everything = _export(world)
    exported_actions = {r[1] for r in everything}
    assert "auth.login.failure" not in exported_actions  # firm-less event
    assert world.other_admin.email not in {r[2] for r in everything}


def test_csv_export_neutralizes_formulas(world):
    formula_user = make_user(world.db, world.firm, email="=1+1@example.hu")
    payloads = ['=HYPERLINK("http://evil")', "+SUM(A1:A9)", "-2+3", "@cmd", "\tTAB", "\rCR", "safe-value"]
    for n, value in enumerate(payloads):
        _event(
            world.db,
            world.firm,
            "document.uploaded",
            created_at=NOW - timedelta(seconds=n),
            actor=formula_user,
            target_type="document",
            target_id=value,
            ip=value[:64],
            details={"filename": value},
        )
    _, rows = _export(world, "?action=document.")
    assert len(rows) == len(payloads)
    by_target = {row[4]: row for row in rows}
    for value in payloads:
        expected = value if value == "safe-value" else "'" + value
        row = by_target[expected]
        assert row[2] == "'=1+1@example.hu"  # actor_email
        assert row[6] == expected  # ip
        assert row[7].startswith("{")  # JSON never starts with a formula character
    for row in rows:
        for cell in row:
            assert not cell.startswith(admin_service.CSV_FORMULA_PREFIXES)


def test_csv_export_keeps_hungarian_accents(world):
    _event(
        world.db,
        world.firm,
        "case.updated",
        created_at=NOW,
        actor=world.lawyer,
        target_type="case",
        details={"title": "Árvíztűrő tükörfúrógép – „idézet”"},
    )
    response, rows = _export(world, "?action=case.updated")
    assert json.loads(rows[0][7]) == {"title": "Árvíztűrő tükörfúrógép – „idézet”"}
    assert "Árvíztűrő".encode() in response.content


def test_profile_switch_and_install_events_are_listed_and_exported(world):
    client = world.admin_client
    assert client.patch("/api/admin/settings", json={"legal_profile": "in"}).status_code == 200
    assert client.patch("/api/admin/settings", json={"legal_profile": "hu"}).status_code == 200
    # the switch back installed the missing HU defaults: a further install adds nothing and records no event
    assert client.post("/api/admin/settings/install-defaults").json()["template_names"] == []
    listed = _list(world, "?action=firm.")
    assert [item["action"] for item in listed["items"]] == ["firm.legal_profile_changed"] * 2
    assert {(item["details"]["from"], item["details"]["to"]) for item in listed["items"]} == {
        ("hu", "in"),
        ("in", "hu"),
    }
    marathi = "कायदेशीर नोटीस – धनादेश अनादर (एनआय कायदा कलम 138) – मराठी"
    response, rows = _export(world, "?action=firm.legal_profile_changed")
    assert len(rows) == 2
    to_india = next(json.loads(r[7]) for r in rows if json.loads(r[7])["to"] == "in")
    assert marathi in to_india["template_names"]
    assert marathi.encode() in response.content  # Devanagari survives the UTF-8 export


def test_csv_export_is_audited_and_excludes_its_own_event(world, events):
    _, rows = _export(world, "?action=user.")
    assert all(r[1] != "audit.exported" for r in rows)
    (event,) = audit_events(world.db, "audit.exported")
    assert event.actor_user_id == world.admin.id
    assert event.details == {
        "filters": {"action": "user.", "actor_id": None, "from": None, "to": None},
        "rows": 2,
    }
    # a second export does list the first export event
    _, rows = _export(world, "?action=audit.")
    assert [r[1] for r in rows] == ["audit.exported"]


def test_csv_export_pages_through_identical_timestamps(world, monkeypatch):
    monkeypatch.setattr(admin_service, "EXPORT_BATCH_SIZE", 2)
    seeded = [
        _event(
            world.db,
            world.firm,
            "draft.exported",
            created_at=NOW - timedelta(minutes=1),
            actor=world.lawyer,
            target_type="draft",
            target_id=f"draft-{n}",
        )
        for n in range(7)
    ]
    _, rows = _export(world, "?action=draft.exported")
    assert len({r[0] for r in rows}) == 1  # all share one timestamp
    # every event exactly once across 4 keyset batches, ties ordered by id (descending)
    assert [r[4] for r in rows] == [e.target_id for e in _newest_first(*seeded)]


def test_csv_export_is_capped(world, monkeypatch):
    monkeypatch.setattr(admin_service, "EXPORT_MAX_ROWS", 3)
    monkeypatch.setattr(admin_service, "EXPORT_BATCH_SIZE", 2)
    for n in range(5):
        _event(world.db, world.firm, "qa.asked", created_at=NOW - timedelta(minutes=n), actor=world.lawyer)
    response, rows = _export(world, "?action=qa.asked")
    assert response.headers["x-total-count"] == "5"
    assert response.headers["x-export-truncated"] == "true"
    assert len(rows) == 3
    assert [r[0] for r in rows] == ["2026-03-20T12:00:00Z", "2026-03-20T11:59:00Z", "2026-03-20T11:58:00Z"]
    assert audit_events(world.db, "audit.exported")[0].details["rows"] == 3


def test_csv_export_rate_limit(world, monkeypatch):
    monkeypatch.setattr(admin_service, "AUDIT_EXPORT_LIMIT", 1)
    assert world.admin_client.get("/api/admin/audit/export.csv").status_code == 200
    limited = world.admin_client.get("/api/admin/audit/export.csv")
    assert limited.status_code == 429
    assert error_code(limited) == "rate_limited"


def test_csv_export_validates_filters(world):
    response = world.admin_client.get("/api/admin/audit/export.csv?from=2026-13-01")
    assert response.status_code == 422
    assert error_code(response) == "invalid_period"
    assert audit_events(world.db, "audit.exported") == []


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=1+1", "'=1+1"),
        ("+1", "'+1"),
        ("-1", "'-1"),
        ("@A1", "'@A1"),
        ("\t=1", "'\t=1"),
        ("\r=1", "'\r=1"),
        ("", ""),
        ("plain", "plain"),
        ("a=1", "a=1"),
        ('{"k":"=1"}', '{"k":"=1"}'),
    ],
)
def test_csv_safe(value, expected):
    assert admin_service.csv_safe(value) == expected


def test_iter_audit_csv_validates_arguments(app):
    with pytest.raises(ValueError):
        list(
            admin_service.iter_audit_csv(
                app.state.session_factory, uuid.uuid4(), admin_service.AuditFilters(), batch_size=0
            )
        )

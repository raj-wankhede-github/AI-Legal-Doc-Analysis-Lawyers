"""Admin AI usage CSV export (FU-37): one row per AI call of a period, firm-scoped, US$ amounts, audited."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests.factories import make_case
from tests.test_admin_support import World, audit_events, error_code, make_usage, make_world
from verdictum.models import Case
from verdictum.services import admin as admin_service

NOW = datetime(2026, 4, 2, 9, 0, tzinfo=UTC)
BOM = "﻿"
MARCH = "?from=2026-03-01&to=2026-03-31"


@pytest.fixture
def world(frozen_time, db, make_client) -> World:
    frozen_time.set(NOW)
    return make_world(db, make_client)


def _at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


def _export(world: World, query: str = MARCH) -> tuple[Any, list[dict[str, str]]]:
    response = world.admin_client.get(f"/api/admin/usage/export.csv{query}")
    assert response.status_code == 200, response.text
    raw = response.content
    assert raw.startswith(BOM.encode("utf-8"))
    text = raw.decode("utf-8")[1:]
    rows = list(csv.reader(io.StringIO(text, newline="")))
    assert rows[0] == list(admin_service.USAGE_CSV_COLUMNS)
    assert all(text_row.endswith("\r\n") for text_row in text.splitlines(keepends=True))
    return response, [dict(zip(rows[0], row, strict=True)) for row in rows[1:]]


@pytest.fixture
def dataset(world: World) -> dict[str, Any]:
    db = world.db
    case_a = make_case(
        db,
        world.firm,
        world.lawyer,
        title="Árvíztűrő Kft. – szerződésszegés",
        reference_no="P.20.123/2026",
        client_name="Árvíztűrő Kft.",
    )
    case_b = make_case(db, world.firm, world.lawyer, title="B ügy – munkajog")
    foreign_case = make_case(
        db, world.other_firm, world.other_admin, title="Idegen ügy", client_name="Idegen"
    )
    rows = {
        "february": make_usage(db, world.firm, created_at=_at(2026, 2, 28, 23, 59, 59), user=world.lawyer),
        "first": make_usage(
            db,
            world.firm,
            created_at=_at(2026, 3, 1),
            cost="0.123456",
            user=world.lawyer,
            case=case_a,
            purpose="analysis.facts",
            input_tokens=1000,
            output_tokens=100,
            cache_read_input_tokens=500,
            cache_creation_input_tokens=200,
        ),
        "batch": make_usage(
            db,
            world.firm,
            created_at=_at(2026, 3, 10, 8),
            cost="2.5",
            user=world.assistant,
            case=case_b,
            purpose="draft.generate",
            model="claude-sonnet-5-5",
            input_tokens=20000,
            output_tokens=4000,
        ),
        "no_case": make_usage(
            db,
            world.firm,
            created_at=_at(2026, 3, 15, 11),
            cost="0",
            purpose="ocr.vision",
            status="refusal",
            input_tokens=300,
            output_tokens=0,
        ),
        # a row pointing at another firm's user and case never reveals them (defence in depth)
        "foreign_refs": make_usage(
            db,
            world.firm,
            created_at=_at(2026, 3, 20, 8),
            user=world.other_admin,
            case=foreign_case,
            purpose="qa",
        ),
        "last": make_usage(
            db,
            world.firm,
            created_at=datetime(2026, 3, 31, 23, 59, 59, 999999, tzinfo=UTC),
            cost="0.044460",
            user=world.admin,
            case=case_a,
            purpose="draft.revise",
            status="truncated",
        ),
        "april": make_usage(db, world.firm, created_at=_at(2026, 4, 1), cost="9", user=world.lawyer),
        "other_firm": make_usage(
            db, world.other_firm, created_at=_at(2026, 3, 10), cost="100", user=world.other_admin
        ),
    }
    rows["batch"].batch = True
    db.commit()
    return {"case_a": case_a, "case_b": case_b, "rows": rows}


def test_export_has_one_row_per_call_of_the_period_oldest_first(world, dataset):
    response, rows = _export(world)
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == (
        'attachment; filename="verdictum-ai-usage-20260301-20260331.csv"'
    )
    assert response.headers["x-total-count"] == "5"
    assert response.headers["x-export-truncated"] == "false"
    assert response.headers["cache-control"] == "no-store"
    case_a, case_b = dataset["case_a"], dataset["case_b"]
    assert rows[0] == {
        "created_at": "2026-03-01T00:00:00Z",
        "case_id": str(case_a.id),
        "case_reference_no": "P.20.123/2026",
        "case_title": "Árvíztűrő Kft. – szerződésszegés",
        "client_name": "Árvíztűrő Kft.",
        "user_name": world.lawyer.full_name,
        "user_email": world.lawyer.email,
        "purpose": "analysis.facts",
        "feature": "analysis",
        "model": "claude-opus-5-5",
        "batch": "no",
        "status": "ok",
        "input_tokens": "1000",
        "output_tokens": "100",
        "cache_read_input_tokens": "500",
        "cache_creation_input_tokens": "200",
        "cost_usd": "0.123456",
    }
    assert [r["created_at"] for r in rows] == [
        "2026-03-01T00:00:00Z",
        "2026-03-10T08:00:00Z",
        "2026-03-15T11:00:00Z",
        "2026-03-20T08:00:00Z",
        "2026-03-31T23:59:59.999999Z",
    ]
    batch = rows[1]
    assert (batch["case_title"], batch["case_reference_no"], batch["client_name"]) == (case_b.title, "", "")
    assert (batch["user_name"], batch["batch"], batch["model"]) == (
        world.assistant.full_name,
        "yes",
        "claude-sonnet-5-5",
    )
    assert (batch["feature"], batch["cost_usd"]) == ("draft", "2.500000")
    no_case = rows[2]
    assert (no_case["case_id"], no_case["case_title"], no_case["user_email"]) == ("", "", "")
    assert (no_case["feature"], no_case["status"], no_case["cost_usd"]) == ("ocr", "refusal", "0.000000")
    assert (rows[4]["feature"], rows[4]["status"], rows[4]["cost_usd"]) == ("revise", "truncated", "0.044460")


def test_export_never_shows_another_firms_rows_users_or_cases(world, dataset):
    response, rows = _export(world)
    foreign = rows[3]
    assert foreign["purpose"] == "qa"
    assert {foreign[k] for k in ("case_id", "case_title", "client_name", "user_name", "user_email")} == {""}
    assert "100.000000" not in {r["cost_usd"] for r in rows}
    body = response.content.decode("utf-8")
    assert world.other_admin.email not in body
    assert "Idegen" not in body
    # the other firm's administrator exports only their own firm's call
    other = world.client(world.other_admin).get(f"/api/admin/usage/export.csv{MARCH}")
    assert other.status_code == 200
    other_rows = list(csv.reader(io.StringIO(other.content.decode("utf-8")[1:], newline="")))[1:]
    assert [(r[0], r[-1]) for r in other_rows] == [("2026-03-10T00:00:00Z", "100.000000")]


def test_a_deleted_case_keeps_its_costs_without_the_case(world, dataset):
    case_a = world.db.get(Case, dataset["case_a"].id)
    world.db.delete(case_a)
    world.db.commit()
    _, rows = _export(world)
    first = rows[0]
    assert (first["case_id"], first["case_title"], first["client_name"]) == ("", "", "")
    assert (first["user_email"], first["cost_usd"]) == (world.lawyer.email, "0.123456")
    assert len(rows) == 5


def test_default_period_is_the_current_month(world, dataset):
    response, rows = _export(world, "")
    assert response.headers["content-disposition"].endswith('verdictum-ai-usage-20260401-20260430.csv"')
    assert [(r["created_at"], r["cost_usd"]) for r in rows] == [("2026-04-01T00:00:00Z", "9.000000")]


def test_export_neutralizes_formulas(world):
    case = make_case(
        world.db,
        world.firm,
        world.lawyer,
        title='=HYPERLINK("http://evil")',
        reference_no="+36 1 234",
        client_name="@cmd",
    )
    make_usage(world.db, world.firm, created_at=_at(2026, 3, 5), user=world.lawyer, case=case)
    _, rows = _export(world)
    (row,) = rows
    assert row["case_title"] == '\'=HYPERLINK("http://evil")'
    assert row["case_reference_no"] == "'+36 1 234"
    assert row["client_name"] == "'@cmd"
    for cell in row.values():
        assert not cell.startswith(admin_service.CSV_FORMULA_PREFIXES)


def test_export_is_audited_with_the_period_and_row_count(world, dataset):
    _export(world)
    (event,) = audit_events(world.db, "usage.exported")
    assert event.actor_user_id == world.admin.id
    assert event.firm_id == world.firm.id
    assert event.target_type == "ai_usage"
    assert event.details == {"period": {"from": "2026-03-01", "to": "2026-03-31"}, "rows": 5}


def test_export_pages_through_identical_timestamps(world, monkeypatch):
    monkeypatch.setattr(admin_service, "EXPORT_BATCH_SIZE", 2)
    seeded = [
        make_usage(world.db, world.firm, created_at=_at(2026, 3, 9, 10), cost=f"0.00000{n + 1}")
        for n in range(7)
    ]
    _, rows = _export(world)
    assert len({r["created_at"] for r in rows}) == 1
    expected = sorted(seeded, key=lambda r: str(r.id))
    assert [r["cost_usd"] for r in rows] == [f"{row.cost_usd:.6f}" for row in expected]


def test_export_is_capped(world, monkeypatch):
    monkeypatch.setattr(admin_service, "EXPORT_MAX_ROWS", 3)
    monkeypatch.setattr(admin_service, "EXPORT_BATCH_SIZE", 2)
    for n in range(5):
        make_usage(world.db, world.firm, created_at=_at(2026, 3, 1) + timedelta(hours=n))
    response, rows = _export(world)
    assert response.headers["x-total-count"] == "5"
    assert response.headers["x-export-truncated"] == "true"
    assert [r["created_at"] for r in rows] == [
        "2026-03-01T00:00:00Z",
        "2026-03-01T01:00:00Z",
        "2026-03-01T02:00:00Z",
    ]
    assert audit_events(world.db, "usage.exported")[0].details["rows"] == 3


def test_export_rate_limit(world, monkeypatch):
    monkeypatch.setattr(admin_service, "USAGE_EXPORT_LIMIT", 1)
    assert world.admin_client.get("/api/admin/usage/export.csv").status_code == 200
    limited = world.admin_client.get("/api/admin/usage/export.csv")
    assert limited.status_code == 429
    assert error_code(limited) == "rate_limited"
    # its own bucket: the audit log export still works
    assert world.admin_client.get("/api/admin/audit/export.csv").status_code == 200


@pytest.mark.parametrize(
    "query", ["?from=2026-13-01", "?from=2026-03-10&to=2026-03-01", "?from=2025-01-01&to=2026-03-01"]
)
def test_export_validates_the_period(world, query):
    response = world.admin_client.get(f"/api/admin/usage/export.csv{query}")
    assert response.status_code == 422
    assert error_code(response) == "invalid_period"
    assert audit_events(world.db, "usage.exported") == []


@pytest.mark.parametrize("role", ["lawyer", "assistant"])
def test_export_is_admin_only(world, role):
    client = world.client(world.lawyer if role == "lawyer" else world.assistant)
    response = client.get(f"/api/admin/usage/export.csv{MARCH}")
    assert response.status_code == 403
    assert error_code(response) == "forbidden"
    assert audit_events(world.db, "usage.exported") == []


def test_iter_usage_csv_validates_arguments(app):
    with pytest.raises(ValueError):
        list(
            admin_service.iter_usage_csv(
                app.state.session_factory, uuid.uuid4(), start=NOW.date(), end=NOW.date(), batch_size=0
            )
        )

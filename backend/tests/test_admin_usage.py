"""Admin usage report: exact aggregation across days, users, cases, purposes and month boundaries."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from tests.factories import make_case
from tests.test_admin_support import World, error_code, make_usage, make_world
from verdictum.services import admin as admin_service

NOW = datetime(2026, 3, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
def world(frozen_time, db, make_client) -> World:
    frozen_time.set(NOW)
    return make_world(db, make_client)


@pytest.fixture
def dataset(world: World):
    """Hand-computed fixture data (expected values are written out in the tests)."""
    db = world.db
    case_a = make_case(db, world.firm, world.lawyer, title="A ügy – szerződés")
    case_b = make_case(db, world.firm, world.lawyer, title="B ügy – munkajog")
    foreign_case = make_case(db, world.other_firm, world.other_admin, title="Idegen ügy")

    def at(*parts: int) -> datetime:
        return datetime(*parts, tzinfo=UTC)

    rows = {
        # February (outside the default period)
        "r1": make_usage(
            db,
            world.firm,
            created_at=at(2026, 2, 28, 23, 59, 59),
            cost="1.000000",
            user=world.lawyer,
            case=case_a,
            purpose="analysis.facts",
            input_tokens=7,
        ),
        # first instant of March
        "r2": make_usage(
            db,
            world.firm,
            created_at=at(2026, 3, 1),
            cost="0.123456",
            user=world.lawyer,
            case=case_a,
            purpose="analysis.facts",
            input_tokens=1000,
            output_tokens=100,
            cache_read_input_tokens=500,
            cache_creation_input_tokens=200,
        ),
        "r3": make_usage(
            db,
            world.firm,
            created_at=datetime(2026, 3, 1, 23, 59, 59, 999999, tzinfo=UTC),
            cost="0.000001",
            user=world.assistant,
            case=case_b,
            purpose="qa",
            status="error",
            error_code="ai_unavailable",
            input_tokens=0,
            output_tokens=0,
        ),
        "r4": make_usage(
            db,
            world.firm,
            created_at=at(2026, 3, 15, 10),
            cost="2.500000",
            user=world.lawyer,
            case=case_b,
            purpose="draft.generate",
            input_tokens=20000,
            output_tokens=4000,
            cache_read_input_tokens=15000,
        ),
        "r5": make_usage(
            db,
            world.firm,
            created_at=at(2026, 3, 15, 11),
            cost="0.333333",
            purpose="ocr.vision",
            status="refusal",
            input_tokens=300,
            output_tokens=0,
        ),
        # a row pointing at another firm's user/case must never reveal them (defence in depth)
        "r8": make_usage(
            db,
            world.firm,
            created_at=at(2026, 3, 20, 8),
            cost="0.010000",
            user=world.other_admin,
            case=foreign_case,
            purpose="qa",
            input_tokens=50,
            output_tokens=5,
        ),
        # last instant of March
        "r6": make_usage(
            db,
            world.firm,
            created_at=datetime(2026, 3, 31, 23, 59, 59, 999999, tzinfo=UTC),
            cost="0.044460",
            user=world.admin,
            case=case_a,
            purpose="draft.revise",
            status="truncated",
            input_tokens=2000,
            output_tokens=16000,
        ),
        # April (outside)
        "r7": make_usage(db, world.firm, created_at=at(2026, 4, 1), cost="9.000000", user=world.lawyer),
        # another firm in March (outside the tenant)
        "foreign": make_usage(
            db, world.other_firm, created_at=at(2026, 3, 10), cost="100.000000", user=world.other_admin
        ),
    }
    return {"case_a": case_a, "case_b": case_b, "rows": rows}


def _ref(user) -> dict[str, str]:
    return {"id": str(user.id), "full_name": user.full_name, "email": user.email}


def test_default_period_is_the_current_month_with_exact_totals(world, dataset):
    response = world.admin_client.get("/api/admin/usage")
    assert response.status_code == 200, response.text
    report = response.json()
    assert set(report) == {
        "period",
        "totals",
        "budget",
        "by_day",
        "by_user",
        "by_case",
        "by_purpose",
        "by_feature",  # FU-4: calls and truncated calls per AI feature
        "recent",
    }
    assert report["period"] == {"from": "2026-03-01", "to": "2026-03-31", "days": 31}
    # 0.123456 + 0.000001 + 2.5 + 0.333333 + 0.01 + 0.04446 = 3.011250 exactly -> 3.0113 (half up)
    assert report["totals"] == {
        "cost_usd": 3.0113,
        "input_tokens": 1000 + 0 + 20000 + 300 + 50 + 2000,
        "output_tokens": 100 + 0 + 4000 + 0 + 5 + 16000,
        "cache_read_input_tokens": 500 + 15000,
        "cache_creation_input_tokens": 200,
        "runs": 6,
        "errors": 3,
    }
    assert report["budget"] == {
        "monthly_usd": None,
        "spent_this_month_usd": 3.0113,
        "remaining_usd": None,
        "exceeded": False,
    }


def test_by_day_is_zero_filled_and_respects_utc_day_boundaries(world, dataset):
    by_day = world.admin_client.get("/api/admin/usage").json()["by_day"]
    assert [d["date"] for d in by_day] == [
        (date(2026, 3, 1) + timedelta(days=i)).isoformat() for i in range(31)
    ]
    non_zero = {d["date"]: (d["cost_usd"], d["runs"]) for d in by_day if d["runs"]}
    assert non_zero == {
        "2026-03-01": (0.1235, 2),  # 0.123456 + 0.000001
        "2026-03-15": (2.8333, 2),  # 2.5 + 0.333333
        "2026-03-20": (0.01, 1),
        "2026-03-31": (0.0445, 1),  # 0.04446
    }
    assert all(d["cost_usd"] == 0 for d in by_day if not d["runs"])


def test_by_user_hides_unknown_and_foreign_users(world, dataset):
    by_user = world.admin_client.get("/api/admin/usage").json()["by_user"]
    assert by_user == [
        {"user": _ref(world.lawyer), "cost_usd": 2.6235, "runs": 2},  # 0.123456 + 2.5
        {"user": None, "cost_usd": 0.3433, "runs": 2},  # no user (0.333333) + foreign user (0.01)
        {"user": _ref(world.admin), "cost_usd": 0.0445, "runs": 1},
        {"user": _ref(world.assistant), "cost_usd": 0.0, "runs": 1},
    ]
    assert world.other_admin.email not in str(by_user)


def test_by_case_and_by_purpose(world, dataset):
    report = world.admin_client.get("/api/admin/usage").json()
    case_a, case_b = dataset["case_a"], dataset["case_b"]
    assert report["by_case"] == [
        {"case": {"id": str(case_b.id), "title": case_b.title}, "cost_usd": 2.5, "runs": 2},
        {"case": None, "cost_usd": 0.3433, "runs": 2},
        {"case": {"id": str(case_a.id), "title": case_a.title}, "cost_usd": 0.1679, "runs": 2},
    ]
    assert "Idegen ügy" not in str(report)
    assert report["by_purpose"] == [
        {"purpose": "draft.generate", "cost_usd": 2.5, "runs": 1},
        {"purpose": "ocr.vision", "cost_usd": 0.3333, "runs": 1},
        {"purpose": "analysis.facts", "cost_usd": 0.1235, "runs": 1},
        {"purpose": "draft.revise", "cost_usd": 0.0445, "runs": 1},
        {"purpose": "qa", "cost_usd": 0.01, "runs": 2},
    ]


def test_by_feature_counts_the_calls_cut_off_at_the_output_cap(world, dataset):
    """FU-4: per AI feature, in the order of the features, the calls of the period and how many of them
    stopped at the output cap (status truncated); a purpose this version does not know is left out."""
    make_usage(
        world.db,
        world.firm,
        created_at=datetime(2026, 3, 10, tzinfo=UTC),
        purpose="legacy.unknown",
        status="truncated",
    )
    make_usage(
        world.db,
        world.firm,
        created_at=datetime(2026, 3, 11, tzinfo=UTC),
        purpose="analysis.issues",
        status="truncated",
        error_code="ai_output_truncated",
    )
    report = world.admin_client.get("/api/admin/usage").json()
    assert report["by_feature"] == [
        {"feature": "analysis", "runs": 2, "truncated": 1},  # facts and issues steps together
        {"feature": "draft", "runs": 1, "truncated": 0},
        {"feature": "revise", "runs": 1, "truncated": 1},
        {"feature": "qa", "runs": 2, "truncated": 0},  # an error is not a truncation
        {"feature": "ocr", "runs": 1, "truncated": 0},  # nor is a refusal
    ]
    assert report["totals"]["runs"] == 8  # the unknown purpose still counts in the totals
    april = world.admin_client.get("/api/admin/usage?from=2026-04-01&to=2026-04-30").json()
    assert april["by_feature"] == [{"feature": "qa", "runs": 1, "truncated": 0}]
    empty = world.admin_client.get("/api/admin/usage?from=2026-01-01&to=2026-01-31").json()
    assert empty["by_feature"] == []


def test_recent_calls_are_newest_first_with_full_precision(world, dataset):
    recent = world.admin_client.get("/api/admin/usage").json()["recent"]
    rows = dataset["rows"]
    assert [r["id"] for r in recent] == [str(rows[k].id) for k in ("r6", "r8", "r5", "r4", "r3", "r2")]
    first, last = recent[0], recent[-1]
    assert set(first) == {
        "id",
        "purpose",
        "model",
        "status",
        "cost_usd",
        "input_tokens",
        "output_tokens",
        "cache_read_input_tokens",
        "latency_ms",
        "created_at",
        "user",
        "case",
        "error_code",
        "batch",
    }
    assert {r["batch"] for r in recent} == {False}
    assert first["status"] == "truncated" and first["user"] == _ref(world.admin)
    assert first["case"] == {"id": str(dataset["case_a"].id), "title": dataset["case_a"].title}
    assert last["cost_usd"] == 0.123456 and last["cache_read_input_tokens"] == 500
    foreign = recent[1]
    assert foreign["user"] is None and foreign["case"] is None
    error_row = next(r for r in recent if r["status"] == "error")
    assert error_row["error_code"] == "ai_unavailable"


@pytest.mark.parametrize(
    ("query", "period", "runs", "cost"),
    [
        ("from=2026-02-28&to=2026-03-01", ("2026-02-28", "2026-03-01", 2), 3, 1.1235),
        ("from=2026-03-31&to=2026-04-01", ("2026-03-31", "2026-04-01", 2), 2, 9.0445),
        ("from=2026-02-10", ("2026-02-10", "2026-02-28", 19), 1, 1.0),
        ("to=2026-04-05", ("2026-04-01", "2026-04-05", 5), 1, 9.0),
        ("from=2028-02-01", ("2028-02-01", "2028-02-29", 29), 0, 0.0),
        ("from=2026-01-01&to=2026-12-31", ("2026-01-01", "2026-12-31", 365), 8, 13.01125),
        ("from=2026-03-02&to=2026-03-02", ("2026-03-02", "2026-03-02", 1), 0, 0.0),
    ],
)
def test_custom_periods(world, dataset, query, period, runs, cost):
    report = world.admin_client.get(f"/api/admin/usage?{query}").json()
    assert report["period"] == {"from": period[0], "to": period[1], "days": period[2]}
    assert len(report["by_day"]) == period[2]
    assert report["totals"]["runs"] == runs
    # 13.01125 has five decimals on purpose: the report must round it half-up to 4 decimals
    assert report["totals"]["cost_usd"] == float(
        Decimal(str(cost)).quantize(Decimal("0.0001"), "ROUND_HALF_UP")
    )
    assert sum(d["runs"] for d in report["by_day"]) == runs


def test_period_of_366_days_is_allowed_but_not_more(world):
    client = world.admin_client
    assert client.get("/api/admin/usage?from=2024-01-01&to=2024-12-31").json()["period"]["days"] == 366
    assert client.get("/api/admin/usage?from=2026-01-01&to=2027-01-01").status_code == 200
    too_long = client.get("/api/admin/usage?from=2026-01-01&to=2027-01-02")
    assert too_long.status_code == 422
    assert error_code(too_long) == "invalid_period"
    assert too_long.json()["error"]["details"]["max_days"] == 366


@pytest.mark.parametrize(
    "query",
    [
        "from=2026-03-10&to=2026-03-01",
        "from=2026-3-1",
        "from=2026-02-30",
        "to=20260301",
        "from=abc",
        "from=2026-03-01T00:00:00",
        "from=1999-12-31",
        "to=3000-01-01",
        "from=2026-03-01&to=2026-13-01",
    ],
)
def test_invalid_periods(world, query):
    response = world.admin_client.get(f"/api/admin/usage?{query}")
    assert response.status_code == 422, (query, response.text)
    assert error_code(response) == "invalid_period"
    assert response.json()["error"]["details"]["fields"]


def test_oversized_date_parameter_is_a_validation_error(world):
    response = world.admin_client.get("/api/admin/usage?from=" + "9" * 100)
    assert response.status_code == 422
    assert error_code(response) == "validation_error"


def test_empty_parameters_fall_back_to_defaults(world):
    report = world.admin_client.get("/api/admin/usage?from=&to=").json()
    assert report["period"] == {"from": "2026-03-01", "to": "2026-03-31", "days": 31}


def test_empty_report(world):
    report = world.admin_client.get("/api/admin/usage").json()
    assert report["totals"] == {
        "cost_usd": 0.0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "runs": 0,
        "errors": 0,
    }
    assert len(report["by_day"]) == 31 and all(d["runs"] == 0 for d in report["by_day"])
    assert report["by_user"] == report["by_case"] == report["by_purpose"] == report["recent"] == []


def test_recent_is_limited_to_fifty_newest_calls(world):
    base = datetime(2026, 3, 2, 8, 0, tzinfo=UTC)
    rows = [
        make_usage(
            world.db, world.firm, created_at=base + timedelta(minutes=i), cost="0.000100", commit=False
        )
        for i in range(55)
    ]
    world.db.commit()
    report = world.admin_client.get("/api/admin/usage").json()
    assert report["totals"]["runs"] == 55
    assert report["totals"]["cost_usd"] == 0.0055
    assert [r["id"] for r in report["recent"]] == [str(r.id) for r in reversed(rows)][:50]


def test_many_small_costs_sum_exactly(world):
    # 1000 x 0.000123 = 0.123 exactly; float summation would drift (and so could rounding at 4 decimals)
    for i in range(1000):
        make_usage(
            world.db,
            world.firm,
            created_at=datetime(2026, 3, 3, tzinfo=UTC) + timedelta(seconds=i),
            cost="0.000123",
            commit=False,
        )
    for i in range(3):
        make_usage(
            world.db,
            world.firm,
            created_at=datetime(2026, 3, 4, tzinfo=UTC) + timedelta(seconds=i),
            cost="0.000050",
            commit=False,
        )
    world.db.commit()
    report = world.admin_client.get("/api/admin/usage").json()
    # 0.123 + 0.00015 = 0.12315 -> 0.1232 (half up); a float sum may land just below the .5 and round down
    assert report["totals"]["cost_usd"] == 0.1232
    assert report["totals"]["runs"] == 1003


def test_budget_block(world, dataset):
    world.admin_client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 10})
    budget = world.admin_client.get("/api/admin/usage?from=2026-01-01&to=2026-01-31").json()["budget"]
    # the budget always reflects the current month, whatever period is shown
    assert budget == {
        "monthly_usd": 10.0,
        "spent_this_month_usd": 3.0113,
        "remaining_usd": 6.9888,
        "exceeded": False,
    }


def test_resolve_usage_period_unit():
    today = date(2026, 12, 31)
    assert admin_service.resolve_usage_period(None, None, today=today) == (
        date(2026, 12, 1),
        date(2026, 12, 31),
    )
    assert admin_service.resolve_usage_period("2026-12-05", None, today=today) == (
        date(2026, 12, 5),
        date(2026, 12, 31),
    )
    assert admin_service.resolve_usage_period(None, "2027-02-10", today=today) == (
        date(2027, 2, 1),
        date(2027, 2, 10),
    )


def test_batch_calls_are_marked_in_the_recent_calls(world, frozen_time):
    """A batch drafting call (FU-8) is shown as such; its cost is already the halved one."""
    from tests.test_admin_support import make_usage

    row = make_usage(
        world.db, world.firm, created_at=frozen_time.now, purpose="draft.generate", cost="0.123000"
    )
    row.batch = True
    world.db.commit()
    [call] = world.admin_client.get("/api/admin/usage").json()["recent"]
    assert (call["batch"], call["cost_usd"], call["purpose"]) == (True, 0.123, "draft.generate")

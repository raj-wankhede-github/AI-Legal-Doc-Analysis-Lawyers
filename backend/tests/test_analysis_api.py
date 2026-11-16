"""Analysis API: permissions, validation, budget, readiness, in-progress guard, rate limit, listing."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ApiClient
from tests.factories import login, make_case, make_document, make_firm, make_user, run_jobs
from verdictum.config import Settings
from verdictum.models import AIUsage, AnalysisRun, AuditEvent, Case, Document, Firm, Job, User
from verdictum.security.rate_limit import RateLimiter
from verdictum.timeutils import utcnow

CONTRACT = (
    "A Megrendelő és a Vállalkozó 2026. február 10-én vállalkozási szerződést kötött.\n\n"
    "A vállalkozói díj nettó 48 500 000 Ft. A Megrendelő 3 395 000 Ft kötbért követel."
)


@dataclass
class World:
    firm: Firm
    owner: User
    editor: User
    viewer: User
    outsider: User
    admin: User
    stranger: User
    case: Case


@pytest.fixture
def world(db: Session) -> World:
    firm = make_firm(db)
    owner = make_user(db, firm)
    editor = make_user(db, firm, role="assistant")
    viewer = make_user(db, firm)
    outsider = make_user(db, firm)
    admin = make_user(db, firm, role="admin")
    other_firm = make_firm(db)
    stranger = make_user(db, other_firm)
    case = make_case(db, firm, owner, members={editor: "editor", viewer: "viewer"})
    make_document(db, case, owner, pages=[CONTRACT])
    return World(firm, owner, editor, viewer, outsider, admin, stranger, case)


@pytest.fixture
def as_user(make_client: Callable[..., ApiClient]) -> Callable[[User], ApiClient]:
    def factory(user: User) -> ApiClient:
        client = make_client()
        login(client, user)
        return client

    return factory


def post_analysis(client: ApiClient, case_id: uuid.UUID, **body: object):
    return client.post(f"/api/cases/{case_id}/analyses", json={"step": "facts", **body})


def test_editor_requests_a_run_that_is_queued_audited_and_processed(
    app: FastAPI, db: Session, world: World, as_user: Callable[[User], ApiClient]
) -> None:
    client = as_user(world.editor)
    response = post_analysis(client, world.case.id, instructions="  Fókuszálj a kötbérre.\r\n  ")
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "queued" and body["step"] == "facts"
    assert body["instructions"] == "Fókuszálj a kötbérre."
    assert body["created_by"] == {
        "id": str(world.editor.id),
        "full_name": world.editor.full_name,
        "email": world.editor.email,
    }
    assert body["result"] is None and body["usage"] is None and body["case_id"] == str(world.case.id)

    db.expire_all()
    job = db.scalar(select(Job).where(Job.kind == "analysis.run"))
    assert job is not None and job.payload == {"analysis_id": body["id"]} and job.case_id == world.case.id
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "analysis.requested"))
    assert event is not None and event.target_id == body["id"] and event.case_id == world.case.id
    assert event.details == {"step": "facts", "instructions_length": len("Fókuszálj a kötbérre.")}

    assert run_jobs(app) == 1
    detail = client.get(f"/api/analyses/{body['id']}").json()
    assert detail["status"] == "succeeded" and detail["error_code"] is None
    assert detail["model"] == "demo-offline"
    assert detail["prompt_version"].startswith("analysis_facts@")
    assert detail["context_info"] == {
        "included_passages": 2,
        "total_passages": 2,
        "truncated": False,
        "estimated_tokens": detail["context_info"]["estimated_tokens"],
        "excluded_duplicates": 0,
    }
    assert detail["usage"] == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    assert detail["result"]["review"]["unverified"] == 0
    assert detail["started_at"] is not None and detail["completed_at"] is not None


def test_a_possible_duplicate_is_left_out_of_the_analysis_and_counted(
    app: FastAPI, db: Session, world: World, as_user: Callable[[User], ApiClient]
) -> None:
    original = db.scalar(select(Document).where(Document.case_id == world.case.id))
    assert original is not None
    copy = make_document(db, world.case, world.owner, pages=[CONTRACT], filename="szerzodes (1).pdf")
    copy.sha256, copy.warnings = original.sha256, ["duplicate_document"]
    db.commit()
    copy_id = str(copy.id)
    client = as_user(world.editor)
    run_id = post_analysis(client, world.case.id).json()["id"]
    assert run_jobs(app) == 1
    detail = client.get(f"/api/analyses/{run_id}").json()
    assert detail["status"] == "succeeded"
    info = detail["context_info"]
    assert (info["included_passages"], info["total_passages"], info["excluded_duplicates"]) == (2, 2, 1)
    assert copy_id not in str(detail["result"])  # no source of the result points to the copy


def test_permission_matrix(world: World, as_user: Callable[[User], ApiClient], db: Session) -> None:
    owner = as_user(world.owner)
    created = post_analysis(owner, world.case.id)
    assert created.status_code == 202
    run_id = created.json()["id"]

    viewer = as_user(world.viewer)
    denied = post_analysis(viewer, world.case.id, step="issues")
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "forbidden"
    assert viewer.get(f"/api/cases/{world.case.id}/analyses").status_code == 200
    assert viewer.get(f"/api/analyses/{run_id}").status_code == 200

    for user in (world.outsider, world.admin, world.stranger):
        client = as_user(user)
        for response in (
            post_analysis(client, world.case.id, step="issues"),
            client.get(f"/api/cases/{world.case.id}/analyses"),
            client.get(f"/api/analyses/{run_id}"),
        ):
            assert response.status_code == 404, (user.role, response.text)
            assert response.json()["error"]["code"] == "not_found"
    assert owner.get(f"/api/analyses/{uuid.uuid4()}").status_code == 404
    db.expire_all()
    assert len(db.scalars(select(AnalysisRun)).all()) == 1


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"step": "summary"}, "step"),
        ({"step": "facts", "instructions": "x" * 4001}, "instructions"),
        ({"step": "facts", "extra": 1}, "extra"),
        ({}, "step"),
    ],
)
def test_invalid_requests_are_rejected(
    world: World, as_user: Callable[[User], ApiClient], body: dict[str, object], field: str
) -> None:
    response = as_user(world.editor).post(f"/api/cases/{world.case.id}/analyses", json=body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"
    assert field in response.json()["error"]["details"]["fields"]


def test_instructions_are_cleaned_and_blank_ones_dropped(
    world: World, as_user: Callable[[User], ApiClient], db: Session
) -> None:
    client = as_user(world.editor)
    first = post_analysis(client, world.case.id, instructions=" \n\t ")
    assert first.status_code == 202 and first.json()["instructions"] is None
    second = post_analysis(client, world.case.id, step="issues", instructions="a\x00b\x1bc\nd")
    assert second.json()["instructions"] == "abc\nd"
    assert post_analysis(client, world.case.id, step="evidence", instructions="x" * 4000).status_code == 202


def test_budget_exhausted_returns_402(
    world: World, as_user: Callable[[User], ApiClient], db: Session
) -> None:
    world.firm.monthly_ai_budget_usd = Decimal("1.00")
    db.add(
        AIUsage(
            id=uuid.uuid4(), firm_id=world.firm.id, purpose="qa", provider="anthropic",
            model="claude-opus-5-5", cost_usd=Decimal("1.500000"), status="ok", created_at=utcnow(),
        )
    )  # fmt: skip
    db.commit()
    response = post_analysis(as_user(world.editor), world.case.id)
    assert response.status_code == 402
    assert response.json()["error"]["code"] == "ai_budget_exceeded"
    db.expire_all()
    assert db.scalar(select(AnalysisRun)) is None and db.scalar(select(Job)) is None


def test_zero_budget_disables_ai(world: World, as_user: Callable[[User], ApiClient], db: Session) -> None:
    world.firm.monthly_ai_budget_usd = Decimal("0")
    db.commit()
    assert post_analysis(as_user(world.editor), world.case.id).status_code == 402


@pytest.mark.parametrize("state", ["no_documents", "processing", "failed", "ready_without_text"])
def test_case_without_ready_text_returns_409(
    db: Session, world: World, as_user: Callable[[User], ApiClient], state: str
) -> None:
    case = make_case(db, world.firm, world.owner, members={world.editor: "editor"})
    if state == "processing":
        make_document(db, case, world.owner, pages=[CONTRACT], status="processing")
    elif state == "failed":
        make_document(db, case, world.owner, pages=[CONTRACT], status="failed")
    elif state == "ready_without_text":
        make_document(db, case, world.owner, pages=["   "], filename="scan.pdf", method="ocr")
    response = post_analysis(as_user(world.editor), case.id)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_documents_ready"


def test_same_step_cannot_be_queued_twice(
    app: FastAPI, world: World, as_user: Callable[[User], ApiClient], db: Session
) -> None:
    client = as_user(world.editor)
    assert post_analysis(client, world.case.id).status_code == 202
    duplicate = post_analysis(client, world.case.id)
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "analysis_in_progress"
    assert post_analysis(client, world.case.id, step="issues").status_code == 202
    run_jobs(app)
    assert post_analysis(client, world.case.id).status_code == 202  # finished runs do not block


def test_stale_active_runs_do_not_block_forever(
    world: World, as_user: Callable[[User], ApiClient], db: Session
) -> None:
    db.add(
        AnalysisRun(
            id=uuid.uuid4(), firm_id=world.firm.id, case_id=world.case.id, step="facts", status="running",
            created_by_id=world.owner.id, created_at=utcnow().replace(year=utcnow().year - 1),
        )
    )  # fmt: skip
    db.commit()
    assert post_analysis(as_user(world.editor), world.case.id).status_code == 202


def test_ai_rate_limit_is_enforced(
    app: FastAPI, settings: Settings, world: World, as_user: Callable[[User], ApiClient]
) -> None:
    limiter = RateLimiter(app.state.session_factory, settings)
    for _ in range(30):
        limiter.hit(f"ai:user:{world.editor.id}", 30, 3600)
    response = post_analysis(as_user(world.editor), world.case.id)
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert "Retry-After" in response.headers


def test_csrf_token_is_required(world: World, as_user: Callable[[User], ApiClient]) -> None:
    client = as_user(world.editor)
    client.auto_csrf = False
    response = post_analysis(client, world.case.id)
    assert response.status_code == 403 and response.json()["error"]["code"] == "csrf_failed"


def test_listing_is_newest_first_and_filterable(
    app: FastAPI, world: World, as_user: Callable[[User], ApiClient], frozen_time
) -> None:
    client = as_user(world.owner)
    ids = []
    for step in ("facts", "issues", "evidence"):
        ids.append(post_analysis(client, world.case.id, step=step).json()["id"])
        frozen_time.advance(minutes=1)
    listing = client.get(f"/api/cases/{world.case.id}/analyses").json()
    assert [item["id"] for item in listing] == list(reversed(ids))
    assert set(listing[0]) == {
        "id",
        "step",
        "status",
        "created_at",
        "completed_at",
        "created_by",
        "error_code",
    }
    only_issues = client.get(f"/api/cases/{world.case.id}/analyses", params={"step": "issues"}).json()
    assert [item["id"] for item in only_issues] == [ids[1]]
    assert client.get(f"/api/cases/{world.case.id}/analyses", params={"step": "nope"}).status_code == 422
    limited = client.get(f"/api/cases/{world.case.id}/analyses", params={"limit": 1}).json()
    assert len(limited) == 1


def test_runs_of_other_cases_are_not_listed(
    db: Session, world: World, as_user: Callable[[User], ApiClient]
) -> None:
    other = make_case(db, world.firm, world.owner)
    make_document(db, other, world.owner, pages=[CONTRACT])
    client = as_user(world.owner)
    post_analysis(client, other.id)
    assert client.get(f"/api/cases/{world.case.id}/analyses").json() == []
    db.expire_all()
    assert db.scalar(select(Document.id).where(Document.case_id == other.id)) is not None

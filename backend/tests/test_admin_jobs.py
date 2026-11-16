"""Admin job monitor: listing/filtering and retrying failed jobs (including the domain-row reset per kind)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest

from tests.factories import make_case, make_document, run_jobs
from tests.test_admin_support import World, audit_events, error_code, make_job, make_world
from verdictum import jobs
from verdictum.models import AnalysisRun, Document, Draft, Job, Template
from verdictum.timeutils import utcnow


@pytest.fixture
def world(frozen_time, db, make_client) -> World:
    return make_world(db, make_client)


def _job(world: World, job: Job) -> Job:
    world.db.expire_all()
    fresh = world.db.get(Job, job.id)
    assert fresh is not None
    return fresh


def _retry(world: World, job: Job) -> Any:
    return world.admin_client.post(f"/api/admin/jobs/{job.id}/retry")


def _assert_not_retryable(response: Any, reason: str) -> None:
    assert response.status_code == 409, response.text
    assert error_code(response) == "job_not_retryable"
    assert response.json()["error"]["details"]["reason"] == reason


# --------------------------------------------------------------------------- listing
def test_list_jobs_filters_paginates_and_is_firm_scoped(world, frozen_time):
    db = world.db
    created = []
    for n, status in enumerate(["queued", "running", "succeeded", "failed", "failed"]):
        created.append(
            make_job(
                db,
                world.firm,
                kind="document.ingest" if n % 2 else "analysis.run",
                status=status,
                created_at=frozen_time.now - timedelta(minutes=10 - n),
            )
        )
    make_job(db, world.other_firm, kind="document.ingest", status="failed")

    body = world.admin_client.get("/api/admin/jobs").json()
    assert body["total"] == 5
    assert [j["id"] for j in body["items"]] == [str(j.id) for j in reversed(created)]
    item = body["items"][0]
    assert set(item) == {
        "id",
        "kind",
        "status",
        "attempts",
        "max_attempts",
        "last_error",
        "case_id",
        "run_after",
        "created_at",
        "finished_at",
        "case_title",
        "subject",
        "started_by",
    }
    assert item["last_error"] == "internal_error: RuntimeError"
    # a payload that names no object: the subject cannot be found (FU-40)
    assert item["subject"] == {"kind": "analysis", "id": None, "label": None, "deleted": True}
    assert item["case_title"] is None and item["started_by"] is None
    assert "payload" not in item and "locked_by" not in item

    failed = world.admin_client.get("/api/admin/jobs?status=failed").json()
    assert failed["total"] == 2 and {j["status"] for j in failed["items"]} == {"failed"}
    by_kind = world.admin_client.get("/api/admin/jobs?kind=document.ingest").json()
    assert by_kind["total"] == 2
    page = world.admin_client.get("/api/admin/jobs?limit=2&offset=2").json()
    assert page["total"] == 5 and [j["id"] for j in page["items"]] == [str(created[2].id), str(created[1].id)]


@pytest.mark.parametrize("query", ["?status=exploded", "?kind=Bad Kind", "?limit=500", "?kind=" + "a" * 65])
def test_list_jobs_validation(world, query):
    response = world.admin_client.get(f"/api/admin/jobs{query}")
    assert response.status_code == 422
    assert error_code(response) == "validation_error"


# --------------------------------------------------------------------------- generic retry
@pytest.mark.parametrize("status", ["queued", "running", "succeeded"])
def test_only_failed_jobs_can_be_retried(world, status):
    job = make_job(world.db, world.firm, kind="custom.kind", status=status, attempts=1)
    _assert_not_retryable(_retry(world, job), "not_failed")
    assert _job(world, job).status == status
    assert audit_events(world.db, "job.retried") == []


def test_retry_requeues_job_and_is_audited(world, frozen_time):
    case = make_case(world.db, world.firm, world.lawyer)
    job = make_job(
        world.db,
        world.firm,
        kind="custom.kind",
        attempts=3,
        case=case,
        last_error="pdf_encrypted: the PDF is password protected",
    )
    frozen_time.advance(minutes=5)
    response = _retry(world, job)
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "queued" and body["attempts"] == 0
    assert body["last_error"] is None and body["finished_at"] is None
    fresh = _job(world, job)
    assert fresh.status == "queued" and fresh.attempts == 0 and fresh.max_attempts == 3
    assert fresh.run_after == frozen_time.now
    assert fresh.locked_at is None and fresh.locked_by is None
    (event,) = audit_events(world.db, "job.retried")
    assert event.actor_user_id == world.admin.id
    assert event.target_type == "job" and event.target_id == str(job.id) and event.case_id == case.id
    assert event.details == {
        "kind": "custom.kind",
        "previous_error_code": "pdf_encrypted",
        "reset_target_type": None,
        "reset_target_id": None,
    }
    # a second (double-click) retry is refused: the job is no longer failed
    _assert_not_retryable(_retry(world, job), "not_failed")


@pytest.fixture
def flaky_handler() -> Iterator[dict[str, int]]:
    """A test job kind that fails permanently on its first run and succeeds afterwards."""
    calls = {"count": 0}

    def handler(db, job):
        calls["count"] += 1
        if calls["count"] == 1:
            raise jobs.JobFailure("temporary_glitch", "first run fails")

    jobs.register_handler("admin_test.flaky")(handler)
    try:
        yield calls
    finally:
        jobs.unregister_handler("admin_test.flaky")


def test_retried_job_runs_again_end_to_end(world, app, flaky_handler):
    job = jobs.enqueue(world.db, firm_id=world.firm.id, kind="admin_test.flaky", payload={})
    world.db.commit()
    run_jobs(app)
    assert _job(world, job).status == "failed"
    assert _job(world, job).last_error == "temporary_glitch: first run fails"

    assert _retry(world, job).status_code == 202
    run_jobs(app)
    final = _job(world, job)
    assert final.status == "succeeded" and final.attempts == 1 and flaky_handler["count"] == 2


# --------------------------------------------------------------------------- domain resets
def test_retry_document_ingest_resets_document(world):
    case = make_case(world.db, world.firm, world.lawyer)
    document = make_document(world.db, case, world.lawyer, status="failed")
    document.error_code = "archive_suspicious"
    world.db.commit()
    job = make_job(
        world.db, world.firm, kind="document.ingest", case=case, payload={"document_id": str(document.id)}
    )

    assert _retry(world, job).status_code == 202
    world.db.expire_all()
    fresh = world.db.get(Document, document.id)
    assert fresh.status == "processing" and fresh.error_code is None and fresh.processed_at is None
    details = audit_events(world.db, "job.retried")[0].details
    assert details["reset_target_type"] == "document" and details["reset_target_id"] == str(document.id)


def test_retry_refuses_missing_completed_and_busy_documents(world):
    case = make_case(world.db, world.firm, world.lawyer)
    ready = make_document(world.db, case, world.lawyer, status="ready")
    failed = make_document(world.db, case, world.lawyer, status="failed")
    foreign_case = make_case(world.db, world.other_firm, world.other_admin)
    foreign_doc = make_document(world.db, foreign_case, world.other_admin, status="failed")

    cases = [
        ({"document_id": str(uuid.uuid4())}, "target_missing"),
        ({"document_id": "not-a-uuid"}, "target_missing"),
        ({}, "target_missing"),
        ({"document_id": str(foreign_doc.id)}, "target_missing"),  # another firm's document
        ({"document_id": str(ready.id)}, "already_completed"),
    ]
    for payload, reason in cases:
        job = make_job(world.db, world.firm, kind="document.ingest", case=case, payload=payload)
        _assert_not_retryable(_retry(world, job), reason)
        assert _job(world, job).status == "failed"

    payload = {"document_id": str(failed.id)}
    make_job(world.db, world.firm, kind="document.ingest", case=case, payload=payload, status="queued")
    busy = make_job(world.db, world.firm, kind="document.ingest", case=case, payload=payload)
    _assert_not_retryable(_retry(world, busy), "busy")
    world.db.expire_all()
    assert world.db.get(Document, foreign_doc.id).status == "failed"


def _analysis_run(world: World, case, *, status: str) -> AnalysisRun:
    now = utcnow()
    run = AnalysisRun(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        case_id=case.id,
        step="facts",
        status=status,
        error_code="ai_refused" if status == "failed" else None,
        error_message="The AI declined" if status == "failed" else None,
        created_by_id=world.lawyer.id,
        started_at=now,
        completed_at=now,
    )
    world.db.add(run)
    world.db.commit()
    return run


def test_retry_analysis_run_resets_run(world):
    case = make_case(world.db, world.firm, world.lawyer)
    run = _analysis_run(world, case, status="failed")
    job = make_job(world.db, world.firm, kind="analysis.run", case=case, payload={"analysis_id": str(run.id)})
    assert _retry(world, job).status_code == 202
    world.db.expire_all()
    fresh = world.db.get(AnalysisRun, run.id)
    assert fresh.status == "queued"
    assert fresh.error_code is None and fresh.error_message is None
    assert fresh.started_at is None and fresh.completed_at is None

    done = _analysis_run(world, case, status="succeeded")
    job = make_job(
        world.db, world.firm, kind="analysis.run", case=case, payload={"analysis_id": str(done.id)}
    )
    _assert_not_retryable(_retry(world, job), "already_completed")


def _draft(world: World, case, *, state: str, version: int, request: dict[str, Any] | None) -> Draft:
    template = Template(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        name="Fizetési felszólítás",
        sections=[],
        version=1,
    )
    world.db.add(template)
    world.db.flush()
    progress: dict[str, Any] = {"done": 1, "total": 3}
    if request is not None:
        progress["request"] = request
        progress["partial"] = {"fingerprint": {"template_version": 1}, "sections": {"intro": {"title": "x"}}}
    draft = Draft(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        case_id=case.id,
        template_id=template.id,
        template_version=1,
        title="Felszólítás",
        current_version_no=version,
        generation_state=state,
        generation_progress=progress,
        generation_error_code="ai_unavailable" if state == "failed" else None,
        created_by_id=world.lawyer.id,
    )
    world.db.add(draft)
    world.db.commit()
    return draft


def test_retry_draft_generation_keeps_pending_request(world):
    case = make_case(world.db, world.firm, world.lawyer)
    request = {"id": "req-1", "kind": "generate", "user_id": str(world.lawyer.id)}
    draft = _draft(world, case, state="failed", version=0, request=request)
    progress_before = dict(draft.generation_progress)
    job = make_job(
        world.db,
        world.firm,
        kind="draft.generate",
        case=case,
        payload={"draft_id": str(draft.id), "request_id": "req-1"},
    )

    assert _retry(world, job).status_code == 202
    world.db.expire_all()
    fresh = world.db.get(Draft, draft.id)
    assert fresh.generation_state == "running"
    assert fresh.generation_error_code is None
    assert fresh.generation_progress == progress_before  # request + partial results survive for resumption


def test_retry_refuses_superseded_or_completed_draft_jobs(world):
    case = make_case(world.db, world.firm, world.lawyer)
    request = {"id": "req-2", "kind": "generate"}
    draft = _draft(world, case, state="failed", version=0, request=request)
    superseded = make_job(
        world.db,
        world.firm,
        kind="draft.generate",
        case=case,
        payload={"draft_id": str(draft.id), "request_id": "req-OLD"},
    )
    _assert_not_retryable(_retry(world, superseded), "stale")

    generated = _draft(world, case, state="idle", version=1, request=None)
    job = make_job(
        world.db,
        world.firm,
        kind="draft.generate",
        case=case,
        payload={"draft_id": str(generated.id), "request_id": "req-3"},
    )
    _assert_not_retryable(_retry(world, job), "already_completed")

    no_request = _draft(world, case, state="idle", version=2, request=None)
    job = make_job(
        world.db,
        world.firm,
        kind="draft.revise",
        case=case,
        payload={"draft_id": str(no_request.id), "request_id": "req-4"},
    )
    _assert_not_retryable(_retry(world, job), "stale")
    world.db.expire_all()
    assert world.db.get(Draft, no_request.id).generation_state == "idle"

    missing = make_job(
        world.db,
        world.firm,
        kind="draft.revise",
        case=case,
        payload={"draft_id": str(uuid.uuid4()), "request_id": "x"},
    )
    _assert_not_retryable(_retry(world, missing), "target_missing")


def test_retry_draft_revision_checks_base_version(world):
    case = make_case(world.db, world.firm, world.lawyer)
    current = _draft(
        world,
        case,
        state="failed",
        version=2,
        request={"id": "rev-1", "kind": "revise", "base_version_no": 2, "section_keys": ["intro"]},
    )
    job = make_job(
        world.db,
        world.firm,
        kind="draft.revise",
        case=case,
        payload={"draft_id": str(current.id), "request_id": "rev-1"},
    )
    assert _retry(world, job).status_code == 202

    outdated = _draft(
        world,
        case,
        state="failed",
        version=3,
        request={"id": "rev-2", "kind": "revise", "base_version_no": 2, "section_keys": ["intro"]},
    )
    job = make_job(
        world.db,
        world.firm,
        kind="draft.revise",
        case=case,
        payload={"draft_id": str(outdated.id), "request_id": "rev-2"},
    )
    _assert_not_retryable(_retry(world, job), "stale")


def test_retry_refuses_while_another_draft_job_is_active(world):
    case = make_case(world.db, world.firm, world.lawyer)
    draft = _draft(world, case, state="failed", version=0, request={"id": "req-9", "kind": "generate"})
    payload = {"draft_id": str(draft.id), "request_id": "req-9"}
    make_job(
        world.db, world.firm, kind="draft.revise", case=case, payload=payload, status="running", attempts=1
    )
    job = make_job(world.db, world.firm, kind="draft.generate", case=case, payload=payload)
    _assert_not_retryable(_retry(world, job), "busy")


# --------------------------------------------------------------------------- names in the list (FU-40)
def _ref(user) -> dict[str, str]:
    return {"id": str(user.id), "full_name": user.full_name, "email": user.email}


def _listed(world: World) -> dict[str, dict[str, Any]]:
    response = world.admin_client.get("/api/admin/jobs?limit=100")
    assert response.status_code == 200, response.text
    return {item["id"]: item for item in response.json()["items"]}


def test_jobs_name_their_case_subject_and_starting_user(world):
    db = world.db
    case = make_case(db, world.firm, world.lawyer, title="Kovács kontra Szabó – munkadíj")
    document = make_document(db, case, world.assistant, filename="Számla 2026-03.pdf", status="failed")
    run = _analysis_run(world, case, status="failed")
    request = {"id": "req-7", "kind": "revise", "user_id": str(world.assistant.id)}
    draft = _draft(world, case, state="failed", version=1, request=request)
    jobs_ = {
        "ingest": make_job(
            db, world.firm, kind="document.ingest", case=case, payload={"document_id": str(document.id)}
        ),
        "analysis": make_job(
            db, world.firm, kind="analysis.run", case=case, payload={"analysis_id": str(run.id)}
        ),
        "generate": make_job(
            db,
            world.firm,
            kind="draft.generate",
            case=case,
            payload={"draft_id": str(draft.id), "request_id": "old"},
        ),
        "revise": make_job(
            db,
            world.firm,
            kind="draft.revise",
            case=case,
            payload={"draft_id": str(draft.id), "request_id": "req-7"},
        ),
        "old_revise": make_job(
            db,
            world.firm,
            kind="draft.revise",
            case=case,
            payload={"draft_id": str(draft.id), "request_id": "req-1"},
        ),
        "email": make_job(
            db,
            world.firm,
            kind="draft.email",
            case=case,
            payload={"draft_id": str(draft.id), "user_id": str(world.lawyer.id), "outcome": "ready"},
        ),
        "alert": make_job(db, world.firm, kind="budget_alert.email", payload={"alert_id": str(uuid.uuid4())}),
    }
    listed = _listed(world)
    by_name = {name: listed[str(job.id)] for name, job in jobs_.items()}

    ingest = by_name["ingest"]
    assert ingest["case_title"] == "Kovács kontra Szabó – munkadíj"
    assert ingest["subject"] == {
        "kind": "document",
        "id": str(document.id),
        "label": "Számla 2026-03.pdf",
        "deleted": False,
    }
    assert ingest["started_by"] == _ref(world.assistant)  # the uploader
    analysis = by_name["analysis"]
    assert analysis["subject"] == {"kind": "analysis", "id": str(run.id), "label": "facts", "deleted": False}
    assert analysis["started_by"] == _ref(world.lawyer)
    for name in ("generate", "revise", "old_revise", "email"):
        assert by_name[name]["subject"] == {
            "kind": "draft",
            "id": str(draft.id),
            "label": "Felszólítás",
            "deleted": False,
        }
    assert by_name["generate"]["started_by"] == _ref(world.lawyer)  # the draft's creator
    assert by_name["revise"]["started_by"] == _ref(world.assistant)  # the pending revision's user
    assert by_name["old_revise"]["started_by"] is None  # a revision whose request is gone: not known
    assert by_name["email"]["started_by"] == _ref(world.lawyer)
    alert = by_name["alert"]
    assert (alert["case_title"], alert["subject"], alert["started_by"]) == (None, None, None)


def test_a_deleted_subject_shows_as_deleted(world):
    db = world.db
    case = make_case(db, world.firm, world.lawyer, title="Törölt dokumentum ügye")
    document = make_document(db, case, world.lawyer, filename="titkos-nev.pdf", status="failed")
    job = make_job(
        db, world.firm, kind="document.ingest", case=case, payload={"document_id": str(document.id)}
    )
    db.delete(db.get(Document, document.id))
    db.commit()
    response = world.admin_client.get("/api/admin/jobs")
    item = _listed(world)[str(job.id)]
    assert item["subject"] == {"kind": "document", "id": str(document.id), "label": None, "deleted": True}
    assert item["case_title"] == "Törölt dokumentum ügye"
    assert item["started_by"] is None
    assert "titkos-nev.pdf" not in response.text


def test_jobs_never_show_another_firms_names(world):
    db = world.db
    foreign_case = make_case(db, world.other_firm, world.other_admin, title="Idegen ügy címe")
    foreign_doc = make_document(
        db, foreign_case, world.other_admin, filename="idegen-fajl.pdf", status="failed"
    )
    # Jobs of OUR firm whose payload and case point into the other firm (defence in depth).
    ingest = make_job(
        db,
        world.firm,
        kind="document.ingest",
        case=foreign_case,
        payload={"document_id": str(foreign_doc.id)},
    )
    email = make_job(
        db,
        world.firm,
        kind="draft.email",
        payload={"draft_id": str(uuid.uuid4()), "user_id": str(world.other_admin.id)},
    )
    make_job(
        db,
        world.other_firm,
        kind="document.ingest",
        case=foreign_case,
        payload={"document_id": str(foreign_doc.id)},
    )
    response = world.admin_client.get("/api/admin/jobs?limit=100")
    assert response.status_code == 200
    assert response.json()["total"] == 2
    listed = {item["id"]: item for item in response.json()["items"]}
    assert listed[str(ingest.id)]["case_title"] is None
    assert listed[str(ingest.id)]["subject"]["deleted"] is True
    assert listed[str(ingest.id)]["started_by"] is None
    assert listed[str(email.id)]["subject"]["deleted"] is True
    assert listed[str(email.id)]["started_by"] is None
    for secret in (
        "Idegen ügy címe",
        "idegen-fajl.pdf",
        world.other_admin.email,
        world.other_admin.full_name,
    ):
        assert secret not in response.text


def test_the_retried_job_comes_back_with_its_names(world):
    case = make_case(world.db, world.firm, world.lawyer, title="Újrapróbált ügy")
    document = make_document(world.db, case, world.lawyer, filename="beadvany.docx", status="failed")
    job = make_job(
        world.db, world.firm, kind="document.ingest", case=case, payload={"document_id": str(document.id)}
    )
    response = _retry(world, job)
    assert response.status_code == 202, response.text
    body = response.json()
    assert (body["status"], body["case_title"]) == ("queued", "Újrapróbált ügy")
    assert body["subject"]["label"] == "beadvany.docx" and body["started_by"] == _ref(world.lawyer)

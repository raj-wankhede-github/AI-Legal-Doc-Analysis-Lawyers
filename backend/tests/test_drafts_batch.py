"""Batch drafting end to end (follow-up FU-8): draft generation jobs that submit each AI section as a Message
Batch, wait without a worker or a lock, collect the result and go on; failures, retries, deletion, the
deployment switch, prices, the e-mail job and the administrator's retry (OB-7).

No paid call: the offline demo provider (simulated batches), a scripted fake batch provider, and the real
``AnthropicProvider`` on the mock transport of ``tests/test_ai_batch_provider.py`` for the prices.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select

from tests.factories import login, make_document, run_jobs
from tests.test_ai_batch_provider import BATCH_COST, BatchWire, message_json, succeeded
from tests.test_drafts_helpers import DraftingWorld, all_paragraphs, section, setup_drafting
from tests.test_drafts_jobs import PAGES, ai_keys, job_of, reload, usage
from verdictum import jobs
from verdictum.ai import pricing
from verdictum.ai.anthropic_provider import AnthropicProvider
from verdictum.ai.demo import DemoProvider
from verdictum.ai.provider import (
    AIBatchExpiredError,
    AIBatchPollError,
    AIRefusalError,
    AIRetryableError,
    AITruncatedError,
    StructuredResult,
)
from verdictum.config import Settings
from verdictum.models import AIUsage, Draft, DraftVersion, Job
from verdictum.services import drafting
from verdictum.services.usage import month_to_date_spend

POLL = 60
Outcome = Exception | None


class FakeBatchProvider:
    """A batch-capable provider double. Each submission gets a new batch id; ``states`` scripts what the
    checks of a batch answer (``"in_progress"``, ``"ended"`` or an exception, default ``"ended"``);
    ``outcomes`` scripts the results in order (an exception is raised, ``None`` gives the demo generator's
    output for the submitted request). Direct calls (``generate_structured``) are recorded separately and
    scripted by ``direct_outcomes`` the same way."""

    name = "anthropic"
    model = "claude-opus-5-5"
    batch_supported = True

    def __init__(self) -> None:
        self.submitted: list[dict[str, Any]] = []
        self.states: list[str | Exception] = []
        self.outcomes: list[Outcome] = []
        self.direct_calls: list[dict[str, Any]] = []
        self.direct_outcomes: list[Outcome] = []
        self.checks: list[str] = []
        self.canceled: list[str] = []
        self._requests: dict[str, dict[str, Any]] = {}
        self._demo = DemoProvider()

    def generate_structured(self, **kwargs: Any) -> StructuredResult[Any]:
        self.direct_calls.append(kwargs)
        outcome = self.direct_outcomes.pop(0) if self.direct_outcomes else None
        if isinstance(outcome, Exception):
            raise outcome
        return StructuredResult(output=self._demo.generate_structured(**kwargs).output, usage=usage())

    def submit_structured_batch(self, **kwargs: Any) -> str:
        batch_id = f"msgbatch_{len(self.submitted) + 1:03d}"
        self.submitted.append(kwargs)
        self._requests[batch_id] = kwargs
        return batch_id

    def batch_state(self, batch_id: str) -> str:
        self.checks.append(batch_id)
        state = self.states.pop(0) if self.states else "ended"
        if isinstance(state, Exception):
            raise state
        return state

    def structured_batch_result(
        self, *, batch_id: str, custom_id: str, **kwargs: Any
    ) -> StructuredResult[Any]:
        request = self._requests[batch_id]
        assert request["custom_id"] == custom_id
        outcome = self.outcomes.pop(0) if self.outcomes else None
        if isinstance(outcome, Exception):
            raise outcome
        direct = {k: v for k, v in request.items() if k != "custom_id"}
        output = self._demo.generate_structured(**direct).output
        return StructuredResult(output=output, usage=usage(batch=True, request_id=batch_id))

    def cancel_batch(self, batch_id: str) -> None:
        self.canceled.append(batch_id)

    def answer_with_citations(self, **kwargs: Any) -> Any:  # pragma: no cover - not used by drafting
        raise NotImplementedError

    def transcribe_page_image(self, **kwargs: Any) -> Any:  # pragma: no cover - not used by drafting
        raise NotImplementedError


@pytest.fixture
def world(db) -> DraftingWorld:
    w = setup_drafting(db, sample_case=False)
    make_document(db, w.case, w.owner, pages=PAGES, filename="level.pdf")
    w.firm.ai_batch_drafting = True
    db.commit()
    return w


@pytest.fixture
def fake(monkeypatch) -> FakeBatchProvider:
    provider = FakeBatchProvider()
    monkeypatch.setattr(drafting, "get_provider", lambda settings=None, **_: provider)
    return provider


def new_draft(
    world: DraftingWorld, db, *, batch: bool = True, objective: str = "fizetesi_felszolitas"
) -> Draft:
    draft = drafting.create_draft(
        db,
        firm_id=world.firm.id,
        case=world.case,
        template=world.template(objective),
        user_id=world.editor.id,
        title=None,
        instructions=None,
        batch=batch,
    )
    db.commit()
    return draft


def run_until_done(app, db, draft: Draft, frozen_time, *, max_rounds: int = 40) -> int:
    """Run due jobs, then let the poll interval pass, until the draft is idle or failed; the rounds used."""
    for rounds in range(1, max_rounds + 1):
        run_jobs(app)
        if reload(db, draft).generation_state != "running":
            return rounds
        frozen_time.advance(seconds=POLL + 1)
    raise AssertionError("the draft did not finish")


def usage_rows(db) -> list[AIUsage]:
    db.expire_all()
    return list(db.scalars(select(AIUsage).order_by(AIUsage.created_at, AIUsage.id)))


def email_jobs(db) -> list[Job]:
    db.expire_all()
    return list(db.scalars(select(Job).where(Job.kind == drafting.DRAFT_EMAIL_JOB).order_by(Job.created_at)))


def texts(content: dict[str, Any]) -> list[tuple[str, str, list[Any], str]]:
    return [
        (
            s["key"],
            p["text"],
            [(x["chunk_id"], x["quote"], x["verified"]) for x in p["sources"]],
            p["support"],
        )
        for s, p in all_paragraphs(content)
    ]


# --------------------------------------------------------------------------- the whole flow (demo provider)
def test_a_batch_draft_runs_end_to_end_and_matches_the_normal_mode(
    world, db, app, make_client, frozen_time, settings: Settings
):
    """Admin switches it on, a lawyer creates a draft, the job submits each AI section, waits without a lock,
    collects and goes on; the result is the same as in the normal mode, recorded as batch calls."""
    world.firm.ai_batch_drafting = False
    db.commit()
    admin = make_client()
    login(admin, world.admin)
    response = admin.patch("/api/admin/ai-settings", json={"batch_drafting": True})
    assert response.status_code == 200, response.text
    assert response.json()["batch_drafting"]["enabled"] is True

    lawyer = make_client()
    login(lawyer, world.editor)
    template = world.template("fizetesi_felszolitas")
    response = lawyer.post(f"/api/cases/{world.case.id}/drafts", json={"template_id": str(template.id)})
    assert response.status_code == 202, response.text
    assert response.json()["generation_mode"] == "batch"
    draft = db.get(Draft, uuid.UUID(response.json()["id"]))
    assert drafting.pending_request(draft)["batch"] is True

    # first run: fixed sections up to the first AI section, which is submitted; then the job waits
    assert run_jobs(app) == 1
    job = job_of(db)
    assert (job.status, job.attempts, job.locked_at, job.locked_by, job.last_error) == (
        "queued",
        0,
        None,
        None,
        None,
    )
    assert job.run_after == frozen_time.now + timedelta(seconds=POLL)
    stored = reload(db, draft)
    pending = stored.generation_progress["partial"]["batch"]
    keys = ai_keys(world)
    assert pending["section"] == keys[0] and pending["batch_id"].startswith("demo_batch_")
    assert (
        pending["custom_id"] == f"draft-{draft.id.hex}-{[s['key'] for s in template.sections].index(keys[0])}"
    )
    assert job.payload["batch_id"] == pending["batch_id"]
    assert stored.generation_state == "running"
    assert run_jobs(app) == 0  # nothing is due while it waits
    body = lawyer.get(f"/api/drafts/{draft.id}").json()
    assert body["generation_mode"] == "batch" and body["generation_state"] == "running"

    rounds = run_until_done(app, db, draft, frozen_time)
    # one round per AI section (each collects one section and submits the next), after a first round that
    # finds nothing due yet
    assert rounds == len(keys) + 1
    stored = reload(db, draft)
    assert (stored.generation_state, stored.current_version_no) == ("idle", 1)
    assert lawyer.get(f"/api/drafts/{draft.id}").json()["generation_mode"] == "standard"
    batch_content = db.scalar(select(DraftVersion).where(DraftVersion.draft_id == draft.id)).content
    rows = usage_rows(db)
    assert len(rows) == len(keys)
    assert all(r.batch and r.status == "ok" and r.cost_usd == 0 for r in rows)  # the demo provider is free
    assert all(r.request_id.startswith("demo_batch_") for r in rows)
    assert "batch_id" not in job_of(db).payload
    [mail_job] = email_jobs(db)
    assert mail_job.payload == {
        "draft_id": str(draft.id),
        "user_id": str(world.editor.id),
        "outcome": "ready",
    }
    assert mail_job.status == "succeeded"  # ran in the same round; e-mail is off in tests: it logs that

    # the same template in the normal mode gives the same draft
    normal = new_draft(world, db, batch=False)
    run_jobs(app)
    normal_content = db.scalar(select(DraftVersion).where(DraftVersion.draft_id == normal.id)).content
    assert texts(batch_content) == texts(normal_content)
    assert batch_content["review"] == normal_content["review"]
    assert batch_content["missing_information"] == normal_content["missing_information"]
    assert batch_content["context"] == normal_content["context"]
    assert len(email_jobs(db)) == 1  # the normal draft sends none


def test_with_the_setting_off_drafting_does_not_change(world, db, app, make_client):
    world.firm.ai_batch_drafting = False
    db.commit()
    lawyer = make_client()
    login(lawyer, world.editor)
    template = world.template("fizetesi_felszolitas")
    response = lawyer.post(f"/api/cases/{world.case.id}/drafts", json={"template_id": str(template.id)})
    assert response.json()["generation_mode"] == "standard"
    draft_id = uuid.UUID(response.json()["id"])
    assert run_jobs(app) == 1
    stored = db.get(Draft, draft_id)
    assert stored.current_version_no == 1 and stored.generation_state == "idle"
    assert not any(r.batch for r in usage_rows(db))
    assert email_jobs(db) == []


def test_revisions_never_use_batches(world, db, app, fake, frozen_time):
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    submitted = len(fake.submitted)
    drafting.request_revision(
        db, draft=reload(db, draft), user_id=world.owner.id, feedback="Rövidebben.", section_keys=None
    )
    db.commit()
    assert reload(db, draft).generation_progress["request"].get("batch") is None
    run_jobs(app)
    assert len(fake.submitted) == submitted and len(fake.direct_calls) == len(ai_keys(world))
    assert reload(db, draft).current_version_no == 2


# --------------------------------------------------------------------------- waiting and idempotency
def test_waiting_holds_no_lock_counts_no_attempt_and_never_submits_twice(world, db, app, fake, frozen_time):
    fake.states = ["in_progress"] * 5
    draft = new_draft(world, db)
    run_jobs(app)
    for _ in range(5):
        frozen_time.advance(seconds=POLL + 1)
        assert run_jobs(app) == 1  # a check of the batch
        job = job_of(db)
        assert (job.status, job.attempts, job.locked_by, job.locked_at) == ("queued", 0, None, None)
    assert len(fake.submitted) == 1  # every re-run found the pending batch
    assert fake.checks == ["msgbatch_001"] * 5
    assert reload(db, draft).generation_progress["done"] == 1  # the fixed heading only
    run_until_done(app, db, draft, frozen_time)
    assert len(fake.submitted) == len(ai_keys(world))
    assert reload(db, draft).current_version_no == 1


def test_a_stale_requeued_job_collects_the_pending_batch_instead_of_submitting_again(
    world, db, app, fake, frozen_time
):
    draft = new_draft(world, db)
    run_jobs(app)
    # a worker claimed the job and died (stale lock): another worker re-queues it
    job = job_of(db)
    job.status, job.locked_at, job.locked_by, job.attempts = "running", frozen_time.now, "dead-worker", 1
    db.commit()
    frozen_time.advance(minutes=16)
    run_jobs(app)  # requeue_stale, then the run collects the first section and submits the second
    assert len(fake.submitted) == 2
    run_until_done(app, db, draft, frozen_time)
    assert len(fake.submitted) == len(ai_keys(world))


def test_an_unreachable_batch_api_waits_and_gives_up_after_25_hours(world, db, app, fake, frozen_time):
    fake.states = [AIBatchPollError("down")] * 3
    draft = new_draft(world, db)
    run_jobs(app)
    for _ in range(3):
        frozen_time.advance(seconds=POLL + 1)
        run_jobs(app)
        assert job_of(db).attempts == 0  # waiting again, the batch stays pending
    assert reload(db, draft).generation_progress["partial"]["batch"]["batch_id"] == "msgbatch_001"
    fake.states = ["in_progress"]
    frozen_time.advance(hours=26)
    run_jobs(app)  # still no result 25 hours after submission: given up as expired
    assert fake.canceled == ["msgbatch_001"]
    job = job_of(db)
    assert job.status == "queued" and job.attempts == 1 and job.last_error.startswith("ai_batch_expired")
    [row] = usage_rows(db)
    assert (row.status, row.error_code, row.batch, row.cost_usd) == ("error", "ai_batch_expired", True, 0)
    run_until_done(app, db, draft, frozen_time)
    assert reload(db, draft).current_version_no == 1


# --------------------------------------------------------------------------- failures of a batch request
def test_an_expired_batch_is_submitted_again_within_the_jobs_attempts(world, db, app, fake, frozen_time):
    fake.outcomes = [AIBatchExpiredError("expired")]
    draft = new_draft(world, db)
    run_jobs(app)
    frozen_time.advance(seconds=POLL + 1)
    run_jobs(app)
    job = job_of(db)
    assert (job.status, job.attempts) == ("queued", 1)
    assert job.run_after == frozen_time.now + timedelta(seconds=jobs.backoff_seconds(1))
    assert "batch" not in reload(db, draft).generation_progress["partial"]
    run_until_done(app, db, draft, frozen_time)
    assert len(fake.submitted) == len(ai_keys(world)) + 1  # the expired section was submitted twice
    stored = reload(db, draft)
    assert stored.current_version_no == 1
    statuses = [(r.status, r.error_code) for r in usage_rows(db)]
    assert statuses.count(("error", "ai_batch_expired")) == 1


def test_a_batch_that_keeps_expiring_fails_the_draft_and_mails_the_lawyer(world, db, app, fake, frozen_time):
    fake.outcomes = [AIBatchExpiredError("expired")] * 10
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time, max_rounds=80)
    stored = reload(db, draft)
    assert (stored.generation_state, stored.generation_error_code) == ("failed", "ai_batch_expired")
    assert job_of(db).status == "failed"
    assert len(fake.submitted) == 3  # the job's three attempts
    [mail_job] = email_jobs(db)
    assert mail_job.payload["outcome"] == "failed"


def test_a_server_error_of_the_request_is_retried(world, db, app, fake, frozen_time):
    fake.outcomes = [AIRetryableError("overloaded")]
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    assert reload(db, draft).current_version_no == 1
    assert len(fake.submitted) == len(ai_keys(world)) + 1


def test_a_refusal_in_a_batch_fails_a_required_section_on_a_model_without_a_fallback(
    world, db, app, fake, frozen_time
):
    """Claude Haiku 5.5 has no server-side fallback, so a section it declines in its batch is not tried again
    directly (FU-20): the required section fails the draft, as a direct refusal would."""
    fake.model = "claude-haiku-5-5"
    refused_usage = usage(batch=True, stop_reason="refusal", output_tokens=0, model="claude-haiku-5-5")
    fake.outcomes = [AIRefusalError("declined; no fallback", category="cyber", usage=refused_usage)]
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    stored = reload(db, draft)
    assert (stored.generation_state, stored.generation_error_code) == ("failed", "ai_refused")
    assert fake.direct_calls == []  # nothing was sent again outside the batch
    [row] = usage_rows(db)
    assert (row.status, row.error_code, row.batch) == ("refusal", "ai_refused", True)
    assert [j.payload["outcome"] for j in email_jobs(db)] == ["failed"]


def test_optional_sections_tolerate_a_refused_or_truncated_batch_request(world, db, app, fake, frozen_time):
    fake.model = "claude-haiku-5-5"  # no fallback, so the refused section is not retried directly (FU-20)
    keys = ai_keys(world)
    outcomes: list[Outcome] = [None] * len(keys)
    outcomes[keys.index("kifogasok")] = AIRefusalError(
        "declined", usage=usage(batch=True, stop_reason="refusal")
    )
    outcomes[keys.index("mellekletek")] = AITruncatedError("max_tokens", usage=usage(batch=True))
    fake.outcomes = outcomes
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    stored = reload(db, draft)
    assert stored.generation_state == "idle" and stored.current_version_no == 1
    content = db.scalar(select(DraftVersion)).content
    for key, code in (("kifogasok", "ai_refused"), ("mellekletek", "ai_output_truncated")):
        [paragraph] = section(content, key)["paragraphs"]
        assert paragraph["text"].startswith("[[HIÁNYZÓ:") and code in paragraph["review_note"]
    statuses = sorted((r.status, r.batch) for r in usage_rows(db))
    assert ("refusal", True) in statuses and ("truncated", True) in statuses


# ------------------------------------------------------------------------- a refusal retried directly (FU-20)
def _refused_in_batch() -> AIRefusalError:
    # A refusal after some output: billed at its tokens, here at half price (batch).
    return AIRefusalError("declined", category="cyber", usage=usage(batch=True, stop_reason="refusal"))


def test_a_section_refused_in_its_batch_is_written_once_by_a_direct_call_with_the_fallback(
    world, db, app, fake, frozen_time
):
    """Opus 5.5 has the server-side fallback on the Claude API: the section its batch request declined is
    written by one direct call (normal price, with the fallback); the draft succeeds and both calls are
    recorded, the batch refusal at half price."""
    keys = ai_keys(world)
    fake.outcomes = [_refused_in_batch()]  # the first AI section
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    stored = reload(db, draft)
    assert (stored.generation_state, stored.current_version_no) == ("idle", 1)
    assert len(fake.submitted) == len(keys)  # the refused section was not submitted again
    [direct] = fake.direct_calls
    assert direct["instruction"] == fake.submitted[0]["instruction"]
    assert direct["effort"] == fake.submitted[0]["effort"]
    rows = usage_rows(db)
    refused = [r for r in rows if r.status == "refusal"]
    direct_rows = [r for r in rows if r.status == "ok" and not r.batch]
    assert [(r.batch, r.error_code, r.cost_usd) for r in refused] == [
        (True, "ai_refused", Decimal("0.012400"))
    ]
    assert [r.cost_usd for r in direct_rows] == [Decimal("0.024800")]  # the same tokens at the normal price
    assert sum(1 for r in rows if r.status == "ok" and r.batch) == len(keys) - 1
    content = db.scalar(select(DraftVersion)).content
    first = section(content, keys[0])["paragraphs"][0]
    assert drafting.DRAFT_TEXTS["hu"].batch_retry_note in first["review_note"]
    assert all(
        drafting.DRAFT_TEXTS["hu"].batch_retry_note not in (p["review_note"] or "")
        for key in keys[1:]
        for p in section(content, key)["paragraphs"]
    )
    version = db.scalar(select(DraftVersion))
    assert {str(r.id) for r in refused + direct_rows} <= set(version.ai_usage_ids)
    assert [j.payload["outcome"] for j in email_jobs(db)] == ["ready"]


def test_no_direct_retry_when_the_deployment_has_the_fallback_off(
    world, db, app, fake, frozen_time, settings: Settings
):
    settings.ai_fallbacks = False  # VERDICTUM_AI_FALLBACKS=false: a direct call would have no fallback either
    fake.outcomes = [_refused_in_batch()]
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    assert reload(db, draft).generation_error_code == "ai_refused"
    assert fake.direct_calls == []


def test_a_direct_retry_that_is_refused_again_fails_the_section_as_before(world, db, app, fake, frozen_time):
    fake.outcomes = [_refused_in_batch()]
    fake.direct_outcomes = [
        AIRefusalError("declined again", category="cyber", usage=usage(stop_reason="refusal"))
    ]
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    stored = reload(db, draft)
    assert (stored.generation_state, stored.generation_error_code) == ("failed", "ai_refused")
    assert len(fake.direct_calls) == 1  # one direct attempt, no more
    refused = sorted((r.batch, r.cost_usd) for r in usage_rows(db) if r.status == "refusal")
    assert refused == [(False, Decimal("0.024800")), (True, Decimal("0.012400"))]
    assert [j.payload["outcome"] for j in email_jobs(db)] == ["failed"]


def test_an_optional_section_refused_in_its_batch_and_again_directly_becomes_a_marker(
    world, db, app, fake, frozen_time
):
    keys = ai_keys(world)
    outcomes: list[Outcome] = [None] * len(keys)
    outcomes[keys.index("kifogasok")] = _refused_in_batch()
    fake.outcomes = outcomes
    fake.direct_outcomes = [AIRefusalError("declined again", usage=usage(stop_reason="refusal"))]
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    assert reload(db, draft).current_version_no == 1
    [paragraph] = section(db.scalar(select(DraftVersion)).content, "kifogasok")["paragraphs"]
    assert paragraph["text"].startswith("[[HIÁNYZÓ:") and "ai_refused" in paragraph["review_note"]
    assert len(fake.direct_calls) == 1


# --------------------------------------------------------------------------- deletion, switch, provider
def test_deleting_a_waiting_draft_cancels_its_batch(world, db, app, fake, frozen_time):
    draft = new_draft(world, db)
    run_jobs(app)
    drafting.delete_draft(db, reload(db, draft))
    db.commit()
    frozen_time.advance(seconds=POLL + 1)
    assert run_jobs(app) == 1
    assert fake.canceled == ["msgbatch_001"]
    job = job_of(db)
    assert job.status == "succeeded" and "batch_id" not in job.payload
    assert email_jobs(db) == []


def test_switching_batches_off_in_the_deployment_collects_the_pending_batch_and_goes_on_directly(
    world, db, app, fake, frozen_time, settings: Settings
):
    draft = new_draft(world, db)
    run_jobs(app)
    settings.ai_batch_enabled = False
    frozen_time.advance(seconds=POLL + 1)
    run_jobs(app)
    stored = reload(db, draft)
    assert stored.current_version_no == 1  # the rest ran on the normal API in the same run
    assert len(fake.submitted) == 1
    assert len(fake.direct_calls) == len(ai_keys(world)) - 1
    rows = usage_rows(db)
    assert sorted(r.batch for r in rows) == [False] * (len(ai_keys(world)) - 1) + [True]
    assert [j.payload["outcome"] for j in email_jobs(db)] == ["ready"]  # the lawyer was told to expect one


def test_a_provider_without_batches_runs_the_sections_directly(world, db, app, monkeypatch):
    from tests.test_drafts_jobs import ScriptedProvider  # a provider with no batch methods

    direct = ScriptedProvider()
    monkeypatch.setattr(drafting, "get_provider", lambda settings=None, **_: direct)
    draft = new_draft(world, db)
    assert run_jobs(app) == 2  # the generation, then the e-mail the lawyer was promised
    assert reload(db, draft).current_version_no == 1
    assert len(direct.calls) == len(ai_keys(world))
    assert [j.payload["outcome"] for j in email_jobs(db)] == ["ready"]


def test_bedrock_deployments_create_normal_drafts(world, db, make_client, settings: Settings):
    settings.llm_provider = "bedrock"  # the firm switched batch drafting on before the provider changed
    lawyer = make_client()
    login(lawyer, world.editor)
    template = world.template("fizetesi_felszolitas")
    response = lawyer.post(f"/api/cases/{world.case.id}/drafts", json={"template_id": str(template.id)})
    assert response.status_code == 202
    assert response.json()["generation_mode"] == "standard"


# --------------------------------------------------------------------------- prices and budget
class EchoBatchWire(BatchWire):
    """A ``BatchWire`` whose batch has ended at the first check and answers each submitted request."""

    def __init__(self) -> None:
        super().__init__()
        self.batch_status = "ended"

    def handler(self, request: Any) -> Any:
        if request.method == "POST" and request.url.path == "/v1/messages/batches":
            [item] = json.loads(request.content)["requests"]
            self.results = [succeeded(message_json(), custom_id=item["custom_id"])]
        return super().handler(request)


def test_batch_calls_are_recorded_at_half_price_and_count_towards_the_budget(
    world, db, app, monkeypatch, frozen_time, make_settings: Callable[..., Settings]
):
    pricing.reset_prices()
    wire = EchoBatchWire()
    api_settings = make_settings(llm_provider="anthropic", anthropic_api_key="sk-ant-test-x")
    provider = AnthropicProvider(api_settings, client=wire.client())
    monkeypatch.setattr(drafting, "get_provider", lambda settings=None, **_: provider)
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    rows = usage_rows(db)
    keys = ai_keys(world)
    assert len(rows) == len(keys)
    assert {(r.batch, r.cost_usd, r.request_id, r.provider) for r in rows} == {
        (True, BATCH_COST, "msgbatch_01TestBatch", "anthropic")
    }
    assert all(r.latency_ms == (POLL + 1) * 1000 for r in rows)  # submission to result
    assert month_to_date_spend(db, world.firm.id) == (BATCH_COST * len(keys)).quantize(Decimal("0.000001"))
    creates = [r for r in wire.requests if r.url.path == "/v1/messages/batches"]
    assert len(creates) == len(keys)
    assert all("fallbacks" not in json.loads(r.content)["requests"][0]["params"] for r in creates)
    assert not any(r.url.path == "/v1/messages" for r in wire.requests)  # never a direct call


def test_the_budget_check_still_refuses_new_batch_drafts(world, db, make_client):
    world.firm.monthly_ai_budget_usd = Decimal("0")
    db.commit()
    lawyer = make_client()
    login(lawyer, world.editor)
    template = world.template("fizetesi_felszolitas")
    response = lawyer.post(f"/api/cases/{world.case.id}/drafts", json={"template_id": str(template.id)})
    assert response.status_code == 402
    assert response.json()["error"]["code"] == "ai_budget_exceeded"
    assert db.scalar(select(Draft)) is None


# --------------------------------------------------------------------------- an administrator's retry (OB-7)
def test_an_administrators_retry_through_the_api_takes_the_current_model_and_batch_mode(
    world, db, app, monkeypatch, make_client, frozen_time
):
    """The admin retry endpoint resets the draft to "running" before the job runs; the job used to keep the
    model it had pinned then (OB-7). Now the retry takes the firm's current model, effort and batch mode."""
    models: list[str | None] = []
    fake = FakeBatchProvider()

    def get_provider(settings: object = None, *, model: str | None = None) -> FakeBatchProvider:
        models.append(model)
        fake.model = model or fake.model
        return fake

    monkeypatch.setattr(drafting, "get_provider", get_provider)
    world.firm.ai_model_settings = {"draft": {"model": "claude-haiku-5-5", "effort": "low"}}
    db.commit()
    fake.outcomes = [AIRefusalError("declined", category="general_harms", usage=usage(batch=True))]
    draft = new_draft(world, db)
    run_until_done(app, db, draft, frozen_time)
    assert reload(db, draft).generation_state == "failed"
    pinned = reload(db, draft).generation_progress["request"]
    assert pinned["ai_choice"] == {"model": "claude-haiku-5-5", "effort": "low"} and pinned["batch"] is True

    # the administrator moves drafting to Opus 5.5 and switches batch drafting off, then retries the job
    world.firm.ai_model_settings = {"draft": {"model": "claude-opus-5-5", "effort": "high"}}
    world.firm.ai_batch_drafting = False
    db.commit()
    admin = make_client()
    login(admin, world.admin)
    assert admin.post(f"/api/admin/jobs/{job_of(db).id}/retry").status_code == 202
    request = reload(db, draft).generation_progress["request"]
    assert "ai_choice" not in request and "batch" not in request
    models.clear()
    run_jobs(app)
    stored = reload(db, draft)
    assert stored.generation_state == "idle" and stored.current_version_no == 1
    assert models == ["claude-opus-5-5"]
    assert {c["effort"] for c in fake.direct_calls} == {"high"}
    assert len(fake.direct_calls) == len(ai_keys(world))  # batch mode off now: direct calls
    assert drafting.generation_mode(stored) == "standard"

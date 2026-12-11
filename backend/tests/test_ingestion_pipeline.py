"""The ingestion pipeline end to end: upload → ``document.ingest`` job → pages/chunks with exact offsets.

Content languages: the upload field and its defaults, Tesseract models and thresholds per language, page
labels, chunk languages, detection (hu, en, hi, mr) and the ``language_mismatch`` warning, vision gating by
the deployment and the firm switch. Indian cases use the committed Hindi, Marathi and English samples.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path

import pytesseract
import pytest
from sqlalchemy import func, select

from tests.factories import login, make_case, make_firm, run_jobs
from tests.fixtures.ingestion.builders import (
    DOCX_MIME,
    IN_MEMO_SCAN_PDF,
    IN_NOTICE_EN_PDF,
    IN_RECEIPT_HI_DOCX,
    IN_REPLY_MR_DOCX,
    IN_STATEMENT_EN_DOCX,
    REPO_SAMPLES_DIR,
    SAMPLE_DOCX,
    SAMPLE_PDF,
    docx_bytes,
    image_pdf,
    make_world,
    text_pdf,
    upload,
)
from tests.test_budget_alerts import spend
from tests.test_job_lock_helpers import fast_heartbeat, requeue_from_another_worker, wait_for_job_lock
from verdictum import jobs
from verdictum.ai.demo.vision import demo_vision_texts
from verdictum.ai.provider import AIRetryableError, LLMUsage
from verdictum.models import AIUsage, AuditEvent, Chunk, Document, DocumentPage, FirmBudgetAlert, Job
from verdictum.services.ingestion import ocr as ocr_module
from verdictum.services.ingestion import pipeline
from verdictum.services.ingestion.extract_pdf import ExtractedPage
from verdictum.services.storage import LocalEncryptedStorage

FULL_ALLOW_LIST = "hun+eng+hin+mar"
MEMO_GROUND_TRUTH = (
    REPO_SAMPLES_DIR / "source" / "in" / "ocr_ground_truth" / "03_cheque_return_memo_scanned.txt"
)


def _upload_ok(client, case_id, filename, data, content_type="application/pdf", *, language=None) -> dict:
    response = upload(client, case_id, filename, data, content_type, language=language)
    assert response.status_code == 201, response.text
    return response.json()


def _mime(path: Path) -> str:
    return DOCX_MIME if path.suffix == ".docx" else "application/pdf"


def _ingest(app, db, client, world, path: Path, language: str | None = None) -> Document:
    """Upload a committed sample as the world's editor and run the ingestion job."""
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, path.name, path.read_bytes(), _mime(path), language=language)
    run_jobs(app)
    return _document(db, body["id"])


def _pages(db, document_id):
    document_id = uuid.UUID(str(document_id))
    return list(
        db.scalars(
            select(DocumentPage).where(DocumentPage.document_id == document_id).order_by(DocumentPage.page_no)
        )
    )


def _chunks(db, document_id):
    document_id = uuid.UUID(str(document_id))
    return list(db.scalars(select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.chunk_index)))


def _document(db, document_id) -> Document:
    db.expire_all()
    document = db.get(Document, uuid.UUID(str(document_id)))
    assert document is not None
    return document


def _assert_page_references(db, document_id):
    pages = {p.id: p for p in _pages(db, document_id)}
    chunks = _chunks(db, document_id)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    for chunk in chunks:
        page = pages[chunk.page_id]  # never crosses a page: the chunk lies inside its own page text
        assert chunk.page_no == page.page_no
        assert page.text[chunk.char_start : chunk.char_end] == chunk.text
        assert 0 < len(chunk.text) <= 1200
    return pages, chunks


# --------------------------------------------------------------------------- happy paths
def test_pdf_upload_is_ingested_with_page_references(app, db, client):
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, SAMPLE_PDF.name, SAMPLE_PDF.read_bytes())
    assert body["status"] == "uploaded"
    assert body["page_count"] == 4
    job = db.scalar(select(Job).where(Job.kind == "document.ingest"))
    assert job is not None
    assert job.payload == {"document_id": body["id"]}  # ids only, never content
    assert job.case_id == world.case.id

    assert run_jobs(app) == 1
    document = _document(db, body["id"])
    assert (document.status, document.page_count, document.ocr_used, document.language) == (
        "ready",
        4,
        False,
        "hu",
    )
    assert (document.content_language, document.warnings) == ("hu", [])
    assert document.processed_at is not None
    assert document.error_code is None
    pages, chunks = _assert_page_references(db, document.id)
    assert [p.label for p in sorted(pages.values(), key=lambda p: p.page_no)] == [
        f"{n}. oldal" for n in range(1, 5)
    ]
    assert {p.method for p in pages.values()} == {"text"}
    assert len(chunks) >= 4
    assert {c.language for c in chunks} == {"hu"}
    first_page = min(pages.values(), key=lambda p: p.page_no)
    assert "Építő-Mester Kft." in first_page.text


def test_docx_upload_is_ingested_into_paragraph_blocks(app, db, client):
    world = make_world(db)
    login(client, world.owner)
    body = _upload_ok(client, world.case.id, SAMPLE_DOCX.name, SAMPLE_DOCX.read_bytes(), DOCX_MIME)
    assert body["mime_type"] == DOCX_MIME
    run_jobs(app)
    document = _document(db, body["id"])
    assert document.status == "ready"
    pages, _ = _assert_page_references(db, document.id)
    labels = [p.label for p in sorted(pages.values(), key=lambda p: p.page_no)]
    assert labels[0] == "¶ 1–12"
    assert all(label.startswith("¶ ") for label in labels)
    assert {p.method for p in pages.values()} == {"docx"}
    assert document.page_count == len(labels)


def test_scanned_pdf_without_ocr_engine_is_ready_with_warnings(app, db, client):
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, "szkennelt.pdf", image_pdf(["VEGSZAMLA"]))
    run_jobs(app)
    document = _document(db, body["id"])
    assert document.status == "ready"
    assert document.warnings == ["ocr_unavailable", "no_text"]
    assert document.ocr_used is False
    assert [p.text for p in _pages(db, document.id)] == [""]
    assert _chunks(db, document.id) == []


def test_scanned_pdf_with_mocked_tesseract(app, db, client, settings, monkeypatch):
    settings.ocr_engine = "tesseract"
    data = {
        "block_num": [1, 1, 1],
        "par_num": [1, 1, 1],
        "line_num": [1, 1, 2],
        "text": ["Számlaszám:", "EM-2026/0147", "43 116 500 Ft"],
        "conf": [90, 80, 85],
    }
    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", lambda image, **kwargs: data)
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, "03_vegszamla_szkennelt.pdf", image_pdf(["x"]))
    run_jobs(app)
    document = _document(db, body["id"])
    assert (document.status, document.ocr_used, document.warnings) == ("ready", True, [])
    page = _pages(db, document.id)[0]
    assert (page.method, page.ocr_confidence, page.label) == ("ocr", 85.0, "1. oldal")
    assert page.text == "Számlaszám: EM-2026/0147\n43 116 500 Ft"
    _assert_page_references(db, document.id)


def test_duplicate_upload_keeps_warning_after_processing(app, db, client):
    world = make_world(db)
    login(client, world.editor)
    data = text_pdf([["Ugyanaz a dokumentum ketszer feltoltve, eleg hosszu szoveggel."]])
    first = _upload_ok(client, world.case.id, "a.pdf", data)
    second = _upload_ok(client, world.case.id, "b.pdf", data)
    assert first["warnings"] == []
    assert second["warnings"] == ["duplicate_document"]
    run_jobs(app)
    assert _document(db, second["id"]).warnings == ["duplicate_document"]
    assert _document(db, first["id"]).warnings == []


# --------------------------------------------------------------------------- idempotency
def test_reprocessing_replaces_pages_and_chunks(app, db, client):
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, SAMPLE_PDF.name, SAMPLE_PDF.read_bytes())
    run_jobs(app)
    before_pages = {p.id for p in _pages(db, body["id"])}
    before_chunks = [(c.page_no, c.char_start, c.char_end, c.text) for c in _chunks(db, body["id"])]

    jobs.enqueue(
        db,
        firm_id=world.firm.id,
        kind="document.ingest",
        payload={"document_id": body["id"]},
        case_id=world.case.id,
    )
    db.commit()
    run_jobs(app)
    db.expire_all()
    after_pages = _pages(db, body["id"])
    after_chunks = [(c.page_no, c.char_start, c.char_end, c.text) for c in _chunks(db, body["id"])]
    assert len(after_pages) == 4
    assert {p.id for p in after_pages}.isdisjoint(before_pages)  # replaced, not duplicated
    assert after_chunks == before_chunks
    assert _document(db, body["id"]).status == "ready"


def test_job_for_deleted_document_is_a_no_op(app, db, client):
    world = make_world(db)
    job = jobs.enqueue(
        db,
        firm_id=world.firm.id,
        kind="document.ingest",
        payload={"document_id": str(uuid.uuid4())},
        case_id=world.case.id,
    )
    db.commit()
    run_jobs(app)
    db.expire_all()
    assert db.get(Job, job.id).status == "succeeded"


# --------------------------------------------------------------------------- failures
def _blob_path(settings, document: Document) -> Path:
    storage = LocalEncryptedStorage(settings.storage_dir, settings)
    return storage._path(document.firm_id, document.storage_key)


def test_tampered_blob_fails_permanently_with_code(app, db, client, settings):
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, SAMPLE_PDF.name, SAMPLE_PDF.read_bytes())
    path = _blob_path(settings, _document(db, body["id"]))
    raw = bytearray(path.read_bytes())
    raw[-5] ^= 0xFF
    path.write_bytes(bytes(raw))
    run_jobs(app)
    document = _document(db, body["id"])
    assert (document.status, document.error_code) == ("failed", "file_corrupted")
    job = db.scalar(select(Job).where(Job.kind == "document.ingest"))
    assert job.status == "failed"
    assert job.last_error.startswith("file_corrupted:")
    assert "Traceback" not in job.last_error


def test_missing_blob_fails(app, db, client, settings):
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, SAMPLE_PDF.name, SAMPLE_PDF.read_bytes())
    _blob_path(settings, _document(db, body["id"])).unlink()
    run_jobs(app)
    document = _document(db, body["id"])
    assert (document.status, document.error_code) == ("failed", "file_missing")


def test_storage_outage_is_retried_then_fails(app, db, client, monkeypatch, frozen_time):
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, SAMPLE_PDF.name, SAMPLE_PDF.read_bytes())

    def broken_get(self, firm_id, document_id, storage_key):
        raise OSError("disk unavailable")

    monkeypatch.setattr(LocalEncryptedStorage, "get", broken_get)
    run_jobs(app)
    job = db.scalar(select(Job).where(Job.kind == "document.ingest"))
    db.refresh(job)
    assert (job.status, job.attempts) == ("queued", 1)
    assert job.last_error.startswith("storage_unavailable:")
    assert _document(db, body["id"]).status == "processing"
    for _ in range(3):
        frozen_time.advance(hours=1)
        run_jobs(app)
    document = _document(db, body["id"])
    assert (document.status, document.error_code) == ("failed", "storage_unavailable")


def test_transient_database_errors_are_retried(app, db, monkeypatch):
    from sqlalchemy.exc import IntegrityError, OperationalError

    world = make_world(db)
    errors = [OperationalError("SELECT 1", {}, Exception("database is locked"))]

    def flaky(*args, **kwargs):
        raise errors[0]

    monkeypatch.setattr(pipeline, "process_document", flaky)
    job = jobs.enqueue(
        db, firm_id=world.firm.id, kind="document.ingest", payload={"document_id": str(uuid.uuid4())}
    )
    db.commit()
    run_jobs(app)
    db.expire_all()
    stored = db.get(Job, job.id)
    assert (stored.status, stored.last_error.split(":")[0]) == ("queued", "database_unavailable")

    errors[0] = IntegrityError("INSERT", {}, Exception("constraint"))  # not transient: fails for good
    stored.run_after = stored.created_at
    db.commit()
    run_jobs(app)
    db.expire_all()
    assert db.get(Job, job.id).status == "failed"


def test_stored_file_is_revalidated(app, db, client):
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, SAMPLE_PDF.name, SAMPLE_PDF.read_bytes())
    document = _document(db, body["id"])
    document.mime_type = DOCX_MIME  # stored bytes no longer match the recorded type
    db.commit()
    run_jobs(app)
    document = _document(db, body["id"])
    assert (document.status, document.error_code) == ("failed", "unsupported_file_type")


def test_page_limit_is_enforced_again_at_ingestion(app, db, client, settings):
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, SAMPLE_PDF.name, SAMPLE_PDF.read_bytes())
    settings.max_pages = 2
    run_jobs(app)
    assert _document(db, body["id"]).error_code == "too_many_pages"


def test_invalid_payload_fails_the_job(app, db):
    world = make_world(db)
    job = jobs.enqueue(db, firm_id=world.firm.id, kind="document.ingest", payload={"document_id": "../etc"})
    db.commit()
    run_jobs(app)
    db.expire_all()
    job = db.get(Job, job.id)
    assert job.status == "failed"
    assert job.last_error.startswith("invalid_payload:")


# --------------------------------------------------------------------------- vision fallback
class FakeVisionProvider:
    name = "anthropic"
    model = "claude-opus-5-5"

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0
        self.requests: list[tuple[str, str]] = []  # (language_hint, content_language)
        self.efforts: list[str] = []

    def transcribe_page_image(
        self, *, png_bytes: bytes, language_hint: str, effort: str, content_language: str = "hu"
    ) -> tuple[str, LLMUsage]:
        self.calls += 1
        self.requests.append((language_hint, content_language))
        self.efforts.append(effort)
        assert png_bytes.startswith(b"\x89PNG")
        if self.error is not None:
            raise self.error
        usage = LLMUsage(
            provider="anthropic",
            model=self.model,
            input_tokens=1500,
            output_tokens=200,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
            latency_ms=900,
            request_id="req_test",
            stop_reason="end_turn",
        )
        return "VÉGSZÁMLA\nSzámlaszám: EM-2026/0147", usage


def _vision_setup(
    app, db, client, settings, monkeypatch, *, legal_profile="hu", language=None, firm_vision=None
):
    settings.ocr_engine = "tesseract"
    settings.ocr_vision_fallback = True
    settings.llm_provider = "anthropic"

    def missing(image, **kwargs):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", missing)
    world = make_world(db, legal_profile=legal_profile)
    if firm_vision is not None:
        world.firm.ocr_vision_fallback = firm_vision
        db.commit()
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, "szkennelt.pdf", image_pdf(["x"]), language=language)
    return world, uuid.UUID(body["id"])


def _process(app, world, document_id, settings, provider) -> None:
    with app.state.session_factory() as session:
        pipeline.process_document(
            session,
            firm_id=world.firm.id,
            document_id=document_id,
            settings=settings,
            provider_factory=lambda s, **_: provider,
        )
        session.commit()


def test_vision_fallback_records_ai_usage(app, db, client, settings, monkeypatch):
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    provider = FakeVisionProvider()
    _process(app, world, document_id, settings, provider)
    assert provider.requests == [("hun+eng", "hu")]  # the Hungarian prompt input is unchanged
    assert provider.efforts == ["low"]  # VERDICTUM_AI_EFFORT_OCR default: the former fixed effort
    document = _document(db, document_id)
    assert (document.status, document.ocr_used, document.warnings) == ("ready", True, [])
    page = _pages(db, document_id)[0]
    assert (page.method, page.text) == ("vision", "VÉGSZÁMLA\nSzámlaszám: EM-2026/0147")
    usage = db.scalar(select(AIUsage).where(AIUsage.purpose == "ocr.vision"))
    assert usage is not None
    assert (usage.status, usage.input_tokens, usage.case_id, usage.user_id) == (
        "ok",
        1500,
        world.case.id,
        world.editor.id,
    )
    assert usage.cost_usd > 0


def test_vision_ocr_uses_the_ocr_effort_setting(app, db, client, settings, monkeypatch):
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    settings.ai_effort_ocr = "medium"
    provider = FakeVisionProvider()
    _process(app, world, document_id, settings, provider)
    assert provider.efforts == ["medium"]
    assert _pages(db, document_id)[0].method == "vision"


def test_vision_ocr_uses_the_firms_ocr_model_and_effort(app, db, client, settings, monkeypatch):
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    settings.ai_model_ocr = "claude-sonnet-5-5"  # deployment default of the ocr feature
    provider = FakeVisionProvider()
    models: list[str | None] = []

    def factory(s: object, *, model: str | None = None) -> FakeVisionProvider:
        models.append(model)
        return provider

    world.firm.ai_model_settings = {"ocr": {"model": "claude-haiku-5-5", "effort": "high"}}
    db.commit()
    with app.state.session_factory() as session:
        pipeline.process_document(
            session,
            firm_id=world.firm.id,
            document_id=document_id,
            settings=settings,
            provider_factory=factory,
        )
        session.commit()
    assert (models, provider.efforts) == (["claude-haiku-5-5"], ["high"])  # the firm override wins
    assert _pages(db, document_id)[0].method == "vision"


def test_vision_errors_are_recorded_and_degrade_to_warning(app, db, client, settings, monkeypatch):
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    provider = FakeVisionProvider(error=AIRetryableError("overloaded"))
    with app.state.session_factory() as session:
        pipeline.process_document(
            session,
            firm_id=world.firm.id,
            document_id=document_id,
            settings=settings,
            provider_factory=lambda s, **_: provider,
        )
        session.commit()
    document = _document(db, document_id)
    assert (document.status, document.warnings) == ("ready", ["ocr_unavailable", "no_text"])
    usage = db.scalar(select(AIUsage).where(AIUsage.purpose == "ocr.vision"))
    assert (usage.status, usage.error_code) == ("error", "ai_unavailable")


def test_one_vision_call_longer_than_the_stale_window_keeps_the_job_lock(
    app, db, client, settings, monkeypatch, frozen_time
):
    """FU-19: one vision OCR call takes 20 minutes on the test clock (beyond STALE_AFTER) inside the
    ``document.ingest`` job. The lock is kept fresh during the call, so another worker re-queues nothing and
    the page is transcribed, and billed, once."""
    fast_heartbeat(monkeypatch)
    _world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    factory = app.state.session_factory
    job_id = db.scalar(select(Job.id).where(Job.kind == "document.ingest"))
    refreshed, requeued = [], []

    class SlowVisionProvider(FakeVisionProvider):
        def transcribe_page_image(self, **kwargs):
            for _ in range(2):
                frozen_time.advance(minutes=10)
                refreshed.append(wait_for_job_lock(factory, job_id, frozen_time.now))
                requeued.append(requeue_from_another_worker(factory))
            return super().transcribe_page_image(**kwargs)

    provider = SlowVisionProvider()
    monkeypatch.setattr(pipeline, "get_provider", lambda settings=None, **_: provider)

    assert run_jobs(app) == 1

    assert (refreshed, requeued) == ([True, True], [0, 0])
    assert provider.calls == 1
    db.expire_all()
    job = db.get(Job, job_id)
    assert (job.status, job.attempts, job.last_error) == ("succeeded", 1, None)
    assert _pages(db, document_id)[0].method == "vision"
    assert db.scalar(select(func.count()).select_from(AIUsage).where(AIUsage.purpose == "ocr.vision")) == 1


# --------------------------------------------------------------------------- simulated vision (demo, FU-30)
def _demo_vision_setup(app, db, client, settings, monkeypatch, **kwargs):
    """:func:`_vision_setup` (both switches on, Tesseract missing) with the demo provider selected."""
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch, **kwargs)
    settings.llm_provider = "demo"
    return world, document_id


def _process_with_the_configured_provider(app, world, document_id, settings) -> None:
    """``process_document`` with the provider ``settings`` select (no test double: the demo provider)."""
    with app.state.session_factory() as session:
        pipeline.process_document(session, firm_id=world.firm.id, document_id=document_id, settings=settings)
        session.commit()


def _usage_rows(db) -> list[AIUsage]:
    db.expire_all()
    return list(db.scalars(select(AIUsage).order_by(AIUsage.created_at)))


def test_the_demo_provider_simulates_vision_ocr_at_no_cost(app, db, client, settings, monkeypatch):
    """FU-30 (before it, ingestion never called vision with the demo provider): with both switches on and
    Tesseract missing, the page is read by the simulated vision. It gets the Hungarian demo text with the
    method ``vision``, the call an ``ocr.vision`` usage row of the demo provider at $0, and no budget alert
    fires, although the firm has spent 95 % of its budget (a charged call would reach the 90 % threshold)."""
    world, document_id = _demo_vision_setup(app, db, client, settings, monkeypatch)
    spend(db, world.firm, "9.50")  # recorded while the firm has no budget: no alert yet
    world.firm.monthly_ai_budget_usd = Decimal("10.00")
    db.commit()

    _process_with_the_configured_provider(app, world, document_id, settings)

    document = _document(db, document_id)
    assert (document.status, document.ocr_used, document.warnings, document.language) == (
        "ready",
        True,
        [],
        "hu",
    )
    page = _pages(db, document_id)[0]
    assert (page.method, page.text, page.ocr_confidence, page.label) == (
        "vision",
        demo_vision_texts()["hu"],
        None,
        "1. oldal",
    )
    assert page.text.startswith("[DEMÓ] ")
    assert "".join(chunk.text for chunk in _chunks(db, document_id)).replace("\n", "") == page.text.replace(
        "\n", ""
    )
    _assert_page_references(db, document_id)
    usage = [row for row in _usage_rows(db) if row.purpose == "ocr.vision"]
    assert [
        (row.provider, row.model, row.status, row.input_tokens, row.output_tokens, row.cost_usd)
        for row in usage
    ] == [("demo", "demo-offline", "ok", 0, 0, Decimal("0"))]
    assert (usage[0].firm_id, usage[0].case_id, usage[0].user_id) == (
        world.firm.id,
        world.case.id,
        world.editor.id,
    )
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(FirmBudgetAlert)) == 0


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_the_simulated_vision_writes_the_documents_language(app, db, client, settings, monkeypatch, language):
    """An India-profile firm with its switch on: the demo text of the document's language (Hindi with the
    danda, Marathi with the full stop), detected as that language, so no ``language_mismatch`` warning."""
    world, document_id = _demo_vision_setup(
        app, db, client, settings, monkeypatch, legal_profile="in", language=language, firm_vision=True
    )
    _process_with_the_configured_provider(app, world, document_id, settings)
    document = _document(db, document_id)
    assert (document.content_language, document.language, document.warnings) == (language, language, [])
    page = _pages(db, document_id)[0]
    assert (page.method, page.text) == ("vision", demo_vision_texts()[language])
    assert page.text.endswith("।" if language == "hi" else ".")
    assert {chunk.language for chunk in _chunks(db, document_id)} == {language}
    assert [(row.purpose, row.cost_usd) for row in _usage_rows(db)] == [("ocr.vision", Decimal("0"))]


@pytest.mark.parametrize("gate", ["deployment switch off", "firm switch off", "budget used up"])
def test_the_simulated_vision_has_the_gates_of_the_real_one(app, db, client, settings, monkeypatch, gate):
    """The demo provider gets a page only where a real provider would: the deployment switch, the firm's
    switch and budget left (a budget of 0 switches AI off, the demo provider included)."""
    world, document_id = _demo_vision_setup(
        app, db, client, settings, monkeypatch, firm_vision=gate != "firm switch off"
    )
    if gate == "deployment switch off":
        settings.ocr_vision_fallback = False
    if gate == "budget used up":
        world.firm.monthly_ai_budget_usd = Decimal("0")
        db.commit()
    _process_with_the_configured_provider(app, world, document_id, settings)
    assert _document(db, document_id).warnings == ["ocr_unavailable", "no_text"]
    assert [(page.method, page.text) for page in _pages(db, document_id)] == [("text", "")]
    assert _usage_rows(db) == []


@pytest.mark.parametrize(("confidence", "method"), [(59.0, "vision"), (60.0, "ocr")])
def test_the_simulated_vision_has_the_trigger_of_the_real_one(
    app, db, client, settings, monkeypatch, confidence, method
):
    """With Tesseract installed, only a reading below the language's threshold (60 for Hungarian) goes to the
    simulated vision; a reading at the threshold is kept, and nothing is recorded."""
    world, document_id = _demo_vision_setup(app, db, client, settings, monkeypatch)
    data = {
        "block_num": [1, 1],
        "par_num": [1, 1],
        "line_num": [1, 1],
        "text": ["Számlaszám:", "EM-2026/0147"],
        "conf": [confidence, confidence],
    }
    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", lambda image, **kwargs: data)
    _process_with_the_configured_provider(app, world, document_id, settings)
    page = _pages(db, document_id)[0]
    assert _document(db, document_id).warnings == []
    if method == "vision":
        assert (page.method, page.text, page.ocr_confidence) == ("vision", demo_vision_texts()["hu"], None)
        assert [row.purpose for row in _usage_rows(db)] == ["ocr.vision"]
    else:
        assert (page.method, page.text, page.ocr_confidence) == ("ocr", "Számlaszám: EM-2026/0147", 60.0)
        assert _usage_rows(db) == []


def test_vision_skipped_when_budget_is_exhausted(app, db, client, settings, monkeypatch):
    from decimal import Decimal

    world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    world.firm.monthly_ai_budget_usd = Decimal("0")
    db.commit()
    provider = FakeVisionProvider()
    with app.state.session_factory() as session:
        pipeline.process_document(
            session,
            firm_id=world.firm.id,
            document_id=document_id,
            settings=settings,
            provider_factory=lambda s, **_: provider,
        )
        session.commit()
    assert provider.calls == 0
    assert "ocr_unavailable" in _document(db, document_id).warnings


def test_hungarian_vision_hint_stays_hun_eng_with_the_full_allow_list(app, db, client, settings, monkeypatch):
    settings.ocr_languages = FULL_ALLOW_LIST
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    provider = FakeVisionProvider()
    _process(app, world, document_id, settings, provider)
    assert provider.requests == [("hun+eng", "hu")]


@pytest.mark.parametrize(
    ("language", "hint"),
    [
        ("en", "English"),
        ("hi", "Hindi (Devanagari script), with some English"),
        ("mr", "Marathi (Devanagari script), possibly with Hindi and English"),
    ],
)
def test_vision_hint_and_content_language_per_language(
    app, db, client, settings, monkeypatch, language, hint
):
    settings.ocr_languages = FULL_ALLOW_LIST
    world, document_id = _vision_setup(
        app, db, client, settings, monkeypatch, legal_profile="in", language=language, firm_vision=True
    )
    provider = FakeVisionProvider()
    _process(app, world, document_id, settings, provider)
    assert provider.requests == [(hint, language)]
    page = _pages(db, document_id)[0]
    assert page.method == "vision"
    assert page.label == {"en": "Page 1", "hi": "पृष्ठ 1", "mr": "पृष्ठ 1"}[language]


def test_vision_is_skipped_when_the_firm_switch_is_off(app, db, client, settings, monkeypatch):
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch, firm_vision=False)
    provider = FakeVisionProvider()
    _process(app, world, document_id, settings, provider)  # the deployment switch is on
    assert provider.calls == 0
    assert _document(db, document_id).warnings == ["ocr_unavailable", "no_text"]
    assert db.scalar(select(func.count()).select_from(AIUsage)) == 0


def test_new_indian_firms_have_vision_off_and_hungarian_firms_on(app, db, client, settings, monkeypatch):
    assert make_firm(db, legal_profile="in").ocr_vision_fallback is False  # flag not given: profile default
    assert make_firm(db).ocr_vision_fallback is True  # neither given: today's behaviour
    settings.ocr_languages = FULL_ALLOW_LIST
    world, document_id = _vision_setup(
        app, db, client, settings, monkeypatch, legal_profile="in", language="mr"
    )
    provider = FakeVisionProvider()
    _process(app, world, document_id, settings, provider)
    assert provider.calls == 0
    assert _document(db, document_id).warnings == ["ocr_unavailable", "no_text"]


# --------------------------------------------------------------------------- content languages
def test_indian_samples_get_their_language_labels_and_chunk_languages(app, db, client):
    world = make_world(db, legal_profile="in")
    expected = [
        (IN_NOTICE_EN_PDF, "en", ["Page 1", "Page 2"]),
        (IN_RECEIPT_HI_DOCX, "hi", ["¶ 1–12", "¶ 13–22"]),
        (IN_REPLY_MR_DOCX, "mr", ["¶ 1–12", "¶ 13–24", "¶ 25–30"]),
        (IN_STATEMENT_EN_DOCX, "en", ["¶ 1–12", "¶ 13–24", "¶ 25–28"]),
    ]
    for path, language, labels in expected:
        document = _ingest(app, db, client, world, path, language)
        assert (document.status, document.content_language, document.language, document.warnings) == (
            "ready",
            language,
            language,
            [],
        ), path.name
        pages, chunks = _assert_page_references(db, document.id)
        assert [p.label for p in sorted(pages.values(), key=lambda p: p.page_no)] == labels
        assert {c.language for c in chunks} == {language}
        event = db.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "document.uploaded", AuditEvent.target_id == str(document.id)
            )
        )
        assert event.details["content_language"] == language
    reply = _ingest(app, db, client, world, IN_REPLY_MR_DOCX, "mr")
    text = "\n\n".join(p.text for p in _pages(db, reply.id))
    assert "धनादेश क्रमांक ००४५१२ हा माझ्या अशिलांनी" in text  # Devanagari digits stored as written


def test_upload_language_defaults_to_the_case_then_the_firm(app, db, client):
    marathi_case_world = make_world(db, legal_profile="in", content_language="mr")
    assert _ingest(app, db, client, marathi_case_world, IN_REPLY_MR_DOCX).content_language == "mr"
    legacy_case = make_case(  # e.g. a case from before a hu -> in profile switch
        db, marathi_case_world.firm, marathi_case_world.owner, members={marathi_case_world.editor: "editor"},
        content_language="hu",
    )  # fmt: skip
    login(client, marathi_case_world.editor)
    body = _upload_ok(client, legacy_case.id, "notice.pdf", IN_NOTICE_EN_PDF.read_bytes())
    assert body["content_language"] == "en"  # "hu" is no document language of the IN profile: firm default
    hungarian = make_world(db)
    assert _ingest(app, db, client, hungarian, SAMPLE_PDF).content_language == "hu"


@pytest.mark.parametrize(
    ("legal_profile", "language"),
    [("hu", "hi"), ("hu", "mr"), ("hu", "xx"), ("hu", ""), ("hu", "HU"), ("in", "hu"), ("in", "de")],
)
def test_invalid_or_forbidden_upload_language_is_rejected(app, db, client, settings, legal_profile, language):
    world = make_world(db, legal_profile=legal_profile)
    login(client, world.editor)
    response = upload(client, world.case.id, "notice.pdf", IN_NOTICE_EN_PDF.read_bytes(), language=language)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert (error["code"], error["details"]["fields"]) == (
        "validation_error",
        {"language": ["invalid_language"]},
    )
    assert db.scalar(select(func.count()).select_from(Document)) == 0
    assert db.scalar(select(func.count()).select_from(Job)) == 0
    assert list(Path(settings.storage_dir).rglob("*.vde")) == []


@pytest.mark.parametrize(
    ("legal_profile", "path", "language", "detected"),
    [
        ("hu", IN_NOTICE_EN_PDF, "hu", "en"),  # Hungarian versus English: today's markers
        ("in", IN_RECEIPT_HI_DOCX, "en", "hi"),  # Devanagari text, Latin language
        ("in", IN_STATEMENT_EN_DOCX, "mr", "en"),  # Latin text, Devanagari language
        ("in", IN_REPLY_MR_DOCX, "hi", "mr"),  # Marathi uploaded as Hindi: 28 Marathi markers, 0 Hindi
        ("in", IN_RECEIPT_HI_DOCX, "mr", "hi"),  # Hindi uploaded as Marathi: 22 Hindi markers, 1 Marathi
    ],
)
def test_language_mismatch_is_a_warning_and_never_switches(
    app, db, client, legal_profile, path, language, detected
):
    world = make_world(db, legal_profile=legal_profile)
    document = _ingest(app, db, client, world, path, language)
    assert (document.status, document.content_language, document.language) == ("ready", language, detected)
    assert document.warnings == ["language_mismatch"]
    assert {c.language for c in _chunks(db, document.id)} == {language}  # searched as chosen


def test_weak_hindi_marathi_evidence_gives_no_warning(app, db, client):
    world = make_world(db, legal_profile="in")
    short_marathi = docx_bytes(
        [
            "सदर धनादेश कोणत्याही कायदेशीर देण्यापोटी देण्यात आला नव्हता आणि ती रक्कम चुकीची आहे.",
            "माझ्या अशिलांनी रोख रक्कम दिली होती, परंतु पावती देण्यात आली नाही व हिशोब मान्य नाही.",
        ]
    )
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, "reply.docx", short_marathi, DOCX_MIME, language="hi")
    run_jobs(app)
    document = _document(db, body["id"])
    assert document.language == "mr"  # shown as the detected language ...
    assert document.warnings == []  # ... but 7 markers are too weak for a Hindi/Marathi warning


def test_hungarian_samples_are_detected_as_hungarian_without_a_warning(app, db, client):
    world = make_world(db)
    for name, detected, warnings in (
        ("01_vallalkozasi_szerzodes.pdf", "hu", []),
        ("02_atadas_atveteli_jegyzokonyv.docx", "hu", []),
        ("03_vegszamla_szkennelt.pdf", None, ["ocr_unavailable", "no_text"]),
        ("04_levelezes.docx", "hu", []),
        ("05_fizetesi_felszolitas.pdf", "hu", []),
    ):
        document = _ingest(app, db, client, world, REPO_SAMPLES_DIR / name)
        assert (document.content_language, document.language, document.warnings) == ("hu", detected, warnings)


def test_scanned_marathi_memo_uses_marathi_models_and_threshold(app, db, client, settings, monkeypatch):
    settings.ocr_engine = "tesseract"
    settings.ocr_languages = FULL_ALLOW_LIST
    calls: list[str] = []
    words = ["धनादेश", "परत", "ज्ञापन", "/", "Cheque", "Return", "Memo", "004512", "अपुरा", "निधी"]
    data = {
        "block_num": [1] * len(words),
        "par_num": [1] * len(words),
        "line_num": [1] * 3 + [2] * 4 + [3] * 3,
        "text": words,
        "conf": [88] * len(words),
    }

    def fake_image_to_data(image, **kwargs):
        calls.append(kwargs["lang"])
        return data

    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", fake_image_to_data)
    world = make_world(db, legal_profile="in")
    document = _ingest(app, db, client, world, IN_MEMO_SCAN_PDF, "mr")
    assert calls == ["mar+eng"]
    page = _pages(db, document.id)[0]
    assert (page.method, page.label, page.ocr_confidence) == ("ocr", "पृष्ठ 1", 88.0)
    assert page.text == "धनादेश परत ज्ञापन\n/ Cheque Return Memo\n004512 अपुरा निधी"
    assert (document.ocr_used, document.warnings) == (True, [])
    assert {c.language for c in _chunks(db, document.id)} == {"mr"}
    # The threshold comes from the language table (calibrated per language).
    monkeypatch.setitem(pipeline.LOW_CONFIDENCE_THRESHOLDS, "mr", 90.0)
    jobs.enqueue(db, firm_id=world.firm.id, kind="document.ingest", payload={"document_id": str(document.id)})
    db.commit()
    run_jobs(app)
    assert _document(db, document.id).warnings == ["ocr_low_confidence"]


def test_scanned_marathi_page_gets_va_corrected_by_the_cross_check(app, db, client, settings, monkeypatch):
    """The second reading (mar_best) corrects व that the main model read as ब, and nothing else (OB-33)."""
    settings.ocr_engine = "tesseract"
    settings.ocr_languages = FULL_ALLOW_LIST
    assert settings.ocr_cross_check is True  # the default
    calls: list[str] = []
    readings = {
        "mar+eng": ["अर्जदार", "बकील", "बँकेत", "हजर", "होते."],
        "mar_best+eng": ["अर्जदार", "वकील", "बँकेत", "हजल", "होते."],
    }

    def fake_image_to_data(image, **kwargs):
        calls.append(kwargs["lang"])
        words = readings[kwargs["lang"]]
        return {
            "block_num": [1] * len(words),
            "par_num": [1] * len(words),
            "line_num": [1] * len(words),
            "text": words,
            "conf": [90] * len(words),
        }

    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", fake_image_to_data)
    world = make_world(db, legal_profile="in")
    document = _ingest(app, db, client, world, IN_MEMO_SCAN_PDF, "mr")
    assert calls == ["mar+eng", "mar_best+eng"]
    page = _pages(db, document.id)[0]
    assert (page.method, page.ocr_confidence) == ("ocr", 90.0)
    assert page.text == "अर्जदार वकील बँकेत हजर होते."
    assert document.warnings == []


@pytest.mark.parametrize(
    ("language", "expected_models", "label"), [("hu", "hun+eng", "1. oldal"), ("en", "eng", "Page 1")]
)
def test_default_allow_list_ocrs_each_document_with_its_own_models(
    app, db, client, settings, monkeypatch, language, expected_models, label
):
    """The default allow-list holds all four models; a Hungarian scan is still read with exactly hun+eng."""
    settings.ocr_engine = "tesseract"
    monkeypatch.delenv("VERDICTUM_OCR_LANGUAGES", raising=False)
    settings.ocr_languages = type(settings)(_env_file=None).ocr_languages
    assert settings.ocr_languages == FULL_ALLOW_LIST
    calls: list[str] = []
    data = {"block_num": [1], "par_num": [1], "line_num": [1], "text": ["EM-2026/0147"], "conf": [90]}

    def fake_image_to_data(image, **kwargs):
        calls.append(kwargs["lang"])
        return data

    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", fake_image_to_data)
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, "scan.pdf", image_pdf(["x"]), language=language)
    run_jobs(app)
    document = _document(db, body["id"])
    assert calls == [expected_models]
    assert (document.content_language, document.ocr_used) == (language, True)
    assert _pages(db, document.id)[0].label == label


def test_language_without_an_allowed_tesseract_model(app, db, client, settings, monkeypatch):
    settings.ocr_engine = "tesseract"
    settings.ocr_languages = "hun+eng"  # a deployment without the hin/mar models
    calls: list[str] = []
    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", lambda image, **kw: calls.append(kw["lang"]))
    world = make_world(db, legal_profile="in")
    document = _ingest(app, db, client, world, IN_MEMO_SCAN_PDF, "mr")
    assert calls == []
    assert document.warnings == ["ocr_language_unavailable", "no_text"]


def test_reprocessing_resets_language_warnings(app, db, client):
    world = make_world(db, legal_profile="in")
    document = _ingest(app, db, client, world, IN_RECEIPT_HI_DOCX, "en")
    assert document.warnings == ["language_mismatch"]
    document.content_language = "hi"
    db.commit()
    jobs.enqueue(db, firm_id=world.firm.id, kind="document.ingest", payload={"document_id": str(document.id)})
    db.commit()
    run_jobs(app)
    document = _document(db, document.id)
    assert (document.warnings, document.language) == ([], "hi")
    assert {c.language for c in _chunks(db, document.id)} == {"hi"}


# --------------------------------------------------------------------------- helpers
def test_heartbeat_refreshes_the_job_lock(app, db, frozen_time):
    world = make_world(db)
    job = jobs.enqueue(db, firm_id=world.firm.id, kind="test.kind", payload={})
    db.commit()
    beat = pipeline.make_heartbeat(db, job, interval_s=0)
    frozen_time.advance(minutes=20)
    beat()
    db.expire_all()
    assert db.get(Job, job.id).locked_at == frozen_time.now


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        (["A Felek a szerződést az alábbi feltételekkel kötik meg, és a Vállalkozó vállalja."], "hu"),
        (["The parties agree that the contractor shall be paid in full by the customer."], "en"),
        (["12345 67890"], None),
        (["सारा माल अच्छी हालत में प्राप्त हुआ है और किसी भी सामान में कोई कमी नहीं पाई गई।"], "hi"),
        (["माझे अशील मान्य करतात की नोटीस मिळाली आहे, परंतु रक्कम मान्य नाही व ते वाद आहेत आणि असे आहे."], "mr"),
        (["धनादेश क्रमांक ००४५१२ परत"], None),  # Devanagari, but too few markers
    ],
)
def test_detect_language(texts, expected):
    pages = [ExtractedPage(page_no=i + 1, label="", text=t, method="text") for i, t in enumerate(texts)]
    assert pipeline.detect_language(pages) == expected


def _evidence(text: str) -> pipeline.LanguageEvidence:
    return pipeline.language_evidence([ExtractedPage(page_no=1, label="", text=text, method="ocr")])


def test_bilingual_marathi_english_memo_is_not_a_mismatch():
    """The scanned bank memo is a bilingual form: mostly Latin letters, but 29 % Devanagari."""
    evidence = _evidence(MEMO_GROUND_TRUTH.read_text(encoding="utf-8"))
    assert evidence.detected == "en"
    assert evidence.dominant_script == "latin"
    assert 0.2 <= evidence.devanagari_share < 0.5
    assert pipeline.language_mismatch(evidence, "mr") is False
    assert pipeline.language_mismatch(evidence, "en") is False


def test_language_mismatch_rules():
    english = " ".join(
        ["The said cheque was returned unpaid by the bank and the payee is entitled to costs."] * 6
    )
    assert pipeline.language_mismatch(_evidence(english), "en") is False
    assert pipeline.language_mismatch(_evidence(english), "hi") is True  # no Devanagari at all
    assert pipeline.language_mismatch(_evidence(english), "hu") is True
    receipt = " ".join(
        ["सारा माल अच्छी हालत में प्राप्त हुआ है और किसी भी सामान में कोई कमी या खराबी नहीं पाई गई।"] * 4
    )
    assert pipeline.language_mismatch(_evidence(receipt), "hi") is False
    assert pipeline.language_mismatch(_evidence(receipt), "mr") is True  # 20 Hindi markers, 4 Marathi ("या")
    assert pipeline.language_mismatch(_evidence(receipt), "en") is True
    short = _evidence("धनादेश क्रमांक ००४५१२ परत आला")  # too little text for any rule
    assert all(pipeline.language_mismatch(short, code) is False for code in ("hu", "en", "hi", "mr"))


def test_failure_after_storing_removes_the_blob(app, db, client, settings, monkeypatch):
    world = make_world(db)
    login(client, world.editor)

    def failing_enqueue(*args, **kwargs):
        raise RuntimeError("simulated failure before commit")

    monkeypatch.setattr(pipeline.jobs, "enqueue", failing_enqueue)
    failing = pytest.raises(RuntimeError)
    with failing:
        upload(client, world.case.id, "a.pdf", text_pdf([["x" * 40]]))
    assert db.scalar(select(Document.id)) is None
    assert list(Path(settings.storage_dir).rglob("*.vde")) == []


def test_accept_upload_cleans_blob_on_commit_error(app, db, settings, monkeypatch):
    import io

    world = make_world(db)
    storage = LocalEncryptedStorage(settings.storage_dir, settings)
    with app.state.session_factory() as session:
        case = session.get(type(world.case), world.case.id)
        actor = session.get(type(world.editor), world.editor.id)

        def failing_commit():
            raise RuntimeError("commit failed")

        monkeypatch.setattr(session, "commit", failing_commit)
        with pytest.raises(RuntimeError):
            pipeline.accept_upload(
                session,
                case=case,
                actor=actor,
                source=io.BytesIO(text_pdf([["x" * 40]])),
                raw_filename="a.pdf",
                settings=settings,
                storage=storage,
            )
    blobs = [p for p in Path(settings.storage_dir).rglob("*.vde")]
    assert blobs == []


def test_accept_upload_rejects_bad_names_before_reading(app, db, settings):
    import io

    from verdictum.errors import AppError

    world = make_world(db)

    class Exploding(io.BytesIO):
        def read(self, size=-1):
            raise AssertionError("body must not be read for a rejected name")

    with app.state.session_factory() as session:
        case = session.get(type(world.case), world.case.id)
        actor = session.get(type(world.editor), world.editor.id)
        for name, code in (
            ("", "unsupported_file_type"),
            ("virus.exe", "unsupported_file_type"),
            ("m.docm", "macro_not_allowed"),
        ):
            with pytest.raises(AppError) as info:
                pipeline.accept_upload(
                    session, case=case, actor=actor, source=Exploding(), raw_filename=name, settings=settings
                )
            assert info.value.code == code


def test_docx_with_only_empty_paragraphs_is_ready_with_no_text(app, db, client):
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, "ures.docx", docx_bytes(["", "  "]), DOCX_MIME)
    run_jobs(app)
    document = _document(db, body["id"])
    assert (document.status, document.page_count, document.warnings) == ("ready", 0, ["no_text"])

"""The ingestion pipeline end to end: upload → ``document.ingest`` job → pages/chunks with exact offsets."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytesseract
import pytest
from sqlalchemy import select

from tests.factories import login, run_jobs
from tests.fixtures.ingestion.builders import (
    DOCX_MIME,
    SAMPLE_DOCX,
    SAMPLE_PDF,
    docx_bytes,
    image_pdf,
    make_world,
    text_pdf,
    upload,
)
from verdictum import jobs
from verdictum.ai.provider import AIRetryableError, LLMUsage
from verdictum.models import AIUsage, Chunk, Document, DocumentPage, Job
from verdictum.services.ingestion import ocr as ocr_module
from verdictum.services.ingestion import pipeline
from verdictum.services.storage import LocalEncryptedStorage


def _upload_ok(client, case_id, filename, data, content_type="application/pdf") -> dict:
    response = upload(client, case_id, filename, data, content_type)
    assert response.status_code == 201, response.text
    return response.json()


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
    assert document.processed_at is not None
    assert document.error_code is None
    pages, chunks = _assert_page_references(db, document.id)
    assert [p.label for p in sorted(pages.values(), key=lambda p: p.page_no)] == [
        f"{n}. oldal" for n in range(1, 5)
    ]
    assert {p.method for p in pages.values()} == {"text"}
    assert len(chunks) >= 4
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

    def transcribe_page_image(self, *, png_bytes: bytes, language_hint: str) -> tuple[str, LLMUsage]:
        self.calls += 1
        assert png_bytes.startswith(b"\x89PNG")
        assert language_hint == "hun+eng"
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


def _vision_setup(app, db, client, settings, monkeypatch):
    settings.ocr_engine = "tesseract"
    settings.ocr_vision_fallback = True
    settings.llm_provider = "anthropic"

    def missing(image, **kwargs):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", missing)
    world = make_world(db)
    login(client, world.editor)
    body = _upload_ok(client, world.case.id, "szkennelt.pdf", image_pdf(["x"]))
    return world, uuid.UUID(body["id"])


def test_vision_fallback_records_ai_usage(app, db, client, settings, monkeypatch):
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    provider = FakeVisionProvider()
    with app.state.session_factory() as session:
        pipeline.process_document(
            session,
            firm_id=world.firm.id,
            document_id=document_id,
            settings=settings,
            provider_factory=lambda s: provider,
        )
        session.commit()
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


def test_vision_errors_are_recorded_and_degrade_to_warning(app, db, client, settings, monkeypatch):
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    provider = FakeVisionProvider(error=AIRetryableError("overloaded"))
    with app.state.session_factory() as session:
        pipeline.process_document(
            session,
            firm_id=world.firm.id,
            document_id=document_id,
            settings=settings,
            provider_factory=lambda s: provider,
        )
        session.commit()
    document = _document(db, document_id)
    assert (document.status, document.warnings) == ("ready", ["ocr_unavailable", "no_text"])
    usage = db.scalar(select(AIUsage).where(AIUsage.purpose == "ocr.vision"))
    assert (usage.status, usage.error_code) == ("error", "ai_unavailable")


def test_vision_is_never_used_in_demo_mode(app, db, client, settings, monkeypatch):
    world, document_id = _vision_setup(app, db, client, settings, monkeypatch)
    settings.llm_provider = "demo"
    provider = FakeVisionProvider()
    with app.state.session_factory() as session:
        pipeline.process_document(
            session,
            firm_id=world.firm.id,
            document_id=document_id,
            settings=settings,
            provider_factory=lambda s: provider,
        )
        session.commit()
    assert provider.calls == 0
    assert _document(db, document_id).warnings == ["ocr_unavailable", "no_text"]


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
            provider_factory=lambda s: provider,
        )
        session.commit()
    assert provider.calls == 0
    assert "ocr_unavailable" in _document(db, document_id).warnings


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
    ],
)
def test_detect_language(texts, expected):
    from verdictum.services.ingestion.extract_pdf import ExtractedPage

    pages = [ExtractedPage(page_no=i + 1, label="", text=t, method="text") for i, t in enumerate(texts)]
    assert pipeline.detect_language(pages) == expected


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

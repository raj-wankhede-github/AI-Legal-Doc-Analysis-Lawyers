"""Documents API: upload validation over HTTP, reading pages/chunks, download (audit + header safety),
deletion, rate limiting, the per-endpoint permission matrix, and the document language: ``content_language``
and ``detected_language`` in every document response, and ``PATCH /api/documents/{id}`` (process again in
another language: atomic, rate limited, audited)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from tests.factories import login, make_document, run_jobs
from tests.fixtures.ingestion.builders import (
    DOCX_MIME,
    IN_NOTICE_EN_PDF,
    IN_RECEIPT_HI_DOCX,
    SAMPLE_PDF,
    World,
    docx_bytes,
    make_world,
    text_pdf,
    upload,
)
from verdictum import jobs
from verdictum.models import AuditEvent, Chunk, Document, DocumentPage, Job
from verdictum.security.rate_limit import RateLimiter
from verdictum.services.storage import LocalEncryptedStorage

DOCUMENT_KEYS = {
    "id",
    "case_id",
    "filename",
    "mime_type",
    "size_bytes",
    "status",
    "error_code",
    "warnings",
    "page_count",
    "ocr_used",
    "created_at",
    "processed_at",
    "uploaded_by",
    "content_language",
    "detected_language",
}
PAGE_TEXT = "Első bekezdés a szerződésről.\n\nMásodik bekezdés: a kötbér összege 242 500 Ft naponta."


def _client_for(make_client, user):
    client = make_client()
    login(client, user)
    return client


def _clients(make_client, world: World) -> dict:
    return {
        name: _client_for(make_client, getattr(world, name))
        for name in ("owner", "editor", "viewer", "admin", "stranger", "outsider")
    }


def _stored_document(
    db, settings, world: World, *, filename="szerzodes.pdf", data=b"%PDF-1.4 original bytes"
):
    document = make_document(
        db, world.case, world.owner, pages=[PAGE_TEXT, "Második oldal szövege."], filename=filename
    )
    storage = LocalEncryptedStorage(settings.storage_dir, settings)
    document.storage_key = storage.put(world.firm.id, document.id, data)
    document.size_bytes = len(data)
    db.commit()
    return document


def _audit(db, action):
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


# --------------------------------------------------------------------------- upload
def test_upload_response_and_audit(db, client):
    world = make_world(db)
    login(client, world.editor)
    response = upload(
        client, world.case.id, "C:\\Users\\x\\Vállalkozási szerződés.pdf", SAMPLE_PDF.read_bytes()
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == DOCUMENT_KEYS
    assert body["filename"] == "Vállalkozási szerződés.pdf"
    assert (body["status"], body["mime_type"], body["page_count"], body["ocr_used"]) == (
        "uploaded",
        "application/pdf",
        4,
        False,
    )
    assert body["size_bytes"] == SAMPLE_PDF.stat().st_size
    assert body["uploaded_by"] == {
        "id": str(world.editor.id),
        "full_name": world.editor.full_name,
        "email": world.editor.email,
    }
    assert body["processed_at"] is None
    assert (body["content_language"], body["detected_language"]) == ("hu", None)
    event = _audit(db, "document.uploaded")[0]
    assert (event.case_id, event.target_id, event.actor_user_id) == (
        world.case.id,
        body["id"],
        world.editor.id,
    )
    assert event.details["filename"] == "Vállalkozási szerződés.pdf"
    assert event.details["content_language"] == "hu"
    assert len(event.details["sha256"]) == 64
    document = db.get(Document, uuid.UUID(body["id"]))
    assert document.sha256 == event.details["sha256"]


@pytest.mark.parametrize(
    ("filename", "data", "content_type", "status", "code"),
    [
        (
            "szerzodes.pdf",
            b"Not a PDF, just text pretending",
            "application/pdf",
            415,
            "unsupported_file_type",
        ),
        ("szamla.pdf", b"MZ\x90\x00" + b"\x00" * 64, "application/pdf", 415, "unsupported_file_type"),
        ("program.exe", b"MZ\x90\x00", "application/octet-stream", 415, "unsupported_file_type"),
        ("makro.docm", docx_bytes(["x"]), DOCX_MIME, 422, "macro_not_allowed"),
        ("titkos.pdf", text_pdf([["secret"]], encrypt=("u", "o")), "application/pdf", 422, "pdf_encrypted"),
        ("", b"%PDF-1.4", "application/pdf", 422, "validation_error"),  # no filename: not a file part
    ],
    ids=["fake-pdf", "renamed-exe", "exe-extension", "docm", "encrypted-pdf", "no-filename"],
)
def test_upload_rejections_use_the_error_envelope(db, client, filename, data, content_type, status, code):
    world = make_world(db)
    login(client, world.editor)
    response = upload(client, world.case.id, filename, data, content_type)
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    assert set(body) == {"error", "request_id"}
    assert db.scalar(select(func.count()).select_from(Document)) == 0
    assert db.scalar(select(func.count()).select_from(Job)) == 0


def test_too_many_pages_over_http(db, client, settings):
    settings.max_pages = 2
    world = make_world(db)
    login(client, world.editor)
    response = upload(client, world.case.id, "hosszu.pdf", text_pdf([["a"], ["b"], ["c"]]))
    assert response.status_code == 422
    assert response.json()["error"] == {
        "code": "too_many_pages",
        "message": "The document has too many pages",
        "details": {"page_count": 3, "max_pages": 2},
    }


def test_oversize_upload_is_rejected_without_trusting_content_length(db, client, settings):
    settings.max_upload_mb = 1  # the middleware cap stays at the app's original 25 MiB + 1 MiB
    world = make_world(db)
    login(client, world.editor)
    data = b"%PDF-1.4\n" + b"0" * (1024 * 1024 + 10)
    response = upload(client, world.case.id, "nagy.pdf", data)
    assert (response.status_code, response.json()["error"]["code"]) == (413, "file_too_large")
    assert list(settings.storage_dir.rglob("*.vde")) == []


def test_upload_requires_a_multipart_file(db, client):
    world = make_world(db)
    login(client, world.editor)
    url = f"/api/cases/{world.case.id}/documents"
    response = client.post(url, json={"file": "x"})
    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")
    response = client.post(
        url, data={"file": "just a string"}, files={"other": ("a.pdf", b"%PDF-1.4", "application/pdf")}
    )
    assert response.status_code == 422
    response = client.post(
        url,
        files=[
            ("file", ("a.pdf", b"%PDF-1.4", "application/pdf")),
            ("file2", ("b.pdf", b"%PDF-1.4", "application/pdf")),
        ],
    )
    assert response.status_code == 400  # more than one file part


def test_upload_rejects_without_parsing_for_unauthorised_users(db, make_client):
    world = make_world(db)
    viewer = _client_for(make_client, world.viewer)
    response = upload(viewer, world.case.id, "a.pdf", text_pdf([["x"]]))
    assert (response.status_code, response.json()["error"]["code"]) == (403, "forbidden")
    anonymous = make_client()
    assert upload(anonymous, world.case.id, "a.pdf", text_pdf([["x"]])).status_code == 401
    viewer.auto_csrf = False
    assert upload(viewer, world.case.id, "a.pdf", text_pdf([["x"]])).json()["error"]["code"] == "csrf_failed"


def test_upload_rate_limit(app, db, client, settings):
    world = make_world(db)
    login(client, world.editor)
    limiter = RateLimiter(app.state.session_factory, settings)
    for _ in range(100):
        assert limiter.hit(f"upload:user:{world.editor.id}", 100, 3600).allowed
    response = upload(client, world.case.id, "a.pdf", text_pdf([["x"]]))
    assert (response.status_code, response.json()["error"]["code"]) == (429, "rate_limited")
    assert int(response.headers["Retry-After"]) > 0


def test_duplicate_upload_warning_is_per_case(db, make_client):
    from tests.factories import make_case

    world = make_world(db)
    other_case = make_case(db, world.firm, world.owner, title="Másik ügy")
    owner = _client_for(make_client, world.owner)
    data = text_pdf([["Azonos tartalom, hogy a duplikacio felismerheto legyen."]])
    assert upload(owner, world.case.id, "a.pdf", data).json()["warnings"] == []
    assert upload(owner, other_case.id, "a.pdf", data).json()["warnings"] == []
    assert upload(owner, world.case.id, "masolat.pdf", data).json()["warnings"] == ["duplicate_document"]


# --------------------------------------------------------------------------- read
def test_list_detail_page_and_chunk(app, db, client):
    world = make_world(db)
    login(client, world.editor)
    first = upload(client, world.case.id, SAMPLE_PDF.name, SAMPLE_PDF.read_bytes()).json()
    second = upload(
        client, world.case.id, "jegyzokonyv.docx", docx_bytes(["Átadás-átvétel 2026. július 14."]), DOCX_MIME
    ).json()
    run_jobs(app)
    login(client, world.viewer)

    listing = client.get(f"/api/cases/{world.case.id}/documents").json()
    assert [d["id"] for d in listing] == [first["id"], second["id"]]  # upload order
    assert {d["status"] for d in listing} == {"ready"}
    assert [(d["content_language"], d["detected_language"]) for d in listing] == [("hu", "hu"), ("hu", None)]

    detail = client.get(f"/api/documents/{first['id']}").json()
    assert set(detail) == DOCUMENT_KEYS | {"pages"}
    assert [p["label"] for p in detail["pages"]] == ["1. oldal", "2. oldal", "3. oldal", "4. oldal"]
    assert set(detail["pages"][0]) == {"page_no", "label", "method", "ocr_confidence", "char_count"}

    page = client.get(f"/api/documents/{first['id']}/pages/2").json()
    assert set(page) == {"page_no", "label", "method", "ocr_confidence", "text", "chunks"}
    assert (page["page_no"], page["label"], page["method"]) == (2, "2. oldal", "text")
    assert len(page["text"]) == detail["pages"][1]["char_count"]
    for ref in page["chunks"]:
        chunk = client.get(f"/api/chunks/{ref['id']}").json()
        assert chunk == {
            "id": ref["id"],
            "document_id": first["id"],
            "filename": SAMPLE_PDF.name,
            "page_no": 2,
            "label": "2. oldal",
            "text": page["text"][ref["char_start"] : ref["char_end"]],
            "char_start": ref["char_start"],
            "char_end": ref["char_end"],
        }
    docx_page = client.get(f"/api/documents/{second['id']}/pages/1").json()
    assert (docx_page["label"], docx_page["method"]) == ("¶ 1", "docx")

    assert client.get(f"/api/documents/{first['id']}/pages/99").status_code == 404
    assert client.get(f"/api/documents/{first['id']}/pages/0").status_code == 422
    assert client.get(f"/api/chunks/{uuid.uuid4()}").status_code == 404


# --------------------------------------------------------------------------- download
def test_download_returns_original_bytes_and_is_audited(db, client, settings):
    world = make_world(db)
    data = SAMPLE_PDF.read_bytes()
    document = _stored_document(db, settings, world, filename="Vállalkozási szerződés.pdf", data=data)
    login(client, world.viewer)
    response = client.get(f"/api/documents/{document.id}/file")
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        'attachment; filename="Vallalkozasi szerzodes.pdf"; '
        "filename*=UTF-8''V%C3%A1llalkoz%C3%A1si%20szerz%C5%91d%C3%A9s.pdf"
    )
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in response.headers["cache-control"]
    events = _audit(db, "document.downloaded")
    assert len(events) == 1
    assert (events[0].actor_user_id, events[0].case_id, events[0].target_id) == (
        world.viewer.id,
        world.case.id,
        str(document.id),
    )


@pytest.mark.parametrize(
    "stored_name",
    [
        'evil"name.pdf',
        "line\r\nX-Injected: 1.pdf",
        "back\\slash\x07bell.pdf",  # NUL never reaches the DB (sanitised; PostgreSQL rejects it)
        '"; filename="other.exe',
        "",
    ],
)
def test_content_disposition_is_safe_for_hostile_names(db, client, settings, stored_name):
    world = make_world(db)
    document = _stored_document(db, settings, world, filename=stored_name)
    login(client, world.owner)
    response = client.get(f"/api/documents/{document.id}/file")
    assert response.status_code == 200
    header = response.headers["content-disposition"]
    assert "x-injected" not in {k.lower() for k in response.headers}
    assert "\r" not in header and "\n" not in header and "\\" not in header
    assert header.startswith('attachment; filename="')
    ascii_part, _, encoded = header.partition("; filename*=UTF-8''")
    assert ascii_part.count('"') == 2  # exactly one quoted value, nothing escapes it
    assert '"' not in encoded and ";" not in encoded and " " not in encoded


def test_download_of_missing_blob_is_404(db, client, settings):
    world = make_world(db)
    document = make_document(db, world.case, world.owner)  # no blob stored
    login(client, world.owner)
    response = client.get(f"/api/documents/{document.id}/file")
    assert (response.status_code, response.json()["error"]["code"]) == (404, "not_found")
    assert _audit(db, "document.downloaded") == []


# --------------------------------------------------------------------------- delete
def test_owner_deletes_document_rows_blob_and_pending_jobs(db, client, settings):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    keep = _stored_document(db, settings, world, filename="marad.pdf", data=b"%PDF-1.4 keep")
    job = jobs.enqueue(
        db,
        firm_id=world.firm.id,
        kind="document.ingest",
        payload={"document_id": str(document.id)},
        case_id=world.case.id,
    )
    other_job = jobs.enqueue(
        db,
        firm_id=world.firm.id,
        kind="document.ingest",
        payload={"document_id": str(keep.id)},
        case_id=world.case.id,
    )
    db.commit()
    storage = LocalEncryptedStorage(settings.storage_dir, settings)
    document_id, storage_key, keep_key, firm_id = (
        document.id,
        document.storage_key,
        keep.storage_key,
        world.firm.id,
    )
    job_id, other_job_id = job.id, other_job.id
    login(client, world.owner)
    assert client.delete(f"/api/documents/{document_id}").status_code == 204
    db.expire_all()
    assert db.get(Document, document_id) is None
    assert (
        db.scalar(
            select(func.count()).select_from(DocumentPage).where(DocumentPage.document_id == document_id)
        )
        == 0
    )
    assert db.scalar(select(func.count()).select_from(Chunk).where(Chunk.document_id == document_id)) == 0
    assert not storage.exists(firm_id, storage_key)
    assert storage.exists(firm_id, keep_key)
    assert db.get(Job, job_id) is None
    assert db.get(Job, other_job_id) is not None
    event = _audit(db, "document.deleted")[0]
    assert (event.target_id, event.case_id, event.details["filename"]) == (
        str(document_id),
        world.case.id,
        "szerzodes.pdf",
    )
    assert client.get(f"/api/documents/{document_id}").status_code == 404


# --------------------------------------------------------------------------- permission matrix
READ_EXPECTED = {"owner": 200, "editor": 200, "viewer": 200, "admin": 404, "stranger": 404, "outsider": 404}


def test_read_endpoints_permission_matrix(db, make_client, settings):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    chunk_id = db.scalar(select(Chunk.id).where(Chunk.document_id == document.id))
    clients = _clients(make_client, world)
    urls = [
        f"/api/cases/{world.case.id}/documents",
        f"/api/documents/{document.id}",
        f"/api/documents/{document.id}/pages/1",
        f"/api/documents/{document.id}/file",
        f"/api/chunks/{chunk_id}",
        f"/api/cases/{world.case.id}/search?q=kötbér",
    ]
    for url in urls:
        for name, status in READ_EXPECTED.items():
            response = clients[name].get(url)
            assert response.status_code == status, (url, name, response.text)
            if status == 404:
                assert response.json()["error"]["code"] == "not_found"
    anonymous = make_client()
    for url in urls:
        assert anonymous.get(url).status_code == 401
    # only the members' downloads were audited
    assert {e.actor_user_id for e in _audit(db, "document.downloaded")} == {
        world.owner.id,
        world.editor.id,
        world.viewer.id,
    }


def test_write_endpoints_permission_matrix(db, make_client, settings):
    world = make_world(db)
    clients = _clients(make_client, world)
    upload_expected = {
        "owner": 201,
        "editor": 201,
        "viewer": 403,
        "admin": 404,
        "stranger": 404,
        "outsider": 404,
    }
    for name, status in upload_expected.items():
        response = upload(
            clients[name], world.case.id, f"{name}.pdf", text_pdf([[f"Feltoltotte: {name} " * 3]])
        )
        assert response.status_code == status, (name, response.text)
    delete_expected = {"editor": 403, "viewer": 403, "admin": 404, "stranger": 404, "outsider": 404}
    document = _stored_document(db, settings, world)
    for name, status in delete_expected.items():
        assert clients[name].delete(f"/api/documents/{document.id}").status_code == status, name
    assert clients["owner"].delete(f"/api/documents/{document.id}").status_code == 204


def test_other_firm_ids_never_leak(db, make_client, settings):
    world = make_world(db)
    from tests.factories import make_case

    foreign_case = make_case(db, world.other_firm, world.outsider)
    foreign_document = make_document(db, foreign_case, world.outsider)
    foreign_chunk = db.scalar(select(Chunk.id).where(Chunk.document_id == foreign_document.id))
    owner = _client_for(make_client, world.owner)
    for url in (
        f"/api/documents/{foreign_document.id}",
        f"/api/documents/{foreign_document.id}/pages/1",
        f"/api/documents/{foreign_document.id}/file",
        f"/api/chunks/{foreign_chunk}",
        f"/api/cases/{foreign_case.id}/documents",
        f"/api/cases/{foreign_case.id}/search?q=dokumentum",
    ):
        assert owner.get(url).status_code == 404, url
    assert owner.delete(f"/api/documents/{foreign_document.id}").status_code == 404
    assert upload(owner, foreign_case.id, "a.pdf", text_pdf([["x"]])).status_code == 404


# --------------------------------------------------------------------------- language change (PATCH)
def _patch_language(client, document_id, language):
    return client.patch(f"/api/documents/{document_id}", json={"content_language": language})


def _ingest_jobs(db, document_id) -> list[Job]:
    db.expire_all()
    return [
        job
        for job in db.scalars(select(Job).where(Job.kind == "document.ingest"))
        if (job.payload or {}).get("document_id") == str(document_id)
    ]


def _labels(db, document_id) -> list[str]:
    return list(
        db.scalars(
            select(DocumentPage.label)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.page_no)
        )
    )


def test_language_change_reprocesses_the_document_and_is_audited(app, db, client):
    world = make_world(db, legal_profile="in")
    login(client, world.editor)
    body = upload(client, world.case.id, IN_NOTICE_EN_PDF.name, IN_NOTICE_EN_PDF.read_bytes(), language="hi")
    document_id = uuid.UUID(body.json()["id"])
    run_jobs(app)
    ready = client.get(f"/api/documents/{document_id}").json()
    assert (ready["content_language"], ready["detected_language"], ready["warnings"]) == (
        "hi",
        "en",
        ["language_mismatch"],
    )
    assert _labels(db, document_id) == ["पृष्ठ 1", "पृष्ठ 2"]

    response = _patch_language(client, document_id, "en")
    assert response.status_code == 200, response.text
    changed = response.json()
    assert set(changed) == DOCUMENT_KEYS
    assert (changed["status"], changed["content_language"], changed["error_code"]) == ("uploaded", "en", None)
    # The mismatch against the old language is gone while the document waits ("English · Language may be
    # wrong · Detected language: English" would contradict itself); the new run sets its own warnings.
    assert changed["warnings"] == []
    assert client.get(f"/api/documents/{document_id}").json()["warnings"] == []
    queued = [job for job in _ingest_jobs(db, document_id) if job.status == "queued"]
    assert [job.payload for job in queued] == [{"document_id": str(document_id)}]  # the payload is unchanged
    event = _audit(db, "document.language_changed")[0]
    assert (event.actor_user_id, event.case_id, event.target_id) == (
        world.editor.id,
        world.case.id,
        str(document_id),
    )
    assert (event.details["from"], event.details["to"]) == ("hi", "en")

    run_jobs(app)
    done = client.get(f"/api/documents/{document_id}").json()
    assert (done["status"], done["content_language"], done["detected_language"], done["warnings"]) == (
        "ready",
        "en",
        "en",
        [],
    )
    assert _labels(db, document_id) == ["Page 1", "Page 2"]
    assert set(db.scalars(select(Chunk.language).where(Chunk.document_id == document_id))) == {"en"}


def test_language_change_drops_processing_warnings_and_keeps_upload_warnings(db, client, settings):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    document.warnings = [
        "duplicate_document",
        "pdf_active_content",
        "ocr_low_confidence",
        "language_mismatch",
        "no_text",
    ]
    db.commit()
    login(client, world.editor)
    response = _patch_language(client, document.id, "en")
    assert response.status_code == 200, response.text
    assert response.json()["warnings"] == ["duplicate_document", "pdf_active_content"]
    db.expire_all()
    assert db.get(Document, document.id).warnings == ["duplicate_document", "pdf_active_content"]


def test_same_language_is_accepted_without_any_change(db, client, settings):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    login(client, world.editor)
    response = _patch_language(client, document.id, "hu")
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["content_language"]) == ("ready", "hu")
    assert _ingest_jobs(db, document.id) == []
    assert _audit(db, "document.language_changed") == []


@pytest.mark.parametrize("status", ["uploaded", "processing"])
def test_language_change_while_processing_is_a_conflict(db, client, settings, status):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    document.status = status
    db.commit()
    login(client, world.editor)
    response = _patch_language(client, document.id, "en")
    assert (response.status_code, response.json()["error"]["code"]) == (409, "conflict")
    db.expire_all()
    assert db.get(Document, document.id).content_language == "hu"
    assert _ingest_jobs(db, document.id) == []


def test_double_click_enqueues_exactly_one_job(db, client, settings):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    login(client, world.editor)
    assert _patch_language(client, document.id, "en").status_code == 200
    second = _patch_language(client, document.id, "en")
    assert (second.status_code, second.json()["error"]["code"]) == (409, "conflict")
    assert [job.status for job in _ingest_jobs(db, document.id)] == ["queued"]
    assert len(_audit(db, "document.language_changed")) == 1


def test_language_change_drops_pending_and_failed_jobs_of_the_document(db, client, settings):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    other = _stored_document(db, settings, world, filename="masik.pdf", data=b"%PDF-1.4 other")
    document.status, document.error_code = "failed", "file_missing"
    payload = {"document_id": str(document.id)}
    failed = jobs.enqueue(
        db, firm_id=world.firm.id, kind="document.ingest", payload=payload, case_id=world.case.id
    )
    failed.status = "failed"
    stray = jobs.enqueue(
        db, firm_id=world.firm.id, kind="document.ingest", payload=payload, case_id=world.case.id
    )
    done = jobs.enqueue(
        db, firm_id=world.firm.id, kind="document.ingest", payload=payload, case_id=world.case.id
    )
    done.status = "succeeded"
    keep = jobs.enqueue(
        db,
        firm_id=world.firm.id,
        kind="document.ingest",
        payload={"document_id": str(other.id)},
        case_id=world.case.id,
    )
    db.commit()
    failed_id, stray_id, done_id, keep_id = failed.id, stray.id, done.id, keep.id
    login(client, world.editor)
    response = _patch_language(client, document.id, "en")
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["error_code"]) == ("uploaded", None)
    remaining = {job.id: job.status for job in _ingest_jobs(db, document.id)}
    assert failed_id not in remaining and stray_id not in remaining
    assert remaining.pop(done_id) == "succeeded"  # history stays
    assert list(remaining.values()) == ["queued"]  # the one new job
    assert db.get(Job, keep_id) is not None  # other documents' jobs are untouched


@pytest.mark.parametrize(
    ("legal_profile", "body"),
    [
        ("hu", {"content_language": "hi"}),  # not a document language of the HU profile
        ("hu", {"content_language": "xx"}),
        ("in", {"content_language": "hu"}),
        ("in", {"content_language": ""}),
    ],
)
def test_language_change_rejects_languages_outside_the_profile(db, client, settings, legal_profile, body):
    world = make_world(db, legal_profile=legal_profile)
    document = _stored_document(db, settings, world)
    document.content_language = "en"
    db.commit()
    login(client, world.editor)
    response = client.patch(f"/api/documents/{document.id}", json=body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert (error["code"], error["details"]["fields"]) == (
        "validation_error",
        {"content_language": ["invalid_language"]},
    )
    assert _ingest_jobs(db, document.id) == []


@pytest.mark.parametrize("body", [{}, {"content_language": "en", "status": "ready"}, {"content_language": 7}])
def test_language_change_body_is_strict(db, client, settings, body):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    login(client, world.editor)
    response = client.patch(f"/api/documents/{document.id}", json=body)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")


def test_language_change_uses_the_upload_rate_limit(app, db, client, settings):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    login(client, world.editor)
    limiter = RateLimiter(app.state.session_factory, settings)
    for _ in range(100):
        assert limiter.hit(f"upload:user:{world.editor.id}", 100, 3600).allowed
    response = _patch_language(client, document.id, "en")
    assert (response.status_code, response.json()["error"]["code"]) == (429, "rate_limited")
    assert int(response.headers["Retry-After"]) > 0
    assert _ingest_jobs(db, document.id) == []


def test_language_change_permissions_and_csrf(db, make_client, settings):
    world = make_world(db)
    document = _stored_document(db, settings, world)
    clients = _clients(make_client, world)
    expected = {"viewer": 403, "admin": 404, "stranger": 404, "outsider": 404}
    for name, status in expected.items():
        assert _patch_language(clients[name], document.id, "en").status_code == status, name
    clients["owner"].auto_csrf = False
    response = _patch_language(clients["owner"], document.id, "en")
    assert (response.status_code, response.json()["error"]["code"]) == (403, "csrf_failed")
    assert (
        make_client().patch(f"/api/documents/{document.id}", json={"content_language": "en"}).status_code
        == 401
    )
    assert _ingest_jobs(db, document.id) == []
    assert _patch_language(clients["editor"], document.id, "en").status_code == 200


def test_upload_language_field_over_http(app, db, client):
    world = make_world(db, legal_profile="in")
    login(client, world.editor)
    response = upload(
        client,
        world.case.id,
        IN_RECEIPT_HI_DOCX.name,
        IN_RECEIPT_HI_DOCX.read_bytes(),
        DOCX_MIME,
        language="hi",
    )
    assert response.status_code == 201, response.text
    assert (response.json()["content_language"], response.json()["detected_language"]) == ("hi", None)
    run_jobs(app)
    detail = client.get(f"/api/documents/{response.json()['id']}").json()
    assert (detail["content_language"], detail["detected_language"], detail["warnings"]) == ("hi", "hi", [])
    forbidden = upload(client, world.case.id, "x.pdf", IN_NOTICE_EN_PDF.read_bytes(), language="hu")
    assert forbidden.json()["error"]["details"]["fields"] == {"language": ["invalid_language"]}

"""Draft export API: the review copy (default, unchanged for a Hungarian firm) and the filing copy as Word and
PDF (``mode``), file names, the ``draft.exported`` audit details, roles, unknown modes, the PDF export without
LibreOffice or with a failed conversion, its rate limit and ``pdf_export`` in ``GET /api/meta``."""

from __future__ import annotations

import io
import re
import uuid
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from docx import Document as load_docx
from sqlalchemy import select

from tests.factories import login, make_document, make_firm, make_user, run_jobs
from tests.test_drafts_helpers import DraftingWorld, setup_drafting, setup_drafting_in
from verdictum.legal_content.in_templates import S138_NOTICE_EN
from verdictum.models import AuditEvent, Draft, DraftVersion
from verdictum.services import docx_export, drafting, pdf_export
from verdictum.timeutils import set_clock

NOW = datetime(2026, 12, 11, 9, 30, tzinfo=UTC)
FAKE_PDF = b"%PDF-1.7 fake pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PAGE = (
    "Az Építő-Mester Kft. és a Lakóház Beruházó Zrt. között 2026. február 10-én vállalkozási szerződés jött "
    "létre.\n\nA Társaság a végszámla ellenértékét a fizetési határidő lejártáig nem fizette meg."
)


@pytest.fixture(autouse=True)
def _fixed_clock() -> Iterator[None]:
    set_clock(lambda: NOW)
    yield
    set_clock(None)


def ready_draft(world: DraftingWorld, app, db, template_name: str) -> Draft:
    draft = drafting.create_draft(
        db,
        firm_id=world.firm.id,
        case=world.case,
        template=world.template(template_name),
        user_id=world.owner.id,
        title=None,
        instructions=None,
    )
    db.commit()
    run_jobs(app)
    db.expire_all()
    stored = db.get(Draft, draft.id)
    assert stored is not None and stored.current_version_no == 1
    return stored


@pytest.fixture
def hu(db, app) -> tuple[DraftingWorld, Draft]:
    world = setup_drafting(db, sample_case=False)
    make_document(db, world.case, world.owner, pages=[PAGE], filename="level.pdf")
    return world, ready_draft(world, app, db, "fizetesi_felszolitas")


@pytest.fixture
def india(db, app) -> tuple[DraftingWorld, Draft]:
    world = setup_drafting_in(db, case_language="en")
    draft = ready_draft(world, app, db, S138_NOTICE_EN["name"])
    draft.title = "Legal notice – Patil"
    db.commit()
    return world, draft


def client_for(make_client, user) -> Any:
    client = make_client()
    login(client, user)
    return client


@pytest.fixture
def converter(monkeypatch) -> list[bytes]:
    """LibreOffice "installed", the conversion faked: the Word files it was given."""
    given: list[bytes] = []

    def convert(data: bytes, settings: Any) -> bytes:
        given.append(data)
        return FAKE_PDF

    monkeypatch.setattr(pdf_export, "find_libreoffice", lambda settings: "/usr/bin/soffice")
    monkeypatch.setattr(pdf_export, "docx_to_pdf", convert)
    return given


def exports(db) -> list[dict[str, Any]]:
    """The details of the ``draft.exported`` events, sorted (one fixed clock: no order by time)."""
    db.expire_all()
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "draft.exported"))
    details = [dict(event.details) for event in events]
    return sorted(details, key=lambda d: (d["format"], d["mode"], d["bytes"]))


def parts(data: bytes) -> dict[str, bytes]:
    """The package parts; comment dates (python-docx writes the real time) masked."""
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        return {
            name: re.sub(rb'w:date="[^"]*"', b'w:date=""', package.read(name)) for name in package.namelist()
        }


# --------------------------------------------------------------------------- Word
def test_the_review_copy_of_a_hungarian_firm_is_unchanged(hu, make_client, db):
    world, draft = hu
    client = client_for(make_client, world.editor)
    default = client.get(f"/api/drafts/{draft.id}/versions/1/export.docx")
    explicit = client.get(f"/api/drafts/{draft.id}/versions/1/export.docx?mode=review")
    assert default.status_code == explicit.status_code == 200
    version = db.scalar(select(DraftVersion).where(DraftVersion.draft_id == draft.id))
    expected = docx_export.build_docx(
        draft=draft, version=version, case=world.case, firm=world.firm, exported_at=NOW
    )
    assert parts(default.content) == parts(explicit.content) == parts(expected)  # identical, dates aside
    assert default.headers["content-type"] == DOCX
    assert default.headers["content-disposition"] == docx_export.content_disposition(
        draft.title, 1, language="hu"
    )
    assert default.headers["content-disposition"].startswith('attachment; filename="Fizetesi_felszolitas')
    sizes = sorted((len(default.content), len(explicit.content)))
    assert exports(db) == [{"version_no": 1, "format": "docx", "mode": "review", "bytes": n} for n in sizes]


def test_the_filing_copy_as_word(india, make_client, db):
    world, draft = india
    response = client_for(make_client, world.owner).get(
        f"/api/drafts/{draft.id}/versions/1/export.docx?mode=filing"
    )
    assert response.status_code == 200 and response.headers["content-type"] == DOCX
    assert response.headers["content-disposition"] == (
        'attachment; filename="Legal_notice_Patil_v1_filing.docx"; '
        "filename*=UTF-8''Legal%20notice%20%E2%80%93%20Patil_v1_filing.docx"
    )
    assert response.headers["x-content-type-options"] == "nosniff"
    document = load_docx(io.BytesIO(response.content))
    texts = [p.text for p in document.paragraphs]
    assert draft.title not in texts and not any(t.startswith(("⚠", "Sources", "Missing")) for t in texts)
    assert "word/comments.xml" not in parts(response.content)
    assert document.styles["Normal"].font.name == "Times New Roman"
    assert exports(db) == [
        {"version_no": 1, "format": "docx", "mode": "filing", "bytes": len(response.content)}
    ]


def test_unknown_modes_are_refused(india, make_client, converter, db):
    world, draft = india
    client = client_for(make_client, world.owner)
    for path in ("export.docx", "export.pdf"):
        for mode in ("court", "FILING", ""):
            response = client.get(f"/api/drafts/{draft.id}/versions/1/{path}?mode={mode}")
            assert response.status_code == 422, (path, mode)
            assert response.json()["error"]["code"] == "validation_error"
    assert exports(db) == [] and converter == []


# --------------------------------------------------------------------------- PDF
def test_pdf_of_the_review_and_the_filing_copy(india, make_client, converter, db):
    world, draft = india
    client = client_for(make_client, world.editor)
    review = client.get(f"/api/drafts/{draft.id}/versions/1/export.pdf")
    filing = client.get(f"/api/drafts/{draft.id}/versions/1/export.pdf?mode=filing")
    for response in (review, filing):
        assert response.status_code == 200, response.text
        assert response.content == FAKE_PDF and response.headers["content-type"] == "application/pdf"
        assert response.headers["x-content-type-options"] == "nosniff"
    assert review.headers["content-disposition"].startswith(
        'attachment; filename="Legal_notice_Patil_v1.pdf"'
    )
    assert filing.headers["content-disposition"].startswith(
        'attachment; filename="Legal_notice_Patil_v1_filing.pdf"'
    )
    review_docx, filing_docx = converter
    assert "word/comments.xml" in parts(review_docx)  # the review copy keeps its comments
    assert "word/comments.xml" not in parts(filing_docx)
    assert load_docx(io.BytesIO(filing_docx)).styles["Normal"].font.name == "Times New Roman"
    assert exports(db) == [
        {"version_no": 1, "format": "pdf", "mode": "filing", "bytes": len(FAKE_PDF)},
        {"version_no": 1, "format": "pdf", "mode": "review", "bytes": len(FAKE_PDF)},
    ]


def test_pdf_without_libreoffice_is_unavailable(india, make_client, db):
    world, draft = india
    client = client_for(make_client, world.owner)
    response = client.get(f"/api/drafts/{draft.id}/versions/1/export.pdf?mode=filing")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "pdf_unavailable"
    assert client.get("/api/meta").json()["pdf_export"] is False
    assert exports(db) == []


def test_a_failed_conversion_is_pdf_failed_and_not_audited(india, make_client, converter, monkeypatch, db):
    world, draft = india

    def fail(data: bytes, settings: Any) -> bytes:
        raise pdf_export.pdf_failed()

    monkeypatch.setattr(pdf_export, "docx_to_pdf", fail)
    client = client_for(make_client, world.owner)
    response = client.get(f"/api/drafts/{draft.id}/versions/1/export.pdf")
    assert response.status_code == 503 and response.json()["error"]["code"] == "pdf_failed"
    assert client.get("/api/meta").json()["pdf_export"] is True
    assert exports(db) == []


def test_export_roles_and_tenancy(india, make_client, converter, db):
    world, draft = india
    other_firm = make_firm(db, legal_profile="in")
    expected = [
        (world.owner, 200),
        (world.editor, 200),
        (world.viewer, 403),  # a viewer reads drafts but exports nothing
        (world.outsider, 404),
        (world.admin, 404),
        (make_user(db, other_firm, role="admin"), 404),
    ]
    for user, status in expected:
        client = client_for(make_client, user)
        for path in ("export.pdf", "export.pdf?mode=filing", "export.docx?mode=filing"):
            response = client.get(f"/api/drafts/{draft.id}/versions/1/{path}")
            assert response.status_code == status, (user.full_name, path)
        missing = client.get(f"/api/drafts/{draft.id}/versions/9/export.pdf?mode=filing")
        assert missing.status_code == (403 if status == 403 else 404)
        assert client.get(f"/api/drafts/{uuid.uuid4()}/versions/1/export.pdf").status_code == 404
    assert len(converter) == 4  # owner and editor, two PDFs each


def test_pdf_exports_are_rate_limited_per_user(india, make_client, db):
    world, draft = india
    owner, editor = client_for(make_client, world.owner), client_for(make_client, world.editor)
    url = f"/api/drafts/{draft.id}/versions/1/export.pdf"
    for _ in range(60):
        assert owner.get(url).status_code == 503  # no LibreOffice in tests: each request still counts
    response = owner.get(url)
    assert response.status_code == 429 and response.json()["error"]["code"] == "rate_limited"
    assert int(response.headers["Retry-After"]) > 0
    assert (
        owner.get(f"/api/drafts/{draft.id}/versions/1/export.docx").status_code == 200
    )  # Word is not limited
    assert editor.get(url).status_code == 503  # the limit is per user

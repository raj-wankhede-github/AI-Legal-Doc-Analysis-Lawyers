"""The hand-authored Indian sample-case fixtures against the REAL Indian sample documents in ``samples/in``.

The Indian counterpart of ``test_demo_sample_fixtures.py`` (design D15, 5.5):

* every fixture quote occurs in the text extracted from the document it names (pypdfium2 for the Latin text
  PDF, python-docx for the Hindi, Marathi and English Word files), never in the scanned memo;
* ingested through the real documents pipeline, each document with its manifest language and OCR off (so the
  scanned cheque return memo has no text), the case is recognised as the Indian set, 100% of the fixture
  quotes resolve to a passage and verify, and the missing-optional note for the memo is present;
* the same holds through the public API (three analysis runs of an India-profile firm);
* the fixtures cover the case brief (timeline, amounts, the six issues, evidence gaps, contradictions).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

import verdictum.ai.demo
from tests.conftest import ApiClient
from tests.factories import login, make_case, make_document, make_firm, make_user, run_jobs
from verdictum.ai.context import demo_context, select_passages
from verdictum.ai.demo import analysis as demo_analysis
from verdictum.ai.verification import annotate, normalize_for_match
from verdictum.config import Settings
from verdictum.models import Case, Chunk, Document, User
from verdictum.services.analysis import case_prompt_metadata
from verdictum.timeutils import utcnow

SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "in"
MANIFEST = SAMPLES / "manifest.json"
FIXTURES = Path(verdictum.ai.demo.__file__).resolve().parent / "fixtures"
pytestmark = pytest.mark.skipif(not MANIFEST.exists(), reason="samples/in is not available")

MEMO = "03_cheque_return_memo_scanned.pdf"
IN_EXTRAS: dict[str, Any] = {"legal_profile": "in", "output_language": "en"}
DEVANAGARI = re.compile("[ऀ-ॿ]")


def manifest() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return data


def languages() -> dict[str, str]:
    return {doc["filename"]: doc["content_language"] for doc in manifest()["documents"]}


def extract_units(path: Path) -> list[str]:
    """Text units of a sample file: PDF pages (pypdfium2) or DOCX paragraphs and table cells."""
    if path.suffix == ".pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(path))
        try:
            return [pdf[index].get_textpage().get_text_range() for index in range(len(pdf))]
        finally:
            pdf.close()
    import docx

    document = docx.Document(str(path))
    units = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            units.extend(cell.text for cell in row.cells)
    return units


def fixtures() -> demo_analysis.SampleFixtures:
    return demo_analysis.load_sample_fixtures("in")


# --------------------------------------------------------------------------- fixture files
def test_the_notes_live_in_the_documents_fixture() -> None:
    """``in_sample_case_notes.json`` was merged into the documents fixture (design Appendix C) and is gone."""
    assert (FIXTURES / "in_sample_case_documents.json").is_file()  # the right directory
    assert not (FIXTURES / "in_sample_case_notes.json").exists()
    notes = fixtures().documents.missing_optional_notes
    assert list(notes) == [MEMO]
    assert "004512" in notes[MEMO] and DEVANAGARI.search(notes[MEMO]) is None  # English prose
    assert (fixtures().fixture_set, fixtures().language) == ("in", "en")


def test_every_fixture_quote_occurs_in_its_sample_document() -> None:
    loaded = fixtures()
    units = {
        name: [normalize_for_match(u) for u in extract_units(SAMPLES / name)]
        for name in loaded.documents.required
    }
    sentences = {
        doc["filename"]: [normalize_for_match(s) for s in doc["verbatim_sentences"]]
        for doc in manifest()["documents"]
    }
    total = from_manifest = 0
    for location, source in loaded.iter_sources():
        assert source.doc in units, location  # never the scanned memo
        quote = normalize_for_match(source.quote)
        assert any(quote in unit for unit in units[source.doc]), f"{location}: {source.quote!r}"
        if source.doc.endswith(".pdf"):
            assert DEVANAGARI.search(source.quote) is None  # no quote from a Devanagari PDF text layer
        total += 1
        from_manifest += any(quote in sentence for sentence in sentences[source.doc])
    assert total >= 90
    assert from_manifest / total >= 0.5
    quoted = {source.doc for _, source in loaded.iter_sources()}
    assert quoted == set(loaded.documents.required) and MEMO not in quoted
    assert any(DEVANAGARI.search(s.quote) for _, s in loaded.iter_sources() if s.doc.endswith("_hi.docx"))
    assert any(DEVANAGARI.search(s.quote) for _, s in loaded.iter_sources() if s.doc.endswith("_mr.docx"))


def test_recognition_signatures_come_from_the_manifest() -> None:
    loaded = fixtures()
    by_name = {doc["filename"]: doc for doc in manifest()["documents"]}
    for spec in loaded.documents.documents:
        assert spec.filename in by_name
        verbatim = [normalize_for_match(s) for s in by_name[spec.filename]["verbatim_sentences"]]
        for signature in spec.signatures:
            assert any(normalize_for_match(signature) in sentence for sentence in verbatim), signature
    assert set(loaded.documents.required) == {name for name in manifest()["upload_order"] if name != MEMO}
    memo = next(spec for spec in loaded.documents.documents if spec.filename == MEMO)
    assert memo.optional and not memo.signatures


def test_the_hungarian_set_still_wins_for_the_hungarian_samples() -> None:
    """One fixture set per legal profile (the set's name); the Hungarian set and its recognition are
    unchanged."""
    assert [name for name, _, _ in demo_analysis.FIXTURE_SETS] == ["hu", "in"]
    hungarian = demo_analysis.load_sample_fixtures("hu")
    assert hungarian.documents.missing_optional_notes == {
        "03_vegszamla_szkennelt.pdf": demo_analysis.INVOICE_NOT_PROCESSED_NOTE
    }
    with pytest.raises(ValueError):
        demo_analysis.load_sample_fixtures("xx")


# --------------------------------------------------------------------------- real ingestion
def _verified_sources(annotated: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("sources"), list):
                found.extend(value["sources"])
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(annotated)
    return found


def _sample_case(db: Session) -> tuple[Case, User]:
    firm = make_firm(db, legal_profile="in")
    owner = make_user(db, firm)
    info = manifest()["case"]
    case = make_case(
        db,
        firm,
        owner,
        title=info["title"],
        client_name=info["client_name"],
        opposing_party=info["opposing_party"],
        reference_no=info["suggested_reference_no"],
        content_language=info["content_language"],
    )
    return case, owner


def _assert_fixtures_fully_verified(db: Session, case: Case, settings: Settings) -> None:
    loaded = fixtures()
    selection = select_passages(
        db, case.id, budget_tokens=settings.ai_context_token_budget, firm_id=case.firm_id
    )
    assert selection.truncated is False
    ctx = demo_context(selection, case=case_prompt_metadata(db, case), extras=dict(IN_EXTRAS))
    match = demo_analysis.recognize_sample_case(ctx.passages, demo_analysis.legal_profile(ctx))
    assert match is not None, "the Indian sample documents must be recognised"
    assert match.fixtures.fixture_set == "in"
    assert set(loaded.documents.required) <= set(match.by_filename)
    assert MEMO not in match.by_filename  # OCR is off: the scan has no text

    expected = sum(1 for _ in loaded.iter_sources())
    resolved = 0
    for generate in (demo_analysis.sample_facts, demo_analysis.sample_issues, demo_analysis.sample_evidence):
        annotated = annotate(generate(match, ctx), selection.ref_map(), selection.chunk_texts())
        sources = _verified_sources(annotated)
        for source in sources:
            assert source["verified"] is True and source["score"] == 100.0, source
            assert source["filename"] in loaded.documents.required  # never the scanned memo
        resolved += len(sources)
        assert annotated["review"]["unverified"] == 0
    assert match.dropped_sources == 0
    assert resolved == expected  # 100% of the fixture quotes resolved and verified
    facts = demo_analysis.sample_facts(match, ctx)
    assert loaded.documents.missing_optional_notes[MEMO] in facts.open_questions


def test_fixtures_verify_against_documents_ingested_by_the_pipeline(
    app: FastAPI, db: Session, settings: Settings
) -> None:
    from verdictum.services.ingestion.pipeline import accept_upload

    case, owner = _sample_case(db)
    for name in manifest()["upload_order"]:
        with (SAMPLES / name).open("rb") as handle:
            accept_upload(
                db,
                case=case,
                actor=owner,
                source=handle,
                raw_filename=name,
                settings=settings,
                content_language=languages()[name],
            )
    run_jobs(app)
    db.expire_all()
    documents = {d.filename: d for d in db.scalars(select(Document).where(Document.case_id == case.id))}
    assert {name: d.content_language for name, d in documents.items()} == languages()
    for name in fixtures().documents.required:
        assert documents[name].status == "ready", (name, documents[name].error_code)
        assert db.scalar(select(Chunk.id).where(Chunk.document_id == documents[name].id).limit(1)) is not None
    _assert_fixtures_fully_verified(db, case, settings)


def test_fixtures_verify_with_direct_extraction(db: Session, settings: Settings) -> None:
    """Independent of the pipeline: PDF pages as passages, DOCX paragraphs grouped like blocks."""
    case, owner = _sample_case(db)
    start = utcnow() - timedelta(hours=1)
    for offset, name in enumerate(manifest()["upload_order"]):
        if name == MEMO:
            continue  # image-only scan: no text without OCR
        units = [u.strip() for u in extract_units(SAMPLES / name) if u.strip()]
        if name.endswith(".pdf"):
            pages = [u.replace("\r\n", "\n") for u in units]
        else:
            pages = ["\n\n".join(units[i : i + 12]) for i in range(0, len(units), 12)]
        make_document(
            db,
            case,
            owner,
            pages=pages,
            filename=name,
            created_at=start + timedelta(minutes=offset),
            content_language=languages()[name],
        )
    _assert_fixtures_fully_verified(db, case, settings)


def test_sample_case_through_the_api(
    app: FastAPI, db: Session, settings: Settings, make_client: Callable[..., ApiClient]
) -> None:
    case, owner = _sample_case(db)
    start = utcnow() - timedelta(hours=1)
    for offset, name in enumerate(manifest()["upload_order"]):
        if name == MEMO:
            continue
        units = [u.strip() for u in extract_units(SAMPLES / name) if u.strip()]
        pages = [u.replace("\r\n", "\n") for u in units] if name.endswith(".pdf") else ["\n\n".join(units)]
        make_document(
            db,
            case,
            owner,
            pages=pages,
            filename=name,
            created_at=start + timedelta(minutes=offset),
            content_language=languages()[name],
        )
    client = make_client()
    login(client, owner)
    for step in ("facts", "issues", "evidence"):
        response = client.post(f"/api/cases/{case.id}/analyses", json={"step": step})
        assert response.status_code == 202, response.text
        run_jobs(app)
        body = client.get(f"/api/analyses/{response.json()['id']}").json()
        assert body["status"] == "succeeded"
        assert body["result"]["review"]["unverified"] == 0
        assert all(source["verified"] for source in _verified_sources(body["result"]))
    facts_run = client.get(f"/api/cases/{case.id}/analyses", params={"step": "facts"}).json()[0]
    facts = client.get(f"/api/analyses/{facts_run['id']}").json()["result"]
    assert facts["case_summary"] == fixtures().facts.case_summary
    assert fixtures().documents.missing_optional_notes[MEMO] in facts["open_questions"]
    assert {amount["currency"] for amount in facts["amounts"]} == {"INR"}


# --------------------------------------------------------------------------- content of the fixtures
def test_fixtures_cover_the_case_brief() -> None:
    loaded = fixtures()
    facts, issues, evidence = loaded.facts, loaded.issues, loaded.evidence

    dates = [event.date for event in facts.timeline]
    assert dates == sorted(dates) and len(dates) == 9
    assert {"2026-07-24", "2026-08-10", "2026-08-14", "2026-08-20", "2026-09-10", "2026-09-14", "2026-09-22",
            "2026-09-30"} <= set(dates)  # fmt: skip
    assert {(amount.amount, amount.currency) for amount in facts.amounts} == {
        ("4,50,000", "INR"),
        ("50,000", "INR"),
    }
    assert 3 <= len(facts.parties) <= 4
    assert set(facts.documents) == set(manifest()["upload_order"])

    titles = [issue.title for issue in issues.issues]
    assert len(titles) == 6
    for topic in ("section 138", "security", "cash", "Limitation", "Jurisdiction", "quality"):
        assert any(topic in title for title in titles), topic
    limitation = next(issue for issue in issues.issues if issue.title.startswith("Limitation"))
    assert "29.10.2026" in limitation.description and "30.10.2026" in limitation.description
    assert "to be verified" in limitation.description
    assert all("verif" in basis for issue in issues.issues for basis in issue.legal_basis)

    missing = " ".join(item.description for item in evidence.missing_evidence)
    for needle in ("tracking report", "original", "invoices", "authority"):
        assert needle in missing, needle
    assert any(item.status == "contradicted" for item in evidence.items)
    assert len(evidence.contradictions) >= 2
    prose = " ".join([facts.case_summary, issues.overall_assessment])
    assert DEVANAGARI.search(prose) is None  # English prose: the case language is en

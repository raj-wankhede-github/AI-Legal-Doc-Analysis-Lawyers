"""The hand-authored sample-case fixtures against the REAL sample documents in ``samples/``.

* every fixture quote occurs in the text extracted from the document it names (pypdfium2 / python-docx);
* ingested through the real documents pipeline (upload → ``document.ingest`` job → pages/chunks), the sample
  case is recognised and 100% of the fixture quotes resolve to a passage and verify (score 100);
* the same holds through the public API (three analysis runs);
* the fixtures cover the case brief (timeline, amounts, legal issues, evidence gaps, contradiction).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ApiClient
from tests.factories import login, make_case, make_document, make_firm, make_user, run_jobs
from verdictum.ai.context import demo_context, select_passages
from verdictum.ai.demo import analysis as demo_analysis
from verdictum.ai.verification import annotate, normalize_for_match
from verdictum.config import Settings
from verdictum.models import Case, Chunk, Document, User
from verdictum.services.analysis import case_prompt_metadata
from verdictum.timeutils import utcnow

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
MANIFEST = SAMPLES / "manifest.json"
pytestmark = pytest.mark.skipif(not MANIFEST.exists(), reason="samples/ is not available")


def manifest() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return data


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


def test_every_fixture_quote_occurs_in_its_sample_document() -> None:
    fixtures = demo_analysis.load_sample_fixtures()
    units = {
        name: [normalize_for_match(u) for u in extract_units(SAMPLES / name)]
        for name in fixtures.documents.required
    }
    sentences = {
        doc["filename"]: [normalize_for_match(s) for s in doc["verbatim_sentences"]]
        for doc in manifest()["documents"]
    }
    total = from_manifest = 0
    for location, source in fixtures.iter_sources():
        assert source.doc in units, location
        quote = normalize_for_match(source.quote)
        assert any(quote in unit for unit in units[source.doc]), f"{location}: {source.quote!r}"
        total += 1
        from_manifest += any(quote in sentence for sentence in sentences[source.doc])
    assert total >= 120
    # Most quotes come straight from the manifest's verbatim sentences; the rest are other verbatim lines of
    # the same documents (party headers, dates, signatures) that the manifest does not list.
    assert from_manifest / total >= 0.6


def test_recognition_signatures_come_from_the_manifest() -> None:
    fixtures = demo_analysis.load_sample_fixtures()
    by_name = {doc["filename"]: doc for doc in manifest()["documents"]}
    for spec in fixtures.documents.documents:
        assert spec.filename in by_name
        sentences = [normalize_for_match(s) for s in by_name[spec.filename]["verbatim_sentences"]]
        for signature in spec.signatures:
            assert any(normalize_for_match(signature) in sentence for sentence in sentences), signature
    assert set(fixtures.documents.required) == {
        name for name in manifest()["upload_order"] if not name.startswith("03_")
    }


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
    firm = make_firm(db)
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
    )
    return case, owner


def _assert_fixtures_fully_verified(db: Session, case: Case, settings: Settings) -> None:
    fixtures = demo_analysis.load_sample_fixtures()
    selection = select_passages(
        db, case.id, budget_tokens=settings.ai_context_token_budget, firm_id=case.firm_id
    )
    assert selection.truncated is False
    ctx = demo_context(selection, case=case_prompt_metadata(db, case), extras={})
    match = demo_analysis.recognize_sample_case(ctx.passages)
    assert match is not None, "the sample documents must be recognised"
    assert set(fixtures.documents.required) <= set(match.by_filename)

    expected = sum(1 for _ in fixtures.iter_sources())
    resolved = 0
    for generate in (demo_analysis.sample_facts, demo_analysis.sample_issues, demo_analysis.sample_evidence):
        annotated = annotate(generate(match, ctx), selection.ref_map(), selection.chunk_texts())
        sources = _verified_sources(annotated)
        for source in sources:
            assert source["verified"] is True and source["score"] == 100.0, source
            assert source["filename"] in fixtures.documents.required  # never the OCR'd invoice
        resolved += len(sources)
        assert annotated["review"]["unverified"] == 0
    assert match.dropped_sources == 0
    assert resolved == expected  # 100% of the fixture quotes resolved and verified


def test_fixtures_verify_against_documents_ingested_by_the_pipeline(
    app: FastAPI, db: Session, settings: Settings
) -> None:
    pipeline = pytest.importorskip("verdictum.services.ingestion.pipeline")
    accept_upload = getattr(pipeline, "accept_upload", None)
    if accept_upload is None:
        pytest.skip("documents pipeline has no accept_upload()")
    case, owner = _sample_case(db)
    for name in manifest()["upload_order"]:
        with (SAMPLES / name).open("rb") as handle:
            accept_upload(db, case=case, actor=owner, source=handle, raw_filename=name, settings=settings)
    run_jobs(app)
    db.expire_all()
    documents = {d.filename: d for d in db.scalars(select(Document).where(Document.case_id == case.id))}
    for name in demo_analysis.load_sample_fixtures().documents.required:
        assert documents[name].status == "ready", (name, documents[name].error_code)
        assert db.scalar(select(Chunk.id).where(Chunk.document_id == documents[name].id).limit(1)) is not None
    _assert_fixtures_fully_verified(db, case, settings)


def test_fixtures_verify_with_direct_extraction(db: Session, settings: Settings) -> None:
    """Independent of the pipeline: PDF pages as passages, DOCX paragraphs grouped like blocks."""
    case, owner = _sample_case(db)
    start = utcnow() - timedelta(hours=1)
    for offset, name in enumerate(manifest()["upload_order"]):
        if name.startswith("03_"):
            continue  # image-only scan: no text without OCR
        units = [u.strip() for u in extract_units(SAMPLES / name) if u.strip()]
        if name.endswith(".pdf"):
            pages = [u.replace("\r\n", "\n") for u in units]
        else:
            pages = ["\n\n".join(units[i : i + 12]) for i in range(0, len(units), 12)]
        make_document(
            db, case, owner, pages=pages, filename=name, created_at=start + timedelta(minutes=offset)
        )
    _assert_fixtures_fully_verified(db, case, settings)


def test_sample_case_through_the_api(
    app: FastAPI, db: Session, settings: Settings, make_client: Callable[..., ApiClient]
) -> None:
    case, owner = _sample_case(db)
    start = utcnow() - timedelta(hours=1)
    for offset, name in enumerate(manifest()["upload_order"]):
        if name.startswith("03_"):
            continue
        units = [u.strip() for u in extract_units(SAMPLES / name) if u.strip()]
        pages = [u.replace("\r\n", "\n") for u in units] if name.endswith(".pdf") else ["\n\n".join(units)]
        make_document(
            db, case, owner, pages=pages, filename=name, created_at=start + timedelta(minutes=offset)
        )
    client = make_client()
    login(client, owner)
    fixtures = demo_analysis.load_sample_fixtures()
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
    assert facts["case_summary"] == fixtures.facts.case_summary
    assert demo_analysis.INVOICE_NOT_PROCESSED_NOTE in facts["open_questions"]
    assert uuid.UUID(facts["parties"][0]["sources"][0]["chunk_id"])


# --------------------------------------------------------------------------- content of the fixtures
def test_fixtures_cover_the_case_brief() -> None:
    fixtures = demo_analysis.load_sample_fixtures()
    facts, issues, evidence = fixtures.facts, fixtures.issues, fixtures.evidence

    dates = [event.date for event in facts.timeline]
    assert dates == sorted(dates)
    assert dates[0] == "2026-02-10" and dates[-1] == "2026-09-10"
    assert {"2026-03-01", "2026-03-18", "2026-02-26", "2026-06-30", "2026-07-14", "2026-07-15", "2026-07-17",
            "2026-07-29", "2026-07-31", "2026-08-14", "2026-08-15"} <= set(dates)  # fmt: skip
    amounts = {amount.amount for amount in facts.amounts}
    assert {"48 500 000", "43 116 500", "3 395 000", "2 400 000"} <= amounts
    roles = {party.name: party.role for party in facts.parties}
    assert "vállalkozó" in roles["Építő-Mester Kft."] and "megrendelő" in roles["Lakóház Beruházó Zrt."]
    assert {claim.claimant for claim in facts.claims} == {"Építő-Mester Kft.", "Lakóház Beruházó Zrt."}
    assert set(facts.documents) == {
        "01_vallalkozasi_szerzodes.pdf", "02_atadas_atveteli_jegyzokonyv.docx", "03_vegszamla_szkennelt.pdf",
        "04_levelezes.docx", "05_fizetesi_felszolitas.pdf",
    }  # fmt: skip

    bases = {basis for issue in issues.issues for basis in issue.legal_basis}
    for provision in ("Ptk. 6:238. §", "Ptk. 6:186. §", "Ptk. 6:49. §", "Ptk. 6:155. §", "Ptk. 6:157. §"):
        assert provision in bases, provision
    titles = " ".join(issue.title for issue in issues.issues).casefold()
    for topic in ("díj", "határidő", "kötbér", "beszámítás", "hiánypótlás", "pótmunka", "kamat"):
        assert topic in titles, topic
    strength = {issue.title: issue.position_strength for issue in issues.issues}
    assert strength["Pótmunka ellenértéke írásbeli megrendelés hiányában"] == "weak"
    assert all(
        "(ellenőrizendő)" in basis or basis.startswith(("Ptk. 6:238", "Ptk. 6:186", "Ptk. 6:49", "Ptk. 6:155",
                                                         "Ptk. 6:157", "Szerződés", "2016. évi IX."))
        for basis in bases
    )  # fmt: skip

    unsupported = [item.claim for item in evidence.items if item.status == "unsupported"]
    assert any("március 18" in claim for claim in unsupported)  # plan delivery date unproven
    assert any("pótmunkát" in claim.casefold() for claim in unsupported)  # no written extra-work order
    assert any("kijavította" in claim for claim in unsupported)  # defect remediation unproven
    assert all(not item.sources for item in evidence.items if item.status == "unsupported")
    assert any(item.status == "contradicted" for item in evidence.items)
    assert any("határidő" in c.description for c in evidence.contradictions)
    assert {m.priority for m in evidence.missing_evidence} == {"high", "medium", "low"}
    assert len(evidence.contradictions) >= 3

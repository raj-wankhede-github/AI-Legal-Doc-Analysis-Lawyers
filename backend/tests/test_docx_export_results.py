"""Word export of an analysis run and of a case's questions and answers (FU-34): the endpoints' permission
matrix (viewer and up; non-members, firm administrators without membership and other firms get 404), the
succeeded-only rule, audit events, file names; the documents' content per step (sections, statements, support
status, source lines, deleted documents), the Q&A layout (oldest first, citation numbers as on the screen,
uncited parts), untrusted text, core properties, and the texts in Hungarian, English, Hindi and Marathi."""

from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, fields
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from docx import Document as load_docx
from docx.enum.text import WD_UNDERLINE
from docx.oxml.ns import qn
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ApiClient
from tests.factories import login, make_case, make_document, make_firm, make_user, run_jobs
from verdictum.models import AnalysisRun, AuditEvent, Case, Chunk, Document, Firm, QAExchange, User
from verdictum.services.docx_export import EXPORT_LABELS
from verdictum.services.docx_export_results import (
    RESULT_LABELS,
    analysis_disposition,
    build_analysis_docx,
    build_qa_docx,
    event_date,
    local_datetime,
    number_citations,
    qa_disposition,
)
from verdictum.services.ingestion.pipeline import delete_document
from verdictum.timeutils import utcnow

EXPORTED_AT = datetime(2026, 3, 3, 9, 0, tzinfo=UTC)
RUN_AT = datetime(2026, 3, 2, 9, 15, tzinfo=UTC)  # 10:15 in Budapest, 14:45 in India
KEPT = str(uuid.uuid4())
GONE = str(uuid.uuid4())
LOCALES = Path(__file__).resolve().parents[2] / "frontend/src/i18n/locales"


def source(
    quote: str,
    *,
    document_id: str = KEPT,
    verified: bool = True,
    filename: str = "szerzodes.pdf",
    label: str = "1. oldal",
    chunk: str | None = "chunk",
) -> dict[str, Any]:
    return {
        "ref": "S1",
        "quote": quote,
        "verified": verified,
        "score": 100.0 if verified else 40.0,
        "chunk_id": f"{chunk}-{uuid.uuid4()}" if chunk else None,
        "document_id": document_id if chunk else None,
        "filename": filename if chunk else None,
        "page_no": 1,
        "label": label if chunk else None,
    }


FACTS: dict[str, Any] = {
    "case_summary": "Az Építő-Mester Kft. a végszámla kifizetését követeli.",
    "parties": [
        {
            "name": "Építő-Mester Kft.",
            "role": "felperes",
            "details": "Cg. 01-09-123456",
            "sources": [source("Építő-Mester Kft."), source("régi idézet", document_id=GONE, verified=False)],
            "support": "supported",
        }
    ],
    "timeline": [
        {"date": "2026-02-10", "date_precision": "day", "description": "Szerződéskötés.", "sources": [],
         "support": "no_source"},
        {"date": "2026-04", "date_precision": "month", "description": "Átadás.",
         "sources": [source("Kitalált", verified=False)], "support": "unverified"},
        {"date": "", "date_precision": "unknown", "description": "Hiánypótlás.", "sources": [],
         "support": "no_source"},
    ],
    "amounts": [
        {"amount": "48 500 000", "currency": "HUF", "description": "nettó vállalkozói díj",
         "sources": [source("nettó 48 500 000 Ft")], "support": "supported"}
    ],
    "claims": [
        {"description": "Kötbért számít be.", "claimant": "",
         "sources": [source("S99", chunk=None, verified=False)], "support": "unverified"}
    ],
    "documents": [{"document_ref": "D1", "doc_type": "vállalkozási szerződés",
                   "summary": "A felek szerződése."}],
    "open_questions": ["Mikor kézbesítették a felszólítást?"],
    "review": {"items_total": 6, "supported": 2, "unverified": 2, "no_source": 2},
}  # fmt: skip

ISSUES: dict[str, Any] = {
    "overall_assessment": "Előzetes értékelés: az ügyfél pozíciója erős.",
    "issues": [
        {
            "title": "Késedelmi kötbér",
            "description": "Jogszerű-e a kötbér beszámítása?",
            "legal_basis": ["Ptk. 6:186. §"],
            "position_strength": "strong",
            "supporting_points": [{"text": "A határidő módosult.", "sources": [source("módosult")],
                                   "support": "supported"}],
            "counter_arguments": [],
            "evidence_needed": [],
        }
    ],
    "review": {"items_total": 1, "supported": 1, "unverified": 0, "no_source": 0},
}  # fmt: skip

EVIDENCE: dict[str, Any] = {
    "items": [
        {"claim": "A munkát határidőben átadták.", "status": "partially_supported",
         "sources": [source("átadás-átvétel")], "support": "supported", "gap": "Nincs jegyzőkönyv.",
         "recommended_evidence": ""}
    ],
    "missing_evidence": [
        {"description": "Építési napló", "why_needed": "A késedelemhez.", "priority": "low"},
        {"description": "Átadási jegyzőkönyv", "why_needed": "", "priority": "high"},
    ],
    "contradictions": [],
    "review": {"items_total": 1, "supported": 1, "unverified": 0, "no_source": 0},
}  # fmt: skip


def hu_firm() -> Firm:
    return Firm(id=uuid.uuid4(), name="Kovács & Társai Ügyvédi Iroda", slug="kt", legal_profile="hu")


def hu_case(firm: Firm) -> Case:
    return Case(
        id=uuid.uuid4(),
        firm_id=firm.id,
        title="Építő-Mester Kft. kontra Lakóház Beruházó Zrt.",
        reference_no="KT/2026/0412",
        content_language="hu",
    )


def analysis_run(step: str, result: Any, **overrides: Any) -> AnalysisRun:
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "step": step,
        "status": "succeeded",
        "result": result,
        "model": "claude-opus-5-5",
        "prompt_version": f"analysis_{step}@v3",
        "instructions": None,
        "context_info": {"included_passages": 3, "total_passages": 3, "truncated": False},
        "created_at": RUN_AT - timedelta(minutes=1),
        "completed_at": RUN_AT,
        "created_by_id": uuid.uuid4(),
    }
    values.update(overrides)
    return AnalysisRun(**values)


def export_run(run: AnalysisRun, *, language: str = "hu", firm: Firm | None = None, case: Case | None = None):
    firm = firm or hu_firm()
    case = case or hu_case(firm)
    data = build_analysis_docx(
        run=run,
        case=case,
        firm=firm,
        run_by="Dr. Kovács Anna",
        language=language,
        document_ids={KEPT},
        exported_at=EXPORTED_AT,
    )
    return load_docx(io.BytesIO(data)), data


def texts(document: Any) -> list[str]:
    return [p.text for p in document.paragraphs]


def headings(document: Any, level: int = 1) -> list[str]:
    return [p.text for p in document.paragraphs if p.style.name == f"Heading {level}"]


def find(document: Any, startswith: str) -> Any:
    return next(p for p in document.paragraphs if p.text.startswith(startswith))


def after(document: Any, startswith: str, count: int) -> list[str]:
    paragraphs = texts(document)
    index = next(i for i, text in enumerate(paragraphs) if text.startswith(startswith))
    return paragraphs[index + 1 : index + 1 + count]


# --------------------------------------------------------------------------- analysis: content
def test_facts_export_has_the_title_block_notice_and_provenance() -> None:
    run = analysis_run(
        "facts",
        FACTS,
        instructions="Fókuszálj a kötbérre.",
        context_info={"included_passages": 3, "total_passages": 5, "truncated": True},
    )
    document, data = export_run(run)
    assert zipfile.is_zipfile(io.BytesIO(data))
    labels = RESULT_LABELS["hu"]
    assert document.paragraphs[0].style.name == "Title" and document.paragraphs[0].text == "Tények és felek"
    assert texts(document)[1:6] == [
        "Ügy: Építő-Mester Kft. kontra Lakóház Beruházó Zrt.",
        "Ügyszám: KT/2026/0412",
        "Futtatta: Dr. Kovács Anna, 2026. március 2. 10:15",
        "Modell: claude-opus-5-5 · Prompt: analysis_facts@v3",
        "Exportálva: 2026. március 3.",
    ]
    assert f"⚠ {labels.notice}" in texts(document)
    assert "Ehhez a futtatáshoz megadott ügyvédi iránymutatás: Fókuszálj a kötbérre." in texts(document)
    assert (
        "Forrásellenőrzés: 6 állításból 2 forrással alátámasztva, 2 ellenőrizendő, 2 forrás nélkül"
        in texts(document)
    )
    assert find(document, "Részleges elemzés: Az elemzés 3/5 szakaszt vett figyelembe.")
    assert find(document, "A futtatás óta az ügyből törölt dokumentumra hivatkozó állítások: 1.")
    section = document.sections[0]
    assert section.header.paragraphs[0].text == "Kovács & Társai Ügyvédi Iroda"
    assert section.footer.paragraphs[0].text.startswith(f"{labels.notice} · Oldal")
    assert document.styles["Normal"].font.name == "Calibri"
    assert document.styles["Heading 1"].font.name == "Cambria"


def test_facts_export_lists_every_section_with_support_and_sources() -> None:
    document, _ = export_run(analysis_run("facts", FACTS))
    assert headings(document) == [
        "Az ügy összefoglalása",
        "Felek és érintettek",
        "Események időrendje",
        "Releváns összegek",
        "A felek állításai és követelései",
        "Iratok áttekintése",
        "Nyitott kérdések",
    ]
    party = find(document, "Építő-Mester Kft. – felperes")
    assert party.text == "Építő-Mester Kft. – felperes\nAzonosító adatok: Cg. 01-09-123456"
    assert party.runs[0].bold is True
    assert after(document, "Építő-Mester Kft. – felperes", 3) == [
        "✓ Forrással alátámasztva",
        "szerzodes.pdf · 1. oldal – „Építő-Mester Kft.” ✓ ellenőrzött",
        "szerzodes.pdf · 1. oldal – „régi idézet” ⚠ nem ellenőrzött · Dokumentum törölve",
    ]
    assert after(document, "Események időrendje", 6) == [
        "2026. február 10. – Szerződéskötés.",
        "✗ Nincs forrás",
        "2026. április – Átadás.",
        "⚠ Ellenőrizendő idézet",
        "szerzodes.pdf · 1. oldal – „Kitalált” ⚠ nem ellenőrzött",
        "Ismeretlen időpont – Hiánypótlás.",
    ]
    assert "48 500 000 Ft – nettó vállalkozói díj" in texts(document)
    assert after(document, "A felek állításai és követelései", 4) == [
        "A felek előadása – nem megállapított tény.",
        "Meg nem nevezett fél: Kötbért számít be.",
        "⚠ Ellenőrizendő idézet",
        "ismeretlen forrás (S1) – „S99” ⚠ nem ellenőrzött",
    ]
    assert "D1 – vállalkozási szerződés: A felek szerződése." in texts(document)
    question = find(document, "Mikor kézbesítették")
    assert question.style.name == "List Bullet"


def test_issues_export() -> None:
    document, _ = export_run(analysis_run("issues", ISSUES))
    assert document.paragraphs[0].text == "Jogi kérdések"
    assert headings(document) == ["Előzetes jogi értékelés", "Jogi kérdések"]
    assert headings(document, 2) == ["1. Késedelmi kötbér"]
    assert after(document, "1. Késedelmi kötbér", 12) == [
        "Erős pozíció",
        "Jogszerű-e a kötbér beszámítása?",
        "Jogszabályi háttér",
        "Ptk. 6:186. §",
        "A megjelölt jogszabályhelyeket minden esetben ellenőrizze.",
        "Az ügyfél pozícióját erősítő érvek",
        "A határidő módosult.",
        "✓ Forrással alátámasztva",
        "szerzodes.pdf · 1. oldal – „módosult” ✓ ellenőrzött",
        "Lehetséges ellenérvek",
        "Nincs ilyen tétel.",
        "Szükséges bizonyítékok",
    ]
    assert find(document, "Ptk. 6:186. §").style.name == "List Bullet"


def test_evidence_export_sorts_missing_evidence_by_priority() -> None:
    document, _ = export_run(analysis_run("evidence", EVIDENCE))
    assert headings(document) == ["Hiányzó bizonyítékok", "Ellentmondások", "Állítások és bizonyítottságuk"]
    assert after(document, "Hiányzó bizonyítékok", 2) == [
        "Magas prioritás: Átadási jegyzőkönyv",
        "Alacsony prioritás: Építési napló\nMiért szükséges: A késedelemhez.",
    ]
    assert after(document, "Ellentmondások", 1) == ["Az elemzés nem talált ellentmondást az iratok között."]
    assert after(document, "Állítások és bizonyítottságuk", 3) == [
        "A munkát határidőben átadták.\nÉrtékelés: Részben alátámasztott\nHiányosság: Nincs jegyzőkönyv.",
        "✓ Forrással alátámasztva",
        "szerzodes.pdf · 1. oldal – „átadás-átvétel” ✓ ellenőrzött",
    ]


@pytest.mark.parametrize("result", [None, [], {"parties": "x", "timeline": [1, "a"], "review": []}])
def test_a_malformed_or_empty_result_still_exports(result: Any) -> None:
    for step in ("facts", "issues", "evidence"):
        document, _ = export_run(analysis_run(step, result))
        all_text = texts(document)
        assert "Forrásellenőrzés: Az eredmény nem tartalmaz forrással alátámasztandó állítást." in all_text
        if step == "facts":
            assert all_text.count("Az elemzés ebben a részben nem talált adatot.") == 7
        if step == "issues":
            assert "Az elemzés nem azonosított jogi kérdést." in all_text
        if step == "evidence":
            assert "Az elemzés nem értékelt állítást." in all_text


def test_untrusted_text_is_literal_and_xml_safe() -> None:
    hostile = "Szöveg <w:t>gonosz</w:t>]]></x> &amp; {{7*7}} {case} \x01vezérlő\x0b ￾ vége"
    result = {**FACTS, "case_summary": hostile}
    run = analysis_run("facts", result, instructions="{name} <b>x</b>\x00", model="m{model}")
    document, _ = export_run(run)
    summary = after(document, "Az ügy összefoglalása", 1)[0]
    assert summary == "Szöveg <w:t>gonosz</w:t>]]></x> &amp; {{7*7}} {case} vezérlő  vége"
    assert "Ehhez a futtatáshoz megadott ügyvédi iránymutatás: {name} <b>x</b>" in texts(document)
    assert find(document, "Modell: m{model}")


def test_core_properties_carry_no_email_addresses() -> None:
    document, data = export_run(analysis_run("facts", FACTS))
    props = document.core_properties
    assert props.title == "Tények és felek – Építő-Mester Kft. kontra Lakóház Beruházó Zrt."
    assert props.subject == "Építő-Mester Kft. kontra Lakóház Beruházó Zrt."
    assert props.author == props.last_modified_by == "Kovács & Társai Ügyvédi Iroda"
    assert props.comments == RESULT_LABELS["hu"].notice and props.language == "hu-HU"
    assert props.category == "Verdictum – MI-elemzés"
    package = zipfile.ZipFile(io.BytesIO(data))
    core = package.read("docProps/core.xml")
    assert b"@" not in core and b"python-docx" not in core


# --------------------------------------------------------------------------- analysis: languages
def in_firm() -> tuple[Firm, Case]:
    firm = Firm(id=uuid.uuid4(), name="Deshpande & Associates", slug="da", legal_profile="in")
    case = Case(id=uuid.uuid4(), firm_id=firm.id, title="धनादेश प्रकरण", reference_no=None)
    return firm, case


def test_english_export_labels_dates_and_page_labels() -> None:
    firm, case = in_firm()
    result = {
        **FACTS,
        "parties": [
            {**FACTS["parties"][0], "sources": [source("x", filename="01_notice.pdf", label="पृष्ठ 2")]}
        ],
    }
    document, _ = export_run(analysis_run("facts", result), language="en", firm=firm, case=case)
    assert document.paragraphs[0].text == "Facts and parties"
    assert texts(document)[1:6] == [
        "Case: धनादेश प्रकरण",
        "Reference: –",
        "Run by Dr. Kovács Anna, 2 March 2026, 14:45",
        "Model: claude-opus-5-5 · Prompt: analysis_facts@v3",
        "Exported: 3 March 2026",
    ]
    assert "01_notice.pdf · Page 2 – “x” ✓ verified" in texts(document)  # the label in the output language
    assert "10 February 2026 – Szerződéskötés." in texts(document)
    assert "April 2026 – Átadás." in texts(document)
    assert "48 500 000 HUF – nettó vállalkozói díj" in texts(document)
    language = document.styles["Normal"].element.rPr.find(qn("w:lang"))
    assert language.get(qn("w:val")) == "en-IN"


@pytest.mark.parametrize(
    ("language", "title", "supported", "deleted", "bidi"),
    [
        ("hi", "तथ्य और पक्षकार", "✓ स्रोत द्वारा समर्थित", "दस्तावेज़ हटाया गया", "hi-IN"),
        ("mr", "तथ्ये आणि पक्षकार", "✓ स्रोताने समर्थित", "दस्तऐवज हटवला", "mr-IN"),
    ],
)
def test_devanagari_exports(language: str, title: str, supported: str, deleted: str, bidi: str) -> None:
    firm, case = in_firm()
    document, _ = export_run(analysis_run("facts", FACTS), language=language, firm=firm, case=case)
    assert document.paragraphs[0].text == title
    assert supported in texts(document)
    assert any(text.endswith(f"· {deleted}") for text in texts(document))
    assert not any("1. oldal" in text for text in texts(document))  # page labels in the output language
    assert any(text.startswith("szerzodes.pdf · पृष्ठ 1 – ") for text in texts(document))
    assert document.core_properties.language == bidi
    assert RESULT_LABELS[language].notice in document.sections[0].footer.paragraphs[0].text


def test_an_unknown_language_falls_back_to_english() -> None:
    document, _ = export_run(analysis_run("facts", FACTS), language="xx")
    assert document.paragraphs[0].text == "Facts and parties"


def test_event_dates_and_times() -> None:
    assert event_date("2026-07-14", "day", "hu") == "2026. július 14."
    assert event_date("2026-07-14", "day", "en") == "14 July 2026"
    assert event_date("2026-07", "month", "hu") == "2026. július"
    assert event_date("2026-07-14", "month", "mr") == "जुलै 2026"
    assert event_date("2026-07-14", "year", "en") == "2026"
    assert event_date("2026-02-31", "day", "en") == "2026-02-31"
    assert event_date("2026 nyara", "day", "hu") == "2026 nyara"
    assert event_date("", "unknown", "hu") is None
    assert event_date("valamikor", "unknown", "hu") == "valamikor"
    hu, india = hu_firm(), in_firm()[0]
    assert local_datetime(hu, RUN_AT, "hu") == "2026. március 2. 10:15"
    assert local_datetime(india, RUN_AT, "hi") == "2 मार्च 2026, 14:45"
    assert local_datetime(hu, RUN_AT.replace(tzinfo=None), "en") == "2 March 2026, 10:15"  # naive = UTC


def test_file_names() -> None:
    header = analysis_disposition("Építő-Mester Kft. kontra Lakóház Zrt.", "facts", "hu")
    assert header.startswith(
        'attachment; filename="Epito-Mester_Kft._kontra_Lakohaz_Zrt_Tenyek_es_felek.docx"; '
    )
    assert header.endswith("%20Zrt_T%C3%A9nyek%20%C3%A9s%20felek.docx")
    assert header.isascii()
    devanagari = analysis_disposition("धनादेश प्रकरण", "issues", "hi")
    assert devanagari.startswith("attachment; filename=\"legal_issues.docx\"; filename*=UTF-8''")
    unsafe = qa_disposition("../../etc\r\nSet-Cookie: x=1", "en")
    assert unsafe.startswith('attachment; filename="etc_Set-Cookie_x_1_Questions_and_answers.docx"')
    assert "\r" not in unsafe and "\n" not in unsafe and unsafe.isascii()
    assert qa_disposition("", "mr").startswith('attachment; filename="questions_and_answers.docx"')


# --------------------------------------------------------------------------- Q&A: content
def citation(label: str = "1. oldal", *, document_id: str = KEPT, chunk: str = "c1", text: str = "x"):
    return {
        "chunk_id": chunk,
        "document_id": document_id,
        "filename": "szerzodes.pdf",
        "page_no": 1,
        "label": label,
        "cited_text": text,
    }


def exchange(question: str, blocks: list[dict[str, Any]], *, minutes: int = 0, **fields: Any) -> QAExchange:
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "question": question,
        "answer": {"blocks": blocks, "context_info": None},
        "has_uncited_content": False,
        "created_at": RUN_AT + timedelta(minutes=minutes),
        "created_by_id": uuid.uuid4(),
        "model": "claude-opus-5-5",
    }
    values.update(fields)
    return QAExchange(**values)


def export_qa(
    exchanges: list[QAExchange], *, language: str = "hu", askers: dict[uuid.UUID, str] | None = None
):
    firm = hu_firm()
    data = build_qa_docx(
        exchanges=exchanges,
        case=hu_case(firm),
        firm=firm,
        askers=askers or {},
        language=language,
        document_ids={KEPT},
        exported_at=EXPORTED_AT,
    )
    return load_docx(io.BytesIO(data)), data


def test_qa_export_lists_the_exchanges_with_numbered_sources() -> None:
    first = exchange(
        "Mennyi a késedelmi kötbér?",
        [
            {
                "text": "A kötbér napi 0,5%",
                "citations": [citation(chunk="a"), citation(chunk="b", document_id=GONE)],
            },
            {"text": ", a díj 48 500 000 Ft.\n\n", "citations": [citation(chunk="a")]},
            {"text": "Új bekezdés.", "citations": []},
        ],
    )
    second = exchange("Ki a felperes?", [{"text": "", "citations": []}], minutes=5, model=None)
    asker = uuid.uuid4()
    first.created_by_id = asker
    document, _ = export_qa([first, second], askers={asker: "Dr. Kovács Anna"})
    assert document.paragraphs[0].text == "Kérdések és válaszok"
    assert texts(document)[1:4] == [
        "Ügy: Építő-Mester Kft. kontra Lakóház Beruházó Zrt.",
        "Ügyszám: KT/2026/0412",
        "Exportálva: 2026. március 3.",
    ]
    assert headings(document) == ["1. kérdés", "2. kérdés"]
    assert after(document, "1. kérdés", 9) == [
        "Dr. Kovács Anna, 2026. március 2. 10:15",
        "Mennyi a késedelmi kötbér?",
        "Válasz",
        "A kötbér napi 0,5%[1][2], a díj 48 500 000 Ft.[1]",
        "Új bekezdés.",
        "Források",
        "1. szerzodes.pdf · 1. oldal",
        "2. szerzodes.pdf · 1. oldal · Dokumentum törölve",
        "Modell: claude-opus-5-5",
    ]
    answer = find(document, "A kötbér napi")
    assert [r.text for r in answer.runs if r.font.superscript] == ["[1]", "[2]", "[1]"]
    assert after(document, "2. kérdés", 4) == [
        "Ismeretlen felhasználó, 2026. március 2. 10:20",
        "Ki a felperes?",
        "Válasz",
        "A válasz nem tartalmaz szöveget.",
    ]
    assert find(document, "Mennyi a késedelmi").runs[0].bold is True


def test_uncited_parts_are_underlined_with_dots_and_noticed() -> None:
    flagged = exchange(
        "Mi a határidő?",
        [],
        has_uncited_content=True,
        answer={
            "blocks": [
                {"text": "A határidő 2026. május 31.", "citations": []},
                {"text": " Igazolt.", "citations": [citation()]},
            ],
            "context_info": {"included_passages": 4, "total_passages": 9, "truncated": True,
                             "estimated_tokens": 100},
        },
    )  # fmt: skip
    document, _ = export_qa([flagged])
    answer = find(document, "A határidő 2026.")
    underlined = [r.text for r in answer.runs if r.font.underline == WD_UNDERLINE.DOTTED]
    assert underlined == ["A határidő 2026. május 31."]
    assert "⚠ A válasz egyes részei nem hivatkoznak forrásra — ellenőrizze." in texts(document)
    assert "A forrásmegjelölés nélküli részeket pontozott aláhúzás jelöli." in texts(document)
    assert find(document, "A válasz az ügy 9 iratszakaszából 4 szakasz alapján készült")
    unflagged, _ = export_qa([exchange("Mi?", [{"text": "Szöveg.", "citations": []}])])
    assert all(r.font.underline is None for r in find(unflagged, "Szöveg.").runs)


def test_an_empty_case_exports_the_no_questions_text() -> None:
    document, _ = export_qa([], language="en")
    assert document.paragraphs[0].text == "Questions and answers"
    assert "No questions have been asked in this case yet" in texts(document)
    assert (
        document.core_properties.title
        == "Questions and answers – Építő-Mester Kft. kontra Lakóház Beruházó Zrt."
    )


def test_qa_in_marathi_renders_page_labels_in_marathi() -> None:
    marathi = exchange("धनादेश केव्हा परत आला?", [{"text": "५ मे रोजी.", "citations": [citation("Page 1")]}])
    document, _ = export_qa([marathi], language="mr")
    assert headings(document) == ["प्रश्न 1"]
    assert "1. szerzodes.pdf · पृष्ठ 1" in texts(document)
    assert "५ मे रोजी.[1]" in texts(document)


def test_citations_are_numbered_as_on_the_screen() -> None:
    blocks = [
        {"text": "a", "citations": [citation(chunk="x"), citation(chunk="y"), citation(chunk="x")]},
        {"text": "b", "citations": [citation(chunk="y"), citation(chunk="x", text="other")]},
        {"text": "c", "citations": "malformed"},
    ]
    per_block, sources = number_citations(blocks)
    assert [[c.number for c in block] for block in per_block] == [[1, 2], [2, 3], []]
    assert [s.number for s in sources] == [1, 2, 3]
    assert sources[2].citation["cited_text"] == "other"


# --------------------------------------------------------------------------- texts
def _bundle(language: str, namespace: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((LOCALES / language / f"{namespace}.json").read_text(encoding="utf-8"))
    return data


def _python_format(text: str) -> str:
    return re.sub(r"\{\{(\w+)\}\}", r"{\1}", text)


@pytest.mark.parametrize("language", ["hu", "en", "hi", "mr"])
def test_the_texts_are_the_interface_texts(language: str) -> None:
    analysis, qa, common = (_bundle(language, ns) for ns in ("analysis", "qa", "common"))
    facts, issues, evidence, review = (
        analysis["facts"],
        analysis["issues"],
        analysis["evidence"],
        analysis["review"],
    )
    labels = RESULT_LABELS[language]
    expected = {
        "notice": analysis["disclaimer"],
        "unknown_user": qa["unknown_user"],
        "run_by": analysis["footer"]["run_by"],
        "model": analysis["footer"]["model"],
        "prompt": analysis["footer"]["prompt"],
        "guidance": analysis["instructions_used"],
        "review": f"{review['title']}: {review['summary']}",
        "review_empty": f"{review['title']}: {review['empty']}",
        "truncated": f"{review['truncated_title']}: {review['truncated']} {review['truncated_hint']}",
        "deleted_sources": review["deleted_sources"],
        "support": {key: common["support"][key] for key in ("supported", "unverified", "no_source")},
        "deleted": common["source"]["deleted_badge"],
        "analysis_title": analysis["title"],
        "steps": {key: re.sub(r"^\d+\. ", "", value["label"]) for key, value in analysis["steps"].items()},
        "none": facts["none"],
        **{name: facts[name] for name in ("summary", "parties", "party_details", "timeline", "unknown_date")},
        **{
            name: facts[name]
            for name in ("amounts", "currency_huf", "claims", "claims_hint", "unknown_claimant")
        },
        "documents": facts["documents"],
        "open_questions": facts["open_questions"],
        "overall": issues["overall"],
        "issues": issues["list"],
        "strength": issues["strength"],
        **{name: issues[name] for name in ("legal_basis", "legal_basis_hint", "supporting", "counter")},
        "evidence_needed": issues["evidence_needed"],
        "issues_none": issues["none"],
        "issues_empty": issues["empty"],
        **{
            name: evidence[name]
            for name in ("missing", "why_needed", "priority", "no_missing", "contradictions")
        },
        **{name: evidence[name] for name in ("no_contradictions", "items", "gap", "recommended", "statuses")},
        "assessment": evidence["status"],
        "no_items": evidence["no_items"],
        "qa_title": qa["title"],
        "answer": qa["answer_label"],
        "sources": qa["sources"],
        "source_line": qa["source_line"],
        "no_answer": qa["no_answer_text"],
        "uncited_notice": qa["uncited_notice"],
        "uncited_legend": qa["uncited_legend"],
        "qa_truncated": qa["truncated"],
        "no_questions": qa["empty"]["title"],
    }
    assert qa["disclaimer"] == analysis["disclaimer"]
    for name, value in expected.items():
        actual = getattr(labels, name)
        if isinstance(value, dict):
            assert dict(actual) == {key: _python_format(text) for key, text in value.items()}, name
        else:
            assert actual == _python_format(value), name
    assert {field.name for field in fields(labels)} - set(expected) == {"question"}


def test_marathi_and_hindi_sentence_ends() -> None:
    for language, stop in (("mr", "."), ("hi", "।")):
        labels = RESULT_LABELS[language]
        for name in (
            "notice",
            "none",
            "issues_empty",
            "no_missing",
            "no_items",
            "no_answer",
            "uncited_legend",
        ):
            assert str(getattr(labels, name)).endswith(stop), (language, name)
    assert not [value for value in vars(RESULT_LABELS["mr"]).values() if "।" in str(value)]
    assert EXPORT_LABELS["mr"].language_tag == "en-IN"


# --------------------------------------------------------------------------- API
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
    document: Document


@pytest.fixture
def world(db: Session) -> World:
    firm = make_firm(db)
    owner = make_user(db, firm, full_name="Dr. Tulajdonos Tamás")
    editor = make_user(db, firm, role="assistant")
    viewer = make_user(db, firm)
    outsider = make_user(db, firm)
    admin = make_user(db, firm, role="admin")
    stranger = make_user(db, make_firm(db))
    case = make_case(
        db, firm, owner, members={editor: "editor", viewer: "viewer"}, title="Teszt ügy", reference_no="KT/1"
    )
    document = make_document(db, case, owner, pages=[CONTRACT])
    return World(firm, owner, editor, viewer, outsider, admin, stranger, case, document)


@pytest.fixture
def as_user(make_client: Callable[..., ApiClient]) -> Callable[[User], ApiClient]:
    def factory(user: User) -> ApiClient:
        client = make_client()
        login(client, user)
        return client

    return factory


def stored_run(db: Session, world: World, *, status: str = "succeeded", result: Any = None) -> AnalysisRun:
    chunk = db.scalars(select(Chunk).where(Chunk.document_id == world.document.id)).first()
    assert chunk is not None
    cited = {
        "ref": "S1",
        "quote": "48 500 000 Ft",
        "verified": True,
        "score": 100.0,
        "chunk_id": str(chunk.id),
        "document_id": str(world.document.id),
        "filename": world.document.filename,
        "page_no": 1,
        "label": "1. oldal",
    }
    default = {
        **FACTS,
        "amounts": [{**FACTS["amounts"][0], "sources": [cited]}],
        "parties": [],
        "claims": [],
        "timeline": [],
    }
    run = AnalysisRun(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        case_id=world.case.id,
        step="facts",
        status=status,
        result=(result if result is not None else default) if status == "succeeded" else None,
        model="demo-offline" if status == "succeeded" else None,
        prompt_version="analysis_facts@v3" if status == "succeeded" else None,
        created_by_id=world.owner.id,
        created_at=utcnow(),
        completed_at=utcnow() if status in ("succeeded", "failed") else None,
    )
    db.add(run)
    db.commit()
    return run


def test_analysis_export_permission_matrix(
    db: Session, world: World, as_user: Callable[[User], ApiClient]
) -> None:
    run = stored_run(db, world)
    path = f"/api/analyses/{run.id}/export.docx"
    for user in (world.owner, world.editor, world.viewer):
        response = as_user(user).get(path)
        assert response.status_code == 200, (user.full_name, response.text)
        assert response.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        assert response.headers["x-content-type-options"] == "nosniff"
    for user in (world.outsider, world.admin, world.stranger):
        response = as_user(user).get(path)
        assert response.status_code == 404, (user.role, response.text)
        assert response.json()["error"]["code"] == "not_found"
    assert as_user(world.owner).get(f"/api/analyses/{uuid.uuid4()}/export.docx").status_code == 404
    db.expire_all()
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "analysis.exported")).all()
    assert len(events) == 3
    assert {event.actor_user_id for event in events} == {world.owner.id, world.editor.id, world.viewer.id}


def test_analysis_export_content_audit_and_file_name(
    db: Session, world: World, as_user: Callable[[User], ApiClient]
) -> None:
    run = stored_run(db, world)
    response = as_user(world.viewer).get(f"/api/analyses/{run.id}/export.docx")
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith(
        "attachment; filename=\"Teszt_ugy_Tenyek_es_felek.docx\"; filename*=UTF-8''Teszt%20%C3%BCgy_"
    )
    document = load_docx(io.BytesIO(response.content))
    assert document.paragraphs[0].text == "Tények és felek"
    assert "Futtatta: Dr. Tulajdonos Tamás" in texts(document)[3]
    assert "szerzodes.pdf · 1. oldal – „48 500 000 Ft” ✓ ellenőrzött" in texts(document)
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "analysis.exported"))
    assert event is not None and event.target_type == "analysis_run" and event.target_id == str(run.id)
    assert event.case_id == world.case.id
    assert event.details == {"step": "facts", "format": "docx", "bytes": len(response.content)}


@pytest.mark.parametrize("status", ["queued", "running", "failed"])
def test_only_a_succeeded_run_is_exported(
    db: Session, world: World, as_user: Callable[[User], ApiClient], status: str
) -> None:
    run = stored_run(db, world, status=status)
    response = as_user(world.owner).get(f"/api/analyses/{run.id}/export.docx")
    assert response.status_code == 409 and response.json()["error"]["code"] == "analysis_not_succeeded"
    # A non-member still learns nothing about the run.
    assert as_user(world.admin).get(f"/api/analyses/{run.id}/export.docx").status_code == 404
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "analysis.exported")) is None


def test_a_source_of_a_deleted_document_is_marked(
    db: Session, world: World, as_user: Callable[[User], ApiClient]
) -> None:
    run = stored_run(db, world)
    delete_document(db, document=world.document, actor=world.owner)
    db.commit()
    response = as_user(world.owner).get(f"/api/analyses/{run.id}/export.docx")
    assert response.status_code == 200
    document = load_docx(io.BytesIO(response.content))
    line = "szerzodes.pdf · 1. oldal – „48 500 000 Ft” ✓ ellenőrzött · Dokumentum törölve"
    assert line in texts(document)
    assert find(document, "A futtatás óta az ügyből törölt dokumentumra hivatkozó állítások: 1.")


def test_a_demo_run_exports_end_to_end(
    app: FastAPI, db: Session, world: World, as_user: Callable[[User], ApiClient]
) -> None:
    client = as_user(world.editor)
    created = client.post(f"/api/cases/{world.case.id}/analyses", json={"step": "facts"})
    assert created.status_code == 202
    assert run_jobs(app) == 1
    response = client.get(f"/api/analyses/{created.json()['id']}/export.docx")
    assert response.status_code == 200
    document = load_docx(io.BytesIO(response.content))
    assert headings(document)[:2] == ["Az ügy összefoglalása", "Felek és érintettek"]
    assert any(text.startswith("✓ Forrással alátámasztva") for text in texts(document))


def test_an_india_case_is_exported_in_the_case_language(
    db: Session, as_user: Callable[[User], ApiClient]
) -> None:
    firm = make_firm(db, legal_profile="in")
    owner = make_user(db, firm)
    case = make_case(db, firm, owner, content_language="hi", title="धनादेश प्रकरण")
    doc = make_document(db, case, owner, pages=["चेक लौटाया गया।"], content_language="hi")
    world = World(firm, owner, owner, owner, owner, owner, owner, case, doc)
    run = stored_run(db, world, result={"case_summary": "सारांश।", "review": {}})
    response = as_user(owner).get(f"/api/analyses/{run.id}/export.docx")
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith('attachment; filename="facts.docx"; filename*=')
    document = load_docx(io.BytesIO(response.content))
    assert document.paragraphs[0].text == "तथ्य और पक्षकार"
    assert headings(document)[0] == "मामले का सारांश"
    qa = as_user(owner).get(f"/api/cases/{case.id}/qa/export.docx")
    assert load_docx(io.BytesIO(qa.content)).paragraphs[0].text == "प्रश्न और उत्तर"


def stored_exchange(db: Session, world: World, question: str, *, minutes: int, user: User) -> QAExchange:
    chunk = db.scalars(select(Chunk).where(Chunk.document_id == world.document.id)).first()
    assert chunk is not None
    row = QAExchange(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        case_id=world.case.id,
        question=question,
        answer={
            "blocks": [
                {
                    "text": f"Válasz erre: {question}",
                    "citations": [
                        {
                            "chunk_id": str(chunk.id),
                            "document_id": str(world.document.id),
                            "filename": world.document.filename,
                            "page_no": 1,
                            "label": "1. oldal",
                            "cited_text": chunk.text,
                        }
                    ],
                }
            ],
            "context_info": None,
        },
        has_uncited_content=False,
        model="demo-offline",
        created_by_id=user.id,
        created_at=utcnow() - timedelta(hours=1) + timedelta(minutes=minutes),
    )
    db.add(row)
    db.commit()
    return row


def test_qa_export_permission_matrix_order_and_audit(
    db: Session, world: World, as_user: Callable[[User], ApiClient]
) -> None:
    stored_exchange(db, world, "Második kérdés?", minutes=10, user=world.editor)
    stored_exchange(db, world, "Első kérdés?", minutes=1, user=world.owner)
    path = f"/api/cases/{world.case.id}/qa/export.docx"
    for user in (world.owner, world.editor, world.viewer):
        response = as_user(user).get(path)
        assert response.status_code == 200, (user.full_name, response.text)
    for user in (world.outsider, world.admin, world.stranger):
        response = as_user(user).get(path)
        assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"
    assert as_user(world.owner).get(f"/api/cases/{uuid.uuid4()}/qa/export.docx").status_code == 404

    response = as_user(world.viewer).get(path)
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="Teszt_ugy_Kerdesek_es_valaszok.docx"'
    )
    document = load_docx(io.BytesIO(response.content))
    assert headings(document) == ["1. kérdés", "2. kérdés"]
    assert after(document, "1. kérdés", 2)[1] == "Első kérdés?"
    assert after(document, "2. kérdés", 2)[1] == "Második kérdés?"
    assert after(document, "1. kérdés", 1)[0].startswith("Dr. Tulajdonos Tamás, ")
    assert "1. szerzodes.pdf · 1. oldal" in texts(document)
    db.expire_all()
    events = db.scalars(
        select(AuditEvent).where(AuditEvent.action == "qa.exported").order_by(AuditEvent.created_at)
    ).all()
    assert len(events) == 4
    assert {event.target_type for event in events} == {"case"}
    assert events[-1].details == {"exchanges": 2, "format": "docx", "bytes": len(response.content)}


def test_qa_export_of_a_case_without_questions(world: World, as_user: Callable[[User], ApiClient]) -> None:
    response = as_user(world.viewer).get(f"/api/cases/{world.case.id}/qa/export.docx")
    assert response.status_code == 200
    document = load_docx(io.BytesIO(response.content))
    assert "Még nem tettek fel kérdést ebben az ügyben" in texts(document)

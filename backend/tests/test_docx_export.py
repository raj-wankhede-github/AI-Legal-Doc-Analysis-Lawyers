"""DOCX export: layout, notice, headings, citation markers, sources list, review comments and highlighting,
placeholder styling, core properties without e-mail addresses, untrusted text and download file names, and the
export of English, Hindi and Marathi drafts (labels, Word language, fonts, dates, page labels, starter
notice)."""

from __future__ import annotations

import io
import uuid
import zipfile
from datetime import UTC, datetime
from typing import Any

import pytest
from docx import Document as load_docx
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml.ns import qn
from docx.shared import Mm, RGBColor

from verdictum.models import Case, Draft, DraftVersion, Firm
from verdictum.services.docx_export import (
    COMMENT_AUTHOR,
    EXPORT_LABELS,
    NOTICE,
    build_docx,
    content_disposition,
    display_label,
    export_filenames,
    export_language,
    review_reasons,
    xml_safe,
)
from verdictum.services.drafting import build_content

CHUNK = str(uuid.uuid4())
OTHER_CHUNK = str(uuid.uuid4())


def source(quote: str, *, verified: bool = True, chunk: str | None = CHUNK) -> dict[str, Any]:
    return {
        "ref": "S1",
        "quote": quote,
        "verified": verified,
        "score": 100.0 if verified else 40.0,
        "chunk_id": chunk,
        "document_id": str(uuid.uuid4()),
        "filename": "szerzodes.pdf",
        "page_no": 1,
        "label": "1. oldal",
    }


def paragraph(
    pid: str, text: str, *, sources=(), support="supported", needs_review=False, note=None, edited=False
):
    return {
        "id": pid,
        "text": text,
        "sources": list(sources),
        "support": support,
        "needs_review": needs_review,
        "review_note": note,
        "edited": edited,
    }


SECTIONS = [
    {
        "key": "fejlec",
        "title": "Fejléc",
        "kind": "fixed",
        "paragraphs": [
            paragraph(
                "p-00000001", "Kovács & Társai Ügyvédi Iroda\nÜgyszám: KT/2026/0412", support="no_source"
            ),
            paragraph(
                "p-00000002",
                "{{7*7}} marad",
                support="no_source",
                needs_review=True,
                note="Ismeretlen helyőrző a sablonban: {{7*7}}",
            ),
        ],
    },
    {
        "key": "tenyek",
        "title": "Tények",
        "kind": "ai",
        "paragraphs": [
            paragraph(
                "p-00000003",
                "A bíróság: [[HIÁNYZÓ: az eljáró bíróság megnevezése]] részére.",
                sources=[
                    source("A végszámla összege 43 116 500 Ft."),
                    source("A végszámla összege 43 116 500 Ft."),
                ],
                needs_review=True,
                note="Hiányzó adatot tartalmaz.",
            ),
            paragraph(
                "p-00000004",
                "A végszámla összege 43 116 500 Ft.",
                sources=[source("A végszámla összege 43 116 500 Ft.")],
            ),
            paragraph(
                "p-00000005",
                "A felek 9 000 000 Ft díjban állapodtak meg.",
                sources=[source("Kitalált idézet", verified=False, chunk=OTHER_CHUNK)],
                support="unverified",
            ),
            paragraph("p-00000006", "Jogi érvelés forrás nélkül.", support="no_source", edited=True),
            paragraph(
                "p-00000007",
                "Szöveg <w:t>gonosz</w:t>]]></x> &amp; \x01vezérlő\x0b karakter ￾ vége",
                sources=[source("A végszámla összege 43 116 500 Ft.")],
            ),
        ],
    },
]


@pytest.fixture
def exported() -> tuple[Any, bytes]:
    firm = Firm(id=uuid.uuid4(), name="Kovács & Társai Ügyvédi Iroda", slug="kt")
    case = Case(
        id=uuid.uuid4(),
        firm_id=firm.id,
        title="Építő-Mester Kft. kontra Lakóház Beruházó Zrt.",
        reference_no="KT/2026/0412",
        case_type="gazdasagi",
        procedural_stage="elsofoku",
        created_by_id=uuid.uuid4(),
    )
    draft = Draft(id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, title="Keresetlevél – tervezet")
    content = build_content(
        [dict(s) for s in SECTIONS],
        context={"included_passages": 3, "total_passages": 3, "truncated": False},
        generation=None,
    )
    content["missing_information"] = ["az eljáró bíróság megnevezése"]
    version = DraftVersion(
        id=uuid.uuid4(), draft_id=draft.id, version_no=2, source="manual_edit", content=content
    )
    data = build_docx(
        draft=draft, version=version, case=case, firm=firm, exported_at=datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
    )
    return load_docx(io.BytesIO(data)), data


def body_paragraphs(document: Any) -> list[Any]:
    return list(document.paragraphs)


def find(document: Any, startswith: str) -> Any:
    return next(p for p in document.paragraphs if p.text.startswith(startswith))


def test_layout_title_block_and_notice(exported):
    document, data = exported
    assert zipfile.is_zipfile(io.BytesIO(data))
    section = document.sections[0]
    assert abs(section.page_width - Mm(210)) < Mm(1) and abs(section.page_height - Mm(297)) < Mm(1)
    assert document.styles["Normal"].font.name == "Calibri"
    assert document.styles["Heading 1"].font.name == "Cambria"
    first = document.paragraphs[0]
    assert first.style.name == "Title" and first.text == "Keresetlevél – tervezet"
    texts = [p.text for p in document.paragraphs]
    assert "Ügy: Építő-Mester Kft. kontra Lakóház Beruházó Zrt." in texts
    assert "Ügyszám: KT/2026/0412" in texts
    assert "Verzió: v2 (kézi szerkesztés) · Exportálva: 2026. március 2." in texts
    assert f"⚠ {NOTICE}" in texts
    assert section.header.paragraphs[0].text == "Kovács & Társai Ügyvédi Iroda"
    assert NOTICE in section.footer.paragraphs[0].text
    package = zipfile.ZipFile(io.BytesIO(data))
    footers = [package.read(name) for name in package.namelist() if name.startswith("word/footer")]
    assert any(b'w:instr="PAGE"' in xml for xml in footers)


def test_sections_are_headings_and_line_breaks_are_kept(exported):
    document, _ = exported
    headings = [p.text for p in document.paragraphs if p.style.name == "Heading 1"]
    assert headings == ["Fejléc", "Tények", "Hiányzó adatok", "Források"]
    header = find(document, "Kovács & Társai Ügyvédi Iroda")
    assert header.text == "Kovács & Társai Ügyvédi Iroda\nÜgyszám: KT/2026/0412"
    assert find(document, "az eljáró bíróság megnevezése").style.name == "List Bullet"


def test_citation_markers_and_sources_list(exported):
    document, _ = exported
    first = find(document, "A bíróság:")
    markers = [r.text for r in first.runs if r.font.superscript]
    assert markers == ["[1]"]  # the same chunk + quote is cited once
    reused = find(document, "A végszámla összege")
    assert [r.text for r in reused.runs if r.font.superscript] == ["[1]"]
    unverified = find(document, "A felek 9 000 000")
    assert [r.text for r in unverified.runs if r.font.superscript] == ["[2]"]
    sources = [p.text for p in document.paragraphs if p.text.startswith("[")]
    assert sources == [
        "[1] szerzodes.pdf, 1. oldal – „A végszámla összege 43 116 500 Ft.” ✓ ellenőrzött",
        "[2] szerzodes.pdf, 1. oldal – „Kitalált idézet” ⚠ nem ellenőrzött",
    ]


def test_flagged_paragraphs_are_highlighted_and_commented(exported):
    document, _ = exported
    comments = list(document.comments)
    assert len(comments) == 4  # fixed with unknown placeholder, marker, unverified, no source
    assert {c.author for c in comments} == {COMMENT_AUTHOR}
    texts = [c.text for c in comments]
    assert any("Ismeretlen helyőrző" in t for t in texts)
    assert any("Felülvizsgálandó: Hiányzó adatot tartalmaz." in t for t in texts)
    assert any("nem ellenőrizhető" in t for t in texts)
    assert any("nem tartozik ellenőrzött forrás" in t and "Kézzel szerkesztett" in t for t in texts)

    for start in ("A bíróság:", "A felek 9 000 000", "Jogi érvelés", "{{7*7}} marad"):
        runs = [r for r in find(document, start).runs if r.text and not r.font.superscript]
        assert runs and all(r.font.highlight_color == WD_COLOR_INDEX.YELLOW for r in runs), start
    for start in ("A végszámla összege", "Kovács & Társai Ügyvédi Iroda"):
        assert all(r.font.highlight_color is None for r in find(document, start).runs), start


def test_missing_markers_are_bold_red(exported):
    document, _ = exported
    marker = next(r for r in find(document, "A bíróság:").runs if r.text.startswith("[[HIÁNYZÓ"))
    assert marker.text == "[[HIÁNYZÓ: az eljáró bíróság megnevezése]]"
    assert marker.bold is True and marker.font.color.rgb == RGBColor(0xC0, 0x00, 0x00)


def test_untrusted_text_is_literal_and_xml_safe(exported):
    document, _ = exported
    text = find(document, "Szöveg").text
    assert text.startswith("Szöveg <w:t>gonosz</w:t>]]></x> &amp; vezérlő karakter")
    assert "\x01" not in text and "\x0b" not in text and "￾" not in text


def test_core_properties_carry_no_email_addresses(exported):
    document, data = exported
    props = document.core_properties
    assert props.title == "Keresetlevél – tervezet"
    assert props.author == "Kovács & Társai Ügyvédi Iroda"
    assert props.last_modified_by == "Kovács & Társai Ügyvédi Iroda"
    assert props.subject == "Építő-Mester Kft. kontra Lakóház Beruházó Zrt."
    assert props.comments == NOTICE and props.language == "hu-HU" and props.revision == 2
    values = [
        props.title,
        props.subject,
        props.author,
        props.last_modified_by,
        props.comments,
        props.keywords,
        props.category,
        props.identifier,
        props.content_status,
        props.version,
    ]
    assert not any("@" in (value or "") for value in values)
    package = zipfile.ZipFile(io.BytesIO(data))
    assert b"@" not in package.read("docProps/core.xml")
    assert b"python-docx" not in package.read("docProps/core.xml")


def test_empty_version_still_exports():
    firm = Firm(id=uuid.uuid4(), name="Iroda", slug="iroda")
    case = Case(id=uuid.uuid4(), title="Ügy", case_type="polgari", procedural_stage="elsofoku")
    draft = Draft(id=uuid.uuid4(), title="Üres")
    version = DraftVersion(version_no=1, source="ai_generate", content={})
    document = load_docx(
        io.BytesIO(
            build_docx(draft=draft, version=version, case=case, firm=firm, exported_at=datetime.now(UTC))
        )
    )
    texts = [p.text for p in document.paragraphs]
    assert "Ügyszám: –" in texts and "A tervezet nem hivatkozik a dokumentumokra." in texts


def test_review_reasons():
    assert review_reasons("fixed", {"needs_review": False, "support": "no_source"}) == []
    assert review_reasons("ai", {"needs_review": True, "review_note": None, "support": "supported"}) == [
        "Felülvizsgálandó bekezdés."
    ]
    assert xml_safe("a\x00b\r\nc\x1f") == "ab\nc"


@pytest.mark.parametrize(
    ("title", "ascii_name", "utf8_name"),
    [
        (
            "Fizetési felszólítás: „EM/2026” <v>",
            "Fizetesi_felszolitas_EM_2026_v_v3.docx",
            "Fizetési felszólítás „EM 2026” v_v3.docx",
        ),
        ("Keresetlevél", "Keresetlevel_v3.docx", "Keresetlevél_v3.docx"),
        ("...", "tervezet_v3.docx", "tervezet_v3.docx"),
        ("../../etc/passwd", "etc_passwd_v3.docx", "etc passwd_v3.docx"),
        ("Ügy\r\nSet-Cookie: x=1", "Ugy_Set-Cookie_x_1_v3.docx", "Ügy Set-Cookie x=1_v3.docx"),
        ("őűŐŰ", "ouOU_v3.docx", "őűŐŰ_v3.docx"),
    ],
)
def test_export_filenames(title, ascii_name, utf8_name):
    assert export_filenames(title, 3) == (ascii_name, utf8_name)
    header = content_disposition(title, 3)
    assert header.startswith(f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''")
    assert "\r" not in header and "\n" not in header
    assert header.isascii()


def test_long_titles_are_truncated():
    ascii_name, utf8_name = export_filenames("é" * 500, 12)
    assert ascii_name == "e" * 120 + "_v12.docx"
    assert utf8_name == "é" * 120 + "_v12.docx"


# --------------------------------------------------------------------------- languages (design D18)
REPLY_MR = "04_reply_notice_mr.docx"
NOTICE_EN = "01_legal_notice_s138_en.pdf"
# 20:00 UTC on 1 March is already 2 March in India (and still 1 March in Budapest).
EVENING_UTC = datetime(2026, 3, 1, 20, 0, tzinfo=UTC)


def in_source(quote: str, *, filename: str, label: str, chunk: str) -> dict[str, Any]:
    return {**source(quote, chunk=chunk), "filename": filename, "label": label}


def india_sections(marker: str) -> list[dict[str, Any]]:
    return [
        {
            "key": "heading",
            "title": "Heading",
            "kind": "fixed",
            "paragraphs": [
                paragraph(
                    "p-00000011",
                    f"To,\nVikram Kulkarni\n{marker}",
                    support="no_source",
                    needs_review=True,
                    note="Contains missing information.",
                )
            ],
        },
        {
            "key": "transaction",
            "title": "Transaction",
            "kind": "ai",
            "paragraphs": [
                paragraph(
                    "p-00000012",
                    "Cheque No. 004512 for ₹ 4,50,000/- was returned unpaid; the reply calls it a security "
                    "cheque.",
                    sources=[
                        in_source(
                            "धनादेश क्र. ००४५१२ बाबत उत्तर", filename=REPLY_MR, label="पृष्ठ 1", chunk=CHUNK
                        ),
                        in_source("Cheque No. 004512", filename=NOTICE_EN, label="Page 2", chunk=OTHER_CHUNK),
                    ],
                ),
                paragraph("p-00000013", "No source here.", support="no_source", edited=True),
            ],
        },
    ]


def export_india(language: str, *, starter: bool = True, marker: str = "[[MISSING: postal address]]") -> Any:
    firm = Firm(
        id=uuid.uuid4(), name="Deshpande & Associates, Advocates (fictional)", slug="da", legal_profile="in"
    )
    case = Case(
        id=uuid.uuid4(),
        firm_id=firm.id,
        title="Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)",
        reference_no="DA/2026/0138",
        case_type="cheque_dishonour",
        procedural_stage="pre_litigation",
        created_by_id=uuid.uuid4(),
    )
    draft = Draft(id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, title="Legal notice – s.138")
    generation: dict[str, Any] = {
        "model": "demo-offline",
        "prompt_version": "draft_section_in@2026-10-20.1",
        "template_version": 1,
        "output_language": language,
    }
    if starter:
        generation["starter_template"] = True
    content = build_content(india_sections(marker), context=None, generation=generation)
    version = DraftVersion(
        id=uuid.uuid4(), draft_id=draft.id, version_no=1, source="ai_generate", content=content
    )
    data = build_docx(draft=draft, version=version, case=case, firm=firm, exported_at=EVENING_UTC)
    return load_docx(io.BytesIO(data)), data


def style_language(document: Any, name: str = "Normal") -> dict[str, str | None]:
    """``w:lang`` of a style: ``val`` (Latin text) and ``bidi`` (complex scripts such as Devanagari)."""
    lang = document.styles[name].element.get_or_add_rPr().find(qn("w:lang"))
    return {"val": lang.get(qn("w:val")), "bidi": lang.get(qn("w:bidi"))}


def style_fonts(document: Any, name: str) -> dict[str, str | None]:
    rfonts = document.styles[name].element.get_or_add_rPr().find(qn("w:rFonts"))
    return {slot: rfonts.get(qn(f"w:{slot}")) for slot in ("ascii", "hAnsi", "eastAsia", "cs")}


def test_english_draft_export_labels_language_and_fonts() -> None:
    document, _ = export_india("en")
    texts = [p.text for p in document.paragraphs]
    assert texts[0] == "Legal notice – s.138"
    assert "Case: Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)" in texts
    assert "Reference: DA/2026/0138" in texts
    assert "Version: v1 (AI generation) · Exported: 2 March 2026" in texts  # the date in India
    assert "⚠ AI-assisted draft – must be reviewed by an advocate" in texts
    assert "⚠ Generated from a starter template – must be reviewed by an advocate." in texts
    headings = [p.text for p in document.paragraphs if p.style.name == "Heading 1"]
    assert headings == ["Heading", "Transaction", "Missing information", "Sources"]
    sources = [p.text for p in document.paragraphs if p.text.startswith("[")]
    assert sources == [
        f"[1] {REPLY_MR}, Page 1 – “धनादेश क्र. ००४५१२ बाबत उत्तर” ✓ verified",  # पृष्ठ 1 re-rendered
        f"[2] {NOTICE_EN}, Page 2 – “Cheque No. 004512” ✓ verified",
    ]
    comments = [c.text for c in document.comments]
    assert "To be reviewed: Contains missing information." in comments
    assert "No verified source supports this paragraph. Paragraph edited by hand." in comments
    marker = next(r for r in find(document, "To,").runs if r.text.startswith("[[MISSING"))
    assert marker.bold is True and marker.font.color.rgb == RGBColor(0xC0, 0x00, 0x00)
    assert (
        "AI-assisted draft – must be reviewed by an advocate · Page"
        in document.sections[0].footer.paragraphs[0].text
    )
    assert style_language(document) == {"val": "en-IN", "bidi": None}
    assert style_fonts(document, "Normal") == {
        "ascii": "Calibri",
        "hAnsi": "Calibri",
        "eastAsia": "Calibri",
        "cs": "Nirmala UI",  # Devanagari runs (quotes, names) render with a Devanagari font
    }
    assert style_fonts(document, "Heading 1")["ascii"] == "Cambria"
    assert style_fonts(document, "Heading 1")["cs"] == "Nirmala UI"
    props = document.core_properties
    assert (
        props.language == "en-IN" and props.category == "Verdictum draft" and props.content_status == "Draft"
    )
    assert props.comments == "AI-assisted draft – must be reviewed by an advocate"


@pytest.mark.parametrize(
    ("language", "version_line", "headings", "verified"),
    [
        ("hi", "संस्करण: v1 (AI द्वारा निर्मित) · निर्यात: 2 मार्च 2026", ["अनुपलब्ध जानकारी", "स्रोत"], "✓ सत्यापित"),
        ("mr", "आवृत्ती: v1 (AI निर्मिती) · निर्यात: 2 मार्च 2026", ["अनुपलब्ध माहिती", "स्रोत"], "✓ पडताळलेले"),
    ],
)
def test_devanagari_draft_export(
    language: str, version_line: str, headings: list[str], verified: str
) -> None:
    document, _ = export_india(language, marker="[[अनुपलब्ध: पत्ता]]")
    texts = [p.text for p in document.paragraphs]
    assert version_line in texts
    assert [p.text for p in document.paragraphs if p.style.name == "Heading 1"][2:] == headings
    sources = [p.text for p in document.paragraphs if p.text.startswith("[")]
    assert sources[1] == f"[2] {NOTICE_EN}, पृष्ठ 2 – “Cheque No. 004512” {verified}"  # Page 2 re-rendered
    marker = next(r for r in find(document, "To,").runs if r.text.startswith("[[अनुपलब्ध"))
    assert marker.text == "[[अनुपलब्ध: पत्ता]]" and marker.bold is True  # a Devanagari keyword is a marker
    assert style_language(document) == {"val": "en-IN", "bidi": f"{language}-IN"}
    assert style_fonts(document, "Normal")["cs"] == style_fonts(document, "Title")["cs"] == "Nirmala UI"
    assert document.core_properties.language == f"{language}-IN"
    assert len(list(document.comments)) == 2


def test_starter_notice_only_for_starter_drafts() -> None:
    document, _ = export_india("en", starter=False)
    texts = [p.text for p in document.paragraphs]
    assert "⚠ AI-assisted draft – must be reviewed by an advocate" in texts
    assert not any("starter template" in t for t in texts)


def test_hungarian_export_keeps_its_language_settings(exported) -> None:
    document, _ = exported
    assert style_language(document) == {"val": "hu-HU", "bidi": None}
    assert style_fonts(document, "Normal") == dict.fromkeys(("ascii", "hAnsi", "eastAsia", "cs"), "Calibri")
    assert style_fonts(document, "Heading 1")["cs"] == "Cambria"
    assert not any("Kezdő sablonból" in p.text for p in document.paragraphs)
    assert export_language(DraftVersion(content={"generation": {"model": "x"}})) == "hu"
    assert export_language(DraftVersion(content={"generation": {"output_language": "xx"}})) == "hu"
    assert export_language(DraftVersion(content={"generation": {"output_language": "mr"}})) == "mr"


def test_display_label_per_language() -> None:
    assert display_label("2. oldal", "en") == "Page 2"
    assert display_label("Page 7", "hi") == "पृष्ठ 7"
    assert display_label("पृष्ठ 3", "en") == "Page 3"
    assert display_label("Page 7", "hu") == "Page 7"  # Hungarian drafts keep every stored label
    assert display_label("¶ 3–5", "mr") == "¶ 3–5"
    assert display_label(None, "en") is None


def test_export_filenames_fall_back_per_language() -> None:
    assert export_filenames("कायदेशीर नोटीस", 1, language="mr") == ("draft_v1.docx", "कायदेशीर नोटीस_v1.docx")
    assert export_filenames("...", 2, language="en") == ("draft_v2.docx", "draft_v2.docx")
    assert export_filenames("कायदेशीर नोटीस", 1) == ("tervezet_v1.docx", "कायदेशीर नोटीस_v1.docx")
    header = content_disposition("कानूनी नोटिस", 4, language="hi")
    assert header.startswith("attachment; filename=\"draft_v4.docx\"; filename*=UTF-8''") and header.isascii()


def test_review_reasons_per_language() -> None:
    flagged = {"needs_review": True, "review_note": "यात अनुपलब्ध माहिती आहे.", "support": "unverified"}
    assert review_reasons("ai", flagged, language="mr") == [
        "तपासावे: यात अनुपलब्ध माहिती आहे.",
        "उद्धृत स्रोत दस्तऐवजांमध्ये पडताळता आला नाही.",
    ]
    assert review_reasons("ai", {"support": "no_source", "edited": True}, language="en") == [
        "No verified source supports this paragraph.",
        "Paragraph edited by hand.",
    ]
    assert set(EXPORT_LABELS) == {"hu", "en", "hi", "mr"}


@pytest.mark.parametrize(
    ("language", "note", "expected"),
    [
        (
            "hu",
            "Az ügy adataiból hiányzik: case.reference_no",  # a note stored before notes ended a sentence
            "Felülvizsgálandó: Az ügy adataiból hiányzik: case.reference_no. Kézzel szerkesztett bekezdés.",
        ),
        (
            "hi",
            "मामले के विवरण में अनुपलब्ध: संदर्भ संख्या",
            "समीक्षा करें: मामले के विवरण में अनुपलब्ध: संदर्भ संख्या। अनुच्छेद हाथ से संपादित किया गया।",
        ),
        ("mr", "यात अनुपलब्ध माहिती आहे.", "तपासावे: यात अनुपलब्ध माहिती आहे. परिच्छेद हाताने संपादित केला."),
        (
            "en",
            "Check the date (verify)",
            "To be reviewed: Check the date (verify). Paragraph edited by hand.",
        ),
    ],
)
def test_a_review_note_ends_its_sentence_in_the_word_comment(language, note, expected) -> None:
    """The reasons of a comment are joined one after another: a note without a sentence end gets the full
    stop of the draft language (the danda in Hindi) instead of running into the next reason."""
    paragraph = {"needs_review": True, "review_note": note, "support": "no_source", "edited": True}
    assert " ".join(review_reasons("fixed", paragraph, language=language)) == expected


def test_marathi_labels_end_sentences_with_the_full_stop_and_hindi_labels_with_the_danda() -> None:
    sentences = ("no_sources", "review_paragraph", "unverified_quote", "no_verified_source", "edited")
    marathi, hindi = EXPORT_LABELS["mr"], EXPORT_LABELS["hi"]
    for name in sentences:
        assert str(getattr(marathi, name)).endswith("."), name
        assert str(getattr(hindi, name)).endswith("।"), name
    assert not [value for value in vars(marathi).values() if "।" in str(value) or "॥" in str(value)]

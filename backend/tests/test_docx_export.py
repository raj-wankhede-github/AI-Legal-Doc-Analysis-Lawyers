"""DOCX export: layout, notice, headings, citation markers, sources list, review comments and highlighting,
placeholder styling, core properties without e-mail addresses, untrusted text and download file names."""

from __future__ import annotations

import io
import uuid
import zipfile
from datetime import UTC, datetime
from typing import Any

import pytest
from docx import Document as load_docx
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import Mm, RGBColor

from verdictum.models import Case, Draft, DraftVersion, Firm
from verdictum.services.docx_export import (
    COMMENT_AUTHOR,
    NOTICE,
    build_docx,
    content_disposition,
    export_filenames,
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

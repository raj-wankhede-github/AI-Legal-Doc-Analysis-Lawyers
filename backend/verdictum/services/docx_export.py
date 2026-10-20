"""Editable Word (DOCX) export of a draft version (python-docx ≥ 1.2).

Layout: A4 portrait, Calibri body text, Cambria headings; the page header carries the firm name and the footer
the review notice plus the page number. The body starts with the title, the case and its reference number, the
version and export date and a highlighted notice "MI által támogatott tervezet – ügyvédi felülvizsgálat
szükséges". Each section is a Heading 1 followed by its paragraphs:

* citation markers ``[n]`` (superscript) follow the paragraph text; the closing "Források" section lists every
  ``[n]`` with file name, page label, the quote and whether it was verified (✓) or not (⚠);
* flagged paragraphs (spec §8) are highlighted yellow and carry a Word comment by "Verdictum" that explains
  why (review note, unverified or missing source);
* ``[[HIÁNYZÓ: …]]`` placeholders are bold red.

Everything inserted is untrusted text (model output, lawyer edits, document quotes): it is written as plain
runs (python-docx escapes XML) after removing characters XML 1.0 cannot carry. Core properties carry the
title and the firm name — never user e-mail addresses.
"""

from __future__ import annotations

import io
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast
from urllib.parse import quote

from docx import Document as new_document
from docx.document import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from docx.styles.style import ParagraphStyle
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from verdictum.ai.schemas.drafting import MISSING_MARKER_RE
from verdictum.models import Case, Draft, DraftVersion, Firm
from verdictum.services.drafting import is_flagged
from verdictum.services.templates import hu_date, local_today

DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
NOTICE = "MI által támogatott tervezet – ügyvédi felülvizsgálat szükséges"
COMMENT_AUTHOR = "Verdictum"
COMMENT_INITIALS = "VD"
BODY_FONT = "Calibri"
HEADING_FONT = "Cambria"
NAVY = RGBColor(0x1B, 0x2A, 0x4A)
MARKER_RED = RGBColor(0xC0, 0x00, 0x00)
NOTICE_RED = RGBColor(0x9C, 0x1C, 0x1C)
MUTED = RGBColor(0x59, 0x59, 0x59)
SOURCE_LABELS = {
    "ai_generate": "MI-generálás",
    "ai_revise": "MI-átdolgozás",
    "manual_edit": "kézi szerkesztés",
}
MAX_FILENAME_CHARS = 120

# XML 1.0 forbids C0 controls (except TAB/LF/CR), U+FFFE/U+FFFF and unpaired surrogates.
_XML_INVALID_RE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿\ud800-\udfff]")
_FILENAME_UNSAFE_RE = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]+')
_ASCII_UNSAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")
_WS_RE = re.compile(r"\s+")


def xml_safe(text: Any) -> str:
    """``text`` as a string Word can store (invalid XML characters removed, CR normalised)."""
    value = str(text if text is not None else "")
    return _XML_INVALID_RE.sub("", value.replace("\r\n", "\n").replace("\r", "\n"))


# --------------------------------------------------------------------------- filenames
def export_filenames(title: str, version_no: int) -> tuple[str, str]:
    """``(ascii_fallback, utf8_name)`` for ``<title>_v<n>.docx``."""
    base = _WS_RE.sub(" ", _FILENAME_UNSAFE_RE.sub(" ", title)).strip(" .")[:MAX_FILENAME_CHARS] or "tervezet"
    utf8_name = f"{base}_v{version_no}.docx"
    folded = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode("ascii")
    ascii_base = _ASCII_UNSAFE_RE.sub("_", folded).strip("._-")[:MAX_FILENAME_CHARS] or "tervezet"
    return f"{ascii_base}_v{version_no}.docx", utf8_name


def content_disposition(title: str, version_no: int) -> str:
    """``attachment`` with an ASCII-safe ``filename`` and an RFC 5987 ``filename*`` (UTF-8)."""
    ascii_name, utf8_name = export_filenames(title, version_no)
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(utf8_name, safe='')}"


# --------------------------------------------------------------------------- sources
@dataclass(frozen=True)
class NumberedSource:
    number: int
    filename: str | None
    label: str | None
    ref: str
    quote: str
    verified: bool


class SourceRegistry:
    """Numbers sources in order of first citation; the same chunk + quote keeps its number."""

    def __init__(self) -> None:
        self._numbers: dict[tuple[str, str], NumberedSource] = {}

    def number(self, source: Mapping[str, Any]) -> int:
        quote_text = xml_safe(source.get("quote")).strip()
        anchor = str(source.get("chunk_id") or source.get("ref") or "")
        key = (anchor, _WS_RE.sub(" ", quote_text).casefold())
        existing = self._numbers.get(key)
        if existing is not None:
            return existing.number
        entry = NumberedSource(
            number=len(self._numbers) + 1,
            filename=xml_safe(source.get("filename")) or None,
            label=xml_safe(source.get("label")) or None,
            ref=xml_safe(source.get("ref")),
            quote=quote_text,
            verified=source.get("verified") is True,
        )
        self._numbers[key] = entry
        return entry.number

    def entries(self) -> list[NumberedSource]:
        return sorted(self._numbers.values(), key=lambda s: s.number)


# --------------------------------------------------------------------------- document setup
def _drop_theme_fonts(style: ParagraphStyle) -> None:
    """Theme font attributes override explicit names in Word; remove them so Calibri/Cambria apply."""
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attribute in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        rfonts.attrib.pop(qn(attribute), None)
    font = style.font.name or BODY_FONT
    for attribute in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attribute), font)


def _set_language(style: ParagraphStyle, language: str = "hu-HU") -> None:
    rpr = style.element.get_or_add_rPr()
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:val"), language)


def _setup(document: Document) -> None:
    section = document.sections[0]
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.left_margin = section.right_margin = Mm(25)
    section.top_margin = Mm(25)
    section.bottom_margin = Mm(22)

    normal = cast(ParagraphStyle, document.styles["Normal"])
    normal.font.name = BODY_FONT
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15
    _drop_theme_fonts(normal)
    _set_language(normal)
    for name, size in (("Title", 22), ("Heading 1", 14), ("Heading 2", 12)):
        style = cast(ParagraphStyle, document.styles[name])
        style.font.name = HEADING_FONT
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = NAVY
        _drop_theme_fonts(style)


def _add_page_number(paragraph: Paragraph) -> None:
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    field.append(run)
    paragraph._p.append(field)


def _header_footer(document: Document, firm_name: str) -> None:
    section = document.sections[0]
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = header.add_run(xml_safe(firm_name))
    run.font.size = Pt(9)
    run.font.color.rgb = MUTED

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    notice = footer.add_run(f"{NOTICE} · Oldal ")
    notice.font.size = Pt(8)
    notice.font.color.rgb = MUTED
    _add_page_number(footer)


def _shade(paragraph: Paragraph, fill: str) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), fill)
    ppr.append(shading)


def _labelled(document: Document, label: str, value: str) -> Paragraph:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(2)
    key = paragraph.add_run(f"{label}: ")
    key.bold = True
    paragraph.add_run(xml_safe(value))
    return paragraph


def _title_block(
    document: Document, *, draft: Draft, version: DraftVersion, case: Case, exported_at: datetime
) -> None:
    document.add_paragraph(xml_safe(draft.title), style="Title")
    _labelled(document, "Ügy", case.title)
    _labelled(document, "Ügyszám", case.reference_no or "–")
    source = SOURCE_LABELS.get(version.source, version.source)
    _labelled(
        document,
        "Verzió",
        f"v{version.version_no} ({source}) · Exportálva: {hu_date(local_today('hu', now=exported_at))}",
    )
    notice = document.add_paragraph()
    notice.paragraph_format.space_before = Pt(8)
    notice.paragraph_format.space_after = Pt(12)
    _shade(notice, "FDECEA")
    run = notice.add_run(f"⚠ {NOTICE}")
    run.bold = True
    run.font.color.rgb = NOTICE_RED


# --------------------------------------------------------------------------- paragraphs
def _text_runs(paragraph: Paragraph, text: str, *, highlight: bool) -> list[Run]:
    runs: list[Run] = []
    lines = xml_safe(text).split("\n")
    for index, line in enumerate(lines):
        position = 0
        for match in MISSING_MARKER_RE.finditer(line):
            if match.start() > position:
                runs.append(paragraph.add_run(line[position : match.start()]))
            marker = paragraph.add_run(match.group(0))
            marker.bold = True
            marker.font.color.rgb = MARKER_RED
            runs.append(marker)
            position = match.end()
        if position < len(line) or not runs:
            runs.append(paragraph.add_run(line[position:]))
        if index < len(lines) - 1:
            runs[-1].add_break()
    if highlight:
        for run in runs:
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW
    return runs


def review_reasons(kind: str, paragraph: Mapping[str, Any]) -> list[str]:
    """Why a paragraph is flagged, in Hungarian (Word comment text)."""
    reasons: list[str] = []
    note = xml_safe(paragraph.get("review_note")).strip()
    if paragraph.get("needs_review"):
        reasons.append(f"Felülvizsgálandó: {note}" if note else "Felülvizsgálandó bekezdés.")
    if kind != "fixed":
        support = paragraph.get("support")
        if support == "unverified":
            reasons.append("A megadott forrásidézet a dokumentumokban nem ellenőrizhető.")
        elif support != "supported":
            reasons.append("A bekezdéshez nem tartozik ellenőrzött forrás.")
    if paragraph.get("edited"):
        reasons.append("Kézzel szerkesztett bekezdés.")
    return reasons


def _add_paragraph(
    document: Document, kind: str, paragraph: Mapping[str, Any], registry: SourceRegistry
) -> None:
    flagged = is_flagged(kind, paragraph)
    target = document.add_paragraph()
    runs = _text_runs(target, str(paragraph.get("text", "")), highlight=flagged)
    sources = [s for s in paragraph.get("sources") or [] if isinstance(s, Mapping)]
    numbers = list(dict.fromkeys(registry.number(s) for s in sources))
    for number in numbers:
        marker = target.add_run(f"[{number}]")
        marker.font.superscript = True
        marker.font.color.rgb = NAVY
        runs.append(marker)
    if flagged and runs:
        reasons = review_reasons(kind, paragraph)
        document.add_comment(runs, text=" ".join(reasons), author=COMMENT_AUTHOR, initials=COMMENT_INITIALS)


def _sources_section(document: Document, registry: SourceRegistry) -> None:
    document.add_heading("Források", level=1)
    entries = registry.entries()
    if not entries:
        document.add_paragraph("A tervezet nem hivatkozik a dokumentumokra.")
        return
    for entry in entries:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(4)
        number = paragraph.add_run(f"[{entry.number}] ")
        number.bold = True
        where = ", ".join(x for x in (entry.filename, entry.label) if x) or f"ismeretlen forrás ({entry.ref})"
        paragraph.add_run(f"{where} – „{entry.quote}” ")
        status = paragraph.add_run("✓ ellenőrzött" if entry.verified else "⚠ nem ellenőrzött")
        status.bold = True
        status.font.color.rgb = RGBColor(0x1E, 0x7B, 0x34) if entry.verified else MARKER_RED


def _core_properties(
    document: Document, *, draft: Draft, version: DraftVersion, case: Case, firm: Firm, exported_at: datetime
) -> None:
    props = document.core_properties
    props.title = xml_safe(draft.title)[:255]
    props.subject = xml_safe(case.title)[:255]
    props.author = xml_safe(firm.name)[:255]
    props.last_modified_by = xml_safe(firm.name)[:255]
    props.comments = NOTICE
    props.keywords = ""
    props.category = "Verdictum tervezet"
    props.content_status = "Tervezet"
    props.language = "hu-HU"
    props.identifier = ""
    props.version = f"v{version.version_no}"
    props.revision = max(1, version.version_no)
    stamp = exported_at.replace(tzinfo=None, microsecond=0)
    props.created = stamp
    props.modified = stamp


def build_docx(
    *, draft: Draft, version: DraftVersion, case: Case, firm: Firm, exported_at: datetime
) -> bytes:
    """Render ``version`` of ``draft`` as an editable DOCX."""
    document = new_document()
    _setup(document)
    _header_footer(document, firm.name)
    _title_block(document, draft=draft, version=version, case=case, exported_at=exported_at)
    registry = SourceRegistry()
    content = version.content if isinstance(version.content, Mapping) else {}
    sections: Sequence[Any] = content.get("sections") or []
    for section in sections:
        if not isinstance(section, Mapping):
            continue
        kind = str(section.get("kind", "ai"))
        document.add_heading(xml_safe(section.get("title") or section.get("key") or "Szakasz"), level=1)
        for paragraph in section.get("paragraphs") or []:
            if isinstance(paragraph, Mapping):
                _add_paragraph(document, kind, paragraph, registry)
    missing = [xml_safe(m) for m in content.get("missing_information") or [] if isinstance(m, str)]
    if missing:
        document.add_heading("Hiányzó adatok", level=1)
        for item in missing:
            document.add_paragraph(item, style="List Bullet")
    _sources_section(document, registry)
    _core_properties(document, draft=draft, version=version, case=case, firm=firm, exported_at=exported_at)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


__all__ = [
    "COMMENT_AUTHOR",
    "DOCX_MEDIA_TYPE",
    "NOTICE",
    "SourceRegistry",
    "build_docx",
    "content_disposition",
    "export_filenames",
    "review_reasons",
    "xml_safe",
]

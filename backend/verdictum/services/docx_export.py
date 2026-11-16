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

Languages (design D18): the export follows the draft's output language
(``content.generation.output_language``; a version without it is Hungarian). Hungarian drafts are exported
exactly as before. English, Hindi and Marathi drafts get the labels of :data:`EXPORT_LABELS`, the Word
language ``en-IN`` (plus the complex-script language ``hi-IN``/``mr-IN`` for Devanagari drafts), the
complex-script font Nirmala UI (on every Windows 8+ system, covers Devanagari), long dates in the draft
language and page labels re-rendered in it. A draft generated from a starter template carries an extra
notice that an advocate must review it.

The Word exports of an analysis run and of a case's questions and answers
(:mod:`verdictum.services.docx_export_results`) use the page setup, header, footer and text helpers of this
module.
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

from verdictum.ai.output_text import as_sentence
from verdictum.ai.schemas.drafting import MISSING_MARKER_RE
from verdictum.languages import page_label, parse_page_label
from verdictum.models import Case, Draft, DraftVersion, Firm
from verdictum.services.drafting import content_language_of, is_flagged
from verdictum.services.templates import format_date, hu_date, local_today

DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
NOTICE = "MI által támogatott tervezet – ügyvédi felülvizsgálat szükséges"
COMMENT_AUTHOR = "Verdictum"
COMMENT_INITIALS = "VD"
BODY_FONT = "Calibri"
HEADING_FONT = "Cambria"
COMPLEX_SCRIPT_FONT = "Nirmala UI"  # Word's cs font slot: Devanagari runs of en/hi/mr drafts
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


@dataclass(frozen=True)
class ExportLabels:
    """Every fixed text of the export in one draft language, and its Word language settings."""

    notice: str
    page: str
    case: str
    reference: str
    version: str
    exported: str
    sources: str
    no_sources: str
    unknown_source: str  # {ref}
    verified: str
    unverified: str
    missing: str
    section: str
    review_with_note: str  # {note}
    review_paragraph: str
    unverified_quote: str
    no_verified_source: str
    edited: str
    source_labels: Mapping[str, str]
    category: str
    content_status: str
    starter_notice: str
    quote_open: str
    quote_close: str
    language_tag: str  # w:lang w:val and the core properties language
    complex_script_tag: str | None  # w:lang w:bidi (the complex-script language), Devanagari drafts only
    complex_script_font: str | None  # w:rFonts w:cs
    filename_fallback: str


# Per draft language. Hungarian is exactly the export as it always was. The Hindi and Marathi texts are
# machine-written and need native review (verify).
EXPORT_LABELS: dict[str, ExportLabels] = {
    "hu": ExportLabels(
        notice=NOTICE,
        page="Oldal",
        case="Ügy",
        reference="Ügyszám",
        version="Verzió",
        exported="Exportálva",
        sources="Források",
        no_sources="A tervezet nem hivatkozik a dokumentumokra.",
        unknown_source="ismeretlen forrás ({ref})",
        verified="✓ ellenőrzött",
        unverified="⚠ nem ellenőrzött",
        missing="Hiányzó adatok",
        section="Szakasz",
        review_with_note="Felülvizsgálandó: {note}",
        review_paragraph="Felülvizsgálandó bekezdés.",
        unverified_quote="A megadott forrásidézet a dokumentumokban nem ellenőrizhető.",
        no_verified_source="A bekezdéshez nem tartozik ellenőrzött forrás.",
        edited="Kézzel szerkesztett bekezdés.",
        source_labels=SOURCE_LABELS,
        category="Verdictum tervezet",
        content_status="Tervezet",
        starter_notice="Kezdő sablonból készült – ügyvédi felülvizsgálat szükséges.",
        quote_open="„",
        quote_close="”",
        language_tag="hu-HU",
        complex_script_tag=None,
        complex_script_font=None,
        filename_fallback="tervezet",
    ),
    "en": ExportLabels(
        notice="AI-assisted draft – must be reviewed by an advocate",
        page="Page",
        case="Case",
        reference="Reference",
        version="Version",
        exported="Exported",
        sources="Sources",
        no_sources="The draft does not cite the documents.",
        unknown_source="unknown source ({ref})",
        verified="✓ verified",
        unverified="⚠ not verified",
        missing="Missing information",
        section="Section",
        review_with_note="To be reviewed: {note}",
        review_paragraph="Paragraph to be reviewed.",
        unverified_quote="The quoted source cannot be verified in the documents.",
        no_verified_source="No verified source supports this paragraph.",
        edited="Paragraph edited by hand.",
        source_labels={
            "ai_generate": "AI generation",
            "ai_revise": "AI revision",
            "manual_edit": "manual edit",
        },
        category="Verdictum draft",
        content_status="Draft",
        starter_notice="Generated from a starter template – must be reviewed by an advocate.",
        quote_open="“",
        quote_close="”",
        language_tag="en-IN",
        complex_script_tag=None,
        complex_script_font=COMPLEX_SCRIPT_FONT,
        filename_fallback="draft",
    ),
    "hi": ExportLabels(
        notice="AI-सहायित मसौदा – अधिवक्ता द्वारा समीक्षा आवश्यक",
        page="पृष्ठ",
        case="मामला",
        reference="संदर्भ संख्या",
        version="संस्करण",
        exported="निर्यात",
        sources="स्रोत",
        no_sources="मसौदे में दस्तावेज़ों का कोई संदर्भ नहीं है।",
        unknown_source="अज्ञात स्रोत ({ref})",
        verified="✓ सत्यापित",
        unverified="⚠ असत्यापित",
        missing="अनुपलब्ध जानकारी",
        section="खंड",
        review_with_note="समीक्षा करें: {note}",
        review_paragraph="समीक्षा हेतु अनुच्छेद।",
        unverified_quote="उद्धृत स्रोत दस्तावेज़ों में सत्यापित नहीं किया जा सका।",
        no_verified_source="इस अनुच्छेद का कोई सत्यापित स्रोत नहीं है।",
        edited="अनुच्छेद हाथ से संपादित किया गया।",
        source_labels={
            "ai_generate": "AI द्वारा निर्मित",
            "ai_revise": "AI द्वारा संशोधित",
            "manual_edit": "हाथ से संपादित",
        },
        category="Verdictum मसौदा",
        content_status="मसौदा",
        starter_notice="प्रारंभिक टेम्पलेट से निर्मित – अधिवक्ता द्वारा समीक्षा अनिवार्य है।",
        quote_open="“",
        quote_close="”",
        language_tag="en-IN",
        complex_script_tag="hi-IN",
        complex_script_font=COMPLEX_SCRIPT_FONT,
        filename_fallback="draft",
    ),
    "mr": ExportLabels(
        notice="AI-सहाय्यित मसुदा – वकिलांकडून तपासणी आवश्यक",
        page="पृष्ठ",
        case="प्रकरण",
        reference="संदर्भ क्रमांक",
        version="आवृत्ती",
        exported="निर्यात",
        sources="स्रोत",
        no_sources="मसुद्यात दस्तऐवजांचा कोणताही संदर्भ नाही.",
        unknown_source="अज्ञात स्रोत ({ref})",
        verified="✓ पडताळलेले",
        unverified="⚠ न पडताळलेले",
        missing="अनुपलब्ध माहिती",
        section="विभाग",
        review_with_note="तपासावे: {note}",
        review_paragraph="तपासणीसाठी परिच्छेद.",
        unverified_quote="उद्धृत स्रोत दस्तऐवजांमध्ये पडताळता आला नाही.",
        no_verified_source="या परिच्छेदासाठी पडताळलेला स्रोत नाही.",
        edited="परिच्छेद हाताने संपादित केला.",
        source_labels={"ai_generate": "AI निर्मिती", "ai_revise": "AI सुधारणा", "manual_edit": "हाताने संपादन"},
        category="Verdictum मसुदा",
        content_status="मसुदा",
        starter_notice="प्रारंभिक नमुन्यावरून तयार – वकिलांकडून तपासणी आवश्यक.",
        quote_open="“",
        quote_close="”",
        language_tag="en-IN",
        complex_script_tag="mr-IN",
        complex_script_font=COMPLEX_SCRIPT_FONT,
        filename_fallback="draft",
    ),
}


def export_labels(language: str) -> ExportLabels:
    """The export texts of ``language`` (Hungarian for an unknown code)."""
    return EXPORT_LABELS.get(language, EXPORT_LABELS["hu"])


def export_language(version: DraftVersion) -> str:
    """The language ``version`` is exported in (its draft's output language; ``hu`` when not recorded)."""
    return content_language_of(version.content if isinstance(version.content, Mapping) else None)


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
def filename_stems(title: str, fallback: str) -> tuple[str, str]:
    """``(ascii_stem, utf8_stem)`` of ``title`` for a file name: path and control characters removed, at
    most :data:`MAX_FILENAME_CHARS` characters; a stem with nothing usable (for the ASCII one: a title in
    Devanagari) is ``fallback``."""
    base = _WS_RE.sub(" ", _FILENAME_UNSAFE_RE.sub(" ", title)).strip(" .")[:MAX_FILENAME_CHARS] or fallback
    folded = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode("ascii")
    ascii_base = _ASCII_UNSAFE_RE.sub("_", folded).strip("._-")[:MAX_FILENAME_CHARS] or fallback
    return ascii_base, base


def export_filenames(title: str, version_no: int, *, language: str = "hu") -> tuple[str, str]:
    """``(ascii_fallback, utf8_name)`` for ``<title>_v<n>.docx``. A title with nothing usable (for the ASCII
    name: a title in Devanagari) falls back to ``tervezet`` (Hungarian) or ``draft`` (other languages)."""
    ascii_base, base = filename_stems(title, export_labels(language).filename_fallback)
    return f"{ascii_base}_v{version_no}.docx", f"{base}_v{version_no}.docx"


def attachment_disposition(ascii_name: str, utf8_name: str) -> str:
    """``attachment`` with the ASCII-safe ``filename`` and an RFC 5987 ``filename*`` (UTF-8)."""
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(utf8_name, safe='')}"


def content_disposition(title: str, version_no: int, *, language: str = "hu") -> str:
    """``attachment`` with an ASCII-safe ``filename`` and an RFC 5987 ``filename*`` (UTF-8). ``language``
    is the draft's language (:func:`export_language`)."""
    return attachment_disposition(*export_filenames(title, version_no, language=language))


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
def _drop_theme_fonts(style: ParagraphStyle, complex_script_font: str | None = None) -> None:
    """Theme font attributes override explicit names in Word; remove them so Calibri/Cambria apply.
    ``complex_script_font`` (the ``cs`` slot, used for Devanagari runs) defaults to the style's font."""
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
    if complex_script_font:
        rfonts.set(qn("w:cs"), complex_script_font)


def _set_language(style: ParagraphStyle, language: str = "hu-HU", complex_script: str | None = None) -> None:
    rpr = style.element.get_or_add_rPr()
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:val"), language)
    if complex_script:
        lang.set(qn("w:bidi"), complex_script)


def _setup(document: Document, labels: ExportLabels = EXPORT_LABELS["hu"]) -> None:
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
    _drop_theme_fonts(normal, labels.complex_script_font)
    _set_language(normal, labels.language_tag, labels.complex_script_tag)
    for name, size in (("Title", 22), ("Heading 1", 14), ("Heading 2", 12)):
        style = cast(ParagraphStyle, document.styles[name])
        style.font.name = HEADING_FONT
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = NAVY
        _drop_theme_fonts(style, labels.complex_script_font)


def _add_page_number(paragraph: Paragraph) -> None:
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    field.append(run)
    paragraph._p.append(field)


def _header_footer(document: Document, firm_name: str, labels: ExportLabels = EXPORT_LABELS["hu"]) -> None:
    section = document.sections[0]
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = header.add_run(xml_safe(firm_name))
    run.font.size = Pt(9)
    run.font.color.rgb = MUTED

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    notice = footer.add_run(f"{labels.notice} · {labels.page} ")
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


def _export_date(firm: Firm, exported_at: datetime, language: str) -> str:
    """The export date in the firm's legal calendar, written in ``language``."""
    if language == "hu":
        return hu_date(local_today("hu", now=exported_at))
    return format_date(local_today(firm.legal_profile, now=exported_at), language)


def _notice(document: Document, text: str, *, space_after: float) -> None:
    notice = document.add_paragraph()
    notice.paragraph_format.space_before = Pt(8)
    notice.paragraph_format.space_after = Pt(space_after)
    _shade(notice, "FDECEA")
    run = notice.add_run(f"⚠ {text}")
    run.bold = True
    run.font.color.rgb = NOTICE_RED


def _title_block(
    document: Document,
    *,
    draft: Draft,
    version: DraftVersion,
    case: Case,
    firm: Firm,
    exported_at: datetime,
    language: str = "hu",
    starter: bool = False,
) -> None:
    labels = export_labels(language)
    document.add_paragraph(xml_safe(draft.title), style="Title")
    _labelled(document, labels.case, case.title)
    _labelled(document, labels.reference, case.reference_no or "–")
    source = labels.source_labels.get(version.source, version.source)
    exported = _export_date(firm, exported_at, language)
    _labelled(document, labels.version, f"v{version.version_no} ({source}) · {labels.exported}: {exported}")
    _notice(document, labels.notice, space_after=4 if starter else 12)
    if starter:
        _notice(document, labels.starter_notice, space_after=12)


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


def review_reasons(kind: str, paragraph: Mapping[str, Any], *, language: str = "hu") -> list[str]:
    """Why a paragraph is flagged, in the draft's ``language`` (Word comment text).

    Every reason is a sentence: a review note without a sentence end gets the full stop of ``language``, so
    the reasons joined in the comment do not run into each other."""
    labels = export_labels(language)
    reasons: list[str] = []
    note = as_sentence(xml_safe(paragraph.get("review_note")).strip(), language)
    if paragraph.get("needs_review"):
        reasons.append(labels.review_with_note.format(note=note) if note else labels.review_paragraph)
    if kind != "fixed":
        support = paragraph.get("support")
        if support == "unverified":
            reasons.append(labels.unverified_quote)
        elif support != "supported":
            reasons.append(labels.no_verified_source)
    if paragraph.get("edited"):
        reasons.append(labels.edited)
    return reasons


def _add_paragraph(
    document: Document,
    kind: str,
    paragraph: Mapping[str, Any],
    registry: SourceRegistry,
    language: str = "hu",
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
        reasons = review_reasons(kind, paragraph, language=language)
        document.add_comment(runs, text=" ".join(reasons), author=COMMENT_AUTHOR, initials=COMMENT_INITIALS)


def display_label(label: str | None, language: str) -> str | None:
    """A stored page label as the draft language writes it (``Page 3`` -> ``पृष्ठ 3`` in a Hindi draft).

    Hungarian drafts keep every label as stored; DOCX block labels (``¶ a–b``) never change.
    """
    if not label or language == "hu":
        return label
    page_no = parse_page_label(label)
    return page_label(language, page_no) if page_no is not None else label


def _sources_section(document: Document, registry: SourceRegistry, language: str = "hu") -> None:
    labels = export_labels(language)
    document.add_heading(labels.sources, level=1)
    entries = registry.entries()
    if not entries:
        document.add_paragraph(labels.no_sources)
        return
    for entry in entries:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(4)
        number = paragraph.add_run(f"[{entry.number}] ")
        number.bold = True
        label = display_label(entry.label, language)
        unknown = labels.unknown_source.format(ref=entry.ref)
        where = ", ".join(x for x in (entry.filename, label) if x) or unknown
        paragraph.add_run(f"{where} – {labels.quote_open}{entry.quote}{labels.quote_close} ")
        status = paragraph.add_run(labels.verified if entry.verified else labels.unverified)
        status.bold = True
        status.font.color.rgb = RGBColor(0x1E, 0x7B, 0x34) if entry.verified else MARKER_RED


def _core_properties(
    document: Document,
    *,
    draft: Draft,
    version: DraftVersion,
    case: Case,
    firm: Firm,
    exported_at: datetime,
    language: str = "hu",
) -> None:
    labels = export_labels(language)
    props = document.core_properties
    props.title = xml_safe(draft.title)[:255]
    props.subject = xml_safe(case.title)[:255]
    props.author = xml_safe(firm.name)[:255]
    props.last_modified_by = xml_safe(firm.name)[:255]
    props.comments = labels.notice
    props.keywords = ""
    props.category = labels.category
    props.content_status = labels.content_status
    # The document's language; Devanagari drafts name their own language here (en-IN is the Latin slot).
    props.language = labels.complex_script_tag or labels.language_tag
    props.identifier = ""
    props.version = f"v{version.version_no}"
    props.revision = max(1, version.version_no)
    stamp = exported_at.replace(tzinfo=None, microsecond=0)
    props.created = stamp
    props.modified = stamp


def build_docx(
    *, draft: Draft, version: DraftVersion, case: Case, firm: Firm, exported_at: datetime
) -> bytes:
    """Render ``version`` of ``draft`` as an editable DOCX in its language (:func:`export_language`)."""
    content = version.content if isinstance(version.content, Mapping) else {}
    language = export_language(version)
    labels = export_labels(language)
    generation = content.get("generation")
    starter = isinstance(generation, Mapping) and generation.get("starter_template") is True
    document = new_document()
    _setup(document, labels)
    _header_footer(document, firm.name, labels)
    _title_block(
        document,
        draft=draft,
        version=version,
        case=case,
        firm=firm,
        exported_at=exported_at,
        language=language,
        starter=starter,
    )
    registry = SourceRegistry()
    sections: Sequence[Any] = content.get("sections") or []
    for section in sections:
        if not isinstance(section, Mapping):
            continue
        kind = str(section.get("kind", "ai"))
        document.add_heading(xml_safe(section.get("title") or section.get("key") or labels.section), level=1)
        for paragraph in section.get("paragraphs") or []:
            if isinstance(paragraph, Mapping):
                _add_paragraph(document, kind, paragraph, registry, language)
    missing = [xml_safe(m) for m in content.get("missing_information") or [] if isinstance(m, str)]
    if missing:
        document.add_heading(labels.missing, level=1)
        for item in missing:
            document.add_paragraph(item, style="List Bullet")
    _sources_section(document, registry, language)
    _core_properties(
        document,
        draft=draft,
        version=version,
        case=case,
        firm=firm,
        exported_at=exported_at,
        language=language,
    )
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


__all__ = [
    "COMMENT_AUTHOR",
    "COMPLEX_SCRIPT_FONT",
    "DOCX_MEDIA_TYPE",
    "EXPORT_LABELS",
    "NOTICE",
    "ExportLabels",
    "SourceRegistry",
    "attachment_disposition",
    "build_docx",
    "content_disposition",
    "display_label",
    "export_filenames",
    "export_labels",
    "export_language",
    "filename_stems",
    "review_reasons",
    "xml_safe",
]

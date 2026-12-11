"""Court-style filing copy (DOCX) of a draft version: a clean copy for the court, in the house style measured
on 326 drafts filed by an Indian advocate (rules 1-4 below).

Unlike the review copy (:mod:`verdictum.services.docx_export`) it has no title block, no AI notice, no header
or footer text, no page numbers, no sources list, no missing-information list, no Word comments and no
highlights. ``[[MISSING: …]]`` markers stay visible: bold red.

Page and Normal style: A4 portrait; margins top 3.81, bottom 3.81, left 4.44 (binding), right 2.54 cm; header
and footer distance 1.27 cm. The Normal style (not direct formatting) is Times New Roman 14 pt with Nirmala UI
in the complex-script slot, the language of :func:`~verdictum.services.docx_export.export_labels` (``en-IN``,
plus ``hi-IN`` / ``mr-IN`` as the complex-script language of Hindi and Marathi drafts), justified, 1.5 lines,
0 pt before and 8 pt after. Paragraphs are separated by spacing, never by empty paragraphs.

1. *Section titles* are printed only when they are written in capitals ("FACTS OF THE CASE", "5. FACTS OF THE
   CASE"): one that starts with a number is left-aligned, any other centred, both bold and underlined.
   Mixed-case titles ("Cause title") are internal labels and never printed.
2. *Layout by section key*: ``cause_title*`` (court lines centred bold, party lines with the role pushed to
   the right margin by a right tab stop, "V/s" centred, the document title centred bold underlined),
   ``*signature*`` (Place/Date at the margin, the rest in the right half), ``*verification*`` / ``*jurat*``
   (justified, capital lines centred bold underlined), ``docket*`` (a new page, the right half, capital lines
   bold), ``*list_of_dates*`` (a bordered table Sr. No. | Date | Particulars of events), any other key a
   justified body.
3. *Headings inside sections*: a paragraph of at most 120 characters in capitals is centred, bold, underlined.
4. *Numbering*: paragraphs of body and verification sections that start with a typed marker ("1." "1)" "(1)",
   "A." "(A)", "a." "a)" "(a)", "i." "(i)") get real Word list numbering and the typed marker is removed.
   Each list run has its own ``w:num`` (with a ``w:startOverride``) of its own ``w:abstractNum``, so every
   run starts at its typed first value and lists restart in every section; a typed value that does not follow
   the previous one starts a new run, so the printed number is always the typed one. The number sits at the
   margin and the text at 1.0 cm (two-digit numbers fit); a letter or roman run inside a decimal run is
   indented one level further.

"In capitals" means: at least one cased letter and no lowercase letter, ``[[MISSING: …]]`` markers ignored.
Devanagari has no letter case, so Hindi and Marathi paragraphs are never taken for headings.

Everything inserted is untrusted text (model output, lawyer edits): it is written as plain runs (python-docx
escapes XML) after :func:`~verdictum.services.docx_export.xml_safe`. Core properties carry the title and the
firm name, never user e-mail addresses, and no AI notice.
"""

from __future__ import annotations

import io
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal, cast

from docx import Document as new_document
from docx.document import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Length, Mm, Pt
from docx.styles.style import ParagraphStyle
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from verdictum.ai.schemas.drafting import MISSING_MARKER_RE
from verdictum.models import Case, Draft, DraftVersion, Firm
from verdictum.services.docx_export import (
    COMPLEX_SCRIPT_FONT,
    MARKER_RED,
    _drop_theme_fonts,
    _set_language,
    attachment_disposition,
    export_labels,
    export_language,
    filename_stems,
    xml_safe,
)

ExportMode = Literal["review", "filing"]
EXPORT_MODES: Final[tuple[ExportMode, ...]] = ("review", "filing")

FILING_FONT = "Times New Roman"
FILING_FONT_SIZE = Pt(14)
PAGE_WIDTH = Mm(210)
PAGE_HEIGHT = Mm(297)
MARGIN_TOP = Cm(3.81)
MARGIN_BOTTOM = Cm(3.81)
MARGIN_LEFT = Cm(4.44)  # binding side
MARGIN_RIGHT = Cm(2.54)
HEADER_FOOTER_DISTANCE = Cm(1.27)
TEXT_WIDTH = Length(PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT)  # 14.02 cm: the right tab stop of party lines
RIGHT_HALF = Length(TEXT_WIDTH // 2)  # left indent of signature blocks and the docket
LIST_TEXT_INDENT_TWIPS = 567  # 1.0 cm: where the text of a numbered paragraph starts (number at the margin)
MAX_HEADING_CHARS = 120
TABLE_WIDTHS = (Cm(2.3), Cm(3.4), Length(TEXT_WIDTH - Cm(2.3) - Cm(3.4)))  # "Sr. No." on one line

# Header row of the list of dates; Hindi and Marathi are machine-written (verify).
LIST_OF_DATES_HEADERS: Final[dict[str, tuple[str, str, str]]] = {
    "en": ("Sr. No.", "Date", "Particulars of events"),
    "hi": ("क्र. सं.", "दिनांक", "घटनाओं का विवरण"),
    "mr": ("अ. क्र.", "दिनांक", "घटनांचा तपशील"),
    "hu": ("Ssz.", "Dátum", "Események"),
}
# First words of the paragraphs a signature section keeps at the left margin ("Place:", "Date:", "Dated …").
PLACE_DATE_WORDS: Final[tuple[str, ...]] = ("place", "date", "स्थान", "दिनांक", "तारीख", "ठिकाण")

ListKind = Literal["decimal", "upperLetter", "lowerLetter", "lowerRoman"]
_RANK: Final[dict[str, int]] = {"decimal": 0, "upperLetter": 1, "lowerLetter": 2, "lowerRoman": 3}

# A typed list marker at the start of a paragraph: "1." "1)" "(1)", "A." "(A)", "a." "a)" "(a)", "i." "(i)"
# (also "ii.", "(iv)" …), followed by white space and text.
_MARKER_RE = re.compile(r"^(?P<open>\()?(?P<token>\d{1,3}|[A-Za-z]|[ivx]{2,6})(?P<close>[.)])[ \t]+(?=\S)")
_ROMAN_RE = re.compile(r"^(?P<tens>x{0,3})(?P<units>ix|iv|v?i{0,3})$")
_ROMAN_UNITS: Final[dict[str, int]] = {
    unit: value for value, unit in enumerate(("", "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix"))
}
_INITIAL_RE = re.compile(r"^[A-Za-z]\.(?:\s|$)")  # "A. B. Patil": initials, not a list marker
_ELLIPSIS_RE = re.compile(r"…|\.{3,}")
_ROLE_NUMBER_RE = re.compile(r"\bno\.?\s*\d", re.IGNORECASE)  # "…Respondent No. 1"
_VERSUS_RE = re.compile(r"^[\s.…]*(?:v/s|versus)[\s.…]*$", re.IGNORECASE)
_DATE_SEPARATOR_RE = re.compile(r"\s[–—-]\s|:\s")
_SALUTATION_ENDINGS: Final[tuple[str, ...]] = (":", ",", ";")  # "MAY IT PLEASE THIS HON'BLE TRIBUNAL:"
MAX_ROLE_CHARS = 60


# --------------------------------------------------------------------------- file names
def export_filenames(
    title: str, version_no: int, *, language: str, mode: ExportMode, extension: Literal["docx", "pdf"]
) -> tuple[str, str]:
    """``(ascii_fallback, utf8_name)``: ``<title>_v<n>.<extension>`` for the review copy (the Word one exactly
    as :func:`verdictum.services.docx_export.export_filenames`), ``<title>_v<n>_filing.<extension>`` for the
    filing copy."""
    ascii_base, base = filename_stems(title, export_labels(language).filename_fallback)
    suffix = "_filing" if mode == "filing" else ""
    return f"{ascii_base}_v{version_no}{suffix}.{extension}", f"{base}_v{version_no}{suffix}.{extension}"


def export_disposition(
    title: str, version_no: int, *, language: str, mode: ExportMode, extension: Literal["docx", "pdf"]
) -> str:
    """``attachment`` with an ASCII-safe ``filename`` and an RFC 5987 ``filename*`` (UTF-8)."""
    return attachment_disposition(
        *export_filenames(title, version_no, language=language, mode=mode, extension=extension)
    )


# --------------------------------------------------------------------------- text tests
def is_caps(text: str) -> bool:
    """True when ``text`` has a cased letter and no lowercase one (``[[MISSING: …]]`` markers ignored)."""
    return MISSING_MARKER_RE.sub("", text).isupper()


def _is_versus(text: str) -> bool:
    return _VERSUS_RE.fullmatch(text) is not None


def _role_split(line: str) -> tuple[str, str] | None:
    """``(name, role)`` of a line that ends with an ellipsis and a role ("A. Kumar …Applicant"), else None."""
    matches = list(_ELLIPSIS_RE.finditer(line))
    if not matches:
        return None
    last = matches[-1]
    tail = line[last.end() :].strip()
    if not tail or len(tail) > MAX_ROLE_CHARS or not any(char.isalpha() for char in tail):
        return None
    if any(char.isdigit() for char in tail) and not _ROLE_NUMBER_RE.search(tail):
        return None  # "S.A. NO. ...... OF 2024" is a registry blank, not a party role
    return line[: last.start()].rstrip(), line[last.start() :].strip()


def party_parts(text: str) -> tuple[list[str], str] | None:
    """``(name_lines, role)`` of a party paragraph of a cause title, else None.

    A party paragraph's last line starts with "…" or "..." ("{{case.client_name}}\\n…Applicant"), or ends with
    one followed by the role ("Ramesh Patil …Applicant")."""
    lines = [line.rstrip() for line in text.split("\n")]
    last = lines[-1].strip()
    if last.startswith(("…", "...")):
        split = _role_split(last)
        if split is None or split[0]:
            return None
        return lines[:-1], split[1]
    split = _role_split(last)
    if split is None:
        return None
    name_lines = [*lines[:-1], split[0]] if split[0] else lines[:-1]
    return name_lines, split[1]


def _roman_value(token: str) -> int | None:
    match = _ROMAN_RE.fullmatch(token)
    if match is None or not token:
        return None
    return 10 * len(match.group("tens")) + _ROMAN_UNITS[match.group("units")]


@dataclass(frozen=True)
class ListMarker:
    """A typed list marker: kind, shape (``(``/``""`` and ``.``/``)``), value and the text after it."""

    kind: ListKind
    prefix: str
    suffix: str
    value: int
    rest: str


@dataclass
class _ListRun:
    kind: ListKind
    prefix: str
    suffix: str
    num_id: int
    last: int

    def follows(self, marker: ListMarker) -> bool:
        return (
            self.kind == marker.kind
            and self.prefix == marker.prefix
            and self.suffix == marker.suffix
            and marker.value == self.last + 1
        )


class _ListState:
    """The list runs of one section: an outer run and at most one run nested in it."""

    def __init__(self) -> None:
        self.outer: _ListRun | None = None
        self.inner: _ListRun | None = None
        self.interrupted = False  # a plain paragraph since the outer run's last item

    def reset(self) -> None:
        self.outer = self.inner = None
        self.interrupted = False

    def interrupt(self) -> None:
        self.interrupted = True

    def expects(self, kind: ListKind, value: int) -> bool:
        runs = (self.inner, self.outer)
        return any(run is not None and run.kind == kind and run.last + 1 == value for run in runs)

    def place(self, marker: ListMarker, numbering: _Numbering) -> int:
        """The ``w:numId`` of ``marker``'s paragraph (a continued run, or a new one starting at its value)."""
        if self.inner is not None and self.inner.follows(marker):
            self.inner.last = marker.value
            self.interrupted = False
            return self.inner.num_id
        if self.outer is not None and self.outer.follows(marker):
            self.outer.last = marker.value
            self.inner = None
            self.interrupted = False
            return self.outer.num_id
        nested = (
            self.outer is not None and not self.interrupted and _RANK[marker.kind] > _RANK[self.outer.kind]
        )
        run = _ListRun(
            kind=marker.kind,
            prefix=marker.prefix,
            suffix=marker.suffix,
            num_id=numbering.new_list(marker, level=1 if nested else 0),
            last=marker.value,
        )
        if nested:
            self.inner = run
        else:
            self.outer, self.inner = run, None
        self.interrupted = False
        return run.num_id


def parse_marker(text: str, state: _ListState | None = None) -> ListMarker | None:
    """The typed list marker at the start of ``text``, or None. ``state`` decides whether "i.", "v." and "x."
    continue a letter run (h → i) or are roman numerals."""
    match = _MARKER_RE.match(text)
    if match is None:
        return None
    prefix = match.group("open") or ""
    suffix = match.group("close")
    if prefix and suffix != ")":
        return None
    token = match.group("token")
    rest = text[match.end() :]
    if token.isdigit():
        value = int(token)
        return ListMarker("decimal", prefix, suffix, value, rest) if value >= 1 else None
    if len(token) == 1 and not prefix and suffix == "." and _INITIAL_RE.match(rest):
        return None
    kind: ListKind
    if len(token) > 1:
        roman = _roman_value(token)
        if roman is None:
            return None
        return ListMarker("lowerRoman", prefix, suffix, roman, rest)
    if token.isupper():
        kind, value = "upperLetter", ord(token) - ord("A") + 1
    else:
        kind, value = "lowerLetter", ord(token) - ord("a") + 1
        roman = _roman_value(token)
        if roman is not None and not (state is not None and state.expects("lowerLetter", value)):
            kind, value = "lowerRoman", roman
    return ListMarker(kind, prefix, suffix, value, rest)


# --------------------------------------------------------------------------- numbering part
class _Numbering:
    """Adds one ``w:abstractNum`` and one ``w:num`` per list run to the document's numbering part."""

    def __init__(self, document: Document) -> None:
        self._element = document.part.numbering_part.element
        abstract_ids = [int(e.get(qn("w:abstractNumId"))) for e in self._element.findall(qn("w:abstractNum"))]
        num_ids = [int(e.get(qn("w:numId"))) for e in self._element.findall(qn("w:num"))]
        self._next_abstract = max(abstract_ids, default=-1) + 1
        self._next_num = max(num_ids, default=0) + 1

    def new_list(self, marker: ListMarker, *, level: int) -> int:
        abstract_id = self._next_abstract
        self._next_abstract += 1
        text_at = LIST_TEXT_INDENT_TWIPS * (level + 1)
        abstract = OxmlElement("w:abstractNum")
        abstract.set(qn("w:abstractNumId"), str(abstract_id))
        nsid = OxmlElement("w:nsid")
        nsid.set(qn("w:val"), f"{(0x56440000 + abstract_id) & 0xFFFFFFFF:08X}")
        multi = OxmlElement("w:multiLevelType")
        multi.set(qn("w:val"), "singleLevel")
        lvl = OxmlElement("w:lvl")
        lvl.set(qn("w:ilvl"), "0")
        for tag, value in (
            ("w:start", str(marker.value)),
            ("w:numFmt", marker.kind),
            ("w:lvlText", f"{marker.prefix}%1{marker.suffix}"),
            ("w:lvlJc", "left"),
        ):
            child = OxmlElement(tag)
            child.set(qn("w:val"), value)
            lvl.append(child)
        ppr = OxmlElement("w:pPr")
        tabs = OxmlElement("w:tabs")
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "num")
        tab.set(qn("w:pos"), str(text_at))
        tabs.append(tab)
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), str(text_at))
        ind.set(qn("w:hanging"), str(LIST_TEXT_INDENT_TWIPS))
        ppr.append(tabs)
        ppr.append(ind)
        lvl.append(ppr)
        abstract.append(nsid)
        abstract.append(multi)
        abstract.append(lvl)
        # Every w:abstractNum precedes the first w:num (schema order).
        first_num = self._element.find(qn("w:num"))
        if first_num is not None:
            first_num.addprevious(abstract)
        else:
            cleanup = self._element.find(qn("w:numIdMacAtCleanup"))
            if cleanup is not None:
                cleanup.addprevious(abstract)
            else:
                self._element.append(abstract)

        num_id = self._next_num
        self._next_num += 1
        num = OxmlElement("w:num")
        num.set(qn("w:numId"), str(num_id))
        abstract_ref = OxmlElement("w:abstractNumId")
        abstract_ref.set(qn("w:val"), str(abstract_id))
        override = OxmlElement("w:lvlOverride")
        override.set(qn("w:ilvl"), "0")
        start = OxmlElement("w:startOverride")
        start.set(qn("w:val"), str(marker.value))
        override.append(start)
        num.append(abstract_ref)
        num.append(override)
        cleanup = self._element.find(qn("w:numIdMacAtCleanup"))
        if cleanup is not None:
            cleanup.addprevious(num)
        else:
            self._element.append(num)
        return num_id


def _set_numbering(paragraph: Paragraph, num_id: int) -> None:
    num_pr = paragraph._p.get_or_add_pPr().get_or_add_numPr()
    num_pr.get_or_add_ilvl().val = 0
    num_pr.get_or_add_numId().val = num_id


# --------------------------------------------------------------------------- document setup
def _setup(document: Document, language: str) -> None:
    labels = export_labels(language)
    section = document.sections[0]
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = PAGE_WIDTH
    section.page_height = PAGE_HEIGHT
    section.top_margin = MARGIN_TOP
    section.bottom_margin = MARGIN_BOTTOM
    section.left_margin = MARGIN_LEFT
    section.right_margin = MARGIN_RIGHT
    section.header_distance = HEADER_FOOTER_DISTANCE
    section.footer_distance = HEADER_FOOTER_DISTANCE

    normal = cast(ParagraphStyle, document.styles["Normal"])
    normal.font.name = FILING_FONT
    normal.font.size = FILING_FONT_SIZE
    paragraph_format = normal.paragraph_format
    paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph_format.line_spacing = 1.5
    paragraph_format.space_before = Pt(0)
    paragraph_format.space_after = Pt(8)
    _drop_theme_fonts(normal, COMPLEX_SCRIPT_FONT)
    rpr = normal.element.get_or_add_rPr()
    size = rpr.find(qn("w:sz"))
    if size is not None and rpr.find(qn("w:szCs")) is None:
        size_cs = OxmlElement("w:szCs")  # the size of complex-script (Devanagari) runs
        size_cs.set(qn("w:val"), str(int(FILING_FONT_SIZE.pt * 2)))
        size.addnext(size_cs)
    _set_language(normal, labels.language_tag, labels.complex_script_tag)

    # Lines that end with a manual line break (addresses, party names) are not stretched when justified.
    settings = document.settings.element
    compat = settings.find(qn("w:compat"))
    if compat is not None and compat.find(qn("w:doNotExpandShiftReturn")) is None:
        compat.insert(0, OxmlElement("w:doNotExpandShiftReturn"))


def _core_properties(
    document: Document,
    *,
    draft: Draft,
    version: DraftVersion,
    case: Case,
    firm: Firm,
    exported_at: datetime,
    language: str,
) -> None:
    labels = export_labels(language)
    props = document.core_properties
    props.title = xml_safe(draft.title)[:255]
    props.subject = xml_safe(case.title)[:255]
    props.author = xml_safe(firm.name)[:255]
    props.last_modified_by = xml_safe(firm.name)[:255]
    props.comments = ""  # the clean copy carries no AI notice, not even in its properties
    props.keywords = ""
    props.category = labels.category
    props.content_status = labels.content_status
    props.language = labels.complex_script_tag or labels.language_tag
    props.identifier = ""
    props.version = f"v{version.version_no}"
    props.revision = max(1, version.version_no)
    stamp = exported_at.replace(tzinfo=None, microsecond=0)
    props.created = stamp
    props.modified = stamp


# --------------------------------------------------------------------------- writer
def _write_runs(paragraph: Paragraph, text: str, *, bold: bool = False, underline: bool = False) -> None:
    """``text`` as runs of ``paragraph``: line breaks kept, ``[[MISSING: …]]`` markers bold red."""
    lines = text.split("\n")
    for index, line in enumerate(lines):
        parts: list[tuple[str, bool]] = []  # (text, is a missing-data marker)
        position = 0
        for match in MISSING_MARKER_RE.finditer(line):
            if match.start() > position:
                parts.append((line[position : match.start()], False))
            parts.append((match.group(0), True))
            position = match.end()
        if position < len(line) or not parts:
            parts.append((line[position:], False))
        run: Run | None = None
        for part, marker in parts:
            run = paragraph.add_run(part)
            run.bold = True if bold or marker else None
            run.underline = True if underline else None
            if marker:
                run.font.color.rgb = MARKER_RED
        if run is not None and index < len(lines) - 1:
            run.add_break()


def _clean(text: Any) -> str:
    """A paragraph's text: XML-safe, without trailing spaces on its lines and blank lines around it."""
    lines = [line.rstrip() for line in xml_safe(text).split("\n")]
    return "\n".join(lines).strip("\n").strip()


def section_layout(key: str) -> str:
    """The layout of a section key: ``cause_title``, ``docket``, ``signature``, ``verification``,
    ``list_of_dates`` or ``body``."""
    value = key.casefold()
    if value.startswith("cause_title"):
        return "cause_title"
    if value.startswith("docket"):
        return "docket"
    if "signature" in value:
        return "signature"
    if "verification" in value or "jurat" in value:
        return "verification"
    if "list_of_dates" in value:
        return "list_of_dates"
    return "body"


def _date_row(text: str) -> tuple[str, str] | None:
    """``(date, event)`` of a list-of-dates paragraph "<date> – <event>" (typed marker dropped), else None."""
    marker = parse_marker(text)
    candidate = marker.rest if marker is not None else text
    # The ": " of a "[[MISSING: date]]" marker is no separator: markers are masked before the search.
    masked = MISSING_MARKER_RE.sub(lambda found: "x" * len(found.group(0)), candidate)
    match = _DATE_SEPARATOR_RE.search(masked)
    if match is None:
        return None
    date, event = candidate[: match.start()].strip(), candidate[match.end() :].strip()
    if not date or not event:
        return None
    return date, event


class _FilingWriter:
    def __init__(self, document: Document, language: str) -> None:
        self.document = document
        self.language = language
        self.numbering = _Numbering(document)
        self.has_content = False
        self.page_break_pending = False

    # ---- paragraphs
    def paragraph(
        self,
        text: str,
        *,
        align: WD_ALIGN_PARAGRAPH | None = None,
        bold: bool = False,
        underline: bool = False,
        left_indent: Length | None = None,
        keep_with_next: bool = False,
    ) -> Paragraph:
        paragraph = self.document.add_paragraph()
        paragraph_format = paragraph.paragraph_format
        if align is not None:
            paragraph_format.alignment = align
        if left_indent is not None:
            paragraph_format.left_indent = left_indent
        if keep_with_next:
            paragraph_format.keep_with_next = True
        if self.page_break_pending:
            paragraph_format.page_break_before = True
            self.page_break_pending = False
        self.has_content = True
        _write_runs(paragraph, text, bold=bold, underline=underline)
        return paragraph

    def heading(self, text: str, *, align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.CENTER) -> None:
        self.paragraph(text, align=align, bold=True, underline=True, keep_with_next=True)

    def section_title(self, title: str) -> None:
        """Rule 1: a title in capitals is printed (numbered ones left-aligned), any other is not."""
        if not is_caps(title):
            return
        numbered = title[:1].isdigit()
        self.heading(title, align=WD_ALIGN_PARAGRAPH.LEFT if numbered else WD_ALIGN_PARAGRAPH.CENTER)

    # ---- layouts
    def body(self, texts: Sequence[str], *, verification: bool = False) -> None:
        state = _ListState()
        for text in texts:
            marker = parse_marker(text, state)
            if marker is not None:
                # A numbered line in capitals ("5. FACTS OF THE CASE") is a numbered heading: bold, underlined
                num_id = state.place(marker, self.numbering)
                rest = marker.rest
                emphasised = is_caps(rest) and len(rest) <= MAX_HEADING_CHARS
                paragraph = self.paragraph(
                    rest, bold=emphasised, underline=emphasised, keep_with_next=emphasised
                )
                _set_numbering(paragraph, num_id)
                continue
            if is_caps(text) and (verification or len(text) <= MAX_HEADING_CHARS):
                self.heading(text)
                state.reset()
                continue
            state.interrupt()
            self.paragraph(text)

    def cause_title(self, texts: Sequence[str]) -> None:
        parties = [index for index, text in enumerate(texts) if party_parts(text) is not None]
        first = parties[0] if parties else len(texts)
        last = parties[-1] if parties else len(texts)
        in_title = True
        for index, text in enumerate(texts):
            party = party_parts(text)
            if party is not None:
                self.party(*party)
            elif _is_versus(text):
                self.paragraph(text, align=WD_ALIGN_PARAGRAPH.CENTER)
            elif index < first:
                self.paragraph(text, align=WD_ALIGN_PARAGRAPH.CENTER, bold=True)
            elif index > last and in_title and is_caps(text) and not text.endswith(_SALUTATION_ENDINGS):
                self.heading(text)
            else:
                if index > last:
                    in_title = False
                self.paragraph(text)

    def party(self, name_lines: list[str], role: str) -> None:
        text = "\n".join(name_lines) + "\t" + role if name_lines else "\t" + role
        paragraph = self.paragraph(text, align=WD_ALIGN_PARAGRAPH.LEFT)
        paragraph.paragraph_format.tab_stops.add_tab_stop(TEXT_WIDTH, WD_TAB_ALIGNMENT.RIGHT)

    def signature(self, texts: Sequence[str]) -> None:
        for text in texts:
            first_line = text.split("\n", 1)[0].strip().casefold()
            if first_line.startswith(PLACE_DATE_WORDS):
                self.paragraph(text, align=WD_ALIGN_PARAGRAPH.LEFT)
            else:
                self.paragraph(text, align=WD_ALIGN_PARAGRAPH.LEFT, left_indent=RIGHT_HALF)

    def docket(self, texts: Sequence[str]) -> None:
        for text in texts:
            self.paragraph(text, align=WD_ALIGN_PARAGRAPH.LEFT, left_indent=RIGHT_HALF, bold=is_caps(text))

    def list_of_dates(self, texts: Sequence[str]) -> None:
        rows: list[tuple[str, str]] = []
        for text in texts:
            row = _date_row(text)
            if row is not None:
                rows.append(row)
            elif is_caps(text) and len(text) <= MAX_HEADING_CHARS:
                self.heading(text)
            else:
                self.paragraph(text)
        if rows:
            self.dates_table(rows)

    def dates_table(self, rows: Sequence[tuple[str, str]]) -> None:
        headers = LIST_OF_DATES_HEADERS.get(self.language, LIST_OF_DATES_HEADERS["en"])
        table = self.document.add_table(rows=len(rows) + 1, cols=3)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        table.autofit = False
        for column, width in zip(table.columns, TABLE_WIDTHS, strict=True):
            column.width = width
        header_row = table.rows[0]
        header_row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))  # repeated on every page
        numbered = ((f"{number}.", date, event) for number, (date, event) in enumerate(rows, 1))
        values: list[tuple[str, ...]] = [headers, *numbered]
        for row_index, (row, cells) in enumerate(zip(table.rows, values, strict=True)):
            for column_index, (cell, text) in enumerate(zip(row.cells, cells, strict=True)):
                cell.width = TABLE_WIDTHS[column_index]
                paragraph = cell.paragraphs[0]
                paragraph_format = paragraph.paragraph_format
                paragraph_format.space_before = Pt(0)
                paragraph_format.space_after = Pt(0)
                paragraph_format.line_spacing = 1.15
                if row_index == 0 or column_index == 0:
                    paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
                elif column_index == 1:
                    paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
                _write_runs(paragraph, text, bold=row_index == 0)
        self.has_content = True


def build_filing_docx(
    *, draft: Draft, version: DraftVersion, case: Case, firm: Firm, exported_at: datetime
) -> bytes:
    """Render ``version`` of ``draft`` as the clean court copy (DOCX) in its language."""
    content = version.content if isinstance(version.content, Mapping) else {}
    language = export_language(version)
    document = new_document()
    _setup(document, language)
    writer = _FilingWriter(document, language)
    sections: Sequence[Any] = content.get("sections") or []
    for section in sections:
        if not isinstance(section, Mapping):
            continue
        layout = section_layout(str(section.get("key") or ""))
        texts = [
            text
            for paragraph in section.get("paragraphs") or []
            if isinstance(paragraph, Mapping) and (text := _clean(paragraph.get("text")))
        ]
        if layout == "docket" and writer.has_content:
            writer.page_break_pending = True
        writer.section_title(_clean(section.get("title")))
        if layout == "cause_title":
            writer.cause_title(texts)
        elif layout == "signature":
            writer.signature(texts)
        elif layout == "verification":
            writer.body(texts, verification=True)
        elif layout == "docket":
            writer.docket(texts)
        elif layout == "list_of_dates":
            writer.list_of_dates(texts)
        else:
            writer.body(texts)
        writer.page_break_pending = False  # an empty docket section breaks no page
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
    "EXPORT_MODES",
    "LIST_OF_DATES_HEADERS",
    "TEXT_WIDTH",
    "ExportMode",
    "ListMarker",
    "build_filing_docx",
    "export_disposition",
    "export_filenames",
    "is_caps",
    "parse_marker",
    "party_parts",
    "section_layout",
]

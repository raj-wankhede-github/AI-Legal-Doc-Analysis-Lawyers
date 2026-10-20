"""Builders for the three DOCX documents of the Indian sample set (python-docx).

* ``02_delivery_receipt_hi.docx`` - Hindi goods receipt (माल प्राप्ति पावती) with a table of deliveries
* ``04_reply_notice_mr.docx`` - the drawer's Marathi reply to the legal notice
* ``05_statement_of_account_en.docx`` - the client's English statement of account (ledger)

Every sentence comes from ``case_facts_in.py``. Devanagari text uses the complex-script font slot
(``w:rFonts w:cs="Noto Serif Devanagari"``, ``w:szCs``, ``w:bCs``) and the language tags
``w:lang w:val="en-IN"`` plus ``w:bidi="hi-IN"``/``"mr-IN"``. The output is byte-reproducible via ``docx_documents.normalize_docx`` (fixed ZIP
timestamps, honest minimal ``app.xml``).
"""

from __future__ import annotations

from datetime import UTC, datetime, time
from pathlib import Path

import case_facts_in as f
import docx_documents as dd
from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.oxml.text.font import CT_RPr
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.shared import Cm, Mm, Pt, RGBColor
from docx.styles.style import BaseStyle
from docx.text.paragraph import Paragraph

NAVY = RGBColor(0x1B, 0x2A, 0x4A)
GREY = RGBColor(0x55, 0x55, 0x55)
LATIN_FONT = "Calibri"
DEVANAGARI_FONT = "Noto Serif Devanagari"  # SIL OFL 1.1 (named, not embedded)
BIDI_LANG = {"en": "hi-IN", "hi": "hi-IN", "mr": "mr-IN"}
CORE_LANG = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN"}
PAGE_WORD = {"en": "Page", "hi": "पृष्ठ", "mr": "पृष्ठ"}
CATEGORY = {"en": "Fictional sample document", "hi": "काल्पनिक नमूना दस्तावेज़", "mr": "काल्पनिक नमुना दस्तऐवज"}


# --------------------------------------------------------------------------------------
# Low-level helpers
# --------------------------------------------------------------------------------------
# Child order of w:rPr (ECMA-376 CT_RPr, as in python-docx's CT_RPr._tag_seq, which is not kept on the class).
_RPR_ORDER = (
    "w:rStyle", "w:rFonts", "w:b", "w:bCs", "w:i", "w:iCs", "w:caps", "w:smallCaps", "w:strike", "w:dstrike",
    "w:outline", "w:shadow", "w:emboss", "w:imprint", "w:noProof", "w:snapToGrid", "w:vanish", "w:webHidden",
    "w:color", "w:spacing", "w:w", "w:kern", "w:position", "w:sz", "w:szCs", "w:highlight", "w:u", "w:effect",
    "w:bdr", "w:shd", "w:fitText", "w:vertAlign", "w:rtl", "w:cs", "w:em", "w:lang", "w:eastAsianLayout",
    "w:specVanish", "w:oMath",
)  # fmt: skip


def _rpr_child(rpr: CT_RPr, tag: str) -> BaseOxmlElement:
    """The ``tag`` child of ``rpr``, created at its schema position (Word rejects out-of-order run properties)."""
    found = rpr.find(qn(tag))
    if found is not None:
        return found  # type: ignore[no-any-return]
    element = OxmlElement(tag)
    rpr.insert_element_before(element, *_RPR_ORDER[_RPR_ORDER.index(tag) + 1 :])
    return element


def _complex_script(rpr: CT_RPr, *, size_pt: float | None, bold: bool | None) -> None:
    """Complex-script (Devanagari) font, size and weight on a run or style ``w:rPr``."""
    _rpr_child(rpr, "w:rFonts").set(qn("w:cs"), DEVANAGARI_FONT)
    if bold is not None:
        bcs = _rpr_child(rpr, "w:bCs")
        if not bold:
            bcs.set(qn("w:val"), "0")
    if size_pt is not None:
        _rpr_child(rpr, "w:szCs").set(qn("w:val"), str(round(size_pt * 2)))


def _style(
    style: BaseStyle, size_pt: float, *, bold: bool | None = None, color: RGBColor | None = None, lang: str
) -> None:
    dd._set_style_font(style, LATIN_FONT, size_pt, bold=bold, color=color)
    rpr = style.element.get_or_add_rPr()
    _complex_script(rpr, size_pt=size_pt, bold=bold)
    lang_el = _rpr_child(rpr, "w:lang")
    lang_el.set(qn("w:val"), "en-IN")
    lang_el.set(qn("w:bidi"), BIDI_LANG[lang])


def _bold(paragraph: Paragraph) -> None:
    for run in paragraph.runs:
        run.bold = True
        _complex_script(run._r.get_or_add_rPr(), size_pt=None, bold=True)


def _new_document(*, lang: str, title: str, subject: str, author: str, keywords: str, when: datetime) -> DocxDocument:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin, section.bottom_margin = Cm(2.2), Cm(2.2)
    section.left_margin, section.right_margin = Cm(2.4), Cm(2.2)
    section.header_distance = section.footer_distance = Cm(1.0)

    styles = doc.styles
    body_pt = 11.5 if lang == "en" else 12.0
    normal = styles["Normal"]
    _style(normal, body_pt, lang=lang)
    normal.paragraph_format.space_after = Pt(5)  # type: ignore[attr-defined]
    # Devanagari needs a little more leading for matras above and below the line.
    normal.paragraph_format.line_spacing = 1.15 if lang == "en" else 1.2  # type: ignore[attr-defined]
    _style(styles["Title"], 16, bold=True, color=NAVY, lang=lang)
    _style(styles["Subtitle"], 12, color=NAVY, lang=lang)
    _style(styles["Heading 1"], 12.5, bold=True, color=NAVY, lang=lang)
    for name in ("List Bullet", "Table Grid"):
        _style(styles[name], body_pt, lang=lang)
    styles["Heading 1"].paragraph_format.space_before = Pt(10)  # type: ignore[attr-defined]
    styles["Heading 1"].paragraph_format.space_after = Pt(4)  # type: ignore[attr-defined]

    core = doc.core_properties
    core.title = title
    core.subject = subject
    core.author = author
    core.last_modified_by = author
    core.keywords = keywords
    core.comments = f.FICTION_NOTICE[lang]
    core.category = CATEGORY[lang]
    core.language = CORE_LANG[lang]
    core.created = when
    core.modified = when
    core.revision = 1
    return doc


def _small_grey(paragraph: Paragraph, size_pt: float = 8.5) -> None:
    for run in paragraph.runs:
        run.font.size = Pt(size_pt)
        run.font.color.rgb = GREY
        _complex_script(run._r.get_or_add_rPr(), size_pt=size_pt, bold=None)


def _header_footer(doc: DocxDocument, *, lang: str, header_text: str) -> None:
    """Header text on the right; the fictional notice and the page number in the footer of every page."""
    section = doc.sections[0]
    hp = section.header.paragraphs[0]
    hp.text = header_text
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _small_grey(hp)
    fp = section.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fp.add_run(f"{f.FICTION_NOTICE[lang]} | {PAGE_WORD[lang]} ")
    _small_grey(fp)
    dd._add_page_field(fp)


def _label_value(doc: DocxDocument, label: str, value: str) -> Paragraph:
    """``Label: value`` with a bold label; ``paragraph.text`` stays plain."""
    p = doc.add_paragraph()
    label_run = p.add_run(f"{label}: ")
    label_run.bold = True
    _complex_script(label_run._r.get_or_add_rPr(), size_pt=None, bold=True)
    p.add_run(value)
    p.paragraph_format.space_after = Pt(2)
    return p


def _notice(doc: DocxDocument, lang: str) -> None:
    p = doc.add_paragraph(f.FICTION_NOTICE[lang])
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(14)
    _small_grey(p, 9)


def _table(
    doc: DocxDocument,
    header: tuple[str, ...],
    rows: list[tuple[str, ...]],
    widths_cm: tuple[float, ...],
    *,
    numeric_cols: tuple[int, ...],
    size_pt: float = 10,
) -> None:
    table = doc.add_table(rows=1, cols=len(header))
    table.style = doc.styles["Table Grid"]
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, text in zip(table.rows[0].cells, header, strict=True):
        cell.text = ""
        run = cell.paragraphs[0].add_run(text)
        run.bold = True
        _complex_script(run._r.get_or_add_rPr(), size_pt=None, bold=True)
        dd._shade(cell, "E8EBF1")
    for values in rows:
        cells = table.add_row().cells
        for col, (cell, text) in enumerate(zip(cells, values, strict=True)):
            cell.text = text
            if col in numeric_cols:
                cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    dd._set_col_widths([r.cells for r in table.rows], widths_cm)
    for row in table.rows:
        for cell in row.cells:
            for par in cell.paragraphs:
                par.paragraph_format.space_after = Pt(0)
                for run in par.runs:
                    run.font.size = Pt(size_pt)
                    _complex_script(run._r.get_or_add_rPr(), size_pt=size_pt, bold=None)
    dd._keep_table_together(table)


def _signature(doc: DocxDocument, lines: tuple[str, ...], *, first_bold: bool = False) -> None:
    for index, line in enumerate(lines):
        p = doc.add_paragraph(line)
        p.paragraph_format.space_after = Pt(0)
        if index == 0:
            p.paragraph_format.space_before = Pt(14)
        if first_bold and index == 0:
            _bold(p)
        p.paragraph_format.keep_with_next = index < len(lines) - 1


# --------------------------------------------------------------------------------------
# 02 - माल प्राप्ति पावती (Hindi)
# --------------------------------------------------------------------------------------
def build_delivery_receipt(out: Path) -> None:
    """Create ``02_delivery_receipt_hi.docx``."""
    when = datetime.combine(f.RECEIPT_DATE, time(16, 20), tzinfo=UTC)
    doc = _new_document(
        lang="hi",
        title=f.RECEIPT_TITLE_HI,
        subject=f"{f.SITE.hi} – {f.DRAWER_BUSINESS.hi}",
        author=f.SUPERVISOR.hi,
        keywords=f"पावती; {'; '.join(inv.no for inv in f.INVOICES)}",
        when=when,
    )
    _header_footer(doc, lang="hi", header_text=f"{f.DRAWER_BUSINESS.hi} | {f.SITE.hi}")

    title = doc.add_paragraph(f.RECEIPT_TITLE_HI, style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph(f.SITE.hi, style="Subtitle")
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for label, value in f.RECEIPT_FIELDS_HI:
        _label_value(doc, label, value)

    sentences = f.RECEIPT_SENTENCES_HI
    doc.add_paragraph(sentences[0]).paragraph_format.space_before = Pt(8)
    intro = doc.add_paragraph(sentences[1])
    intro.paragraph_format.keep_with_next = True
    rows: list[tuple[str, ...]] = [
        (
            f"{f.deva_digits(str(i))}.",
            f.deva_digits(f.dmy(inv.issued)),
            inv.no,
            inv.description_hi,
            inv.quantity_hi,
            f.in_number(inv.amount),
        )
        for i, inv in enumerate(f.INVOICES, start=1)
    ]
    rows.append(("", "", "", f.RECEIPT_TOTAL_LABEL_HI, "", f"₹{f.in_number(f.INVOICE_TOTAL)}"))
    _table(doc, f.RECEIPT_TABLE_HEADER_HI, rows, (1.0, 2.4, 3.4, 5.4, 2.2, 2.2), numeric_cols=(5,))
    doc.add_paragraph()
    for sentence in sentences[2:]:
        doc.add_paragraph(sentence)
    _signature(doc, f.RECEIPT_SIGNATURE_HI, first_bold=True)
    _notice(doc, "hi")

    doc.save(str(out))
    dd.normalize_docx(out, when)


# --------------------------------------------------------------------------------------
# 04 - नोटिशीस उत्तर (Marathi)
# --------------------------------------------------------------------------------------
def build_reply_notice(out: Path) -> None:
    """Create ``04_reply_notice_mr.docx``."""
    when = datetime.combine(f.REPLY_DATE, time(12, 10), tzinfo=UTC)
    doc = _new_document(
        lang="mr",
        title=f"नोटिशीस उत्तर – धनादेश क्र. {f.deva_digits(f.CHEQUE_NO)}",
        subject=f"{f.DRAWER.mr} – {f.CLIENT.mr}",
        author=f.DRAWER_ADVOCATE.mr,
        keywords=f"उत्तर; धनादेश; कलम १३८; {f.LAW_FIRM_FILE_NO}",
        when=when,
    )
    _header_footer(doc, lang="mr", header_text=f"{f.DRAWER_ADVOCATE.mr} | {f.REPLY_REF_MR}")

    for index, line in enumerate(f.REPLY_HEADER_MR):
        p = doc.add_paragraph(line)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        if index == 0:
            _bold(p)
    dd._bottom_border(p)
    p.paragraph_format.space_after = Pt(10)
    ref = doc.add_paragraph(f.REPLY_REF_MR)
    ref.paragraph_format.space_after = Pt(0)
    doc.add_paragraph(f"दि. {f.deva_digits(f.dmy(f.REPLY_DATE))}")
    for line in f.REPLY_ADDRESSEE_MR:
        doc.add_paragraph(line).paragraph_format.space_after = Pt(0)
    subject = doc.add_paragraph(f.REPLY_SUBJECT_MR)
    subject.paragraph_format.space_before = Pt(10)
    _bold(subject)
    doc.add_paragraph(f.REPLY_REFERENCE_MR)
    doc.add_paragraph(f.REPLY_SALUTATION_MR)
    doc.add_paragraph(f.REPLY_INTRO_MR)
    for number, sentences in enumerate(f.REPLY_PARAGRAPHS_MR, start=1):
        p = doc.add_paragraph(f"{f.deva_digits(str(number))}. " + " ".join(sentences))
        p.paragraph_format.left_indent = Cm(0.6)
        p.paragraph_format.first_line_indent = Cm(-0.6)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    doc.add_paragraph(f.REPLY_DEMAND_MR)
    _signature(doc, f.REPLY_SIGNATURE_MR)
    copy = doc.add_paragraph(f.REPLY_COPY_MR)
    copy.paragraph_format.space_before = Pt(12)
    _notice(doc, "mr")

    doc.save(str(out))
    dd.normalize_docx(out, when)


# --------------------------------------------------------------------------------------
# 05 - Statement of account (English)
# --------------------------------------------------------------------------------------
def build_statement_of_account(out: Path) -> None:
    """Create ``05_statement_of_account_en.docx``."""
    when = datetime.combine(f.STATEMENT_DATE, time(10, 30), tzinfo=UTC)
    doc = _new_document(
        lang="en",
        title=f"Statement of account – {f.DRAWER_BUSINESS.en}",
        subject=f"{f.CLIENT.en} – {f.DRAWER_BUSINESS.en}, {f.dmy(f.STATEMENT_FROM)} to {f.dmy(f.STATEMENT_DATE)}",
        author=f.CLIENT.en,
        keywords=f"ledger; statement of account; cheque {f.CHEQUE_NO}",
        when=when,
    )
    _header_footer(doc, lang="en", header_text=f"{f.CLIENT.en} | Statement of account")

    name = doc.add_paragraph(f.CLIENT.en, style="Title")
    name.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for line in (f.CLIENT_ADDRESS, f"GSTIN: {f.CLIENT_GSTIN} (fictional) | {f.CLIENT_EMAIL}"):
        p = doc.add_paragraph(line)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
    dd._bottom_border(p)
    p.paragraph_format.space_after = Pt(10)
    heading = doc.add_paragraph(f.STATEMENT_TITLE, style="Heading 1")
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for label, value in f.STATEMENT_FIELDS:
        _label_value(doc, label, value)
    last_field = doc.paragraphs[-1]
    last_field.paragraph_format.space_after = Pt(8)
    _table(
        doc,
        f.STATEMENT_HEADER,
        list(f.statement_rows()),
        (2.0, 5.7, 3.1, 1.7, 1.7, 2.2),  # 16.4 cm = the text width; reference numbers and balances do not wrap
        numeric_cols=(3, 4, 5),
        size_pt=9.5,
    )
    totals = doc.add_paragraph(f.STATEMENT_TOTALS)
    totals.paragraph_format.space_before = Pt(8)
    doc.add_paragraph("Notes", style="Heading 1")
    for note in f.STATEMENT_NOTES:
        doc.add_paragraph(note, style="List Bullet").paragraph_format.space_after = Pt(1)
    _signature(doc, f.STATEMENT_SIGNATURE, first_bold=True)
    _notice(doc, "en")
    doc.paragraphs[-1].paragraph_format.space_before = Pt(8)

    doc.save(str(out))
    dd.normalize_docx(out, when)

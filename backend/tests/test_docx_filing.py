"""Filing copy (court-style DOCX) of a draft version: page setup and Normal style, nothing of the review
copy (title block, notice, header/footer text, sources, missing list, comments, highlights), missing-data
markers in bold red, the cause title (court lines, party lines with a right tab, V/s, document title), printed
and hidden section titles, real Word numbering (typed markers removed, restarts, kinds, nesting, two-digit
numbers), the list of dates as a table, the docket on a new page, signature blocks, Hindi/Marathi language
tags and the download file names."""

from __future__ import annotations

import io
import uuid
import zipfile
from datetime import UTC, datetime
from typing import Any

import pytest
from docx import Document as load_docx
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Cm, Length, Mm, Pt, RGBColor

from verdictum.models import Case, Draft, DraftVersion, Firm
from verdictum.services import docx_export
from verdictum.services.docx_filing import (
    LIST_OF_DATES_HEADERS,
    TEXT_WIDTH,
    build_filing_docx,
    export_disposition,
    export_filenames,
    is_caps,
    parse_marker,
    party_parts,
    section_layout,
)
from verdictum.services.drafting import build_content

RED = RGBColor(0xC0, 0x00, 0x00)
HALF = Length(TEXT_WIDTH // 2).twips  # lengths are stored in twips: compare twips


def paragraph(pid: str, text: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": pid,
        "text": text,
        "sources": [],
        "support": "no_source",
        "needs_review": False,
        "review_note": None,
        "edited": False,
        **extra,
    }


def section(key: str, title: str, *texts: str, kind: str = "fixed") -> dict[str, Any]:
    return {
        "key": key,
        "title": title,
        "kind": kind,
        "paragraphs": [paragraph(f"p-{key[:4]}{n:04d}", text) for n, text in enumerate(texts)],
    }


def build(sections: list[dict[str, Any]], *, language: str = "en", title: str = "Securitisation application"):
    """``(document, bytes)`` of the filing copy of a version with ``sections``."""
    generation = None if language == "hu" else {"output_language": language}
    content = build_content([dict(s) for s in sections], context=None, generation=generation)
    content["missing_information"] = ["date of the demand notice"]
    firm = Firm(id=uuid.uuid4(), name="Example Legal LLP", slug="ex", legal_profile="in")
    case = Case(
        id=uuid.uuid4(),
        firm_id=firm.id,
        title="Patil v. Example Bank",
        reference_no="SA/2026/1",
        case_type="sarfaesi",
        procedural_stage="filing",
        created_by_id=uuid.uuid4(),
    )
    draft = Draft(id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, title=title)
    version = DraftVersion(
        id=uuid.uuid4(), draft_id=draft.id, version_no=2, source="ai_generate", content=content
    )
    data = build_filing_docx(
        draft=draft,
        version=version,
        case=case,
        firm=firm,
        exported_at=datetime(2026, 12, 11, 9, 0, tzinfo=UTC),
    )
    return load_docx(io.BytesIO(data)), data


def find(document: Any, startswith: str) -> Any:
    return next(p for p in document.paragraphs if p.text.startswith(startswith))


def num_id(p: Any) -> int | None:
    num_pr = p._p.pPr.numPr if p._p.pPr is not None else None
    return None if num_pr is None else int(num_pr.numId.val)


def level_of(document: Any, num: int) -> dict[str, Any]:
    """numFmt, lvlText, start, startOverride and indentation of the list ``num``."""
    numbering = document.part.numbering_part.element
    num_el = next(n for n in numbering.findall(qn("w:num")) if n.get(qn("w:numId")) == str(num))
    abstract_id = num_el.find(qn("w:abstractNumId")).get(qn("w:val"))
    override = num_el.find(f"{qn('w:lvlOverride')}/{qn('w:startOverride')}")
    abstract = next(
        a for a in numbering.findall(qn("w:abstractNum")) if a.get(qn("w:abstractNumId")) == abstract_id
    )
    lvl = abstract.find(qn("w:lvl"))
    ind = lvl.find(f"{qn('w:pPr')}/{qn('w:ind')}")
    return {
        "fmt": lvl.find(qn("w:numFmt")).get(qn("w:val")),
        "text": lvl.find(qn("w:lvlText")).get(qn("w:val")),
        "start": int(lvl.find(qn("w:start")).get(qn("w:val"))),
        "override": int(override.get(qn("w:val"))),
        "left": int(ind.get(qn("w:left"))),
        "hanging": int(ind.get(qn("w:hanging"))),
    }


SA = [
    section(
        "cause_title",
        "Cause title",
        "IN THE DEBTS RECOVERY TRIBUNAL – I AT PUNE",
        "SECURITISATION APPLICATION NO. ______ OF 20__",
        "IN",
        "Ramesh Kumar Patil,\nAge 45 years, Occ.: Business,\nR/o. Pune\n…Applicant",
        "V/s",
        "Example Co-operative Bank Ltd. …Respondent No. 1",
        "APPLICATION UNDER SECTION 17 OF THE SARFAESI ACT, 2002",
        "MAY IT PLEASE THIS HON'BLE TRIBUNAL:",
    ),
    section(
        "facts",
        "FACTS OF THE CASE",
        "1. The Applicant owns the secured asset.",
        "2. The Respondent issued a notice dated [[MISSING: date of the demand notice]].",
        "a) The notice was never served;",
        "b) The amount is wrong.",
        *(f"{n}. Fact number {n}." for n in range(3, 12)),
        kind="ai",
    ),
    section(
        "grounds", "Grounds", "A. Because the notice was not served.", "B. Because of the second ground."
    ),
    section(
        "prayer",
        "PRAYER",
        "It is therefore prayed that this Hon'ble Tribunal may be pleased to:",
        "a. set aside the measures;",
        "b. grant any other relief.",
    ),
    section("signature", "Signature", "Place: Pune\nDate: ______", "Advocate for the Applicant"),
    section(
        "verification",
        "Verification",
        "VERIFICATION",
        "I, the Applicant, verify that paragraphs 1 to 11 are true.",
    ),
    section(
        "synopsis_list_of_dates",
        "LIST OF DATES AND EVENTS",
        "The Applicant relies on these dates:",
        "12.03.2019 – Loan sanctioned.",
        "05.06.2023 - Notice under Section 13(2).",
        "[[MISSING: date]]: Possession notice.",
    ),
    section("docket", "Docket", "IN THE DEBTS RECOVERY TRIBUNAL – I AT PUNE", "=====\nSA\n=====", "Filed by"),
]


@pytest.fixture(scope="module")
def sa() -> tuple[Any, bytes]:
    return build(SA)


# --------------------------------------------------------------------------- page and Normal style
def test_page_setup_and_normal_style(sa):
    document, data = sa
    page = document.sections[0]
    assert abs(page.page_width - Mm(210)) < Mm(1) and abs(page.page_height - Mm(297)) < Mm(1)
    assert (page.top_margin.twips, page.bottom_margin.twips) == (Cm(3.81).twips, Cm(3.81).twips)
    assert (page.left_margin.twips, page.right_margin.twips) == (Cm(4.44).twips, Cm(2.54).twips)
    assert page.header_distance.twips == page.footer_distance.twips == Cm(1.27).twips
    normal = document.styles["Normal"]
    assert normal.font.name == "Times New Roman" and normal.font.size == Pt(14)
    fmt = normal.paragraph_format
    assert fmt.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert fmt.line_spacing == 1.5 and fmt.space_before == Pt(0) and fmt.space_after == Pt(8)
    rpr = normal.element.rPr
    fonts = rpr.find(qn("w:rFonts"))
    assert fonts.get(qn("w:ascii")) == fonts.get(qn("w:hAnsi")) == "Times New Roman"
    assert fonts.get(qn("w:cs")) == "Nirmala UI" and fonts.get(qn("w:asciiTheme")) is None
    assert rpr.find(qn("w:szCs")).get(qn("w:val")) == "28"
    assert rpr.find(qn("w:lang")).get(qn("w:val")) == "en-IN"
    # values live in the Normal style: body paragraphs carry no direct font or spacing
    body = find(document, "It is therefore prayed")
    assert body.paragraph_format.alignment is None and body.paragraph_format.space_after is None
    assert all(run.font.name is None and run.font.size is None for run in body.runs)
    settings = zipfile.ZipFile(io.BytesIO(data)).read("word/settings.xml")
    assert b"<w:doNotExpandShiftReturn/>" in settings


def test_none_of_the_review_copy_parts(sa):
    document, data = sa
    texts = [p.text for p in document.paragraphs]
    assert "Securitisation application" not in texts  # no title block
    assert not any(p.style.name in ("Title", "Heading 1", "List Bullet") for p in document.paragraphs)
    for label in ("AI-assisted draft", "Sources", "Missing information", "Case:", "Version", "Page"):
        assert not any(label in text for text in texts), label
    page = document.sections[0]
    assert all(not p.text for p in page.header.paragraphs) and all(not p.text for p in page.footer.paragraphs)
    package = zipfile.ZipFile(io.BytesIO(data))
    assert "word/comments.xml" not in package.namelist()
    body = package.read("word/document.xml")
    assert b"w:highlight" not in body and b'w:instr="PAGE"' not in body and b"w:commentReference" not in body
    assert all(text.strip() for text in texts)  # never an empty paragraph
    props = document.core_properties
    assert props.title == "Securitisation application" and props.author == "Example Legal LLP"
    assert props.comments == "" and "@" not in props.author + props.last_modified_by
    assert props.language == "en-IN"


def test_missing_markers_are_bold_red_and_nothing_else_is_red(sa):
    document, _ = sa
    item = find(document, "The Respondent issued a notice")
    marker = next(run for run in item.runs if run.text.startswith("[[MISSING"))
    assert marker.text == "[[MISSING: date of the demand notice]]"
    assert marker.bold is True and marker.font.color.rgb == RED
    plain = [run for run in item.runs if not run.text.startswith("[[MISSING")]
    assert plain and all(run.font.color.rgb is None and run.bold is None for run in plain)


# --------------------------------------------------------------------------- cause title
def test_cause_title_court_lines_parties_versus_and_document_title(sa):
    document, _ = sa
    court = find(document, "IN THE DEBTS RECOVERY TRIBUNAL")
    assert court.alignment == WD_ALIGN_PARAGRAPH.CENTER and all(run.bold for run in court.runs)
    blank = find(document, "SECURITISATION APPLICATION NO.")  # a registry blank, not a party line
    assert blank.alignment == WD_ALIGN_PARAGRAPH.CENTER and all(run.bold for run in blank.runs)
    assert find(document, "IN").alignment == WD_ALIGN_PARAGRAPH.CENTER

    applicant = find(document, "Ramesh Kumar Patil")
    assert applicant.text == "Ramesh Kumar Patil,\nAge 45 years, Occ.: Business,\nR/o. Pune\t…Applicant"
    assert applicant.alignment == WD_ALIGN_PARAGRAPH.LEFT
    stops = list(applicant.paragraph_format.tab_stops)
    assert [(s.position.twips, s.alignment) for s in stops] == [(TEXT_WIDTH.twips, WD_TAB_ALIGNMENT.RIGHT)]
    assert abs(TEXT_WIDTH - Cm(14.02)) < Cm(0.01)
    respondent = find(document, "Example Co-operative Bank")
    assert respondent.text == "Example Co-operative Bank Ltd.\t…Respondent No. 1"  # name and role on one line

    versus = find(document, "V/s")
    assert versus.alignment == WD_ALIGN_PARAGRAPH.CENTER and not any(run.bold for run in versus.runs)
    title = find(document, "APPLICATION UNDER SECTION 17")
    assert title.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert all(run.bold and run.underline for run in title.runs)
    address = find(document, "MAY IT PLEASE")
    assert address.alignment is None and not any(run.bold for run in address.runs)  # a justified body line


def test_party_lines_and_versus_recognition():
    assert party_parts("A. Kumar\n…Applicant") == (["A. Kumar"], "…Applicant")
    assert party_parts("A. Kumar ...Defendant No.2") == (["A. Kumar"], "...Defendant No.2")
    assert party_parts("…Applicant") == ([], "…Applicant")
    assert party_parts("S.A. NO. ...... OF 2024") is None  # a registry blank with dots
    assert party_parts("IN THE DEBTS RECOVERY TRIBUNAL") is None
    assert party_parts("The applicant waited...") is None


def test_section_layouts_by_key():
    assert section_layout("cause_title") == section_layout("cause_title_ia") == "cause_title"
    assert section_layout("advocate_signature") == "signature"
    assert section_layout("verification") == section_layout("jurat") == "verification"
    assert section_layout("docket") == section_layout("docket_back") == "docket"
    assert section_layout("synopsis_list_of_dates") == "list_of_dates"
    assert section_layout("facts") == section_layout("title_cause") == "body"


# --------------------------------------------------------------------------- rule 1: section titles
def test_only_titles_in_capitals_are_printed():
    document, _ = build(
        [
            section("facts", "FACTS OF THE CASE", "The facts."),
            section("details", "5. PARTICULARS OF THE APPLICANT", "The particulars."),
            section("grounds", "Grounds", "The grounds."),
            section("notes", "Cause title", "Notes."),
        ]
    )
    texts = [p.text for p in document.paragraphs]
    assert texts == [
        "FACTS OF THE CASE",
        "The facts.",
        "5. PARTICULARS OF THE APPLICANT",
        "The particulars.",
        "The grounds.",
        "Notes.",
    ]
    centred, numbered = document.paragraphs[0], document.paragraphs[2]
    assert centred.alignment == WD_ALIGN_PARAGRAPH.CENTER and numbered.alignment == WD_ALIGN_PARAGRAPH.LEFT
    for heading in (centred, numbered):
        assert all(run.bold and run.underline for run in heading.runs)
        assert heading.paragraph_format.keep_with_next is True
    assert num_id(numbered) is None  # a printed title is never a list item


def test_headings_inside_sections_and_their_limits():
    long_caps = "THE APPLICANT " * 10  # 140 characters in capitals: a body paragraph, not a heading
    document, _ = build([section("body", "Body", "PRAYER", long_caps.strip(), "MISSING [[MISSING: x]]")])
    prayer = find(document, "PRAYER")
    assert prayer.alignment == WD_ALIGN_PARAGRAPH.CENTER and all(r.bold and r.underline for r in prayer.runs)
    assert find(document, "THE APPLICANT THE").alignment is None
    assert find(document, "MISSING [[").alignment == WD_ALIGN_PARAGRAPH.CENTER  # markers are ignored


def test_capitals_test():
    assert is_caps("FACTS OF THE CASE") and is_caps("5. FACTS") and is_caps("HON'BLE [[MISSING: court]]")
    assert not is_caps("Grounds") and not is_caps("V/s") and not is_caps("12.03.2019") and not is_caps("")
    assert not is_caps("तथ्य")  # Devanagari has no capitals: never a heading


# --------------------------------------------------------------------------- rule 4: numbering
def test_typed_markers_become_real_numbering(sa):
    document, _ = sa
    first = find(document, "The Applicant owns the secured asset.")
    assert first.text == "The Applicant owns the secured asset."  # the typed "1. " is removed
    facts = [
        find(document, text) for text in ("The Applicant owns", "The Respondent issued", "Fact number 3.")
    ]
    ids = {num_id(p) for p in facts}
    assert len(ids) == 1 and None not in ids  # one list: 1, 2, (nested a, b), 3 … 11
    level = level_of(document, ids.pop())
    assert level == {"fmt": "decimal", "text": "%1.", "start": 1, "override": 1, "left": 567, "hanging": 567}
    for n in (10, 11):  # two-digit numbers continue the same list
        assert num_id(find(document, f"Fact number {n}.")) == num_id(first)


def test_letter_run_inside_a_decimal_run_is_indented_one_level(sa):
    document, _ = sa
    a, b = find(document, "The notice was never served"), find(document, "The amount is wrong.")
    assert num_id(a) == num_id(b) != num_id(find(document, "The Applicant owns"))
    assert level_of(document, num_id(a)) == {
        "fmt": "lowerLetter",
        "text": "%1)",
        "start": 1,
        "override": 1,
        "left": 1134,
        "hanging": 567,
    }


def test_lists_restart_in_every_section_and_keep_their_kind(sa):
    document, _ = sa
    grounds = find(document, "Because the notice was not served.")
    assert level_of(document, num_id(grounds))["fmt"] == "upperLetter"
    assert num_id(find(document, "Because of the second ground.")) == num_id(grounds)
    prayer = find(document, "set aside the measures;")
    level = level_of(document, num_id(prayer))
    assert (level["fmt"], level["text"], level["override"], level["left"]) == ("lowerLetter", "%1.", 1, 567)
    # the facts' a), b) and the prayer's a., b. are different lists: each restarts at a
    assert num_id(prayer) != num_id(find(document, "The notice was never served"))
    all_ids = [num_id(p) for p in document.paragraphs if num_id(p) is not None]
    numbering = document.part.numbering_part.element
    used = {n.get(qn("w:numId")) for n in numbering.findall(qn("w:num"))}
    assert {str(i) for i in all_ids} <= used


def test_numbering_follows_the_typed_values():
    document, _ = build(
        [
            section(
                "facts",
                "Facts",
                "1. First.",
                "2. Second.",
                "4. Fourth (typed after 2).",
                "(i) a roman point;",
                "(ii) another one.",
                "A. K. Sharma is the manager.",
                "h. eighth letter.",
            ),
            section("more", "More", "1. Again one.", "a. one", "h. eight"),
        ]
    )
    fourth = find(document, "Fourth")
    assert num_id(fourth) != num_id(find(document, "First."))  # a skipped value starts a new run …
    assert level_of(document, num_id(fourth))["override"] == 4  # … at the typed value
    roman = level_of(document, num_id(find(document, "a roman point;")))
    assert (roman["fmt"], roman["text"], roman["left"]) == ("lowerRoman", "(%1)", 1134)
    assert num_id(find(document, "another one.")) == num_id(find(document, "a roman point;"))
    initials = find(document, "A. K. Sharma")  # initials are no list marker
    assert initials.text == "A. K. Sharma is the manager." and num_id(initials) is None
    again = find(document, "Again one.")
    assert (
        num_id(again) != num_id(find(document, "First."))
        and level_of(document, num_id(again))["override"] == 1
    )


def test_marker_parsing():
    assert parse_marker("1. Text").kind == "decimal"
    assert (m := parse_marker("(12) Text")) is not None and (m.value, m.prefix, m.suffix) == (12, "(", ")")
    assert (
        parse_marker("10.The") is None
        and parse_marker("1.5 lakh") is None
        and parse_marker("2026. Text") is None
    )
    assert parse_marker("(A) Text").kind == "upperLetter" and parse_marker("a) Text").kind == "lowerLetter"
    assert (m := parse_marker("iv. Text")) is not None and (m.kind, m.value) == ("lowerRoman", 4)
    assert parse_marker("i. Text").kind == "lowerRoman"  # no letter run expects i
    assert parse_marker("i.e. not a marker") is None and parse_marker("(1. odd") is None
    assert parse_marker("iiii. Text") is None


def test_verification_heading_and_numbering():
    document, _ = build(
        [section("verification", "Verification", "VERIFICATION", "1. I verify paragraph one.", "2. And two.")]
    )
    heading = find(document, "VERIFICATION")
    assert heading.alignment == WD_ALIGN_PARAGRAPH.CENTER and all(
        r.bold and r.underline for r in heading.runs
    )
    assert num_id(find(document, "I verify")) == num_id(find(document, "And two.")) is not None


# --------------------------------------------------------------------------- other layouts
def test_list_of_dates_is_a_table_with_serial_numbers(sa):
    document, _ = sa
    assert len(document.tables) == 1
    table = document.tables[0]
    rows = [[cell.text for cell in row.cells] for row in table.rows]
    assert rows == [
        list(LIST_OF_DATES_HEADERS["en"]),
        ["1.", "12.03.2019", "Loan sanctioned."],
        ["2.", "05.06.2023", "Notice under Section 13(2)."],
        ["3.", "[[MISSING: date]]", "Possession notice."],  # the marker's own ": " is no separator
    ]
    assert rows[0] == ["Sr. No.", "Date", "Particulars of events"]
    assert all(run.bold for run in table.rows[0].cells[0].paragraphs[0].runs)
    assert table.style.name == "Table Grid"
    marker = table.rows[3].cells[1].paragraphs[0].runs[0]
    assert marker.font.color.rgb == RED and marker.bold is True
    # a paragraph without a separator comes before the table, the printed title before it
    body = list(document.element.body)
    intro = find(document, "The Applicant relies on these dates:")
    assert body.index(intro._p) < body.index(table._tbl)
    assert find(document, "LIST OF DATES AND EVENTS").alignment == WD_ALIGN_PARAGRAPH.CENTER


def test_docket_starts_on_a_new_page_in_the_right_half(sa):
    document, _ = sa
    docket = [p for p in document.paragraphs if p.paragraph_format.page_break_before]
    assert [p.text for p in docket] == ["IN THE DEBTS RECOVERY TRIBUNAL – I AT PUNE"]
    first = docket[0]
    assert first.paragraph_format.left_indent.twips == HALF and all(run.bold for run in first.runs)
    rule = find(document, "=====")
    assert rule.text == "=====\nSA\n=====" and rule.paragraph_format.left_indent.twips == HALF
    filed = find(document, "Filed by")
    assert filed.paragraph_format.left_indent.twips == HALF and not any(run.bold for run in filed.runs)


def test_a_docket_first_or_empty_breaks_no_page():
    document, _ = build(
        [
            section("docket", "Docket", "FIRST PAGE"),
            section("docket_2", "Docket"),
            section("body", "B", "Text."),
        ]
    )
    assert not any(p.paragraph_format.page_break_before for p in document.paragraphs)


def test_signature_place_and_date_left_the_rest_in_the_right_half(sa):
    document, _ = sa
    place = find(document, "Place: Pune")
    assert place.paragraph_format.left_indent is None and place.alignment == WD_ALIGN_PARAGRAPH.LEFT
    advocate = find(document, "Advocate for the Applicant")
    assert (
        advocate.paragraph_format.left_indent.twips == HALF and advocate.alignment == WD_ALIGN_PARAGRAPH.LEFT
    )
    assert num_id(advocate) is None


def test_untrusted_text_is_written_as_text():
    document, _ = build([section("body", "Body", "Text <w:t>evil</w:t>]]></x> &amp; \x01control\x0b end")])
    assert find(document, "Text <w:t>").text == "Text <w:t>evil</w:t>]]></x> &amp; control end"


# --------------------------------------------------------------------------- languages
@pytest.mark.parametrize(("language", "complex_script"), [("hi", "hi-IN"), ("mr", "mr-IN")])
def test_devanagari_drafts_get_their_complex_script_language(language, complex_script):
    document, _ = build(
        [section("facts", "तथ्य", "1. पहला अनुच्छेद।", "दूसरा अनुच्छेद।"), section("list_of_dates", "x", "१ – घटना")],
        language=language,
    )
    lang = document.styles["Normal"].element.rPr.find(qn("w:lang"))
    assert lang.get(qn("w:val")) == "en-IN" and lang.get(qn("w:bidi")) == complex_script
    assert document.core_properties.language == complex_script
    texts = [p.text for p in document.paragraphs]
    assert "तथ्य" not in texts  # a Devanagari title is never printed
    plain = find(document, "दूसरा")
    assert plain.alignment is None and not any(run.bold for run in plain.runs)  # never a heading
    assert num_id(find(document, "पहला")) is not None
    assert [c.text for c in document.tables[0].rows[0].cells] == list(LIST_OF_DATES_HEADERS[language])


# --------------------------------------------------------------------------- file names
def test_file_names():
    review = export_filenames("Keresetlevél – tervezet", 3, language="hu", mode="review", extension="docx")
    assert review == docx_export.export_filenames("Keresetlevél – tervezet", 3, language="hu")
    assert export_disposition(
        "Keresetlevél – tervezet", 3, language="hu", mode="review", extension="docx"
    ) == docx_export.content_disposition("Keresetlevél – tervezet", 3, language="hu")
    assert export_filenames("Vakil Patra", 2, language="en", mode="filing", extension="docx") == (
        "Vakil_Patra_v2_filing.docx",
        "Vakil Patra_v2_filing.docx",
    )
    assert (
        export_filenames("Vakil Patra", 2, language="en", mode="review", extension="pdf")[0]
        == "Vakil_Patra_v2.pdf"
    )
    assert export_filenames("कायदेशीर नोटीस", 1, language="mr", mode="filing", extension="pdf") == (
        "draft_v1_filing.pdf",
        "कायदेशीर नोटीस_v1_filing.pdf",
    )
    disposition = export_disposition("Vakil Patra", 2, language="en", mode="filing", extension="pdf")
    assert (
        disposition
        == "attachment; filename=\"Vakil_Patra_v2_filing.pdf\"; filename*=UTF-8''Vakil%20Patra_v2_filing.pdf"
    )

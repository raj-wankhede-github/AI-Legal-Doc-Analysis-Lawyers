"""Fixed-text placeholder rendering (injection safety, dates and markers per language) and the default
template library."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from tests.factories import make_case, make_firm, make_user
from tests.test_drafts_helpers import EXTRA_TAXONOMY
from verdictum.errors import AppError
from verdictum.models import Template
from verdictum.schemas.templates import MAX_FIXED_TEXT, MAX_INSTRUCTIONS, SECTION_KEY_RE, TemplateIn
from verdictum.services import taxonomy
from verdictum.services.drafting import render_fixed_section
from verdictum.services.template_library import DEFAULT_TEMPLATES, REQUIRED_TAXONOMY
from verdictum.services.templates import (
    ALLOWED_PLACEHOLDERS,
    MISSING_VALUE_LABELS,
    format_date,
    hu_date,
    install_default_templates,
    local_today,
    missing_taxonomy,
    placeholder_values,
    render_fixed_text,
    unknown_placeholders,
    validate_template,
)

VALUES: dict[str, str | None] = {
    "case.title": "Építő-Mester Kft. kontra Lakóház Beruházó Zrt.",
    "case.reference_no": "KT/2026/0412",
    "case.client_name": "Építő-Mester Kft.",
    "case.opposing_party": "Lakóház Beruházó Zrt.",
    "today": "2026. október 17.",
    "firm.name": "Kovács & Társai Ügyvédi Iroda",
    # the court details of the case and the drafting advocate's profile (2026-12-11, India DRT templates)
    "case.court_name": "Fővárosi Törvényszék",
    "case.court_case_number": "12.P.20.123/2026",
    "case.cnr_number": "MHPU010012342026",
    "case.judge_name": "Dr. Bíró Béla",
    "case.filing_date": "2026. március 5.",
    "case.opposing_advocate": "Dr. Ellenfél Ede",
    "advocate.name": "Dr. Kovács Anna",
    "advocate.designation": "ügyvéd",
    "advocate.enrolment_no": "36061234",
    "advocate.phone": "+36 1 234 5678",
    "advocate.email": "kovacs@example.invalid",
    "advocate.office_address": "1055 Budapest, Példa utca 1.",
}


def test_allowlisted_placeholders_are_replaced():
    text = (
        "{{firm.name}} | {{ case.title }} | {{case.reference_no}} | {{case.client_name}} | "
        "{{case.opposing_party}} | {{today}}"
    )
    rendered = render_fixed_text(text, VALUES)
    assert rendered.text == (
        "Kovács & Társai Ügyvédi Iroda | Építő-Mester Kft. kontra Lakóház Beruházó Zrt. | KT/2026/0412 | "
        "Építő-Mester Kft. | Lakóház Beruházó Zrt. | 2026. október 17."
    )
    assert rendered.unknown_placeholders == ()
    assert rendered.missing_values == ()
    assert set(ALLOWED_PLACEHOLDERS) == set(VALUES)


def test_court_and_advocate_placeholders_are_replaced():
    text = (
        "{{case.court_name}} | {{case.court_case_number}} | {{case.cnr_number}} | {{case.judge_name}} | "
        "{{case.filing_date}} | {{case.opposing_advocate}}\n{{advocate.name}} | {{advocate.designation}} | "
        "{{advocate.enrolment_no}} | {{advocate.phone}} | {{advocate.email}} | {{ advocate.office_address }}"
    )
    rendered = render_fixed_text(text, VALUES)
    assert rendered.text == (
        "Fővárosi Törvényszék | 12.P.20.123/2026 | MHPU010012342026 | Dr. Bíró Béla | 2026. március 5. | "
        "Dr. Ellenfél Ede\nDr. Kovács Anna | ügyvéd | 36061234 | +36 1 234 5678 | kovacs@example.invalid | "
        "1055 Budapest, Példa utca 1."
    )
    assert rendered.unknown_placeholders == () and rendered.missing_values == ()


@pytest.mark.parametrize(
    "payload",
    [
        "{{7*7}}",
        "{{case.__class__}}",
        "{{ case.__class__.__mro__ }}",
        "{{firm.name.upper()}}",
        "{{config}}",
        "{{case.title|safe}}",
        "{{''.__class__.__subclasses__()}}",
        "{{request.application.__globals__}}",
        "{{ self }}",
    ],
)
def test_unknown_placeholders_are_never_evaluated(payload):
    rendered = render_fixed_text(f"Előtte {payload} utána", VALUES)
    assert rendered.text == f"Előtte {payload} utána"
    assert rendered.unknown_placeholders == (payload,)
    assert "49" not in rendered.text
    assert unknown_placeholders(f"x {payload}") == [payload]


@pytest.mark.parametrize(
    "text",
    [
        "{% for x in range(3) %}{{ x }}{% endfor %}",
        "{%raw%}{{firm.name}}{%endraw%}",
        "${case.title} #{case.title} <%= case.title %> {case.title}",
        "{{{firm.name}}}",
        "{{\nfirm.name}}",
    ],
)
def test_template_syntax_is_plain_text(text):
    rendered = render_fixed_text(text, VALUES)
    assert "012" not in rendered.text
    # Only an exact allowlisted {{name}} is replaced; everything else stays literally as written.
    expected = text
    for name, value in VALUES.items():
        expected = expected.replace("{{" + name + "}}", value or "")
    assert rendered.text == expected


def test_replacement_values_are_not_rescanned():
    values = dict(VALUES, **{"case.title": "{{firm.name}} {{7*7}}", "case.client_name": "{% x %}"})
    rendered = render_fixed_text("{{case.title}} / {{case.client_name}}", values)
    assert rendered.text == "{{firm.name}} {{7*7}} / {% x %}"
    assert rendered.unknown_placeholders == ()


def test_missing_case_values_become_markers():
    values = dict(VALUES, **{"case.reference_no": None})
    rendered = render_fixed_text("Ügyszám: {{case.reference_no}}", values)
    assert rendered.text == "Ügyszám: [[HIÁNYZÓ: ügyszám]]"
    assert rendered.missing_values == ("case.reference_no",)


def test_pathological_input_is_linear_and_safe():
    text = "{{" * 5000 + "x" * 5000 + "}}" * 5000
    rendered = render_fixed_text(text, VALUES)
    assert rendered.text == text


def test_fixed_section_paragraphs_and_flags():
    spec = {
        "key": "fejlec",
        "title": "Fejléc",
        "kind": "fixed",
        "fixed_text": "{{firm.name}}\nÜgyszám: {{case.reference_no}}\n\n\n{{7*7}} marad\n\nTisztelettel:",
    }
    taken: set[str] = set()
    section = render_fixed_section(spec, dict(VALUES, **{"case.reference_no": None}), taken)
    assert section["kind"] == "fixed" and section["key"] == "fejlec"
    texts = [p["text"] for p in section["paragraphs"]]
    assert texts == [
        "Kovács & Társai Ügyvédi Iroda\nÜgyszám: [[HIÁNYZÓ: ügyszám]]",
        "{{7*7}} marad",
        "Tisztelettel:",
    ]
    first, second, third = section["paragraphs"]
    # The note names the empty case field as its marker does, never by its placeholder, and ends a sentence.
    assert first["needs_review"] is True and first["review_note"] == "Az ügy adataiból hiányzik: ügyszám."
    assert second["needs_review"] is True
    assert second["review_note"] == "Ismeretlen helyőrző a sablonban: {{7*7}}."
    assert third["needs_review"] is False and third["review_note"] is None
    for paragraph in section["paragraphs"]:
        assert paragraph["support"] == "no_source" and paragraph["sources"] == []
        assert paragraph["edited"] is False
        assert paragraph["id"].startswith("p-") and len(paragraph["id"]) == 10
    assert len(taken) == 3


@pytest.mark.parametrize(
    ("language", "note"),
    [
        ("hu", "Az ügy adataiból hiányzik: ügyszám, az ügyfél neve."),
        ("en", "Missing from the case data: reference number, client's name."),
        ("hi", "मामले के विवरण में अनुपलब्ध: संदर्भ संख्या, मुवक्किल का नाम।"),
        ("mr", "प्रकरणाच्या तपशिलात अनुपलब्ध: संदर्भ क्रमांक, अशिलाचे नाव."),
    ],
)
def test_missing_case_data_note_names_the_fields_in_the_template_language(language, note):
    spec = {"key": "heading", "title": "Heading", "kind": "fixed"}
    spec["fixed_text"] = "{{case.reference_no}} {{case.client_name}} {{firm.name}}"
    values = dict(VALUES, **{"case.reference_no": None, "case.client_name": None})
    (paragraph,) = render_fixed_section(spec, values, set(), language=language)["paragraphs"]
    assert paragraph["needs_review"] is True and paragraph["review_note"] == note
    assert "case." not in paragraph["review_note"]  # never the placeholder name
    for name in ("case.reference_no", "case.client_name"):  # the note and the marker name the field alike
        assert MISSING_VALUE_LABELS[language][name] in paragraph["text"]


def test_hungarian_dates_follow_the_budapest_calendar():
    assert hu_date(date(2026, 3, 1)) == "2026. március 1."
    # 23:30 UTC on 17 October is already 18 October in Budapest (CEST, UTC+2)
    assert local_today("hu", now=datetime(2026, 10, 17, 23, 30, tzinfo=UTC)) == date(2026, 10, 18)
    assert local_today("hu", now=datetime(2026, 1, 5, 22, 59, tzinfo=UTC)) == date(2026, 1, 5)
    assert local_today(now=datetime(2026, 10, 17, 23, 30, tzinfo=UTC)) == date(2026, 10, 18)  # default: hu


def test_indian_dates_follow_the_kolkata_calendar():
    # 19:00 UTC is 00:30 the next day in India (IST, UTC+5:30) but still the same day in Budapest
    moment = datetime(2026, 10, 19, 19, 0, tzinfo=UTC)
    assert local_today("in", now=moment) == date(2026, 10, 20)
    assert local_today("hu", now=moment) == date(2026, 10, 19)
    assert local_today("in", now=datetime(2026, 10, 19, 18, 29, tzinfo=UTC)) == date(2026, 10, 19)
    assert local_today("unknown", now=moment) == date(2026, 10, 19)  # unknown profile: Hungarian calendar


def test_local_today_reads_the_application_clock(frozen_time):
    frozen_time.set(datetime(2026, 10, 19, 19, 0, tzinfo=UTC))
    assert local_today() == date(2026, 10, 19)
    assert local_today("in") == date(2026, 10, 20)


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("hu", "2026. október 20."),
        ("en", "20 October 2026"),
        ("hi", "20 अक्टूबर 2026"),
        ("mr", "20 ऑक्टोबर 2026"),
        ("xx", "2026. október 20."),
    ],
)
def test_format_date_per_language(language, expected):
    assert format_date(date(2026, 10, 20), language) == expected


def test_format_date_uses_latin_digits_and_every_month():
    for month in range(1, 13):
        value = date(2026, month, 1)
        assert format_date(value, "hu") == hu_date(value)
        for language in ("en", "hi", "mr"):
            text = format_date(value, language)
            assert text.startswith("1 ") and text.endswith(" 2026")
    assert format_date(date(2026, 2, 9), "hi") == "9 फ़रवरी 2026"
    assert format_date(date(2026, 7, 31), "mr") == "31 जुलै 2026"


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("hu", "Ügyszám: [[HIÁNYZÓ: ügyszám]] / [[HIÁNYZÓ: az ügyfél neve]]"),
        ("en", "Ügyszám: [[MISSING: reference number]] / [[MISSING: client's name]]"),
        ("hi", "Ügyszám: [[MISSING: संदर्भ संख्या]] / [[MISSING: मुवक्किल का नाम]]"),
        ("mr", "Ügyszám: [[MISSING: संदर्भ क्रमांक]] / [[MISSING: अशिलाचे नाव]]"),
        ("xx", "Ügyszám: [[HIÁNYZÓ: ügyszám]] / [[HIÁNYZÓ: az ügyfél neve]]"),
    ],
)
def test_missing_value_markers_follow_the_template_language(language, expected):
    values = dict(VALUES, **{"case.reference_no": None, "case.client_name": None})
    rendered = render_fixed_text(
        "Ügyszám: {{case.reference_no}} / {{case.client_name}}", values, language=language
    )
    assert rendered.text == expected
    assert rendered.missing_values == ("case.reference_no", "case.client_name")


def test_missing_value_labels_cover_every_placeholder_and_language():
    assert set(MISSING_VALUE_LABELS) == {"hu", "en", "hi", "mr"}
    for labels in MISSING_VALUE_LABELS.values():
        assert set(labels) == set(ALLOWED_PLACEHOLDERS)
        assert all(label.strip() for label in labels.values())


def test_hungarian_rendering_is_unchanged():
    """Golden strings: the default (Hungarian) rendering is byte-identical to the one before languages."""
    values = dict(VALUES, **{"case.reference_no": None, "firm.name": None, "today": None})
    rendered = render_fixed_text("{{firm.name}} – {{case.reference_no}} – {{today}} – {{case.title}}", values)
    assert rendered.text == (
        "[[HIÁNYZÓ: az iroda neve]] – [[HIÁNYZÓ: ügyszám]] – [[HIÁNYZÓ: dátum]] – "
        "Építő-Mester Kft. kontra Lakóház Beruházó Zrt."
    )
    assert render_fixed_text("{{case.title}}", values, language="hu") == render_fixed_text(
        "{{case.title}}", values
    )


def test_placeholder_values_from_case_and_firm(db, frozen_time):
    firm = make_firm(db, name="Teszt & Társa Iroda")
    owner = make_user(db, firm)
    case = make_case(db, firm, owner, title="Ügy", client_name="  ", opposing_party="Ellenfél Kft.")
    values = placeholder_values(case, firm)
    assert values == {
        "case.title": "Ügy",
        "case.reference_no": None,
        "case.client_name": None,
        "case.opposing_party": "Ellenfél Kft.",
        "today": "2026. március 2.",
        "firm.name": "Teszt & Társa Iroda",
        # not set on the case, and no advocate profile passed
        "case.court_name": None,
        "case.court_case_number": None,
        "case.cnr_number": None,
        "case.judge_name": None,
        "case.filing_date": None,
        "case.opposing_advocate": None,
        "advocate.name": None,
        "advocate.designation": None,
        "advocate.enrolment_no": None,
        "advocate.phone": None,
        "advocate.email": None,
        "advocate.office_address": None,
    }
    assert placeholder_values(case, firm, language="hu") == values


@pytest.mark.parametrize(
    ("language", "today"),
    [("en", "3 March 2026"), ("hi", "3 मार्च 2026"), ("mr", "3 मार्च 2026")],
)
def test_placeholder_values_of_an_indian_firm(db, frozen_time, language, today):
    # 20:00 UTC on 2 March is already 3 March in India
    frozen_time.set(datetime(2026, 3, 2, 20, 0, tzinfo=UTC))
    firm = make_firm(db, name="Udaharan & Associates (fictional)", legal_profile="in")
    owner = make_user(db, firm)
    case = make_case(db, firm, owner, title="Udaharan Traders v. Namuna Stores", reference_no="NI/2026/0045")
    values = placeholder_values(case, firm, language=language)
    assert values["today"] == today
    assert values["case.reference_no"] == "NI/2026/0045"
    assert values["firm.name"] == "Udaharan & Associates (fictional)"
    assert placeholder_values(case, firm, language=language, today=date(2026, 10, 20))[
        "today"
    ] == format_date(date(2026, 10, 20), language)


# --------------------------------------------------------------------------- default template library
def test_four_default_templates_cover_spec_objectives():
    objectives = [(t["procedural_stage"], t["objective"]) for t in DEFAULT_TEMPLATES]
    assert objectives == [
        ("peren_kivuli", "fizetesi_felszolitas"),
        ("elsofoku", "keresetlevel"),
        ("elsofoku", "ellenkerelem"),
        ("peren_kivuli", "jogi_velemeny"),
    ]
    assert DEFAULT_TEMPLATES[3]["case_type"] == "munkajog"
    assert {("objective", "keresetlevel"), ("case_type", "munkajog")} <= set(REQUIRED_TAXONOMY)


@pytest.mark.parametrize("spec", DEFAULT_TEMPLATES, ids=lambda s: s["objective"] or s["name"])
def test_default_templates_pass_api_validation(spec, db):
    firm = make_firm(db)
    taxonomy.seed_items(db, firm.id, EXTRA_TAXONOMY)
    data = TemplateIn.model_validate(dict(spec))
    validate_template(db, firm.id, data)
    assert data.model_dump()["sections"] == [dict(s) for s in spec["sections"]]  # nothing was cleaned away
    kinds = {s["kind"] for s in spec["sections"]}
    assert kinds == {"ai", "fixed"}
    assert spec["sections"][-1]["kind"] == "fixed" or spec["sections"][-1]["key"] == "mellekletek"
    for section in spec["sections"]:
        assert SECTION_KEY_RE.fullmatch(section["key"])
        assert len(section["instructions"]) <= MAX_INSTRUCTIONS
        assert len(section["fixed_text"]) <= MAX_FIXED_TEXT
        if section["kind"] == "ai":
            text = section["instructions"]
            assert "verbatim source" in text
            assert "[[HIÁNYZÓ:" in text
            assert "Never invent" in text
            assert not section["fixed_text"]
        else:
            assert unknown_placeholders(section["fixed_text"]) == []
            assert not section["instructions"]


def test_statement_of_claim_follows_pp_170_structure():
    spec = next(t for t in DEFAULT_TEMPLATES if t["objective"] == "keresetlevel")
    keys = [s["key"] for s in spec["sections"]]
    assert keys == [
        "birosag",
        "felek",
        "cim",
        "erveny_jog",
        "kereseti_kerelem",
        "tenyek",
        "jogi_indokolas",
        "hataskor_illetekesseg",
        "illetek",
        "egyeb_nyilatkozatok",
        "mellekletek",
        "alairas",
    ]
    instructions = {s["key"]: s["instructions"] for s in spec["sections"]}
    assert "[[HIÁNYZÓ: az eljáró bíróság megnevezése]]" in instructions["birosag"]
    assert "[[HIÁNYZÓ: az eljárási illeték összege]]" in instructions["illetek"]
    assert "cégjegyzékszám" in instructions["felek"]
    assert "Do NOT calculate the fee" in instructions["illetek"]
    assert "Pp. 170" in spec["description"]


def test_install_default_templates_is_idempotent_and_needs_taxonomy(db):
    firm = make_firm(db)
    assert missing_taxonomy(db, firm.id) == ["objective:ellenkerelem", "objective:jogi_velemeny"]
    with pytest.raises(AppError) as excinfo:
        install_default_templates(db, firm.id)
    assert excinfo.value.code == "invalid_template"
    db.rollback()

    taxonomy.seed_items(db, firm.id, EXTRA_TAXONOMY)
    assert missing_taxonomy(db, firm.id) == []
    created = install_default_templates(db, firm.id)
    db.commit()
    assert len(created) == 4
    assert install_default_templates(db, firm.id) == []
    names = db.scalars(select(Template.name).where(Template.firm_id == firm.id)).all()
    assert sorted(names) == sorted(t["name"] for t in DEFAULT_TEMPLATES)

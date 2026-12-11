"""The Debts Recovery Tribunal (DRT) starter templates of the India profile and the court and advocate
placeholders of fixed text (2026-12-11).

The templates are checked as data (request schema, limits, placeholders, grounding rule, filing-copy
conventions), as installed defaults (India firms get them, Hungarian firms do not, a firm created before gets
them through "Install missing defaults") and end to end with the offline demo provider.
"""

from __future__ import annotations

import json
import re
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select

from tests.factories import make_case, make_firm, make_user, run_jobs
from tests.test_drafts_helpers import add_in_sample_documents
from verdictum.db import set_tenant
from verdictum.legal_content import GROUNDING_RULE_IN, STARTER_DISCLAIMERS
from verdictum.legal_content.in_drt_templates import IN_DRT_TEMPLATES
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.legal_content.in_templates import IN_TEMPLATES
from verdictum.models import Draft, DraftVersion, TaxonomyItem, Template
from verdictum.schemas.templates import (
    MAX_DESCRIPTION,
    MAX_FIXED_TEXT,
    MAX_INSTRUCTIONS,
    MAX_NAME,
    MAX_SECTIONS,
    TemplateIn,
)
from verdictum.services import drafting, legal_profiles
from verdictum.services.legal_profiles import IN_PROFILE_TEMPLATES, install_profile_defaults
from verdictum.services.template_library import DEFAULT_TEMPLATES, TemplateSpec
from verdictum.services.templates import (
    ADVOCATE_FIELDS,
    ALLOWED_PLACEHOLDERS,
    MISSING_VALUE_LABELS,
    format_date,
    placeholder_values,
    render_fixed_text,
    unknown_placeholders,
)

DRT_NAMES = [spec["name"] for spec in IN_DRT_TEMPLATES]
DRT_TAXONOMY = {
    ("case_type", "sarfaesi"),
    ("case_type", "drt_recovery"),
    ("procedural_stage", "interim_relief"),
    ("objective", "securitisation_application"),
    ("objective", "synopsis"),
    ("objective", "affidavit"),
    ("objective", "interim_application"),
    ("objective", "praecipe"),
    ("objective", "vakalatnama"),
    ("objective", "service_affidavit"),
    ("objective", "undertaking"),
    ("objective", "memo_of_address"),
    ("objective", "docket"),
}
NEW_PLACEHOLDERS = (
    "case.court_name",
    "case.court_case_number",
    "case.cnr_number",
    "case.judge_name",
    "case.filing_date",
    "case.opposing_advocate",
    *(f"advocate.{field}" for field in ADVOCATE_FIELDS),
)
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
HUNGARIAN = re.compile(r"[őűŐŰ]|HIÁNYZÓ|Hiányzó")
PLACEHOLDER = re.compile(r"\{\{([^{}\n]{0,100})\}\}")
BLANK_LINES = re.compile(r"\n[ \t]*\n+")  # paragraph split of drafting.render_fixed_section


def _ids(spec: TemplateSpec) -> str:
    return spec["name"]


def _fixed(spec: TemplateSpec) -> list[dict[str, Any]]:
    return [dict(s) for s in spec["sections"] if s["kind"] == "fixed"]


def _ai(spec: TemplateSpec) -> list[dict[str, Any]]:
    return [dict(s) for s in spec["sections"] if s["kind"] == "ai"]


# --------------------------------------------------------------------------- the templates as data
def test_sixteen_drt_templates_with_unique_names():
    assert len(IN_DRT_TEMPLATES) == 16
    names = DRT_NAMES + [t["name"] for t in IN_TEMPLATES] + [t["name"] for t in DEFAULT_TEMPLATES]
    assert len(names) == len(set(names))
    assert (*IN_TEMPLATES, *IN_DRT_TEMPLATES) == IN_PROFILE_TEMPLATES
    assert legal_profiles.templates_for("in") is IN_PROFILE_TEMPLATES


def test_drt_taxonomy_items_are_added_after_the_general_ones():
    keys = [(item.kind, item.key) for item in IN_TAXONOMY]
    assert set(keys) >= DRT_TAXONOMY
    assert len(IN_TAXONOMY) == 37
    for item in IN_TAXONOMY:
        assert re.fullmatch(r"[a-z0-9_]{2,40}", item.key)
        if (item.kind, item.key) in DRT_TAXONOMY:
            assert set(item.labels) == {"en", "hi", "mr"}
            assert not DEVANAGARI.search(item.labels["en"])
            assert DEVANAGARI.search(item.labels["hi"]) and DEVANAGARI.search(item.labels["mr"])
    # each new item closes the block of its kind (existing firms keep their display order)
    for kind in ("case_type", "procedural_stage", "objective"):
        block = [key for k, key in keys if k == kind]
        new = [key for key in block if (kind, key) in DRT_TAXONOMY]
        assert block[-len(new) :] == new


@pytest.mark.parametrize("spec", IN_DRT_TEMPLATES, ids=_ids)
def test_template_passes_the_request_schema_unchanged(spec):
    model = TemplateIn.model_validate(dict(spec))
    assert model.name == spec["name"] and model.language == "en"
    assert [s.model_dump() for s in model.sections] == [dict(s) for s in spec["sections"]]


@pytest.mark.parametrize("spec", IN_DRT_TEMPLATES, ids=_ids)
def test_template_limits_starter_flag_and_disclaimer(spec):
    assert spec["is_starter"] is True and spec["language"] == "en"
    assert spec["description"].startswith(STARTER_DISCLAIMERS["en"] + "\n\n")
    assert len(spec["name"]) <= MAX_NAME and len(spec["description"]) <= MAX_DESCRIPTION
    assert 1 <= len(spec["sections"]) <= MAX_SECTIONS
    keys = [s["key"] for s in spec["sections"]]
    assert len(keys) == len(set(keys))
    for section in spec["sections"]:
        assert len(section["instructions"]) <= MAX_INSTRUCTIONS
        assert len(section["fixed_text"]) <= MAX_FIXED_TEXT
        assert section["required"] is True


@pytest.mark.parametrize("spec", IN_DRT_TEMPLATES, ids=_ids)
def test_template_refers_to_india_taxonomy(spec):
    keys = {(item.kind, item.key) for item in IN_TAXONOMY}
    for kind in ("case_type", "procedural_stage", "objective"):
        assert (kind, spec[kind]) in keys, (kind, spec[kind])
    assert spec["case_type"] in {"sarfaesi", "drt_recovery"}


@pytest.mark.parametrize("spec", IN_DRT_TEMPLATES, ids=_ids)
def test_ai_sections_carry_the_drafting_rules_and_end_with_the_grounding_rule(spec):
    sections = _ai(spec)
    if spec["objective"] != "docket":
        assert sections, "every DRT template except the docket has an AI section"
    for section in sections:
        instructions = section["instructions"]
        assert instructions.endswith("\n\n" + GROUNDING_RULE_IN)
        assert instructions.count(GROUNDING_RULE_IN) == 1
        # no drafting notes in the pleading; verify tags are for the advocate, never copied
        assert "Write only the words of the document" in instructions
        assert "never copy them into the text" in instructions
        assert not DEVANAGARI.search(instructions) and not HUNGARIAN.search(instructions)


@pytest.mark.parametrize("spec", IN_DRT_TEMPLATES, ids=_ids)
def test_fixed_text_uses_only_allowlisted_placeholders_and_no_notes(spec):
    for section in _fixed(spec):
        text = section["fixed_text"]
        assert unknown_placeholders(text) == []
        assert {m.strip() for m in PLACEHOLDER.findall(text)} <= set(ALLOWED_PLACEHOLDERS)
        lowered = text.lower()
        for note in ("(confirm", "insert ", "todo", "(verify", "– verify", "if applicable", "xxx"):
            assert note not in lowered, (section["key"], note)
        assert not DEVANAGARI.search(text) and not HUNGARIAN.search(text)
        # missing facts are English markers; registry numbers are blanks, not markers
        for marker in re.findall(r"\[\[([^\]]*)\]\]", text):
            assert marker.startswith("MISSING: "), marker
            assert "number of the securitisation application" not in marker.lower()


@pytest.mark.parametrize("spec", IN_DRT_TEMPLATES, ids=_ids)
def test_filing_copy_conventions(spec):
    sections = spec["sections"]
    if spec["objective"] == "docket":
        assert [s["key"] for s in sections] == ["docket"]
    else:
        assert sections[0]["key"] == "cause_title" and sections[0]["kind"] == "fixed"
    first = sections[0]["fixed_text"]
    assert first.startswith("IN THE HON'BLE {{case.court_name}}\n\n")
    numbered_case = "{{case.court_case_number}}" in first
    assert numbered_case or "NO. ______ OF 20__" in first
    for section in sections:
        if section["key"] == "docket":
            assert section["fixed_text"].count("==============================") == 2
            assert section is sections[-1]
    # a filing-copy title is printed only when it has no lowercase letters; the numbered heads are printed
    if spec["objective"] == "securitisation_application":
        heads = [s["title"] for s in sections if re.match(r"\d+\. ", s["title"])]
        assert [h.split(".")[0] for h in heads] == [str(n) for n in range(1, 13)]
        assert all(h == h.upper() for h in heads)


@pytest.mark.parametrize("spec", IN_DRT_TEMPLATES, ids=_ids)
def test_signature_and_jurat_lines_do_not_turn_into_headings(spec):
    """A short paragraph without lowercase letters becomes a centred heading in the filing copy, so
    signature, jurat and acceptance paragraphs keep lowercase letters even with values in capitals."""
    values = {name: "SAMPLE VALUE IN CAPITALS" for name in ALLOWED_PLACEHOLDERS}
    for section in _fixed(spec):
        key = section["key"]
        if not any(part in key for part in ("signature", "jurat", "acceptance", "deponent", "verification")):
            continue
        rendered = render_fixed_text(section["fixed_text"], values, language="en").text
        for paragraph in BLANK_LINES.split(rendered):
            if paragraph.strip() == "VERIFICATION":
                continue
            assert any(ch.islower() for ch in paragraph), (key, paragraph)


# --------------------------------------------------------------------------- installation
def _template_rows(db, firm) -> list[Template]:
    db.expire_all()
    return list(db.scalars(select(Template).where(Template.firm_id == firm.id).order_by(Template.created_at)))


def test_install_india_defaults_adds_the_drt_templates_once(db):
    firm = make_firm(db, legal_profile="in", with_taxonomy=False)
    admin = make_user(db, firm, role="admin")
    set_tenant(db, firm.id)

    installed = install_profile_defaults(db, firm, actor=admin)
    db.commit()

    assert installed.template_names == [t["name"] for t in IN_PROFILE_TEMPLATES]
    assert len(installed.taxonomy_keys) == 37
    stored = {t.name: t for t in _template_rows(db, firm)}
    for spec in IN_DRT_TEMPLATES:
        row = stored[spec["name"]]
        assert row.sections == [dict(s) for s in spec["sections"]]
        assert (row.case_type, row.procedural_stage, row.objective) == (
            spec["case_type"],
            spec["procedural_stage"],
            spec["objective"],
        )
        assert row.is_starter and row.is_active and row.language == "en"

    again = install_profile_defaults(db, firm, actor=admin)
    db.commit()
    assert again.empty
    assert len(_template_rows(db, firm)) == len(IN_PROFILE_TEMPLATES)


def test_an_india_firm_created_before_gets_only_the_drt_pack(db, monkeypatch):
    firm = make_firm(db, legal_profile="in", with_taxonomy=False)
    admin = make_user(db, firm, role="admin")
    set_tenant(db, firm.id)
    old_taxonomy = tuple(item for item in IN_TAXONOMY if (item.kind, item.key) not in DRT_TAXONOMY)
    monkeypatch.setitem(legal_profiles._TAXONOMY, "in", old_taxonomy)
    monkeypatch.setitem(legal_profiles._TEMPLATES, "in", IN_TEMPLATES)
    install_profile_defaults(db, firm, actor=admin)
    db.commit()
    monkeypatch.undo()

    added = install_profile_defaults(db, firm, actor=admin)
    db.commit()

    assert added.template_names == DRT_NAMES
    assert {tuple(key.split(":")) for key in added.taxonomy_keys} == DRT_TAXONOMY
    db.expire_all()
    items = list(db.scalars(select(TaxonomyItem).where(TaxonomyItem.firm_id == firm.id)))
    assert len(items) == 37
    for kind in ("case_type", "procedural_stage", "objective"):  # appended after the firm's items of the kind
        old = [i.sort_order for i in items if i.kind == kind and (i.kind, i.key) not in DRT_TAXONOMY]
        new = [i.sort_order for i in items if i.kind == kind and (i.kind, i.key) in DRT_TAXONOMY]
        assert min(new) > max(old), kind


def test_a_hungarian_firm_gets_no_drt_template_or_item(db):
    firm = make_firm(db, with_taxonomy=False)
    admin = make_user(db, firm, role="admin")
    set_tenant(db, firm.id)

    installed = install_profile_defaults(db, firm, actor=admin)
    db.commit()

    assert installed.template_names == [t["name"] for t in DEFAULT_TEMPLATES]
    assert not set(installed.template_names) & set(DRT_NAMES)
    assert not {tuple(key.split(":")) for key in installed.taxonomy_keys} & DRT_TAXONOMY


# --------------------------------------------------------------------------- placeholders
ADVOCATE = {
    "name": "Adv. Sample Advocate",
    "designation": "Advocate, High Court",
    "enrolment_no": "MAH/0000/2000",
    "phone": "+91 90000 00000",
    "email": "advocate@example.invalid",
    "office_address": "Office 1, Sample Road, Sample City",
}


def test_new_placeholders_have_missing_labels_in_every_language():
    assert set(NEW_PLACEHOLDERS) <= set(ALLOWED_PLACEHOLDERS)
    assert len(ALLOWED_PLACEHOLDERS) == len(set(ALLOWED_PLACEHOLDERS)) == 18
    for language, labels in MISSING_VALUE_LABELS.items():
        for name in NEW_PLACEHOLDERS:
            assert labels[name].strip(), (language, name)
            if language in {"hi", "mr"}:
                assert DEVANAGARI.search(labels[name])


def test_placeholder_values_fill_court_details_and_the_advocate_profile(db):
    firm = make_firm(db, legal_profile="in")
    owner = make_user(db, firm, role="lawyer")
    case = make_case(
        db,
        firm,
        owner,
        court_name="DEBTS RECOVERY TRIBUNAL – I, SAMPLE CITY",
        court_case_number="  S.A. No. 1 of 2026 ",
        cnr_number="MHXX010000012026",
        judge_name="Presiding Officer",
        filing_date=date(2026, 3, 5),
        opposing_advocate="Adv. Opposing Counsel",
    )
    values = placeholder_values(case, firm, language="en", advocate={**ADVOCATE, "phone": "  "})

    assert values["case.court_name"] == "DEBTS RECOVERY TRIBUNAL – I, SAMPLE CITY"
    assert values["case.court_case_number"] == "S.A. No. 1 of 2026"
    assert values["case.cnr_number"] == "MHXX010000012026"
    assert values["case.judge_name"] == "Presiding Officer"
    assert values["case.filing_date"] == "5 March 2026" == format_date(date(2026, 3, 5), "en")
    assert values["case.opposing_advocate"] == "Adv. Opposing Counsel"
    assert values["advocate.name"] == "Adv. Sample Advocate"
    assert values["advocate.enrolment_no"] == "MAH/0000/2000"
    assert values["advocate.phone"] is None  # blank -> missing
    assert set(values) == set(ALLOWED_PLACEHOLDERS)

    hindi = placeholder_values(case, firm, language="hi", advocate=ADVOCATE)
    assert hindi["case.filing_date"] == format_date(date(2026, 3, 5), "hi")
    assert DEVANAGARI.search(hindi["case.filing_date"] or "")


def test_missing_court_and_advocate_values_become_markers(db):
    firm = make_firm(db, legal_profile="in")
    owner = make_user(db, firm, role="lawyer")
    case = make_case(db, firm, owner)
    text = "IN THE HON'BLE {{case.court_name}}\n{{ case.filing_date }}\n{{advocate.enrolment_no}}"

    values = placeholder_values(case, firm, language="en")  # no advocate profile at all
    assert all(values[name] is None for name in NEW_PLACEHOLDERS)
    rendered = render_fixed_text(text, values, language="en")
    assert rendered.text == (
        "IN THE HON'BLE [[MISSING: name of the court]]\n[[MISSING: filing date]]\n"
        "[[MISSING: advocate's enrolment number]]"
    )

    hindi = render_fixed_text(text, placeholder_values(case, firm, language="hi"), language="hi")
    assert "[[MISSING: न्यायालय का नाम]]" in hindi.text
    assert "[[MISSING: अधिवक्ता की नामांकन संख्या]]" in hindi.text

    hungarian = render_fixed_text("{{advocate.name}}", placeholder_values(case, firm), language="hu")
    assert hungarian.text == "[[HIÁNYZÓ: az ügyvéd neve]]"


def test_a_partial_advocate_mapping_is_accepted():
    case = SimpleNamespace(
        title="T",
        reference_no=None,
        client_name=None,
        opposing_party=None,
        court_name=None,
        court_case_number=None,
        cnr_number=None,
        judge_name=None,
        filing_date=None,
        opposing_advocate=None,
    )
    firm = SimpleNamespace(name="F", legal_profile="in")
    values = placeholder_values(
        case,  # type: ignore[arg-type]
        firm,  # type: ignore[arg-type]
        language="en",
        today=date(2026, 12, 11),
        advocate={"name": " Adv. Only Name ", "unknown": "ignored"},
    )
    assert values["advocate.name"] == "Adv. Only Name"
    assert values["advocate.email"] is None and "advocate.unknown" not in values
    assert values["today"] == "11 December 2026"


# --------------------------------------------------------------------------- demo provider, end to end
def test_every_drt_template_drafts_end_to_end_with_the_demo_provider(db, app):
    firm = make_firm(db, legal_profile="in", with_taxonomy=False)
    admin = make_user(db, firm, role="admin")
    owner = make_user(db, firm, role="lawyer")
    set_tenant(db, firm.id)
    install_profile_defaults(db, firm, actor=admin)
    db.commit()
    case = make_case(
        db,
        firm,
        owner,
        title="Sample borrowers v. Sample Bank (fictional)",
        case_type="sarfaesi",
        procedural_stage="interim_relief",
        client_name="SAMPLE BORROWER AND ANOTHER",
        opposing_party="SAMPLE BANK LIMITED",
        court_name="DEBTS RECOVERY TRIBUNAL – I, SAMPLE CITY",
        court_case_number="SECURITISATION APPLICATION NO. 1 OF 2026",
        filing_date=date(2026, 3, 5),
        content_language="en",
    )
    add_in_sample_documents(db, case, owner)
    templates = {t.name: t for t in _template_rows(db, firm)}

    drafts = {}
    for name in DRT_NAMES:
        drafts[name] = drafting.create_draft(
            db,
            firm_id=firm.id,
            case=case,
            template=templates[name],
            user_id=owner.id,
            title=None,
            instructions=None,
        )
        db.commit()
    run_jobs(app, max_jobs=200)
    db.expire_all()

    for spec in IN_DRT_TEMPLATES:
        draft = db.get(Draft, drafts[spec["name"]].id)
        assert draft is not None
        assert (draft.generation_state, draft.generation_error_code) == ("idle", None), spec["name"]
        assert draft.current_version_no == 1, spec["name"]
        version = db.scalar(
            select(DraftVersion).where(DraftVersion.draft_id == draft.id, DraftVersion.version_no == 1)
        )
        assert version is not None
        content: dict[str, Any] = version.content
        assert [s["key"] for s in content["sections"]] == [s["key"] for s in spec["sections"]]
        assert content["generation"]["output_language"] == "en"
        first = "\n".join(p["text"] for p in content["sections"][0]["paragraphs"])
        assert "IN THE HON'BLE DEBTS RECOVERY TRIBUNAL – I, SAMPLE CITY" in first
        if "{{case.court_case_number}}" in spec["sections"][0]["fixed_text"]:
            assert "SECURITISATION APPLICATION NO. 1 OF 2026" in first
        stored = json.dumps(content, ensure_ascii=False)
        assert "{{" not in stored and "HIÁNYZÓ" not in stored
        for section in content["sections"]:
            assert section["paragraphs"], (spec["name"], section["key"])

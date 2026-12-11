"""India legal content pack (design §4.1-4.2): the taxonomy seeds and the nine starter templates are valid API
data, written in their language, grounded and marked for advocate review ("verify")."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

import pytest

from verdictum.legal_content import GROUNDING_RULE_IN, STARTER_DISCLAIMERS, TaxonomySeed
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.legal_content.in_templates import (
    BAIL_APPLICATION_EN,
    CONSUMER_COMPLAINT_EN,
    IN_TEMPLATES,
    PLAINT_RECOVERY_EN,
    S138_COMPLAINT_EN,
    S138_COMPLAINT_MR,
    S138_NOTICE_EN,
    S138_NOTICE_HI,
    S138_NOTICE_MR,
    WRITTEN_STATEMENT_EN,
)
from verdictum.models import TAXONOMY_KINDS
from verdictum.schemas.templates import (
    MAX_DESCRIPTION,
    MAX_FIXED_TEXT,
    MAX_INSTRUCTIONS,
    MAX_NAME,
    MAX_SECTIONS,
    SECTION_KEY_RE,
    TemplateIn,
    TemplateSectionIn,
)
from verdictum.services import taxonomy
from verdictum.services.template_library import DEFAULT_TEMPLATES, TemplateSpec
from verdictum.services.templates import ALLOWED_PLACEHOLDERS, render_fixed_text, unknown_placeholders

# == languages.PROFILES["in"].output_languages (hard-coded: the content pack does not import languages.py).
IN_LANGUAGES = ("en", "hi", "mr")
DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
TAXONOMY_KEY_RE = re.compile(r"^[a-z0-9_]{2,40}$")
PLACEHOLDER_RE = re.compile(r"\{\{([^{}\n]{0,100})\}\}")
MARKER_RE = re.compile(r"\[\[(?P<body>[^\]]*)\]\]")
# A statutory reference in an instruction: "s.138", "ss.138/142", "Order VII", "Article 14", "Section 223".
STATUTE_RE = re.compile(r"\bss?\.\s?\d|\bOrder [IVXL]+\b|\bArticles? \d|\bSections? \d")

TEMPLATE_NAMES = (
    "Legal notice – cheque dishonour (NI Act s.138) – English",
    "कानूनी नोटिस – चेक अनादरण (एनआई अधिनियम धारा 138) – हिन्दी",
    "कायदेशीर नोटीस – धनादेश अनादर (एनआय कायदा कलम 138) – मराठी",
    "Complaint – cheque dishonour (NI Act ss.138/142) – English",
    "फिर्याद – धनादेश अनादर (एनआय कायदा कलम 138/142) – मराठी",
    "Plaint – recovery of money (CPC Order VII / Order XXXVII)",
    "Written statement (CPC Order VIII)",
    "Regular bail application (BNSS s.480 / s.483)",
    "Consumer complaint (CPA 2019 s.35)",
)


def _sections(spec: TemplateSpec, kind: str) -> list[dict[str, Any]]:
    return [dict(s) for s in spec["sections"] if s["kind"] == kind]


def _all_text(spec: TemplateSpec) -> list[str]:
    texts = [spec["name"], spec["description"]]
    for section in spec["sections"]:
        texts += [section["title"], section["instructions"], section["fixed_text"]]
    return texts


def _template_id(spec: TemplateSpec) -> str:
    return f"{spec['objective']}-{spec['language']}"


# --------------------------------------------------------------------------- shared wording
def test_starter_disclaimers_are_the_reviewed_wording_in_each_language() -> None:
    assert set(STARTER_DISCLAIMERS) == set(IN_LANGUAGES)
    assert STARTER_DISCLAIMERS["en"] == (
        "Starter template – must be reviewed by an advocate before use. Statutory references as of October "
        "2026; verify against current law and local court practice."
    )
    assert STARTER_DISCLAIMERS["hi"].startswith("प्रारंभिक टेम्पलेट – उपयोग से पहले किसी अधिवक्ता द्वारा समीक्षा")
    assert STARTER_DISCLAIMERS["hi"].endswith("वर्तमान कानून और स्थानीय न्यायालय प्रथा से सत्यापित करें।")
    assert STARTER_DISCLAIMERS["mr"].startswith("प्रारंभिक नमुना – वापरण्यापूर्वी वकिलांकडून तपासणी आवश्यक.")
    assert STARTER_DISCLAIMERS["mr"].endswith("सध्याचा कायदा व स्थानिक न्यायालयीन पद्धतीशी पडताळून पाहा.")
    for language, text in STARTER_DISCLAIMERS.items():
        assert unicodedata.is_normalized("NFC", text), language
        assert "2026" in text
        assert bool(DEVANAGARI_RE.search(text)) == (language != "en")
    with pytest.raises(TypeError):
        STARTER_DISCLAIMERS["en"] = "changed"  # type: ignore[index]


def test_grounding_rule_asks_for_sources_markers_and_no_computed_figures() -> None:
    for needle in (
        "cite them",
        "[[MISSING: short description in the output language]]",
        "'(to be verified)' in the output language",
        "never compute interest, court fees or limitation dates",
    ):
        assert needle in GROUNDING_RULE_IN, needle
    assert "HIÁNYZÓ" not in GROUNDING_RULE_IN


# --------------------------------------------------------------------------- taxonomy (§4.1)
def test_taxonomy_keys_are_unique_valid_slugs_of_known_kinds() -> None:
    assert len(IN_TAXONOMY) == 37  # 24 general items and 13 of the DRT pack (2026-12-11)
    pairs = [(item.kind, item.key) for item in IN_TAXONOMY]
    assert len(set(pairs)) == len(pairs)
    counts = {kind: sum(1 for item in IN_TAXONOMY if item.kind == kind) for kind in TAXONOMY_KINDS}
    assert counts == {"case_type": 10, "procedural_stage": 10, "objective": 17}
    for item in IN_TAXONOMY:
        assert TAXONOMY_KEY_RE.fullmatch(item.key), item.key
        assert taxonomy.KEY_RE.fullmatch(item.key), item.key  # what the admin API accepts
    assert ("objective", "summary_suit") not in pairs  # the plaint template covers Order XXXVII


@pytest.mark.parametrize("item", IN_TAXONOMY, ids=lambda item: f"{item.kind}:{item.key}")
def test_taxonomy_labels_exist_in_english_hindi_and_marathi(item: TaxonomySeed) -> None:
    assert set(item.labels) == set(IN_LANGUAGES)
    for language, label in item.labels.items():
        assert label == label.strip() and 0 < len(label) <= 200, (language, label)
        assert unicodedata.is_normalized("NFC", label), (language, label)
        assert bool(DEVANAGARI_RE.search(label)) == (language != "en"), (language, label)


def test_taxonomy_uses_the_glossary_terms() -> None:
    labels = {(item.kind, item.key): item.labels for item in IN_TAXONOMY}
    assert labels[("case_type", "cheque_dishonour")] == {
        "en": "Cheque dishonour (NI Act s.138)",
        "hi": "चेक अनादरण (एनआई अधिनियम धारा 138)",
        "mr": "धनादेश अनादर (एनआय कायदा कलम 138)",
    }
    assert labels[("objective", "cheque_complaint")]["mr"] == "एनआय कायदा कलम 138 अंतर्गत फिर्याद"
    assert labels[("objective", "bail_application")] == {
        "en": "Bail application",
        "hi": "जमानत आवेदन",
        "mr": "जामीन अर्ज",
    }
    assert labels[("procedural_stage", "pre_institution_mediation")]["en"] == (
        "Pre-institution mediation (CCA s.12A)"
    )
    assert labels[("case_type", "criminal")]["mr"] == "फौजदारी"


def test_taxonomy_seed_is_immutable_and_hashable() -> None:
    seed = IN_TAXONOMY[0]
    with pytest.raises(TypeError):
        seed.labels["en"] = "changed"  # type: ignore[index]
    with pytest.raises(AttributeError):
        seed.key = "changed"  # type: ignore[misc]
    source = {"en": "Civil", "hi": "दीवानी", "mr": "दिवाणी"}
    copy = TaxonomySeed(kind="case_type", key="civil", labels=source)
    source["en"] = "mutated after construction"
    assert copy.labels["en"] == "Civil"
    assert copy == TaxonomySeed(
        kind="case_type", key="civil", labels={"en": "Civil", "hi": "दीवानी", "mr": "दिवाणी"}
    )
    assert len({copy, TaxonomySeed(kind="case_type", key="civil", labels=dict(copy.labels))}) == 1


# --------------------------------------------------------------------------- templates (§4.2)
def test_nine_starter_templates_with_stable_unique_names() -> None:
    assert tuple(t["name"] for t in IN_TEMPLATES) == TEMPLATE_NAMES
    assert IN_TEMPLATES == (
        S138_NOTICE_EN,
        S138_NOTICE_HI,
        S138_NOTICE_MR,
        S138_COMPLAINT_EN,
        S138_COMPLAINT_MR,
        PLAINT_RECOVERY_EN,
        WRITTEN_STATEMENT_EN,
        BAIL_APPLICATION_EN,
        CONSUMER_COMPLAINT_EN,
    )
    assert [t["language"] for t in IN_TEMPLATES] == ["en", "hi", "mr", "en", "mr", "en", "en", "en", "en"]
    hu_names = {t["name"] for t in DEFAULT_TEMPLATES}
    assert not hu_names & set(TEMPLATE_NAMES)


def test_templates_refer_to_existing_taxonomy_items() -> None:
    keys = {(item.kind, item.key) for item in IN_TAXONOMY}
    expected = {
        "Legal notice": ("cheque_dishonour", "pre_litigation", "legal_notice"),
        "Complaint": ("cheque_dishonour", "filing", "cheque_complaint"),
        "Plaint": ("civil_recovery", "filing", "plaint"),
        "Written statement": ("civil_recovery", "pleadings", "written_statement"),
        "Regular bail application": ("criminal", "bail", "bail_application"),
        "Consumer complaint": ("consumer", "filing", "consumer_complaint"),
    }
    for spec in IN_TEMPLATES:
        refs = (spec["case_type"], spec["procedural_stage"], spec["objective"])
        for kind, key in zip(("case_type", "procedural_stage", "objective"), refs, strict=True):
            assert (kind, key) in keys, (spec["name"], kind, key)
        if spec["language"] == "en":
            assert refs == next(v for k, v in expected.items() if spec["name"].startswith(k))


@pytest.mark.parametrize("spec", IN_TEMPLATES, ids=_template_id)
def test_template_is_a_starter_in_an_india_language_with_the_disclaimer_first(spec: TemplateSpec) -> None:
    assert spec["language"] in IN_LANGUAGES
    assert spec.get("is_starter") is True
    assert spec.get("is_active", True) is True
    disclaimer = STARTER_DISCLAIMERS[spec["language"]]
    assert spec["description"].startswith(f"{disclaimer}\n\n")
    assert len(spec["description"]) > len(disclaimer) + 40  # a real description follows
    for section in spec["sections"]:
        # Fixed text is printed into the legal document: the disclaimer must never be there.
        assert disclaimer not in section["fixed_text"]
        assert "Starter template" not in section["fixed_text"]


@pytest.mark.parametrize("spec", IN_TEMPLATES, ids=_template_id)
def test_template_passes_the_request_schema_and_its_limits(spec: TemplateSpec) -> None:
    assert len(spec["name"]) <= MAX_NAME
    assert len(spec["description"]) <= MAX_DESCRIPTION
    assert 1 <= len(spec["sections"]) <= MAX_SECTIONS
    keys = [s["key"] for s in spec["sections"]]
    assert len(set(keys)) == len(keys)
    for section in spec["sections"]:
        assert SECTION_KEY_RE.fullmatch(section["key"]), section["key"]
        assert len(section["instructions"]) <= MAX_INSTRUCTIONS
        assert len(section["fixed_text"]) <= MAX_FIXED_TEXT
        # Nothing is cleaned away by the request schema (control characters, surrounding whitespace).
        assert TemplateSectionIn.model_validate(dict(section)).model_dump() == dict(section)
    # The complete spec, language and is_starter included, passes the template body schema unchanged.
    data = TemplateIn.model_validate(dict(spec))
    assert data.name == spec["name"]
    assert data.description == spec["description"]
    assert (data.language, data.is_starter) == (spec["language"], spec["is_starter"])
    assert data.model_dump()["sections"] == [dict(s) for s in spec["sections"]]


@pytest.mark.parametrize("spec", IN_TEMPLATES, ids=_template_id)
def test_section_kinds_follow_the_library_rules(spec: TemplateSpec) -> None:
    assert {s["kind"] for s in spec["sections"]} == {"ai", "fixed"}
    for section in _sections(spec, "fixed"):
        assert section["fixed_text"] and not section["instructions"]
        assert unknown_placeholders(section["fixed_text"]) == []
        for match in PLACEHOLDER_RE.finditer(section["fixed_text"]):
            assert match.group(1).strip() in ALLOWED_PLACEHOLDERS
    for section in _sections(spec, "ai"):
        text = section["instructions"]
        assert text and not section["fixed_text"]
        assert text.endswith(f"\n\n{GROUNDING_RULE_IN}")
        assert "{{" not in text and "}}" not in text  # instructions are never rendered
        # Instructions are English whatever the template language; the prompt sets the output language.
        assert not DEVANAGARI_RE.search(text), section["key"]


@pytest.mark.parametrize("spec", IN_TEMPLATES, ids=_template_id)
def test_only_missing_markers_with_a_description_in_the_template_language(spec: TemplateSpec) -> None:
    for text in _all_text(spec):
        assert "HIÁNYZÓ" not in text.upper()
        assert "ellenőrizendő" not in text
        for match in MARKER_RE.finditer(text):
            assert match.group("body").startswith("MISSING: "), match.group(0)
    for section in _sections(spec, "fixed"):
        for match in MARKER_RE.finditer(section["fixed_text"]):
            description = match.group("body").removeprefix("MISSING: ")
            assert description.strip()
            assert bool(DEVANAGARI_RE.search(description)) == (spec["language"] != "en"), match.group(0)


@pytest.mark.parametrize("spec", IN_TEMPLATES, ids=_template_id)
def test_titles_and_fixed_text_are_in_the_template_language(spec: TemplateSpec) -> None:
    devanagari = spec["language"] in ("hi", "mr")
    assert bool(DEVANAGARI_RE.search(spec["name"])) == devanagari
    assert bool(DEVANAGARI_RE.search(spec["description"])) == devanagari
    for section in spec["sections"]:
        assert bool(DEVANAGARI_RE.search(section["title"])) == devanagari, section["title"]
    for fixed in _sections(spec, "fixed"):
        latin_letters = len(
            re.findall(r"[A-Za-z]", re.sub(r"\{\{[^}]*\}\}|\[\[MISSING:", "", fixed["fixed_text"]))
        )
        if devanagari:
            assert DEVANAGARI_RE.search(fixed["fixed_text"])
            assert latin_letters <= 3, (fixed["key"], latin_letters)  # only e.g. "12A"
        else:
            assert not DEVANAGARI_RE.search(fixed["fixed_text"])


@pytest.mark.parametrize("spec", IN_TEMPLATES, ids=_template_id)
def test_all_text_is_nfc_without_invisible_characters(spec: TemplateSpec) -> None:
    for text in _all_text(spec):
        assert unicodedata.is_normalized("NFC", text)
        assert not re.search(r"[​-‏‪-‮⁠﻿]", text)


def test_marathi_ends_sentences_with_the_full_stop_and_hindi_with_the_danda() -> None:
    """Product owner, 2026-10-21: Marathi uses "." (as English), Hindi the danda "।"."""
    marathi = [STARTER_DISCLAIMERS["mr"], *(item.labels["mr"] for item in IN_TAXONOMY)]
    marathi += [text for spec in IN_TEMPLATES if spec["language"] == "mr" for text in _all_text(spec)]
    assert not [text for text in marathi if "।" in text or "॥" in text]
    assert sum(text.count(".") for text in marathi) > 20
    hindi = [text for spec in IN_TEMPLATES if spec["language"] == "hi" for text in _all_text(spec)]
    assert "।" in STARTER_DISCLAIMERS["hi"] and any("।" in text for text in hindi)


@pytest.mark.parametrize(
    "variants",
    [(S138_NOTICE_EN, S138_NOTICE_HI, S138_NOTICE_MR), (S138_COMPLAINT_EN, S138_COMPLAINT_MR)],
    ids=["s138-notice", "s138-complaint"],
)
def test_language_variants_share_keys_kinds_and_instructions(variants: tuple[TemplateSpec, ...]) -> None:
    first = variants[0]

    def shape(spec: TemplateSpec) -> list[tuple[str, str, bool, str]]:
        return [(s["key"], s["kind"], s["required"], s["instructions"]) for s in spec["sections"]]

    for other in variants[1:]:
        assert shape(other) == shape(first)
        assert (other["case_type"], other["procedural_stage"], other["objective"]) == (
            first["case_type"],
            first["procedural_stage"],
            first["objective"],
        )
        # Fixed text differs (it is translated), but carries the same placeholders.
        for mine, theirs in zip(_sections(first, "fixed"), _sections(other, "fixed"), strict=True):
            assert mine["fixed_text"] != theirs["fixed_text"]
            assert sorted(PLACEHOLDER_RE.findall(mine["fixed_text"])) == sorted(
                PLACEHOLDER_RE.findall(theirs["fixed_text"])
            )


def test_notice_sections_follow_the_design() -> None:
    assert [s["key"] for s in S138_NOTICE_EN["sections"]] == [
        "heading",
        "instructions_of_client",
        "transaction",
        "cheque_and_dishonour",
        "demand",
        "consequences",
        "signature",
    ]
    heading = S138_NOTICE_EN["sections"][0]["fixed_text"]
    assert "Under Section 138 read with Section 142 of the Negotiable Instruments Act, 1881" in heading
    assert (
        "{{today}}" in heading and "{{case.reference_no}}" in heading and "{{case.opposing_party}}" in heading
    )
    assert "[[MISSING: postal address of the drawer]]" in heading
    assert (
        "परक्राम्य लिखत अधिनियम, 1881 की धारा 138 सपठित धारा 142 के अंतर्गत"
        in S138_NOTICE_HI["sections"][0]["fixed_text"]
    )
    assert (
        "परक्राम्य संलेख अधिनियम, 1881 चे कलम 138 सहवाचन कलम 142 अन्वये"
        in S138_NOTICE_MR["sections"][0]["fixed_text"]
    )
    demand = next(s["instructions"] for s in S138_NOTICE_EN["sections"] if s["key"] == "demand")
    for needle in (
        "15 (fifteen) days",
        "Suman Sethi",
        "Rahul Builders",
        "Dashrathbhai",
        "part payment",
        "NOT adjust",
    ):
        assert needle in demand, needle


def test_complaint_practice_points_t4() -> None:
    instructions = " ".join(s["instructions"] for s in S138_COMPLAINT_EN["sections"])
    for needle in (
        "223(1)",
        "Sanjabij Tari",
        "verify",
        "143A",
        "142(1)(b)",
        "142(2)",
        "Saketh India",
        "Econ Antri",
    ):
        assert needle in instructions, needle
    limitation = next(s for s in S138_COMPLAINT_EN["sections"] if s["key"] == "cause_of_action_limitation")
    assert "candidate last dates" in limitation["instructions"]
    assert "Do not state a single computed last date as a fact" in limitation["instructions"]
    title = next(s["fixed_text"] for s in S138_COMPLAINT_EN["sections"] if s["key"] == "title")
    assert "SECTION 223 OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023" in title


def test_bail_application_states_the_criminal_transition_rule_t8() -> None:
    particulars = next(
        s["instructions"] for s in BAIL_APPLICATION_EN["sections"] if s["key"] == "fir_particulars"
    )
    for needle in ("1 July 2024", "BNS s.358", "Article 20(1)", "531(2)(a)", "(to be verified)", "verify"):
        assert needle in particulars, needle
    grounds = next(s["instructions"] for s in BAIL_APPLICATION_EN["sections"] if s["key"] == "grounds")
    for needle in ("s.193", "s.479", "s.478", "s.480", "s.483"):
        assert needle in grounds, needle


def test_plaint_covers_summary_suits_and_commercial_mediation() -> None:
    text = " ".join(s["instructions"] for s in PLAINT_RECOVERY_EN["sections"])
    for needle in (
        "Order XXXVII",
        "s.12A",
        "₹3 lakh",
        "Patil Automation",
        "Article 14",
        "s.34 CPC",
        "Do NOT calculate",
    ):
        assert needle in text, needle


def test_written_statement_and_consumer_complaint_key_rules() -> None:
    ws = " ".join(s["instructions"] for s in WRITTEN_STATEMENT_EN["sections"])
    for needle in ("Order VIII r.3", "r.5", "evasive", "120 days", "r.6A"):
        assert needle in ws, needle
    cc = " ".join(s["instructions"] for s in CONSUMER_COMPLAINT_EN["sections"])
    for needle in (
        "s.2(7)",
        "s.2(10)",
        "s.2(11)",
        "s.2(47)",
        "₹50 lakh",
        "₹2 crore",
        "s.34(2)",
        "s.69",
        "e-Daakhil",
    ):
        assert needle in cc, needle


@pytest.mark.parametrize("spec", IN_TEMPLATES, ids=_template_id)
def test_every_statute_and_judgment_reference_carries_a_verify_tag(spec: TemplateSpec) -> None:
    for section in _sections(spec, "ai"):
        body = section["instructions"].removesuffix(GROUNDING_RULE_IN)
        if STATUTE_RE.search(body):
            assert "verify" in body, section["key"]
        for match in re.finditer(r" v\. ", body):
            assert "verify" in body[match.end() : match.end() + 150], (
                section["key"],
                body[match.start() - 30 :],
            )


# --------------------------------------------------------------------------- rendering with real case data
RENDER_VALUES: dict[str, dict[str, str]] = {
    "en": {
        "case.title": "Asha Textiles Pvt. Ltd. v. Rahul Sharma (Cheque No. 118204)",
        "case.reference_no": "IR/2026/0072",
        "case.client_name": "Asha Textiles Pvt. Ltd.",
        "case.opposing_party": "Rahul Sharma",
        "today": "20 October 2026",
        "firm.name": "Iyer & Rao, Advocates",
    },
    "hi": {
        "case.title": "आशा टेक्सटाइल्स प्रा. लि. बनाम राहुल शर्मा (चेक क्रमांक 118204)",
        "case.reference_no": "IR/2026/0072",
        "case.client_name": "आशा टेक्सटाइल्स प्रा. लि.",
        "case.opposing_party": "राहुल शर्मा",
        "today": "20 अक्टूबर 2026",
        "firm.name": "अय्यर एवं राव, अधिवक्ता",
    },
    "mr": {
        "case.title": "आशा टेक्सटाइल्स प्रा. लि. विरुद्ध राहुल शर्मा (धनादेश क्रमांक ११८२०४)",
        "case.reference_no": "IR/2026/0072",
        "case.client_name": "आशा टेक्सटाइल्स प्रा. लि.",
        "case.opposing_party": "राहुल शर्मा",
        "today": "20 ऑक्टोबर 2026",
        "firm.name": "अय्यर आणि राव, वकील",
    },
}


@pytest.mark.parametrize("spec", IN_TEMPLATES, ids=_template_id)
def test_fixed_text_renders_with_case_data_in_the_template_language(spec: TemplateSpec) -> None:
    values = RENDER_VALUES[spec["language"]]
    for section in _sections(spec, "fixed"):
        rendered = render_fixed_text(section["fixed_text"], values)
        assert rendered.unknown_placeholders == ()
        assert rendered.missing_values == ()
        assert "{{" not in rendered.text and "}}" not in rendered.text
        for name in PLACEHOLDER_RE.findall(section["fixed_text"]):
            assert values[name.strip()] in rendered.text
        # Markers survive rendering unchanged, so the editor and the DOCX export flag them for review.
        assert MARKER_RE.findall(rendered.text) == MARKER_RE.findall(section["fixed_text"])
        assert unicodedata.is_normalized("NFC", rendered.text)


def test_marathi_complaint_renders_a_complete_cause_title() -> None:
    court = next(s["fixed_text"] for s in S138_COMPLAINT_MR["sections"] if s["key"] == "court")
    text = render_fixed_text(court, RENDER_VALUES["mr"]).text
    assert text.startswith("मा. [[MISSING: प्रथम वर्ग न्यायदंडाधिकारी / महानगर दंडाधिकारी व ठिकाण]] यांचे न्यायालयात")
    assert "आशा टेक्सटाइल्स प्रा. लि.\n… फिर्यादी\n\nविरुद्ध\n\nराहुल शर्मा\n… आरोपी" in text


def test_hindi_notice_signature_renders_the_firm_and_client() -> None:
    signature = next(s["fixed_text"] for s in S138_NOTICE_HI["sections"] if s["key"] == "signature")
    text = render_fixed_text(signature, RENDER_VALUES["hi"]).text
    assert text.endswith("अय्यर एवं राव, अधिवक्ता\nआशा टेक्सटाइल्स प्रा. लि. के अधिवक्ता")


# --------------------------------------------------------------------------- the HU library is untouched
def test_hungarian_default_templates_are_not_starters() -> None:
    for spec in DEFAULT_TEMPLATES:
        assert spec["language"] == "hu"
        assert "is_starter" not in spec

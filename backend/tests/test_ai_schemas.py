"""Output schemas: valid structured-output JSON schemas that steer the model, drafting placeholders in every
language, and the per-profile schema descriptions (India overrides; the Hungarian schema is untouched)."""

from __future__ import annotations

import json
from typing import Any

import anthropic
import pytest

from verdictum.ai.schemas import (
    DraftParagraph,
    DraftSectionOutput,
    EvidenceOutput,
    FactsOutput,
    IssuesOutput,
    apply_description_overrides,
    has_missing_marker,
    missing_marker_prefix,
    missing_markers,
    normalize_missing_markers,
    schema_for,
)

OUTPUT_MODELS = [FactsOutput, IssuesOutput, EvidenceOutput, DraftSectionOutput]


def _objects(schema: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema)
    return found


@pytest.mark.parametrize("model", OUTPUT_MODELS)
def test_schema_is_strict_and_fully_required(model: type) -> None:
    schema = anthropic.transform_schema(model)
    objects = _objects(schema)
    assert objects
    for obj in objects:
        assert obj["additionalProperties"] is False
        assert set(obj["required"]) == set(obj["properties"]), obj.get("title")


@pytest.mark.parametrize("model", OUTPUT_MODELS)
def test_every_field_has_a_description_and_no_unenforceable_constraints(model: type) -> None:
    schema = model.model_json_schema()
    for obj in _objects(schema):
        for name, prop in obj["properties"].items():
            assert prop.get("description"), f"{obj.get('title')}.{name} lacks a description"
            for constraint in ("maxLength", "minLength", "maximum", "minimum", "default", "pattern"):
                assert constraint not in prop, f"{obj.get('title')}.{name} has {constraint}"


def test_source_ref_description_demands_verbatim_quotes() -> None:
    schema = anthropic.transform_schema(FactsOutput)
    source = schema["$defs"]["SourceRef"]["properties"]
    assert "character-for-character" in source["quote"]["description"]
    assert "300 characters" in source["quote"]["description"]
    assert '"S12"' in source["ref"]["description"]


def test_enums_are_exposed() -> None:
    schema = anthropic.transform_schema(EvidenceOutput)
    status = schema["$defs"]["EvidenceItem"]["properties"]["status"]
    assert status["enum"] == ["supported", "partially_supported", "unsupported", "contradicted"]


def test_round_trip_of_example_outputs() -> None:
    facts = FactsOutput.model_validate_json(
        json.dumps(
            {
                "case_summary": "x",
                "parties": [{"name": "A Kft.", "role": "felperes", "details": "", "sources": []}],
                "timeline": [
                    {"date": "2024-03", "date_precision": "month", "description": "d", "sources": []}
                ],
                "amounts": [{"amount": "5 000 000", "currency": "HUF", "description": "díj", "sources": []}],
                "claims": [
                    {"description": "c", "claimant": "A Kft.", "sources": [{"ref": "S1", "quote": "q"}]}
                ],
                "documents": [{"document_ref": "D1", "doc_type": "szerződés", "summary": "s"}],
                "open_questions": [],
            }
        )
    )
    assert facts.claims[0].sources[0].ref == "S1"
    issues = IssuesOutput.model_validate(
        {
            "overall_assessment": "o",
            "issues": [
                {
                    "title": "t",
                    "description": "d",
                    "legal_basis": ["Ptk. 6:238. §"],
                    "position_strength": "moderate",
                    "supporting_points": [{"text": "p", "sources": []}],
                    "counter_arguments": [],
                    "evidence_needed": [],
                }
            ],
        }
    )
    assert issues.issues[0].position_strength == "moderate"


def test_missing_marker_forces_review() -> None:
    paragraph = DraftParagraph(
        text="Az alperes székhelye: [[HIÁNYZÓ: székhely]].", sources=[], needs_review=False, review_note=None
    )
    assert paragraph.needs_review is True
    assert paragraph.review_note


def test_existing_review_note_is_kept() -> None:
    paragraph = DraftParagraph(
        text="[[ hiányzó : kézbesítés napja ]]", sources=[], needs_review=False, review_note="Ellenőrizni."
    )
    assert paragraph.needs_review is True
    assert paragraph.review_note == "Ellenőrizni."


def test_paragraph_without_marker_is_unchanged() -> None:
    paragraph = DraftParagraph(text="Tisztelt Bíróság!", sources=[], needs_review=False, review_note=None)
    assert paragraph.needs_review is False and paragraph.review_note is None


def test_marker_helpers() -> None:
    text = "Kelt: [[HIÁNYZÓ: dátum]], [[hiányzó: hely]]; nem marker: [HIÁNYZÓ: x]"
    assert has_missing_marker(text)
    assert missing_markers(text) == ["dátum", "hely"]
    assert not has_missing_marker("Minden adat megvan.")


# --------------------------------------------------------------------------- languages (design D13, D14)
HINDI_DRAFT = "प्रतिवादी का पता [[अनुपलब्ध: पत्ता]] है और भुगतान की तिथि [[ अनुपलब्ध जानकारी : तिथि ]] है।"
MARATHI_DRAFT = "धनादेश दि. [[माहिती उपलब्ध नाही: तारीख]] रोजी परत आला; पत्ता: [[अनुपलब्ध: पत्ता]]."
ENGLISH_DRAFT = "Served at [[MISSING: postal address of the drawer]] by Speed Post."


def test_marker_regex_accepts_missing_hianyzo_and_devanagari_keywords() -> None:
    assert missing_markers(ENGLISH_DRAFT) == ["postal address of the drawer"]
    assert missing_markers("[[missing:x]] és [[HIÁNYZÓ: dátum]]") == ["x", "dátum"]
    assert missing_markers(HINDI_DRAFT) == ["पत्ता", "तिथि"]
    assert missing_markers(MARATHI_DRAFT) == ["तारीख", "पत्ता"]
    zwnj, zwj = chr(0x200C), chr(0x200D)  # may sit inside a Devanagari keyword
    assert has_missing_marker(f"[[अनु{zwnj}पलब्ध: पत्ता]]") and has_missing_marker(f"[[माहि{zwj}ती: x]]")
    # Not markers: other Latin keywords, single brackets, plain Hindi/Marathi prose, an over-long keyword.
    for text in (
        "[[Note: x]]",
        "[MISSING: x]",
        "धनादेश क्रमांक ००४५१२ दि. १४.०८.२०२६ रोजी परत आला.",
        "चेक 14.08.2026 को लौटा दिया गया।",
        f"[[{'क' * 41}: x]]",
    ):
        assert not has_missing_marker(text), text
    assert has_missing_marker(f"[[{'क' * 40}: x]]")


@pytest.mark.parametrize("text", [ENGLISH_DRAFT, HINDI_DRAFT, MARATHI_DRAFT])
def test_any_marker_forces_review(text: str) -> None:
    paragraph = DraftParagraph(text=text, sources=[], needs_review=False, review_note=None)
    assert paragraph.needs_review is True and paragraph.review_note  # the drafting service localises it


def test_normalize_missing_markers_only_for_non_hungarian_output() -> None:
    assert normalize_missing_markers(HINDI_DRAFT, "hi") == (
        "प्रतिवादी का पता [[MISSING: पत्ता]] है और भुगतान की तिथि [[MISSING: तिथि]] है।"
    )
    assert normalize_missing_markers(MARATHI_DRAFT, "mr") == (
        "धनादेश दि. [[MISSING: तारीख]] रोजी परत आला; पत्ता: [[MISSING: पत्ता]]."
    )
    # Latin keywords stay as written; English text without Devanagari keywords is unchanged.
    assert normalize_missing_markers(ENGLISH_DRAFT, "en") == ENGLISH_DRAFT
    assert (
        normalize_missing_markers("[[HIÁNYZÓ: dátum]] [[missing: x]]", "mr")
        == "[[HIÁNYZÓ: dátum]] [[missing: x]]"
    )
    # Hungarian output is never rewritten (a Hungarian draft never has a Devanagari keyword anyway).
    assert normalize_missing_markers(MARATHI_DRAFT, "hu") == MARATHI_DRAFT
    assert normalize_missing_markers("Kelt: [[HIÁNYZÓ: dátum]]", "hu") == "Kelt: [[HIÁNYZÓ: dátum]]"
    normalized = normalize_missing_markers(MARATHI_DRAFT, "mr")
    assert missing_markers(normalized) == missing_markers(MARATHI_DRAFT)


def test_missing_marker_prefix_per_language() -> None:
    assert missing_marker_prefix("hu") == "[[HIÁNYZÓ:"
    assert [missing_marker_prefix(code) for code in ("en", "hi", "mr")] == ["[[MISSING:"] * 3
    assert missing_marker_prefix("xx") == "[[HIÁNYZÓ:"  # like languages.missing_marker


def _all_descriptions(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "description" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_all_descriptions(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_all_descriptions(value))
    return found


@pytest.mark.parametrize("model", OUTPUT_MODELS)
def test_hungarian_schema_is_exactly_the_transformed_model(model: type) -> None:
    expected = anthropic.transform_schema(model)
    assert schema_for(model) == expected and schema_for(model, "hu") == expected
    assert schema_for(model, "xx") == expected  # a profile without overrides


@pytest.mark.parametrize("model", OUTPUT_MODELS)
def test_india_schema_only_changes_descriptions(model: type) -> None:
    hungarian = anthropic.transform_schema(model)
    india = schema_for(model, "in")
    assert india != hungarian

    def strip(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k != "description"}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    assert strip(india) == strip(hungarian)
    for description in _all_descriptions(india):
        for word in ("Hungarian", "HUF", "Ptk", "HIÁNYZÓ", "tényállás"):
            assert word not in description, (model.__name__, description)


def test_apply_description_overrides_replaces_root_defs_and_object_descriptions() -> None:
    schema = anthropic.transform_schema(FactsOutput)
    before = json.dumps(schema, sort_keys=True)
    applied = apply_description_overrides(
        schema,
        {
            "FactsOutput": {"$description": "Root.", "case_summary": "Summary.", "no_such_field": "x"},
            "Amount": {"currency": "INR for ₹."},
            "NoSuchClass": {"x": "y"},
        },
    )
    assert json.dumps(schema, sort_keys=True) == before  # the input is not modified
    assert applied["description"] == "Root."
    assert applied["properties"]["case_summary"]["description"] == "Summary."
    assert applied["$defs"]["Amount"]["properties"]["currency"]["description"] == "INR for ₹."
    assert "no_such_field" not in applied["properties"]  # nothing is added
    india = schema_for(FactsOutput, "in")
    assert india["$defs"]["Amount"]["properties"]["currency"]["description"].startswith("ISO currency code")
    assert "INR" in india["$defs"]["Amount"]["properties"]["currency"]["description"]
    assert (
        "[[MISSING:"
        in schema_for(DraftSectionOutput, "in")["$defs"]["DraftParagraph"]["properties"]["text"][
            "description"
        ]
    )

"""Output schemas: valid structured-output JSON schemas that steer the model, and drafting placeholders."""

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
    has_missing_marker,
    missing_markers,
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

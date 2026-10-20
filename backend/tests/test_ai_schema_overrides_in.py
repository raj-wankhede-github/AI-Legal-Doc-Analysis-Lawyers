"""India-profile JSON-schema description overrides (design D14): every key exists in the schema Claude
receives, every Hungarian description is covered, and no Hungarian wording is left after applying them."""

from __future__ import annotations

import copy
import re
import unicodedata
from typing import Any

import anthropic
import pytest
from pydantic import BaseModel

from verdictum.ai.schemas import DraftSectionOutput, EvidenceOutput, FactsOutput, IssuesOutput
from verdictum.ai.schemas.descriptions_in import IN_DESCRIPTION_OVERRIDES, OBJECT_DESCRIPTION

OUTPUT_MODELS: list[type[BaseModel]] = [FactsOutput, IssuesOutput, EvidenceOutput, DraftSectionOutput]
# Hungarian wording: the words the design names, the HU markers, and letters only the Hungarian text uses.
HUNGARIAN_RE = re.compile(r"Hungarian|HUF|Ptk|HIÁNYZÓ|ellenőrizendő|[áéíóöőúüűÁÉÍÓÖŐÚÜŰ]")
FORBIDDEN = ("Hungarian", "HUF", "Ptk")
DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")


def _schemas() -> dict[str, dict[str, Any]]:
    return {model.__name__: anthropic.transform_schema(model) for model in OUTPUT_MODELS}


def _objects(schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """``{title: object schema}`` for the root and every ``$defs`` entry."""
    found = {schema["title"]: schema}
    found.update(schema.get("$defs", {}))
    return found


def _descriptions() -> dict[tuple[str, str], str]:
    """Every description of the four output schemas, by ``(schema title, property)``; an object's own
    description (its class docstring) is keyed ``(schema title, OBJECT_DESCRIPTION)``."""
    result: dict[tuple[str, str], str] = {}
    for schema in _schemas().values():
        for title, obj in _objects(schema).items():
            if "description" in obj:
                result[(title, OBJECT_DESCRIPTION)] = obj["description"]
            for name, prop in obj.get("properties", {}).items():
                result[(title, name)] = prop["description"]
    return result


def _all_descriptions(node: Any, path: str = "") -> list[tuple[str, str]]:
    """Every ``description`` string anywhere in ``node`` (objects, properties, nested items) and its path."""
    found: list[tuple[str, str]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "description" and isinstance(value, str):
                found.append((path or "/", value))
            else:
                found.extend(_all_descriptions(value, f"{path}/{key}"))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(_all_descriptions(value, f"{path}/{index}"))
    return found


def _apply(schema: dict[str, Any], overrides: dict[str, dict[str, str]]) -> dict[str, Any]:
    """Reference application of the overrides (as the provider's ``apply_description_overrides`` does)."""
    result = copy.deepcopy(schema)
    for title, obj in _objects(result).items():
        for name, description in overrides.get(title, {}).items():
            if name == OBJECT_DESCRIPTION:
                if "description" in obj:
                    obj["description"] = description
            elif name in obj.get("properties", {}):
                obj["properties"][name]["description"] = description
    return result


def _without_descriptions(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _without_descriptions(v) for k, v in node.items() if k != "description"}
    if isinstance(node, list):
        return [_without_descriptions(v) for v in node]
    return node


def test_every_override_key_exists_in_the_transformed_schemas() -> None:
    descriptions = _descriptions()
    for title, properties in IN_DESCRIPTION_OVERRIDES.items():
        assert properties, title
        for name in properties:
            assert (title, name) in descriptions, f"{title}.{name} is not in any output schema"
    # The object key can never collide with a real property name.
    assert all(OBJECT_DESCRIPTION not in model.model_fields for model in OUTPUT_MODELS)


def test_no_override_mentions_hungarian_terms() -> None:
    for title, properties in IN_DESCRIPTION_OVERRIDES.items():
        for name, text in properties.items():
            for word in FORBIDDEN:
                assert word not in text, f"{title}.{name} contains {word!r}"
            assert not HUNGARIAN_RE.search(text), f"{title}.{name}: {text}"


def test_overrides_are_clean_text_that_changes_the_description() -> None:
    descriptions = _descriptions()
    for title, properties in IN_DESCRIPTION_OVERRIDES.items():
        for name, text in properties.items():
            assert text == text.strip() and text, f"{title}.{name}"
            assert unicodedata.is_normalized("NFC", text), f"{title}.{name}"
            assert text != descriptions[(title, name)], f"{title}.{name} repeats the HU description"


def test_every_hungarian_description_is_overridden() -> None:
    hungarian = {key for key, text in _descriptions().items() if HUNGARIAN_RE.search(text)}
    assert hungarian  # the HU schema really has Hungarian wording, so this test is meaningful
    covered = {(title, name) for title, properties in IN_DESCRIPTION_OVERRIDES.items() for name in properties}
    assert hungarian <= covered, sorted(hungarian - covered)
    # The lines the design lists (analysis.py and drafting.py) are among them.
    for key in (
        ("FactsOutput", OBJECT_DESCRIPTION),  # the class docstring names the "tényállás"
        ("Party", "role"),
        ("TimelineEvent", "description"),
        ("Amount", "currency"),
        ("DocumentOverview", "doc_type"),
        ("DocumentOverview", "summary"),
        ("FactsOutput", "case_summary"),
        ("FactsOutput", "open_questions"),
        ("Point", "text"),
        ("Issue", "title"),
        ("Issue", "legal_basis"),
        ("Issue", "evidence_needed"),
        ("IssuesOutput", "overall_assessment"),
        ("MissingEvidence", "description"),
        ("Contradiction", "description"),
        ("DraftParagraph", "text"),
        ("DraftParagraph", "review_note"),
        ("DraftSectionOutput", "missing_information"),
    ):
        assert key in covered, key


@pytest.mark.parametrize("model", OUTPUT_MODELS, ids=lambda m: m.__name__)
def test_applied_overrides_leave_no_hungarian_description(model: type) -> None:
    schema = anthropic.transform_schema(model)
    applied = _apply(schema, IN_DESCRIPTION_OVERRIDES)
    # Every description anywhere in the schema, not only property descriptions: object docstrings too.
    for path, description in _all_descriptions(applied):
        assert not HUNGARIAN_RE.search(description), f"{path}: {description}"
    # Only descriptions change: the structure, types, enums and required lists stay identical.
    assert _without_descriptions(applied) == _without_descriptions(schema)
    # The HU schema itself is untouched (the overrides are applied to a copy).
    assert schema == anthropic.transform_schema(model)


def test_india_examples_and_markers() -> None:
    o = IN_DESCRIPTION_OVERRIDES
    assert '"INR" for ₹' in o["Amount"]["currency"]
    assert "लाख" not in o["Amount"]["amount"] and "lakh/crore" in o["Amount"]["amount"]
    assert "२,३५,०००" in o["Amount"]["amount"]  # Devanagari digits stay as written
    for example in ("NI Act s.138", "CPC Order XXXVII r.2", "BNSS s.480 (formerly CrPC s.437)"):
        assert example in o["Issue"]["legal_basis"]
    # The localised uncertainty markers (languages.UNCERTAIN_MARKERS, hard-coded here).
    for marker in ("(to be verified)", "(सत्यापन आवश्यक)", "(पडताळणी आवश्यक)"):
        assert marker in o["Issue"]["legal_basis"]
    # Hindi and Marathi role words for the two most common roles.
    role = o["Party"]["role"]
    for word in ("complainant", "accused", "परिवादी", "अभियुक्त", "फिर्यादी", "आरोपी"):
        assert word in role
    assert DEVANAGARI_RE.search(role)
    for key in ("text", "needs_review"):
        assert "[[MISSING:" in o["DraftParagraph"][key]
    assert "[[MISSING: …]]" in o["DraftSectionOutput"]["missing_information"]
    assert "null if none" in o["DraftParagraph"]["review_note"]  # the nullable contract is still stated
    quote = o["SourceRef"]["quote"]
    for needle in (
        "character-for-character",
        "original language and script",
        "transliterate",
        "300 characters",
    ):
        assert needle in quote


def test_free_text_fields_ask_for_the_output_language() -> None:
    for title, name in (
        ("TimelineEvent", "description"),
        ("DocumentOverview", "summary"),
        ("FactsOutput", "case_summary"),
        ("Point", "text"),
        ("Issue", "title"),
        ("IssuesOutput", "overall_assessment"),
        ("MissingEvidence", "description"),
        ("Contradiction", "description"),
        ("DraftParagraph", "text"),
        ("DraftParagraph", "review_note"),
        ("DraftSectionOutput", "missing_information"),
    ):
        assert "in the output language" in IN_DESCRIPTION_OVERRIDES[title][name], (title, name)

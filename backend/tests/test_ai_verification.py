"""Grounding verification: normalisation, exact/fuzzy matching, fabrication guards and ``annotate``."""

from __future__ import annotations

import copy
import uuid
from typing import Any

import pytest

from verdictum.ai.context import RefEntry, RefMap
from verdictum.ai.schemas import FactsOutput
from verdictum.ai.verification import (
    FUZZY_THRESHOLD,
    MAX_SOURCES_PER_ITEM,
    annotate,
    match_score,
    normalize_for_match,
    verify_source,
)

DOC_ID = uuid.uuid4()
CONTRACT = (
    "A Megrendelő a vállalkozási díjat, azaz bruttó 5 000 000 Ft-ot a teljesítésigazolás kiállításától "
    "számított 30 napon belül köteles megfizetni a Vállalkozó bankszámlájára."
)
NOTICE = (
    "Az alperes a felszólítás ellenére nem fizetett határidőben, ezért késedelmi kamat illeti meg "
    "a felperest."
)
OCR_PAGE = (
    "A kőműves munkát a Vállalkozó 2024. március 5-én befejezte, a mű-\nszaki átadás-átvétel megtörtént."
)
TEXTS = [CONTRACT, NOTICE, OCR_PAGE]
CHUNK_IDS = [uuid.uuid4() for _ in TEXTS]
REF_MAP = RefMap(
    RefEntry(
        ref=f"S{i + 1}",
        chunk_id=chunk_id,
        document_id=DOC_ID,
        document_ref="D1",
        filename="szerzodes.pdf",
        page_no=i + 1,
        label=f"{i + 1}. oldal",
    )
    for i, chunk_id in enumerate(CHUNK_IDS)
)
CHUNK_TEXTS = dict(zip(CHUNK_IDS, TEXTS, strict=True))


# --------------------------------------------------------------------------- normalisation
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Kovács &amp; Társai &lt;Kft.&gt;", "kovács & társai <kft.>"),  # bundle text is XML-escaped
        ("bruttó 5 000 Ft", "bruttó 5 000 ft"),  # NBSP / narrow NBSP via NFKC
        ("ﬁzetés", "fizetés"),  # ligature
        ("szerző­dés", "szerződés"),  # soft hyphen
        ("a mű-\nszaki átadás", "a műszaki átadás"),  # hyphenation across a line break
        ("a mű-  \n   szaki", "a műszaki"),
        ("„Teljesítésigazolás”", '"teljesítésigazolás"'),
        ("»idézet« ‚egy‘ 'két' “három”", '"idézet" "egy" "két" "három"'),
        ("2019–2020 — kb. ‑ ‐", "2019-2020 - kb. - -"),
        ("  sok \t\n  szóköz  ", "sok szóköz"),
        ("NAGYBETŰ", "nagybetű"),
        ("rejtett​szöveg‮", "rejtettszöveg"),
        ("vezérlő\x00karakter", "vezérlő karakter"),
    ],
)
def test_normalize_for_match(raw: str, expected: str) -> None:
    assert normalize_for_match(raw) == expected


def test_hungarian_accents_are_preserved_not_folded() -> None:
    assert normalize_for_match("Őszi ŰRLAP") == "őszi űrlap"
    assert normalize_for_match("ő") != normalize_for_match("o")
    assert normalize_for_match("ű") != normalize_for_match("u")
    assert normalize_for_match("ő") == "ő"  # combining double acute composes to ő (NFKC)
    assert normalize_for_match("kőműves") == "kőműves"


def test_real_hyphen_compounds_are_not_joined_without_line_break() -> None:
    assert normalize_for_match("Építő-Mester Kft.") == "építő-mester kft."


# --------------------------------------------------------------------------- verify_source
def test_exact_quote_is_verified_with_location() -> None:
    result = verify_source("S1", "bruttó 5 000 000 Ft-ot", REF_MAP, CHUNK_TEXTS)
    assert result.verified is True
    assert result.score == 100.0
    assert result.chunk_id == str(CHUNK_IDS[0])
    assert result.document_id == str(DOC_ID)
    assert (result.filename, result.page_no, result.label) == ("szerzodes.pdf", 1, "1. oldal")
    assert result.to_dict()["verified"] is True


def test_quote_matches_despite_whitespace_hyphenation_and_quote_style() -> None:
    result = verify_source("S3", "a  műszaki átadás-átvétel   megtörtént", REF_MAP, CHUNK_TEXTS)
    assert (result.verified, result.score) == (True, 100.0)
    escaped = verify_source("S1", "a Vállalkozó bankszámlájára", REF_MAP, CHUNK_TEXTS)
    assert escaped.verified is True


def test_ref_is_normalised() -> None:
    assert verify_source(" s2 ", "nem fizetett határidőben", REF_MAP, CHUNK_TEXTS).ref == "S2"
    assert verify_source("[S2]", "nem fizetett határidőben", REF_MAP, CHUNK_TEXTS).verified is True


def test_fuzzy_match_tolerates_ocr_noise() -> None:
    # One OCR slip (ö instead of ő) in a long quote.
    quote = "A kőműves munkát a Vállalkozó 2024. március 5-én befejezte, a müszaki átadás"
    result = verify_source("S3", quote, REF_MAP, CHUNK_TEXTS)
    assert result.verified is True
    assert FUZZY_THRESHOLD <= result.score < 100


def test_fuzzy_below_threshold_is_rejected() -> None:
    result = verify_source(
        "S1", "A Megrendelő az ellenértéket haladéktalanul átutalja a fővállalkozónak.", REF_MAP, CHUNK_TEXTS
    )
    assert result.verified is False
    assert result.score < FUZZY_THRESHOLD


def test_accent_folded_quote_is_not_treated_as_exact() -> None:
    folded = verify_source("S3", "komuves", REF_MAP, CHUNK_TEXTS)  # short: exact match required
    assert folded.verified is False
    assert verify_source("S3", "kőműves", REF_MAP, CHUNK_TEXTS).verified is True


def test_short_quotes_must_match_exactly() -> None:
    near = verify_source("S1", "5 000 00 Ft", REF_MAP, CHUNK_TEXTS)  # 11 chars, high partial ratio
    assert near.verified is False
    assert near.score >= FUZZY_THRESHOLD  # would pass a pure fuzzy check
    assert verify_source("S1", "30 napon", REF_MAP, CHUNK_TEXTS).verified is True


def test_unknown_ref_is_unverified_with_score_zero() -> None:
    for ref in ("S99", "D1", "", "S1; DROP TABLE", None, 7):
        result = verify_source(ref, "bruttó 5 000 000 Ft-ot", REF_MAP, CHUNK_TEXTS)
        assert (result.verified, result.score, result.chunk_id) == (False, 0.0, None)


def test_fabricated_quote_is_rejected() -> None:
    result = verify_source(
        "S2", "Az alperes elismerte a teljes tartozást és lemondott a kifogásairól.", REF_MAP, CHUNK_TEXTS
    )
    assert result.verified is False


def test_changed_amount_is_rejected_even_with_high_similarity() -> None:
    quote = "a vállalkozási díjat, azaz bruttó 8 000 000 Ft-ot a teljesítésigazolás kiállításától"
    verified, score = match_score(quote, CONTRACT)
    assert score >= FUZZY_THRESHOLD  # a pure fuzzy check would accept it
    assert verified is False


def test_differently_formatted_same_amount_is_still_accepted() -> None:
    quote = "a vállalkozási díjat, azaz bruttó 5.000.000 Ft-ot a teljesítésigazolás kiállításától"
    assert match_score(quote, CONTRACT)[0] is True


def test_dropped_or_inserted_negation_is_rejected() -> None:
    dropped = "Az alperes a felszólítás ellenére fizetett határidőben, ezért késedelmi kamat illeti meg"
    verified, score = match_score(dropped, NOTICE)
    assert score >= FUZZY_THRESHOLD and verified is False
    inserted = "köteles nem megfizetni a Vállalkozó bankszámlájára"
    verified, score = match_score(inserted, CONTRACT)
    assert score >= FUZZY_THRESHOLD and verified is False


def test_real_text_with_appended_fabrication_is_rejected() -> None:
    quote = NOTICE + " Az alperes a tartozást írásban elismerte."
    verified, _ = match_score(quote, NOTICE)
    assert verified is False


def test_missing_chunk_text_is_unverified_but_located() -> None:
    result = verify_source("S1", "bruttó", REF_MAP, {})
    assert result.verified is False and result.chunk_id == str(CHUNK_IDS[0])


def test_chunk_texts_keyed_by_string_ids_also_work() -> None:
    texts = {str(k): v for k, v in CHUNK_TEXTS.items()}
    assert verify_source("S1", "bruttó 5 000 000 Ft-ot", REF_MAP, texts).verified is True


def test_empty_or_non_string_quote_is_unverified() -> None:
    assert verify_source("S1", "", REF_MAP, CHUNK_TEXTS).verified is False
    assert verify_source("S1", None, REF_MAP, CHUNK_TEXTS).verified is False


def test_overlong_quotes_need_an_exact_match() -> None:
    assert match_score("x" * 1500, "y" * 3000) == (False, 0.0)


# --------------------------------------------------------------------------- annotate
def facts_output() -> dict[str, Any]:
    return {
        "case_summary": "Összefoglaló.",
        "parties": [
            {
                "name": "Építő-Mester Kft.",
                "role": "felperes",
                "details": "",
                "support": "supported",  # model-supplied value must be recomputed
                "sources": [
                    {"ref": "S99", "quote": "kitalált"},
                    {"ref": "S1", "quote": "a Vállalkozó bankszámlájára"},
                    {"ref": "S1", "quote": "a Vállalkozó bankszámlájára"},  # duplicate
                ],
            }
        ],
        "timeline": [{"date": "", "date_precision": "unknown", "description": "x", "sources": []}],
        "amounts": [],
        "claims": [
            {
                "description": "c",
                "claimant": "x",
                "sources": [{"ref": "S2", "quote": "teljesen kitalált idézet szöveg"}],
            }
        ],
        "documents": [{"document_ref": "D1", "doc_type": "szerződés", "summary": "s"}],
        "open_questions": ["Mi történt?"],
        "review": {"items_total": 999},
    }


def test_annotate_verifies_nested_sources_and_counts_support() -> None:
    original = facts_output()
    snapshot = copy.deepcopy(original)

    result = annotate(original, REF_MAP, CHUNK_TEXTS)

    assert original == snapshot  # input not mutated
    party = result["parties"][0]
    assert party["support"] == "supported"
    assert [s["verified"] for s in party["sources"]] == [False, True]  # duplicate dropped
    assert party["sources"][1]["chunk_id"] == str(CHUNK_IDS[0])
    assert result["timeline"][0]["support"] == "no_source"
    assert result["claims"][0]["support"] == "unverified"
    assert "support" not in result["documents"][0]  # no sources list -> not an evidence item
    assert result["open_questions"] == ["Mi történt?"]
    assert result["review"] == {"items_total": 3, "supported": 1, "unverified": 1, "no_source": 1}


def test_annotate_accepts_pydantic_models_and_deep_nesting() -> None:
    issues_like = {
        "overall_assessment": "o",
        "issues": [
            {
                "title": "t",
                "supporting_points": [
                    {"text": "a", "sources": [{"ref": "S2", "quote": "nem fizetett határidőben"}]},
                    {"text": "b", "sources": []},
                ],
                "counter_arguments": [
                    {"text": "c", "sources": [{"ref": "S1", "quote": "kitalált szöveg ami nincs ott"}]}
                ],
            }
        ],
    }
    result = annotate(issues_like, REF_MAP, CHUNK_TEXTS)
    assert result["review"] == {"items_total": 3, "supported": 1, "unverified": 1, "no_source": 1}

    model = FactsOutput.model_validate({k: v for k, v in facts_output().items() if k != "review"})
    assert annotate(model, REF_MAP, CHUNK_TEXTS)["review"]["items_total"] == 3


def test_annotate_caps_sources_per_item_and_skips_malformed_items() -> None:
    many = [{"ref": "S1", "quote": f"idézet {i}"} for i in range(MAX_SOURCES_PER_ITEM + 10)]
    result = annotate({"items": [{"sources": [*many, "garbage", 5]}]}, REF_MAP, CHUNK_TEXTS)
    assert len(result["items"][0]["sources"]) == MAX_SOURCES_PER_ITEM


def test_annotate_empty_output() -> None:
    assert annotate({}, REF_MAP, CHUNK_TEXTS) == {
        "review": {"items_total": 0, "supported": 0, "unverified": 0, "no_source": 0}
    }


def test_verify_sources_accepts_models_and_ignores_non_lists() -> None:
    from verdictum.ai.schemas import SourceRef
    from verdictum.ai.verification import verify_sources

    results = verify_sources([SourceRef(ref="S2", quote="nem fizetett határidőben")], REF_MAP, CHUNK_TEXTS)
    assert [r.verified for r in results] == [True]
    assert verify_sources("S1", REF_MAP, CHUNK_TEXTS) == []
    assert verify_sources(None, REF_MAP, CHUNK_TEXTS) == []


def test_prompt_view_strips_ids_refs_and_unverified_quotes() -> None:
    from verdictum.ai.verification import prompt_view

    annotated = annotate(facts_output(), REF_MAP, CHUNK_TEXTS)
    view = prompt_view(annotated)
    text = repr(view)
    for chunk_id in CHUNK_IDS:
        assert str(chunk_id) not in text
    assert str(DOC_ID) not in text and "szerzodes.pdf" not in text
    assert "review" not in view and "support" not in view["parties"][0]
    assert view["parties"][0]["sources"] == [{"quote": "a Vállalkozó bankszámlájára"}]
    assert view["claims"][0]["sources"] == []  # unverified quote not passed on
    assert view["documents"] == annotated["documents"]  # D-refs of the overview are not DB ids
    assert view["case_summary"] == "Összefoglaló."

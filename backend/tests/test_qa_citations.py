"""Q&A citation plumbing: per-document grouping, mapping raw citations back to chunks, uncited content."""

from __future__ import annotations

import logging
import uuid

import pytest

from verdictum.ai.context import PassageSelection, SelectedPassage
from verdictum.ai.provider import CitedTextBlock, RawCitation
from verdictum.services.qa import (
    citation_context,
    citation_count,
    group_citation_documents,
    looks_factual,
    resolve_answer,
)

DOC_A, DOC_B = uuid.uuid4(), uuid.uuid4()


def selected(
    ref: str, doc_ref: str, document_id: uuid.UUID, filename: str, page_no: int, text: str
) -> SelectedPassage:
    return SelectedPassage(
        ref=ref,
        document_ref=doc_ref,
        chunk_id=uuid.uuid4(),
        document_id=document_id,
        filename=filename,
        kind="pdf",
        document_pages=3,
        page_no=page_no,
        page_label=f"{page_no}. oldal",
        chunk_index=page_no - 1,
        text=text,
        token_estimate=10,
    )


PASSAGES = [
    selected("S1", "D1", DOC_A, "szerzodes.pdf", 1, "Első‮ szakasz."),
    selected("S2", "D1", DOC_A, "szerzodes.pdf", 2, "Második szakasz."),
    selected("S3", "D1", DOC_A, "szerzodes.pdf", 3, "Harmadik szakasz."),
    selected("S4", "D2", DOC_B, "level\u0007.docx", 1, "Levél első bekezdése."),
    selected("S5", "D2", DOC_B, "level\u0007.docx", 2, "Levél második bekezdése."),
]
SELECTION = PassageSelection(passages=PASSAGES, total=5, truncated=False, estimated_tokens=50)


def test_grouping_builds_one_document_per_file_in_passage_order() -> None:
    documents, index = group_citation_documents(SELECTION)
    assert [d.title for d in documents] == ["szerzodes.pdf", "level .docx"]  # control characters cleaned
    assert [d.context for d in documents] == ["Dokumentum D1, 3 szakasz", "Dokumentum D2, 2 szakasz"]
    assert documents[0].passages == ["Első szakasz.", "Második szakasz.", "Harmadik szakasz."]  # bidi removed
    assert [len(blocks) for blocks in index.documents] == [3, 2]
    assert [entry.chunk_id for entry in index.documents[1]] == [PASSAGES[3].chunk_id, PASSAGES[4].chunk_id]


def test_single_block_citation_resolves_to_its_chunk() -> None:
    documents, index = group_citation_documents(SELECTION)
    resolved = resolve_answer(
        [CitedTextBlock("A levél szerint …", [RawCitation(1, 1, 2, "Levél második bekezdése.")])],
        index,
        documents,
    )
    citation = resolved.blocks[0]["citations"][0]
    assert citation == {
        "chunk_id": str(PASSAGES[4].chunk_id),
        "document_id": str(DOC_B),
        "filename": "level\u0007.docx",
        "page_no": 2,
        "label": "2. oldal",
        "cited_text": "Levél második bekezdése.",
    }
    assert resolved.citation_count == 1 and resolved.dropped_citations == 0
    assert resolved.has_uncited_content is False


def test_multi_block_range_resolves_to_every_covered_chunk() -> None:
    documents, index = group_citation_documents(SELECTION)
    raw = RawCitation(0, 0, 3, "Első szakasz.Második szakasz.Harmadik szakasz.")
    resolved = resolve_answer([CitedTextBlock("Összefoglalva …", [raw])], index, documents)
    citations = resolved.blocks[0]["citations"]
    assert [c["chunk_id"] for c in citations] == [str(p.chunk_id) for p in PASSAGES[:3]]
    assert [c["cited_text"] for c in citations] == documents[0].passages
    assert [c["page_no"] for c in citations] == [1, 2, 3]


@pytest.mark.parametrize(
    "raw",
    [
        RawCitation(2, 0, 1, "x"),  # document index outside the request
        RawCitation(-1, 0, 1, "x"),
        RawCitation(0, 2, 4, "x"),  # end beyond the document's blocks
        RawCitation(0, 1, 1, "x"),  # empty range
        RawCitation(1, -1, 1, "x"),
    ],
)
def test_out_of_range_citations_are_dropped_and_logged(
    raw: RawCitation, caplog: pytest.LogCaptureFixture
) -> None:
    documents, index = group_citation_documents(SELECTION)
    case_id = uuid.uuid4()
    with caplog.at_level(logging.WARNING, logger="verdictum.services.qa"):
        resolved = resolve_answer(
            [CitedTextBlock("Állítás 2026-ból.", [raw, RawCitation(0, 0, 1, "Első szakasz.")])],
            index,
            documents,
            case_id=case_id,
        )
    assert resolved.dropped_citations == 1
    assert [c["chunk_id"] for c in resolved.blocks[0]["citations"]] == [str(PASSAGES[0].chunk_id)]
    record = next(r for r in caplog.records if r.getMessage() == "qa.citation_out_of_range")
    assert record.case_id == str(case_id)  # type: ignore[attr-defined]
    assert "x" not in {getattr(record, "cited_text", None)}  # cited text is never logged


def test_only_out_of_range_citations_leave_the_block_uncited() -> None:
    documents, index = group_citation_documents(SELECTION)
    resolved = resolve_answer(
        [CitedTextBlock("A díj 5 000 000 Ft.", [RawCitation(9, 0, 1, "x")])], index, documents
    )
    assert resolved.blocks[0]["citations"] == []
    assert resolved.has_uncited_content is True


def test_duplicate_chunks_in_one_block_are_merged() -> None:
    documents, index = group_citation_documents(SELECTION)
    resolved = resolve_answer(
        [CitedTextBlock("x", [RawCitation(0, 0, 2, "a"), RawCitation(0, 1, 2, "b")])], index, documents
    )
    assert [c["chunk_id"] for c in resolved.blocks[0]["citations"]] == [
        str(PASSAGES[0].chunk_id),
        str(PASSAGES[1].chunk_id),
    ]
    assert citation_count({"blocks": resolved.blocks}) == 2
    assert citation_count({"blocks": "nope"}) == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A szerződést 2026-ban kötötték.", True),  # digits
        ("A határidő július közepén járt le.", True),  # date word
        ("A tartozás negyvenmillió forint.", True),  # amount word
        ("Az összeg 40 €.", True),
        (
            "A dokumentumok alapján a megrendelő késedelme nem állapítható meg egyértelműen, "
            "ezért vizsgálandó.",
            True,
        ),
        ("Röviden összefoglalva:", False),
        ("A válasz az alábbi:\n\nLásd lent.", False),
        ("   ", False),
        ("", False),
    ],
)
def test_looks_factual(text: str, expected: bool) -> None:
    assert looks_factual(text) is expected


def test_has_uncited_content_considers_only_blocks_without_citations() -> None:
    documents, index = group_citation_documents(SELECTION)
    blocks = [
        CitedTextBlock("Röviden:", []),
        CitedTextBlock("A díj 12 500 000 Ft.", [RawCitation(0, 0, 1, "Első szakasz.")]),
        CitedTextBlock("\n\n", []),
    ]
    assert resolve_answer(blocks, index, documents).has_uncited_content is False
    blocks.append(CitedTextBlock("A Megrendelő 2026. március 18-án adta át a terveket.", []))
    assert resolve_answer(blocks, index, documents).has_uncited_content is True


# --------------------------------------------------------------------------- India profile
def test_citation_context_in_english_for_the_india_profile() -> None:
    assert citation_context("D2", 7) == "Dokumentum D2, 7 szakasz"
    assert citation_context("D2", 7, labels="en") == "Document D2, 7 passages"
    assert citation_context("D1", 1, labels="en") == "Document D1, 1 passage"
    documents, index = group_citation_documents(SELECTION, labels="en")
    assert [d.context for d in documents] == ["Document D1, 3 passages", "Document D2, 2 passages"]
    hungarian, _ = group_citation_documents(SELECTION)
    assert [d.passages for d in documents] == [d.passages for d in hungarian]
    assert [len(blocks) for blocks in index.documents] == [3, 2]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The cheque was returned on 14.08.2026.", True),
        ("चेक १४.०८.२०२६ को लौटा।", True),  # Devanagari digits are digits
        ("धनादेश ऑगस्टमध्ये परत आला", True),
        ("नोटीस सप्टेंबर महिन्यात मिळाली", True),
        ("आरोपीने रुपयांची रोख रक्कम दिल्याचा दावा केला", True),
        ("Rs. paid in cash", True),
        ("The claim is about five lakh", True),
        ("Paid in August", True),
        ("मई में", True),
        ("मे महिन्यात", True),
        ("करोड़ों का दावा", True),  # nukta spelling and the folded spelling both match
        ("Yes.", False),
        ("होय. नाही.", False),
        ("घर में है।", False),  # में (in) is not the Marathi month मे
        ("हाँ। ठीक है।", False),  # the danda ends short sentences
        ("Paid in May", True),  # the month
        ("The cheque bounced in May.", True),
        ("The defence may fail.", False),  # the modal verb is legal reasoning, not a fact
        ("This may be contested.", False),
        ("May be contested.", False),
        ("THE ACCUSED MAY ARGUE OTHERWISE.", False),
    ],
)
def test_looks_factual_for_india_answers(text: str, expected: bool) -> None:
    assert looks_factual(text, legal_profile="in") is expected


def test_looks_factual_for_hungarian_answers_is_unchanged() -> None:
    assert looks_factual("A díj 2026. március 18-án esedékes.") is True
    assert looks_factual("Augusztusban fizetett.") is False  # the Hungarian rule does not know this form
    assert looks_factual("Paid in August") is False  # English words are not Hungarian date words
    assert looks_factual("Igen.") is False
    assert looks_factual("Az összeg forintban értendő.") is True and looks_factual("Fizetett.") is False

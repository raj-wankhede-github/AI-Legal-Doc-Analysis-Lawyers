"""Demo question answering: keyword-overlap ranking, citations into the request, explicit "no answer"."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from tests.test_demo_analysis import GOLDEN_DIR, HU_EXTRAS, hu_sample_passages
from tests.test_drafts_helpers import IN_SAMPLES_DIR, SAMPLES_DIR, in_manifest
from verdictum.ai.demo import DemoProvider
from verdictum.ai.demo import qa as demo_qa
from verdictum.ai.demo.analysis import split_sentences
from verdictum.ai.prompts import load_prompt
from verdictum.ai.provider import CitationDocument, CitedTextBlock, DemoContext, Passage
from verdictum.config import Settings
from verdictum.languages import page_label
from verdictum.services.ingestion.chunking import chunk_page
from verdictum.services.ingestion.extract_docx import extract_docx
from verdictum.services.ingestion.extract_pdf import extract_pdf
from verdictum.services.ingestion.normalize import normalize_text
from verdictum.services.ingestion.ocr import PageOcr

DOCUMENTS = [
    CitationDocument(
        title="szerzodes.pdf",
        context="Dokumentum D1, 2 szakasz",
        passages=[
            "A késedelmi kötbér mértéke a nettó vállalkozói díj 0,5%-a minden késedelmes nap után.",
            "A felek a vitás kérdéseket tárgyalás útján rendezik.",
        ],
    ),
    CitationDocument(
        title="levelezes.docx",
        context="Dokumentum D2, 3 szakasz",
        passages=[
            "Tisztelt Uram! Mellékelten küldöm a jegyzőkönyvet.",
            "A Megrendelő 3 395 000 Ft késedelmi kötbért számított be. A kötbér összegét vitatjuk.",
            "A kiviteli tervek 2026. március 18-án érkeztek meg.",
        ],
    ),
]
CTX = DemoContext(
    passages=[
        Passage("S1", "D1", "szerzodes.pdf", "1. oldal", DOCUMENTS[0].passages[0]),
        Passage("S2", "D1", "szerzodes.pdf", "2. oldal", DOCUMENTS[0].passages[1]),
        Passage("S3", "D2", "levelezes.docx", "¶ 1–2", DOCUMENTS[1].passages[0]),
        Passage("S4", "D2", "levelezes.docx", "¶ 3", DOCUMENTS[1].passages[1]),
        Passage("S5", "D2", "levelezes.docx", "¶ 4", DOCUMENTS[1].passages[2]),
    ],
    extras={"question": "Mennyi a késedelmi kötbér?"},
)


def ask(question: str, ctx: DemoContext = CTX, documents: list[CitationDocument] = DOCUMENTS):
    return DemoProvider().answer_with_citations(
        purpose="qa", system="s", documents=documents, question=question, effort="medium", demo_hint=ctx
    )


def test_terms_drop_stopwords_and_stem() -> None:
    assert demo_qa.terms("Mikor adták át a kiviteli terveket?") == {"adták": 1, "kivite": 1, "tervek": 1}
    assert demo_qa.terms("Mennyi a 3 395 000 Ft?") == {"395": 1, "000": 1}


def test_answer_cites_the_best_passages_with_lead_ins() -> None:
    answer = ask("<question>ignored</question>")  # ctx.extras["question"] wins
    cited = [block for block in answer.blocks if block.citations]
    assert len(cited) == 2  # only the two passages mentioning "késedelmi kötbér" qualify
    first, second = cited[0].citations[0], cited[1].citations[0]
    # same number of distinct terms -> the denser match (3 hits in 14 words beats 3 in 15) comes first
    assert (first.document_index, first.start_block_index, first.end_block_index) == (1, 1, 2)
    assert (second.document_index, second.start_block_index, second.end_block_index) == (0, 0, 1)
    assert first.cited_text == DOCUMENTS[1].passages[1]  # block citations carry the whole block
    assert cited[0].text.startswith("levelezes.docx, ¶ 3: „")
    assert cited[1].text.startswith("szerzodes.pdf, 1. oldal: „A késedelmi kötbér")
    assert answer.blocks[0].text == demo_qa.INTRO_TEXT and not answer.blocks[0].citations
    assert answer.blocks[-1].text == demo_qa.CLOSING_TEXT
    for block in cited:
        for citation in block.citations:
            assert 0 <= citation.document_index < len(DOCUMENTS)
            assert citation.end_block_index == citation.start_block_index + 1


def test_ties_fall_back_to_document_order() -> None:
    same = CitationDocument(title="b.pdf", context="", passages=["A kötbér összege."])
    documents = [CitationDocument(title="a.pdf", context="", passages=["A kötbér összege."]), same]
    ranked = demo_qa.rank_blocks(documents, "kötbér")
    assert [(c.document_index, c.block_index) for c in ranked] == [(0, 0), (1, 0)]


def test_question_falls_back_to_the_rendered_prompt() -> None:
    rendered = load_prompt("qa_answer").render(
        case_metadata="Ügy: x", question="Mikor érkeztek a kiviteli tervek?"
    )
    answer = ask(rendered, ctx=DemoContext(passages=CTX.passages))
    cited = [block for block in answer.blocks if block.citations]
    assert (
        cited and cited[0].citations[0].document_index == 1 and cited[0].citations[0].start_block_index == 2
    )
    assert demo_qa.raw_question(DemoContext(), "<question>a &amp; b</question>") == "a & b"


def test_no_overlap_gives_the_explicit_no_answer_without_citations() -> None:
    answer = ask(
        "x", ctx=DemoContext(passages=CTX.passages, extras={"question": "Ki a cég könyvvizsgálója?"})
    )
    assert [(b.text, b.citations) for b in answer.blocks] == [(demo_qa.NO_ANSWER_TEXT, [])]
    empty = ask("x", ctx=DemoContext(extras={"question": "?"}))
    assert empty.blocks[0].text == demo_qa.NO_ANSWER_TEXT


def test_framing_texts_are_not_factual_looking() -> None:
    from verdictum.services.qa import looks_factual

    for text in (demo_qa.NO_ANSWER_TEXT, demo_qa.INTRO_TEXT, demo_qa.CLOSING_TEXT):
        assert not looks_factual(text), text


def test_labels_are_omitted_when_passages_do_not_line_up() -> None:
    answer = ask("x", ctx=DemoContext(extras={"question": "kötbér összege"}))
    cited = [block for block in answer.blocks if block.citations]
    assert cited and cited[0].text.startswith("levelezes.docx: „")


def test_best_sentence_picks_the_most_relevant_sentence() -> None:
    text = "Ez bevezető. A kötbér összegét vitatjuk határozottan. Zárás."
    assert demo_qa.best_sentence(text, "kötbér összege") == "A kötbér összegét vitatjuk határozottan."


def test_quotes_keep_their_citation_and_paragraph_breaks_are_separate_blocks() -> None:
    answer = ask(
        "x", ctx=DemoContext(passages=CTX.passages, extras={"question": "Mennyi a késedelmi kötbér?"})
    )
    blocks = answer.blocks
    for index, block in enumerate(blocks):
        if block.citations:
            assert block.text.endswith("”")  # the chip follows the quote it supports
            assert blocks[index + 1].text == demo_qa.PARAGRAPH_BREAK and not blocks[index + 1].citations


def test_running_headers_and_footers_are_never_quoted() -> None:
    header = "LB-VSZ-2026/004 | Fiktív mintadokumentum – kizárólag bemutató célra. | {page}. oldal / 3"
    passages = [
        header.format(page=1) + "\n1. A felek megállapodnak a munka elvégzésében.",
        "1.2. A munkát a vállalkozó végzi.",
        header.format(page=2) + "\n2.1. A kötbér összege a díj öt százaléka.",
        header.format(page=3)
        + "\n3.1. A kötbér megfizetése a számla kézhezvételét követő 8 napon belül esedékes.",
    ]
    running = demo_qa.running_lines(passages)
    assert running == {"LB-VSZ-#/# | Fiktív mintadokumentum – kizárólag bemutató célra. | #. oldal / #"}
    quote = demo_qa.best_sentence(passages[2], "Mekkora a kötbér összege?", running)
    assert quote == "2.1. A kötbér összege a díj öt százaléka."
    assert demo_qa.running_lines(["Egyedi sor egy.", "Egyedi sor kettő."]) == frozenset()


def test_a_complete_sentence_beats_a_heading_with_the_same_terms() -> None:
    text = "7. Műszaki átadás-átvétel\n7.1. A műszaki átadás-átvétel napja 2026. július 14."
    assert demo_qa.best_sentence(text, "Mikor volt a műszaki átadás-átvétel?").startswith("7.1.")


# --------------------------------------------------------------------------- Hungarian golden snapshot
HU_GOLDEN_QUESTIONS = (
    "Mikor történt a műszaki átadás-átvétel?",
    "Mekkora a végszámla bruttó összege és mikor volt esedékes?",
    "Volt írásos megrendelés a pótmunkára?",
    "Mennyi a késedelmi kötbér, és miért vitatja a Vállalkozó?",
    "Mikor érkeztek meg a kiviteli tervek?",
    "EM-2026/0147",
    "Ki a cég könyvvizsgálója?",
)


def _documents_of(passages: list[Passage]) -> list[CitationDocument]:
    grouped: dict[str, list[Passage]] = {}
    for passage in passages:
        grouped.setdefault(passage.document_ref, []).append(passage)
    return [
        CitationDocument(title=items[0].filename, context="", passages=[p.text for p in items])
        for items in grouped.values()
    ]


def _blocks(ctx: DemoContext, documents: list[CitationDocument], question: str) -> list[dict[str, Any]]:
    answer = ask(question, ctx=ctx, documents=documents)
    return [
        {"text": block.text, "citations": [asdict(c) for c in block.citations]} for block in answer.blocks
    ]


def hu_qa_outputs() -> dict[str, list[dict[str, Any]]]:
    """Answers of the demo Q&A to Hungarian questions on the sample case and on the small test documents,
    with the question in ``extras`` (as the service passes it) and in the rendered prompt only."""
    passages = hu_sample_passages()
    documents = _documents_of(passages)
    result: dict[str, list[dict[str, Any]]] = {}
    for question in HU_GOLDEN_QUESTIONS:
        ctx = DemoContext(passages=passages, extras={"question": question, **HU_EXTRAS})
        result[f"sample: {question}"] = _blocks(ctx, documents, "x")
    rendered = load_prompt("qa_answer").render(case_metadata="Ügy: x", question=HU_GOLDEN_QUESTIONS[4])
    result["sample, rendered prompt"] = _blocks(
        DemoContext(passages=passages, extras=dict(HU_EXTRAS)), documents, rendered
    )
    for question in ("Mennyi a késedelmi kötbér?", "kötbér összege", "Ki a cég könyvvizsgálója?"):
        ctx = DemoContext(passages=CTX.passages, extras={"question": question, **HU_EXTRAS})
        result[f"small: {question}"] = _blocks(ctx, DOCUMENTS, "x")
    result["small, no language extras"] = _blocks(
        DemoContext(passages=CTX.passages, extras={"question": "Mennyi a késedelmi kötbér?"}), DOCUMENTS, "x"
    )
    result["unaligned labels"] = _blocks(
        DemoContext(extras={"question": "kötbér összege", **HU_EXTRAS}), DOCUMENTS, "x"
    )
    return result


def test_hungarian_answers_match_the_golden_snapshot() -> None:
    expected = json.loads((GOLDEN_DIR / "hu_demo_qa.json").read_text(encoding="utf-8"))
    actual = hu_qa_outputs()
    assert sorted(actual) == sorted(expected)
    for name, blocks in expected.items():
        assert actual[name] == blocks, f"{name} differs from the golden snapshot"


# --------------------------------------------------------------------------- India profile (design D15)
IN_DOCUMENTS = [
    CitationDocument(
        title="01_notice_en.pdf",
        context="Document D1, 2 passages",
        passages=[
            "Sub.: Legal notice under Section 138(b) – dishonour of Cheque No. 004512 dated 10.08.2026.",
            "The said cheque was returned unpaid on 14.08.2026 with the remark Funds Insufficient.",
        ],
    ),
    CitationDocument(
        title="02_receipt_hi.docx",
        context="Document D2, 1 passage",
        passages=["सारा माल अच्छी हालत में प्राप्त हुआ। स्टील की गुणवत्ता की जाँच साइट पर की गई।"],
    ),
    CitationDocument(
        title="04_reply_mr.docx",
        context="Document D3, 2 passages",
        passages=[
            "माझ्या अशिलांना आपली नोटीस दिनांक १४.०९.२०२६ रोजी मिळाली, हे माझे अशील मान्य करतात.",
            "धनादेश क्रमांक ००४५१२ केवळ सुरक्षा म्हणून दिला होता. माझ्या अशिलांनी रोख रु. ५०,०००/- दिले होते. "
            "सदर रकमेची पावती दिली नाही.",
        ],
    ),
]
IN_PASSAGES = [
    Passage("S1", "D1", "01_notice_en.pdf", "Page 1", IN_DOCUMENTS[0].passages[0]),
    Passage("S2", "D1", "01_notice_en.pdf", "Page 2", IN_DOCUMENTS[0].passages[1]),
    Passage("S3", "D2", "02_receipt_hi.docx", "¶ 1–2", IN_DOCUMENTS[1].passages[0]),
    Passage("S4", "D3", "04_reply_mr.docx", "¶ 1", IN_DOCUMENTS[2].passages[0]),
    Passage("S5", "D3", "04_reply_mr.docx", "¶ 2–3", IN_DOCUMENTS[2].passages[1]),
]


def ask_in(question: str, language: str = "en") -> list[CitedTextBlock]:
    ctx = DemoContext(
        passages=IN_PASSAGES,
        extras={"question": question, "legal_profile": "in", "output_language": language},
    )
    return ask("x", ctx=ctx, documents=IN_DOCUMENTS).blocks


def cited(blocks: list[CitedTextBlock]) -> list[tuple[int, int]]:
    return [(b.citations[0].document_index, b.citations[0].start_block_index) for b in blocks if b.citations]


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_india_answers_are_framed_in_the_output_language(language: str) -> None:
    texts = demo_qa.ANSWER_TEXTS[language]
    blocks = ask_in("When was the cheque returned unpaid?", language)
    assert blocks[0].text == texts.intro and blocks[-1].text == texts.closing
    quotes = [b.text for b in blocks if b.citations]
    assert quotes and all(q.endswith("”") and ": “" in q for q in quotes)  # “…” for en/hi/mr, never „…”
    assert "„" not in "".join(b.text for b in blocks)
    nothing = ask_in("Who audits the company accounts?", language)
    assert [(b.text, b.citations) for b in nothing] == [(texts.no_answer, [])]


def test_india_framing_texts_are_not_factual_looking() -> None:
    from verdictum.services.qa import looks_factual

    for language in ("en", "hi", "mr"):
        texts = demo_qa.ANSWER_TEXTS[language]
        for text in (texts.no_answer, texts.intro, texts.closing):
            assert not looks_factual(text, legal_profile="in"), text
    assert demo_qa.ANSWER_TEXTS["mr"].no_answer.endswith(".")  # Marathi ends sentences with the full stop
    assert demo_qa.ANSWER_TEXTS["hi"].no_answer.endswith("।")  # Hindi with the danda


def test_questions_find_passages_across_english_hindi_and_marathi() -> None:
    # a Marathi question about the cash payment finds the Marathi reply
    assert cited(ask_in("उत्तर नोटिशीत रोख रकमेबद्दल काय म्हटले आहे?"))[0] == (2, 1)
    # an English question finds the Marathi passage through the glossary (security = सुरक्षा, cheque = धनादेश)
    assert cited(ask_in("Does the drawer claim that the cheque was given only as security?"))[0] == (2, 1)
    # Devanagari digits in a question match ASCII digits in the text and the other way round
    assert (0, 0) in cited(ask_in("धनादेश ००४५१२"))
    assert (2, 1) in cited(ask_in("Cheque 004512"))
    # a Hindi question about the quality finds the Hindi receipt
    assert cited(ask_in("माल की गुणवत्ता की जाँच कहाँ हुई?"))[0] == (1, 0)


def test_india_best_sentence_is_danda_aware() -> None:
    text = IN_DOCUMENTS[1].passages[0]
    quote = demo_qa.best_sentence(text, "स्टील की गुणवत्ता", profile="in")
    assert quote == "स्टील की गुणवत्ता की जाँच साइट पर की गई।"
    marathi = IN_DOCUMENTS[2].passages[1]
    assert demo_qa.best_sentence(marathi, "रोख रक्कम", profile="in").startswith("माझ्या अशिलांनी रोख रु.")
    assert demo_qa.terms("माझ्या अशिलांना आहे", profile="in") == {"अशिल": 1, "माझ्या": 1}


def test_the_answer_language_follows_the_profile_and_the_output_language() -> None:
    assert demo_qa.answer_language(DemoContext()) == "hu"
    assert (
        demo_qa.answer_language(DemoContext(extras={"legal_profile": "hu", "output_language": "hu"})) == "hu"
    )
    assert (
        demo_qa.answer_language(DemoContext(extras={"legal_profile": "in", "output_language": "mr"})) == "mr"
    )
    assert demo_qa.answer_language(DemoContext(extras={"legal_profile": "in"})) == "en"
    hungarian = ask(
        "x", ctx=DemoContext(passages=CTX.passages, extras={"question": "kötbér összege", **HU_EXTRAS})
    )
    assert hungarian.blocks[0].text == demo_qa.INTRO_TEXT  # Hungarian answers keep their texts


def test_india_quote_prefers_the_sentence_with_the_rare_question_term() -> None:
    """ "Notice" and "reply" stand in most sentences of a reply notice; the sentence with "cash" answers."""
    text = (
        "माझ्या अशिलांच्या वतीने मी आपल्या नोटिशीस खालीलप्रमाणे उत्तर देत आहे. "
        "माझ्या अशिलांना आपली नोटीस मिळाली. "
        "नोटिशीतील जो मजकूर या उत्तरात मान्य केलेला नाही, तो नाकारण्यात येत आहे. "
        "माझ्या अशिलांनी रोख रु. ५०,०००/- दिले होते."
    )
    question = "उत्तर नोटिशीत रोख रकमेबद्दल काय म्हटले आहे?"
    assert demo_qa.best_sentence(text, question, profile="in") == "माझ्या अशिलांनी रोख रु. ५०,०००/- दिले होते."
    # counted plainly (the Hungarian rule), the opening sentence's two generic terms would win
    wanted = demo_qa.terms(question, profile="in").keys()
    sentences = split_sentences(text, profile="in")
    assert [len(wanted & demo_qa.terms(s, profile="in").keys()) for s in sentences] == [2, 1, 2, 1]


def test_india_ranking_prefers_the_block_that_states_the_terms_together() -> None:
    question = "Does the drawer claim that the cheque was given only as security?"
    memo = CitationDocument(
        title="03_memo.pdf",
        context="",
        passages=[
            "Cheque Return Memo\nCheque No.: 004512\nDrawer: Kalpit Constructions\nThe cheque is returned."
        ],
    )
    reply = CitationDocument(
        title="04_reply_mr.docx",
        context="",
        passages=[
            "धनादेश क्रमांक ००४५१२ हा माझ्या अशिलांनी केवळ सुरक्षा म्हणून कोरा व सही करून दिला होता. "
            "सदर धनादेश कोणत्याही कायदेशीर देण्यापोटी देण्यात आला नव्हता. "
            "धनादेशावरील रक्कम व दिनांक माझ्या अशिलांनी लिहिलेले नाहीत."
        ],
    )
    ranked = demo_qa.rank_blocks([memo, reply], question, profile="in")
    assert [(c.document_index, c.distinct, c.cohesion) for c in ranked] == [(1, 2, 2), (0, 2, 1)]
    assert ranked[1].density > ranked[0].density  # density alone would put the memo first


IN_MEMO = "03_cheque_return_memo_scanned.pdf"
IN_MEMO_OCR_TEXT = SAMPLES_DIR / "source" / "in" / "ocr_ground_truth" / "03_cheque_return_memo_scanned.txt"


def in_ingested_passages() -> list[Passage]:
    """The Indian sample documents as the pipeline stores them: the production extractors' PDF pages and DOCX
    blocks (``¶ 1–12``, ``¶ 13–24``, …; the scanned memo with its OCR ground truth), cut by the production
    chunker, so the demo answers here are the ones the seeded case shows."""
    no_ocr = PageOcr(Settings(_env_file=None, env="test", ocr_engine="none"))  # type: ignore[call-arg]
    languages = {d["filename"]: d["content_language"] for d in in_manifest()["documents"]}
    result: list[Passage] = []
    for doc_index, filename in enumerate(in_manifest()["upload_order"], start=1):
        data = (IN_SAMPLES_DIR / filename).read_bytes()
        if filename == IN_MEMO:  # a scan: what Tesseract reads, as its ground truth
            memo_text = normalize_text(IN_MEMO_OCR_TEXT.read_text("utf-8"))
            pages = [(page_label(languages[filename], 1), memo_text)]
        elif filename.endswith(".pdf"):
            extracted = extract_pdf(data, max_pages=50, ocr=no_ocr, language=languages[filename])
            pages = [(page.label, page.text) for page in extracted.pages]
        else:
            pages = [(page.label, page.text) for page in extract_docx(data, max_blocks=50).pages]
        for label, text in pages:
            for chunk in chunk_page(text):
                result.append(Passage(f"S{len(result) + 1}", f"D{doc_index}", filename, label, chunk.text))
    return result


def test_the_seeded_indian_questions_on_the_ingested_samples() -> None:
    passages = in_ingested_passages()
    reply_labels = [p.page_label for p in passages if p.filename == "04_reply_notice_mr.docx"]
    assert reply_labels == ["¶ 1–12", "¶ 13–24", "¶ 13–24", "¶ 25–30"]  # as the seed ingests the reply
    documents = _documents_of(passages)
    filenames = [doc.title for doc in documents]

    def quotes(question: str, language: str = "en") -> list[tuple[str, str]]:
        ctx = DemoContext(
            passages=passages,
            extras={"question": question, "legal_profile": "in", "output_language": language},
        )
        return [
            (filenames[b["citations"][0]["document_index"]], b["text"])
            for b in _blocks(ctx, documents, "x")
            if b["citations"]
        ]

    returned = quotes("When was the cheque returned unpaid, and for what reason?")
    assert returned[0] == (
        IN_MEMO,
        f"{IN_MEMO}, Page 1: “The above cheque is returned unpaid for the reason stated above.”",
    )  # the Marathi document's stored label पृष्ठ 1 reads Page 1 in an English answer
    assert any("Funds Insufficient" in text for _, text in returned)
    sent = quotes("When was the legal notice under section 138 sent, and when was it received?")
    assert any("नोटीस दिनांक १४.०९.२०२६ रोजी मिळाली" in text for _, text in sent)  # the date of receipt
    security = quotes("Does the drawer claim that the cheque was given only as security?")
    assert security[0][0] == "04_reply_notice_mr.docx"
    assert "केवळ सुरक्षा म्हणून" in security[0][1]
    cash = quotes("उत्तर नोटिशीत रोख रकमेबद्दल काय म्हटले आहे?")
    assert cash[0][0] == "04_reply_notice_mr.docx"
    assert cash[0][1].startswith("04_reply_notice_mr.docx, ¶ 13–24: “५. ")  # DOCX block labels stay as stored
    assert "रोख रु. ५०,०००/- दिले होते" in cash[0][1]  # the paragraph on the alleged cash payment
    marathi = quotes("When was the cheque returned unpaid, and for what reason?", "mr")
    assert marathi[0][1].startswith(f"{IN_MEMO}, पृष्ठ 1: “")
    assert any(text.startswith("01_legal_notice_s138_en.pdf, पृष्ठ 2: “") for _, text in marathi)


# --------------------------------------------------------------------------- English questions, HU case
EN_QA_BUNDLE = Path(__file__).resolve().parents[2] / "frontend/src/i18n/locales/en/qa.json"


def test_the_english_example_questions_are_answered_from_the_hungarian_sample_case() -> None:
    """A Hungarian-profile firm with the English interface sees English example questions (``examples.*`` of
    the en bundle); the demo answers them from the Hungarian sample documents with citations, through
    :data:`~verdictum.ai.demo.qa.HU_QUESTION_GLOSSARY`, instead of the no-answer text."""
    examples = json.loads(EN_QA_BUNDLE.read_text(encoding="utf-8"))["examples"]
    assert set(examples) == {"handover", "fee", "defects", "penalty"}
    passages = hu_sample_passages()
    documents = _documents_of(passages)
    expected = {
        "handover": "átadás-átvétel",
        "fee": "Vállalkozói Díj",
        "defects": "hiány",
        "penalty": "késedelem",
    }
    for key, question in examples.items():
        ctx = DemoContext(passages=passages, extras={"question": question, **HU_EXTRAS})
        blocks = _blocks(ctx, documents, "x")
        cited = [block["text"] for block in blocks if block["citations"]]
        assert cited, question
        assert demo_qa.NO_ANSWER_TEXT not in [block["text"] for block in blocks], question
        assert any(expected[key].casefold() in text.casefold() for text in cited), (question, cited)


def test_the_glossary_maps_only_english_question_words() -> None:
    assert demo_qa.question_terms("When did the technical handover take place?") == Counter(
        {"műszak": 1, "átadás": 1, "átvéte": 1}
    )
    # Hungarian questions keep their terms (no glossary word), so their answers are unchanged.
    for question in HU_GOLDEN_QUESTIONS:
        assert demo_qa.question_terms(question) == demo_qa.terms(question), question
    # A glossary term with alternatives counts every alternative found in a passage.
    found = demo_qa.terms("A hibák és a hiányosságok listája")
    (defects,) = demo_qa.question_terms("defects")
    assert demo_qa.term_count(defects, found) == 2
    # The India profile keeps its own terms.
    india = "cheque handover"
    assert demo_qa.question_terms(india, profile="in") == demo_qa.terms(india, profile="in")

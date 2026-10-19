"""Demo question answering: keyword-overlap ranking, citations into the request, explicit "no answer"."""

from __future__ import annotations

from verdictum.ai.demo import DemoProvider
from verdictum.ai.demo import qa as demo_qa
from verdictum.ai.prompts import load_prompt
from verdictum.ai.provider import CitationDocument, DemoContext, Passage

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

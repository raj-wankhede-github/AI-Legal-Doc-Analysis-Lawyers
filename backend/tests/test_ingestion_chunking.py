"""Chunking: exact offsets, size limit, paragraph awareness, Hungarian and Devanagari sentence boundaries."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

import pytest

from tests.fixtures.ingestion.builders import IN_NOTICE_EN_PDF, IN_RECEIPT_HI_DOCX, IN_REPLY_MR_DOCX
from verdictum.config import Settings
from verdictum.services.ingestion.chunking import (
    MAX_CHUNK_CHARS,
    chunk_page,
    estimate_tokens,
    paragraph_spans,
    sentence_spans,
)
from verdictum.services.ingestion.extract_docx import extract_docx
from verdictum.services.ingestion.extract_pdf import extract_pdf
from verdictum.services.ingestion.ocr import PageOcr
from verdictum.text import scripts
from verdictum.text.scripts import VIRAMA, is_mark

IN_DOCUMENTS_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "verdictum"
    / "ai"
    / "demo"
    / "fixtures"
    / "in_sample_case_documents.json"
)


def _sentences(text: str) -> list[str]:
    return [text[s:e] for s, e in sentence_spans(text)]


def _assert_chunk_invariants(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list:
    chunks = chunk_page(text, max_chars=max_chars)
    previous_end = 0
    covered = []
    for chunk in chunks:
        assert chunk.text == text[chunk.char_start : chunk.char_end]
        assert 0 < len(chunk.text) <= max_chars
        assert chunk.text == chunk.text.strip()
        assert chunk.char_start >= previous_end  # ordered, non-overlapping
        assert text[previous_end : chunk.char_start].strip() == ""  # only whitespace between chunks
        previous_end = chunk.char_end
        covered.append(chunk.text)
    assert text[previous_end:].strip() == ""
    # every non-whitespace character ends up in exactly one chunk
    assert "".join("".join(c.split()) for c in covered) == "".join(text.split())
    return chunks


# --------------------------------------------------------------------------- sentences
def test_hungarian_abbreviations_do_not_end_sentences():
    text = (
        "A szerződést az Építő-Mester Kft. és a Lakóház Beruházó Zrt. kötötte. "
        "A Ptk. 6:155. §-a szerint késedelmi kamat jár. "
        "Ilyen pl. a kötbér, stb. Az ún. pótmunka külön díjazás. "
        "Dr. Kovács Anna ügyvéd képviseli. Az ügyvéd dr. Szabó Péter."
    )
    assert _sentences(text) == [
        "A szerződést az Építő-Mester Kft. és a Lakóház Beruházó Zrt. kötötte.",
        "A Ptk. 6:155. §-a szerint késedelmi kamat jár.",
        "Ilyen pl. a kötbér, stb. Az ún. pótmunka külön díjazás.",
        "Dr. Kovács Anna ügyvéd képviseli.",
        "Az ügyvéd dr. Szabó Péter.",
    ]


def test_abbreviation_before_capitalised_word_is_not_a_boundary():
    text = "Szerződő fél az Építő-Mester Kft. A megrendelő a Lakóház Zrt. Budapesten."
    assert _sentences(text) == [text]


def test_dates_are_never_split():
    text = (
        "A műszaki átadás-átvétel 2026. július 14. napján történt. "
        "A határidő 2026. július 31. A számla 2026. augusztus 14. napján esedékes."
    )
    sentences = _sentences(text)
    assert sentences[0] == "A műszaki átadás-átvétel 2026. július 14. napján történt."
    assert all("2026." not in s or "2026. " in s for s in sentences)
    joined = " ".join(sentences)
    assert "2026. július 31. A számla" in joined  # date followed by a capital stays together
    for date in ("2026. július 14.", "2026. július 31.", "2026. augusztus 14."):
        assert any(date in s for s in sentences)


def test_clause_numbers_and_ordinals():
    text = (
        "1. A szerződés tárgya\n1.1. Megrendelő megrendeli a Munkát. "
        "1.2. A Munka része a tetőszerkezet. Vége!"
    )
    assert _sentences(text) == [
        "1. A szerződés tárgya\n1.1. Megrendelő megrendeli a Munkát.",
        "1.2. A Munka része a tetőszerkezet.",
        "Vége!",
    ]


def test_question_exclamation_and_quotes():
    text = "Ki fizet? Senki! „Kivitelezésre” jelzéssel. Az iratot átadták."
    assert _sentences(text) == ["Ki fizet?", "Senki!", "„Kivitelezésre” jelzéssel.", "Az iratot átadták."]


def test_initials_and_roman_numerals():
    text = "Kiss B. Bence aláírta. A XII. kerületi ingatlan. A Ptk. V. könyve. Rendben."
    assert _sentences(text) == [
        "Kiss B. Bence aláírta.",
        "A XII. kerületi ingatlan.",
        "A Ptk. V. könyve.",
        "Rendben.",
    ]


# --------------------------------------------------------------------------- chunks
def test_short_page_is_one_chunk_with_exact_offsets():
    text = "Első bekezdés.\n\nMásodik bekezdés."
    chunks = _assert_chunk_invariants(text)
    assert len(chunks) == 1
    assert (chunks[0].char_start, chunk_end := chunks[0].char_end) == (0, len(text))
    assert chunk_end == len(text)


def test_empty_page_gives_no_chunks():
    assert chunk_page("") == []
    assert chunk_page("   \n\n  ") == []


def test_paragraphs_are_packed_without_splitting_them():
    paragraphs = [
        f"{i}. bekezdés. " + ("Ez egy hosszabb mondat a szerződésről. " * 8).strip() for i in range(1, 9)
    ]
    text = "\n\n".join(paragraphs)
    chunks = _assert_chunk_invariants(text)
    assert len(chunks) > 1
    for chunk in chunks:  # every chunk boundary is a paragraph boundary
        assert text[chunk.char_start - 2 : chunk.char_start] in ("", "\n\n")
        assert text[chunk.char_end : chunk.char_end + 2] in ("", "\n\n")


def test_long_paragraph_splits_at_sentence_boundaries():
    sentence = "A Vállalkozó a 2026. július 14. napján átadta a Munkát az Építő-Mester Kft. részéről. "
    text = (sentence * 40).strip()  # one ~3500 character paragraph
    chunks = _assert_chunk_invariants(text)
    assert len(chunks) >= 3
    for chunk in chunks:
        assert chunk.text.endswith("részéről.")
        assert chunk.text.startswith("A Vállalkozó a 2026. július 14.")


def test_pdf_like_page_without_blank_lines():
    lines = [
        f"{n}.1. Megrendelő köteles a {n}. pontban foglaltakat teljesíteni, a határidő 2026. március"
        for n in range(1, 40)
    ]
    text = "\n".join(line + "\n1. napja." for line in lines)
    chunks = _assert_chunk_invariants(text)
    assert len(chunks) > 1


def test_oversized_sentence_without_boundaries_is_split_on_whitespace():
    text = " ".join(["szó"] * 1000)  # 3999 characters, no punctuation
    chunks = _assert_chunk_invariants(text, max_chars=500)
    assert all(len(c.text) <= 500 for c in chunks)
    assert all(not c.text.endswith("sz") for c in chunks)  # never cuts inside a word when spaces exist


def test_unbreakable_text_is_hard_split():
    text = "x" * 2500
    chunks = _assert_chunk_invariants(text)
    assert [len(c.text) for c in chunks] == [1200, 1200, 100]


def test_line_breaks_preferred_over_spaces_for_oversized_sentence():
    text = "\n".join(["sor " * 40] * 20)
    chunks = _assert_chunk_invariants(text, max_chars=400)
    for chunk in chunks:
        following = text[chunk.char_end : chunk.char_end + 1]
        assert following in ("", "\n", " ")


@pytest.mark.parametrize("seed", range(12))
def test_random_text_invariants(seed):
    rng = random.Random(seed)
    words = [
        "szerződés",
        "Kft.",
        "2026.",
        "július",
        "14.",
        "A",
        "Ptk.",
        "kötbér",
        "pl.",
        "díj",
        "§",
        "„idézet”",
    ]
    pieces = []
    for _ in range(rng.randint(50, 900)):
        word = rng.choice(words)
        pieces.append(word)
        roll = rng.random()
        if roll < 0.08:
            pieces.append(".\n\n")
        elif roll < 0.15:
            pieces.append(".\n")
        elif roll < 0.2:
            pieces.append("! ")
        else:
            pieces.append(" ")
    text = "".join(pieces).strip()
    _assert_chunk_invariants(text, max_chars=rng.choice([80, 300, 1200]))


def test_token_estimate_and_paragraph_spans():
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd") == math.ceil(4 / 3)
    chunk = chunk_page("Egy rövid szöveg.")[0]
    assert chunk.token_estimate == math.ceil(len("Egy rövid szöveg.") / 3)
    assert paragraph_spans(" a \n\n\n b ") == [(1, 2), (7, 8)]


def test_invalid_max_chars():
    with pytest.raises(ValueError):
        chunk_page("szöveg", max_chars=0)


# --------------------------------------------------------------------------- Devanagari
def test_danda_and_double_danda_end_sentences():
    text = (
        "मैं पुष्टि करता हूँ कि सारा माल साइट पर प्राप्त हुआ है। सारा माल अच्छी हालत में प्राप्त हुआ है। "
        "यह पावती साइट पर तैयार की गई॥ (प्रति आपूर्तिकर्ता को दी गई।) २४.०७.२०२६ को अंतिम खेप आई।"
    )
    assert _sentences(text) == [
        "मैं पुष्टि करता हूँ कि सारा माल साइट पर प्राप्त हुआ है।",
        "सारा माल अच्छी हालत में प्राप्त हुआ है।",
        "यह पावती साइट पर तैयार की गई॥",
        "(प्रति आपूर्तिकर्ता को दी गई।)",
        "२४.०७.२०२६ को अंतिम खेप आई।",
    ]


def test_danda_before_a_lowercase_latin_word_still_ends_the_sentence():
    assert _sentences("चेक वापस आया। and the memo followed.") == ["चेक वापस आया।", "and the memo followed."]


@pytest.mark.parametrize(
    "text",
    [
        "पत्र दि. १४.०९.२०२६ रोजी मिळाले.",
        "रोख रु. ४,५०,०००/- दिले होते.",
        "धनादेश क्र. ००४५१२ परत आला.",
        "श्री. रमेश पाटील उपस्थित होते.",
        "उत्तर ॲड. एस. मोरे यांनी पाठवले.",
        "अ.क्र. १२ येथे नोंद आहे.",
        "पो.स्टे. हिंजवडी येथे तक्रार दिली.",
        "दि. २२.०९.२०२६",
    ],
)
def test_devanagari_abbreviations_and_initials_do_not_end_sentences(text):
    assert _sentences(text) == [text]


def test_marathi_sentences_ending_with_a_period_are_split():
    paragraph = (
        "५. माझ्या अशिलांनी दि. २०.०८.२०२६ रोजी आपल्या अशिलांच्या प्रतिनिधीस रोख रु. ५०,०००/- दिले होते. "
        "सदर रकमेची पावती माझ्या अशिलांना देण्यात आली नाही. "
        "त्यामुळे नोटिशीत मागितलेली रु. ४,५०,०००/- ही रक्कम चुकीची व वाढवून मागितलेली आहे."
    )
    assert _sentences(paragraph) == [
        "५. माझ्या अशिलांनी दि. २०.०८.२०२६ रोजी आपल्या अशिलांच्या प्रतिनिधीस रोख रु. ५०,०००/- दिले होते.",
        "सदर रकमेची पावती माझ्या अशिलांना देण्यात आली नाही.",
        "त्यामुळे नोटिशीत मागितलेली रु. ४,५०,०००/- ही रक्कम चुकीची व वाढवून मागितलेली आहे.",
    ]


def test_a_page_mixing_the_full_stop_and_the_danda_is_split_at_both():
    """A Hindi page that also uses the full stop (Hindi ends sentences with the danda, Marathi with ".")."""
    mixed = "३. माल की आपूर्ति हुई, यह सही माना गया. लेकिन दर पर विवाद है। चेक ००४५१२ वापस आया."
    assert _sentences(mixed) == [
        "३. माल की आपूर्ति हुई, यह सही माना गया.",
        "लेकिन दर पर विवाद है।",
        "चेक ००४५१२ वापस आया.",
    ]


def test_a_one_cluster_hindi_verb_before_a_full_stop_ends_the_sentence():
    """Hindi sentence-final verbs are mostly one cluster (है, था, दी): unlike an abbreviation or an initial,
    the period after them ends the sentence."""
    assert _sentences("लेकिन दर पर विवाद है. चेक वापस आया.") == ["लेकिन दर पर विवाद है.", "चेक वापस आया."]
    assert _sentences("माल प्राप्त हुआ था. बिल बाद में दिया गया.") == [
        "माल प्राप्त हुआ था.",
        "बिल बाद में दिया गया.",
    ]
    assert _sentences("पावती उन्हें दी. उन्होंने रसीद नहीं दी.") == ["पावती उन्हें दी.", "उन्होंने रसीद नहीं दी."]
    assert _sentences("रु. ५०,००० दिए.") == ["रु. ५०,००० दिए."]  # an abbreviation still does not


def test_a_danda_before_a_currency_sign_ends_the_sentence():
    assert _sentences("माल प्राप्त हुआ। ₹ 50,000 नकद दिए गए।") == ["माल प्राप्त हुआ।", "₹ 50,000 नकद दिए गए।"]


@pytest.mark.parametrize(
    "text",
    [
        "Mulshi Valley Building Supplies Pvt. Ltd. supplied steel worth Rs. 4,50,000/- to Adv. Meera Joshi.",
        "The goods were billed under Invoice Nos. MV/0411 and MV/0412 to the accused.",
        "Smt. Kavita Joshi and Shri. Ramesh Patil signed the receipt Dt. 24.07.2026 at the site.",
    ],
)
def test_indian_english_abbreviations_do_not_end_sentences(text):
    assert _sentences(text) == [text]


def test_the_english_indian_notice_has_no_false_sentence_ends():
    """samples/in/01 (text layer): no sentence ends at "Pvt.", "Adv." or "Nos."."""
    result = extract_pdf(
        IN_NOTICE_EN_PDF.read_bytes(), max_pages=10, ocr=PageOcr(Settings(ocr_engine="none"))
    )
    for page in result.pages:
        ends = [page.text[start:end].split()[-1] for start, end in sentence_spans(page.text)]
        assert not {"Pvt.", "Adv.", "Nos.", "Rs."} & set(ends), ends


def test_period_before_a_devanagari_word_ends_an_english_sentence():
    assert _sentences("The cheque was returned unpaid. धनादेश परत आला.") == [
        "The cheque was returned unpaid.",
        "धनादेश परत आला.",
    ]


def _docx_paragraphs(path: Path) -> list[str]:
    pages = extract_docx(path.read_bytes(), max_blocks=500).pages
    return [page.text[start:end] for page in pages for start, end in paragraph_spans(page.text)]


def test_indian_sample_sentences_are_never_split():
    """Every verbatim sentence the IN demo quotes from the Hindi and Marathi DOCX lies in one sentence."""
    signatures = {
        entry["filename"]: entry.get("signatures", [])
        for entry in json.loads(IN_DOCUMENTS_FIXTURE.read_text(encoding="utf-8"))["documents"]
    }
    for path in (IN_RECEIPT_HI_DOCX, IN_REPLY_MR_DOCX):
        paragraphs = _docx_paragraphs(path)
        sentences = [p[s:e] for p in paragraphs for s, e in sentence_spans(p)]
        assert len(signatures[path.name]) >= 3
        for signature in signatures[path.name]:
            assert any(signature in sentence for sentence in sentences), (path.name, signature)
        for paragraph in paragraphs:
            _assert_chunk_invariants(paragraph, max_chars=120)


def test_marathi_reply_paragraphs_split_into_their_source_sentences():
    paragraphs = _docx_paragraphs(IN_REPLY_MR_DOCX)
    counts = {
        p[:2]: len(sentence_spans(p)) for p in paragraphs if p[:2] in {"१.", "२.", "४.", "५.", "७.", "८."}
    }
    assert counts == {"१.": 1, "२.": 2, "४.": 3, "५.": 3, "७.": 1, "८.": 2}
    header = [p for p in paragraphs if p.startswith("ॲड.")]
    assert header and all(len(sentence_spans(p)) == 1 for p in header)  # "ॲड. एस. मोरे (काल्पनिक)"


_SYLLABLES = [
    "क्ष",
    "त्र",
    "द्ध",
    "र्य",
    "न्या",
    "य",
    "ल",
    "यां",
    "त",
    "धना",
    "देश",
    "क्रमां",
    "क",
    "प्रति",
    "नि",
    "धी",
    "ज़",
    "ऱ्या",
]


@pytest.mark.parametrize("seed", range(10))
def test_devanagari_hard_cuts_never_split_a_cluster(seed):
    rng = random.Random(seed)
    text = "".join(rng.choice(_SYLLABLES) for _ in range(rng.randint(200, 600)))  # no spaces: hard cuts only
    chunks = _assert_chunk_invariants(text, max_chars=rng.choice([7, 13, 40, 97]))
    assert len(chunks) > 1
    for chunk in chunks:
        assert not is_mark(chunk.text[0])  # no chunk starts with a vowel sign, anusvara, nukta or virama
        assert not chunk.text.endswith(VIRAMA)  # a conjunct is never cut after its virama
        if chunk.char_start > 0:
            assert text[chunk.char_start - 1] != VIRAMA


def test_devanagari_token_estimate_is_conservative():
    text = "धनादेश क्रमांक ००४५१२ परत आला."
    assert estimate_tokens(text) == scripts.estimate_tokens(text)
    assert estimate_tokens(text) > math.ceil(len(text) / 3)  # one token per Devanagari code point
    assert estimate_tokens("Cheque No. 004512") == math.ceil(len("Cheque No. 004512") / 3)
    chunk = chunk_page(text)[0]
    assert chunk.token_estimate == scripts.estimate_tokens(text)

"""Chunking: exact offsets, size limit, paragraph awareness, Hungarian sentence boundaries."""

from __future__ import annotations

import math
import random

import pytest

from verdictum.services.ingestion.chunking import (
    MAX_CHUNK_CHARS,
    chunk_page,
    estimate_tokens,
    paragraph_spans,
    sentence_spans,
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

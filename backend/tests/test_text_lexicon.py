"""verdictum.text.lexicon: Hindi/Marathi word lists and the light Devanagari stemmer."""

from __future__ import annotations

import unicodedata

import pytest

from verdictum.text import lexicon
from verdictum.text.lexicon import (
    DEVA_ABBREVIATIONS,
    DEVA_NEGATING_PREFIXES,
    DEVA_SHORT_WORDS,
    DEVA_STOPWORDS,
    DEVA_SUFFIXES,
    HI_MARKERS,
    HI_NEGATIONS,
    HI_STOPWORDS,
    MR_MARKERS,
    MR_NEGATIONS,
    MR_STOPWORDS,
    deva_stem,
)
from verdictum.text.scripts import VIRAMA, WORD_RE, fold_search, grapheme_clusters

# The suffix list as the design states it (order there is not strictly by length), plus "ियां", the anusvara
# spelling of "ियाँ": search folds chandrabindu to anusvara before stemming (wave-2 gate).
DESIGN_SUFFIXES = [
    "ांच्या",
    "च्या",
    "ांनी",
    "ांना",
    "ाचा",
    "ाची",
    "ाचे",
    "ाला",
    "ाशी",
    "ाने",
    "ात",
    "ांत",
    "मध्ये",
    "साठी",
    "पर्यंत",
    "हून",
    "ियों",
    "ियाँ",
    "ियां",
    "ाओं",
    "ाएँ",
    "ाएं",
    "ों",
    "ें",
    "ीं",
    "ता",
    "ती",
    "ते",
    "ना",
    "ला",
    "ने",
    "ची",
    "चा",
    "चे",
    "शी",
    "त",
    "ी",
    "े",
    "ा",
]


@pytest.mark.parametrize(
    ("token", "stem"),
    [
        ("न्यायालयात", "न्यायालय"),  # mr: "in the court"
        ("धनादेशाचा", "धनादेश"),
        ("धनादेशाची", "धनादेश"),
        ("कंपनीने", "कंपनी"),
        ("आरोपीला", "आरोपी"),
        ("तक्रारदाराने", "तक्रारदार"),
        ("दिवसांच्या", "दिवस"),
        ("अदालतों", "अदालत"),  # hi: "courts" (oblique)
        ("लडकियों", "लडक"),
        ("शिकायतकर्ता", "शिकायतकर्त"),  # "ता" would end the stem in a virama; "ा" is stripped instead
        ("धनादेश", "धनादेश"),  # no suffix
        ("चेक", "चेक"),  # shorter than 3 clusters
        ("आला", "आला"),
        ("०००४५१२", "०००४५१२"),  # all digits
        ("004512", "004512"),
    ],
)
def test_deva_stem_examples(token: str, stem: str) -> None:
    assert deva_stem(token) == stem


def test_deva_stem_never_cuts_after_a_virama() -> None:
    # "ता" would leave "महासत्"; the stemmer takes the next suffix instead
    assert deva_stem("महासत्ता") == "महासत्त"
    for word in WORD_RE.findall("महासत्ता शक्ता वक्ता प्रमुख्ता स्पष्टता"):
        assert not deva_stem(word).endswith(VIRAMA)


def test_deva_stem_keeps_two_clusters() -> None:
    assert deva_stem("कसाठी") == "कसाठ"  # "साठी" would leave one cluster
    words = WORD_RE.findall(fold_search("तक्रारदार कंपनीने आरोपीला माल पुरवला होता आणि त्याच्या मोबदल्यात"))
    for word in words:
        if grapheme_clusters(word) >= 3:
            assert grapheme_clusters(deva_stem(word)) >= 2


def test_chandrabindu_plural_stems_like_its_singular_after_search_folding() -> None:
    assert deva_stem(fold_search("लड़कियाँ")) == deva_stem(fold_search("लड़की")) == "लडक"


def test_suffixes_are_unique_and_longest_first() -> None:
    assert len(set(DEVA_SUFFIXES)) == len(DEVA_SUFFIXES)
    assert set(DEVA_SUFFIXES) == set(DESIGN_SUFFIXES)
    lengths = [len(suffix) for suffix in DEVA_SUFFIXES]
    assert lengths == sorted(lengths, reverse=True)


def test_stopwords_and_negations_do_not_overlap() -> None:
    assert not DEVA_STOPWORDS & (HI_NEGATIONS | MR_NEGATIONS)
    assert HI_STOPWORDS | MR_STOPWORDS <= DEVA_STOPWORDS
    assert {"the", "of", "and"} <= DEVA_STOPWORDS
    assert {"न", "ना", "नहीं", "नाही"} <= HI_NEGATIONS | MR_NEGATIONS


def test_detection_markers_tell_hindi_from_marathi() -> None:
    assert not HI_MARKERS & MR_MARKERS
    assert {"है", "में", "नहीं"} <= HI_MARKERS
    assert {"आहे", "आणि", "नाही"} <= MR_MARKERS


def test_abbreviations_have_no_trailing_period() -> None:
    assert DEVA_ABBREVIATIONS
    assert not any(entry.endswith(".") for entry in DEVA_ABBREVIATIONS)
    assert {"दि", "रु", "क्र", "श्री", "ॲड", "अ.क्र", "स.पो.नि"} <= DEVA_ABBREVIATIONS


def test_short_words_are_one_grapheme_cluster() -> None:
    for word in DEVA_SHORT_WORDS:
        assert grapheme_clusters(word) == 1, word
    assert "दि" not in DEVA_SHORT_WORDS  # the classic fragment of दिनांक


def test_negating_prefixes() -> None:
    assert DEVA_NEGATING_PREFIXES == ("अ", "अन", "अन्", "नि", "निर्", "निस्", "बे", "गैर", "ना")


def test_every_word_is_nfc() -> None:
    for name in lexicon.__all__:
        value = getattr(lexicon, name)
        if callable(value):
            continue
        for word in value:
            assert unicodedata.normalize("NFC", word) == word, (name, word)

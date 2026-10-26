"""verdictum.text.scripts: word pattern, query normalisation, folding, clusters, script statistics, tokens.

Hungarian behaviour must not change: the word pattern gives exactly ``\\w+``'s tokens on the whole Hungarian
corpus (sample documents, demo fixtures, prompts), and the token estimate stays ``ceil(len / 3)``.

Invisible and combining characters are written as ``\\N{...}`` escapes so the tests show what they contain.
"""

from __future__ import annotations

import importlib.util
import json
import math
import random
import re
import sys
import unicodedata
from functools import cache
from pathlib import Path
from typing import Any

import pytest

import verdictum.ai.demo
import verdictum.ai.prompts
import verdictum.text.scripts as scripts_module
from tests.test_drafts_helpers import manifest, sample_pages
from verdictum.text.scripts import (
    DEVA_DIGITS,
    DEVA_FRAGMENTATION_THRESHOLD,
    INVISIBLE_CODEPOINTS,
    SEARCH_FOLD_FROM,
    SEARCH_FOLD_TO,
    WORD_RE,
    deva_fragmentation,
    devanagari_share,
    dominant_script,
    estimate_tokens,
    fold_deva_digits,
    fold_match,
    fold_search,
    grapheme_clusters,
    is_mark,
    normalize_query,
    restore_ocr_danda,
    script_counts,
    sql_unicode_literal,
    tokens,
)

MIGRATION_0002 = Path(__file__).resolve().parents[1] / "alembic/versions/0002_languages_and_legal_profile.py"

VIRAMA = "\N{DEVANAGARI SIGN VIRAMA}"
NUKTA = "\N{DEVANAGARI SIGN NUKTA}"
ZWJ = "\N{ZERO WIDTH JOINER}"
ZWNJ = "\N{ZERO WIDTH NON-JOINER}"
QA = "\N{DEVANAGARI LETTER QA}"  # U+0958, precomposed; a composition exclusion, so NFC decomposes it
KA = "\N{DEVANAGARI LETTER KA}"
NNNA = "\N{DEVANAGARI LETTER NNNA}"  # U+0929 = NA + nukta, composed by NFC
RRA = "\N{DEVANAGARI LETTER RRA}"  # U+0931 = RA + nukta (Marathi eyelash ra)
LLLA = "\N{DEVANAGARI LETTER LLLA}"  # U+0934 = LLA + nukta
CANDRABINDU = "\N{DEVANAGARI SIGN CANDRABINDU}"
ANUSVARA = "\N{DEVANAGARI SIGN ANUSVARA}"

# Fictional legal prose (cheque dishonour), as a lawyer would write it.
HINDI_PARAGRAPH = (
    "शिकायतकर्ता कंपनी ने अभियुक्त को माल की आपूर्ति की थी और इसके भुगतान के लिए अभियुक्त ने एक चेक जारी किया था। "
    "यह चेक बैंक में प्रस्तुत किए जाने पर अपर्याप्त निधि के कारण बिना भुगतान के लौटा दिया गया। इसके बाद शिकायतकर्ता ने "
    "अपने अधिवक्ता के माध्यम से अभियुक्त को कानूनी नोटिस भेजा, जिसमें पंद्रह दिनों के भीतर चेक की राशि का भुगतान "
    "करने की मांग की गई थी। अभियुक्त ने नोटिस प्राप्त होने के बाद भी भुगतान नहीं किया और न ही नोटिस का कोई उत्तर "
    "दिया। इसलिए परक्राम्य लिखत अधिनियम की धारा 138 के अंतर्गत यह परिवाद दायर किया जा रहा है।"
)
MARATHI_PARAGRAPH = (
    "तक्रारदार कंपनीने आरोपीला माल पुरवला होता आणि त्याच्या मोबदल्यात आरोपीने एक धनादेश दिला होता. हा धनादेश "
    "बँकेत सादर केल्यावर अपुऱ्या निधीमुळे न वटता परत आला. त्यानंतर तक्रारदाराने आपल्या वकिलामार्फत आरोपीला "
    "कायदेशीर नोटीस पाठवली व पंधरा दिवसांच्या आत धनादेशाची रक्कम देण्याची मागणी केली. नोटीस मिळाल्यानंतरही "
    "आरोपीने रक्कम दिली नाही आणि नोटिशीला उत्तरही दिले नाही. त्यामुळे परक्राम्य संलेख अधिनियमाच्या कलम 138 "
    "अन्वये ही फिर्याद दाखल करण्यात येत आहे."
)
ENGLISH_PARAGRAPH = (
    "The complainant supplied goods to the accused, who issued a cheque for the price. The cheque was "
    "returned unpaid with the remark 'funds insufficient'. A legal notice under Section 138 of the "
    "Negotiable Instruments Act, 1881 was served on the accused, who neither paid the amount within fifteen "
    "days nor replied to the notice. The complaint is filed within one month of the cause of action."
)
# A Marathi sentence as PDFium returns it from a Chrome-printed PDF: spaces inside words (critic B-M1).
FRAGMENTED_MARATHI = "धना देश क्रमां क ००४५१२ दि नां क १४.०९.२०२६ रो जी परत आला . " * 3


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for item in value.values() for s in _strings(item)]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    return []


@cache
def hungarian_corpus() -> tuple[str, ...]:
    """Every Hungarian text the application ships: sample documents, demo fixtures and the HU prompts."""
    texts: list[str] = []
    for filename in manifest()["upload_order"]:
        texts.extend(sample_pages(filename))
    fixtures = Path(verdictum.ai.demo.__file__).parent / "fixtures"
    for path in sorted(fixtures.glob("sample_case_*.json")):
        texts.extend(_strings(json.loads(path.read_text(encoding="utf-8"))))
    prompts = Path(verdictum.ai.prompts.__file__).parent
    for path in sorted(prompts.glob("*.md")):
        if path.stem.endswith("_in") or path.stem == "ocr_transcribe_generic":
            continue
        texts.append(path.read_text(encoding="utf-8"))
    texts += [
        "Építő-Mester Kft. kontra Lakóház Beruházó Zrt. – 2026. október 17., Ptk. 6:155. § (1) bekezdés",
        "szerződésszegés, kártérítés, „fizetési felszólítás”, 5 000 000 Ft + ÁFA, e-napló, EU-tagállam",
        ENGLISH_PARAGRAPH,
    ]
    return tuple(unicodedata.normalize("NFC", text) for text in texts if text)


# --------------------------------------------------------------------------- word pattern
def test_word_pattern_equals_backslash_w_on_the_hungarian_corpus() -> None:
    corpus = hungarian_corpus()
    assert len(corpus) > 50
    for text in corpus:
        assert WORD_RE.findall(text) == re.findall(r"\w+", text)


def test_word_pattern_keeps_devanagari_words_whole() -> None:
    assert WORD_RE.findall("न्यायालयात नहीं " + KA + NUKTA + "ानून।") == ["न्यायालयात", "नहीं", KA + NUKTA + "ानून"]
    # \w alone splits at every vowel sign and virama
    assert re.findall(r"\w+", "न्यायालयात")[:2] == ["न", "य"]
    # the danda and double danda are punctuation (Hindi); Devanagari digits are word characters
    assert WORD_RE.findall("चेक संख्या ००४५१२ वापस आया॥ आगे") == [
        "चेक",
        "संख्या",
        "००४५१२",
        "वापस",
        "आया",
        "आगे",
    ]
    words = WORD_RE.findall(HINDI_PARAGRAPH)
    assert "शिकायतकर्ता" in words and "अधिनियम" in words and "138" in words
    assert all("।" not in word for word in words)


def test_tokens_carry_offsets_into_the_original_text() -> None:
    text = "दि. १४.०९.२०२६ रोजी, Page 3"
    found = tokens(text)
    assert [t for t, _, _ in found] == ["दि", "१४", "०९", "२०२६", "रोजी", "Page", "3"]
    for token, start, end in found:
        assert text[start:end] == token


# --------------------------------------------------------------------------- query normalisation
def test_normalize_query_composes_and_strips_invisible_code_points() -> None:
    # NFD Hungarian (macOS input) becomes NFC; NFC Hungarian is unchanged
    assert normalize_query("o\N{COMBINING DOUBLE ACUTE ACCENT}") == "ő"
    assert normalize_query("szerződésszegés kártérítés") == "szerződésszegés kártérítés"
    assert normalize_query("न्" + ZWJ + "याय" + ZWNJ + "ालय") == "न्यायालय"
    bidi = "\N{RIGHT-TO-LEFT OVERRIDE}abc\N{POP DIRECTIONAL FORMATTING} \N{LEFT-TO-RIGHT MARK}szerződés"
    assert normalize_query(bidi + "\N{RIGHT-TO-LEFT MARK}") == "abc szerződés"
    assert normalize_query(QA + "ानून") == KA + NUKTA + "ानून"
    assert normalize_query("\N{DEVANAGARI LETTER NA}" + NUKTA) == NNNA
    for codepoint in INVISIBLE_CODEPOINTS:
        assert normalize_query(f"a{chr(codepoint)}b") == "ab"


def test_invisible_code_points_are_the_ingestion_tuple() -> None:
    from verdictum.services.ingestion import normalize

    assert normalize.INVISIBLE_CODEPOINTS is INVISIBLE_CODEPOINTS
    assert INVISIBLE_CODEPOINTS == (
        0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x2060, 0xFEFF, 0x061C,
        0x202A, 0x202B, 0x202C, 0x202D, 0x202E,
        0x2066, 0x2067, 0x2068, 0x2069,
    )  # fmt: skip


# --------------------------------------------------------------------------- folding
def test_search_fold_constants() -> None:
    assert len(SEARCH_FOLD_FROM) == 17 and len(SEARCH_FOLD_TO) == 16
    assert SEARCH_FOLD_FROM[-1] == NUKTA  # the deleted nukta comes after every mapped character
    assert len(set(SEARCH_FOLD_FROM)) == 17


def test_fold_search() -> None:
    assert fold_search(normalize_query(QA + "ानून")) == "कानून"
    assert fold_search(unicodedata.normalize("NFC", QA)) == KA
    assert fold_search(f"{NNNA} {RRA} {LLLA}") == "न र ळ"
    assert fold_search("हा" + CANDRABINDU) == "हा" + ANUSVARA
    assert fold_search("००४५१२ रु. ४,५०,०००/-") == "004512 रु. 4,50,000/-"
    assert fold_search("आया। आगे॥") == "आया  आगे "
    assert fold_search("Építő-Mester Kft. 1 500 000 Ft") == "Építő-Mester Kft. 1 500 000 Ft"


def test_fold_deva_digits_changes_only_devanagari_digits() -> None:
    """The query fold of the Hungarian and English search branches (product owner, 2026-10-26)."""
    assert SEARCH_FOLD_FROM[:10] == DEVA_DIGITS and fold_search(DEVA_DIGITS) == "0123456789"
    assert fold_deva_digits(DEVA_DIGITS) == "0123456789"
    assert fold_deva_digits("धनादेश क्र. ००४५१२, दि. १४.०९.२०२६") == "धनादेश क्र. 004512, दि. 14.09.2026"
    # Nothing else: the nukta, chandrabindu, the danda and digits of other scripts stay as they are.
    other = f"{KA}{NUKTA} हा{CANDRABINDU} आया। \N{BENGALI DIGIT THREE}\N{ARABIC-INDIC DIGIT THREE}３"
    assert fold_deva_digits(other) == other
    for text in hungarian_corpus():  # an equal string for every Hungarian (and English) text
        assert fold_deva_digits(text) == text


def test_fold_match() -> None:
    assert fold_match("००४५१२") == "004512"
    digits = "\N{ARABIC-INDIC DIGIT THREE} \N{BENGALI DIGIT THREE} \N{DEVANAGARI DIGIT THREE} 3"
    assert fold_match(digits) == "3 3 3 3"  # every Nd digit, not only Devanagari
    assert fold_match(KA + NUKTA + "ानून") == "कानून"
    assert fold_match(NNNA + RRA + LLLA) == "नरळ"
    assert fold_match("हा" + CANDRABINDU) == "हा" + ANUSVARA
    assert fold_match("आया।") == "आया।"  # punctuation is not folded for verification
    for text in hungarian_corpus():
        assert fold_match(text) == text


def test_fold_match_covers_every_code_point_and_keeps_no_state() -> None:
    """Every ``Nd`` digit of every plane folds to its ASCII value and every other code point outside the five
    Devanagari variants stays as it is. Folding all of them leaves the module's variant table at its fixed
    five entries: model-written quotes must not grow per-process state."""
    variants = {0x093C, 0x0901, 0x0929, 0x0931, 0x0934}
    every = "".join(chr(cp) for cp in range(sys.maxunicode + 1) if cp not in variants)
    expected = "".join(
        str(unicodedata.decimal(ch)) if unicodedata.category(ch) == "Nd" else ch for ch in every
    )
    assert fold_match(every) == expected
    assert {ord(ch) for ch in scripts_module._MATCH_VARIANTS} == variants


def _sql_translate(text: str, source: str, target: str) -> str:
    """PostgreSQL translate(): a source character without a target counterpart is deleted."""
    out: list[str] = []
    for ch in text:
        index = source.find(ch)
        if index < 0:
            out.append(ch)
        elif index < len(target):
            out.append(target[index])
    return "".join(out)


def _decode_unicode_literal(literal: str) -> str:
    assert literal.startswith("U&'") and literal.endswith("'")
    body = literal[3:-1]
    return re.sub(r"\\([0-9A-F]{4})", lambda m: chr(int(m.group(1), 16)), body)


def test_python_folding_equals_sql_translate_character_by_character() -> None:
    others = "कखगनरळ ािे" + VIRAMA + ANUSVARA + " abcőű0123456789" + QA + "\N{DEVANAGARI LETTER FA}"
    sample = SEARCH_FOLD_FROM + SEARCH_FOLD_TO + others
    for ch in sample:
        assert fold_search(ch) == _sql_translate(ch, SEARCH_FOLD_FROM, SEARCH_FOLD_TO), hex(ord(ch))
    assert fold_search(sample) == _sql_translate(sample, SEARCH_FOLD_FROM, SEARCH_FOLD_TO)


def test_sql_literals_equal_the_migration_constants() -> None:
    spec = importlib.util.spec_from_file_location("migration_0002", MIGRATION_0002)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert sql_unicode_literal(SEARCH_FOLD_FROM) == migration.FOLD_FROM
    assert sql_unicode_literal(SEARCH_FOLD_TO) == migration.FOLD_TO
    assert sql_unicode_literal(SEARCH_FOLD_TO) == r"U&'0123456789  \0902\0928\0930\0933'"
    assert _decode_unicode_literal(migration.FOLD_FROM) == SEARCH_FOLD_FROM
    assert _decode_unicode_literal(migration.FOLD_TO) == SEARCH_FOLD_TO


def test_sql_unicode_literal_never_emits_quotes_or_raw_backslashes() -> None:
    assert sql_unicode_literal("a'b\\c") == r"U&'a\0027b\005Cc'"
    assert sql_unicode_literal("\N{GRINNING FACE}") == r"U&'\+01F600'"


# --------------------------------------------------------------------------- clusters and scripts
@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("क्ष", 1),
        ("रु", 1),
        ("आहे", 2),
        ("श्री", 1),
        ("श्रीमती", 3),
        ("न्यायालयात", 5),
        (KA + NUKTA + "ानून", 3),  # a decomposed nukta stays with its consonant
        ("र" + VIRAMA + ZWJ + "य", 1),  # a ZWJ after the virama still joins
        (ANUSVARA, 1),
        ("szerződés", 9),
        ("", 0),
    ],
)
def test_grapheme_clusters(token: str, expected: int) -> None:
    assert grapheme_clusters(token) == expected


def test_is_mark() -> None:
    marks = "ािीुूेैोौ" + VIRAMA + ANUSVARA + CANDRABINDU + NUKTA + "\N{COMBINING ACUTE ACCENT}"
    assert all(is_mark(ch) for ch in marks)
    assert not any(is_mark(ch) for ch in "कआ०।a ")


def test_script_counts_share_and_dominant_script() -> None:
    assert script_counts("abc ő क्षा १२") == (4, 2)  # marks and digits are not letters
    assert devanagari_share("") == 0.0
    assert devanagari_share(MARATHI_PARAGRAPH) > 0.9
    assert devanagari_share(ENGLISH_PARAGRAPH) == 0.0
    assert 0.3 < devanagari_share(HINDI_PARAGRAPH + " " + ENGLISH_PARAGRAPH) < 0.7
    assert dominant_script(HINDI_PARAGRAPH) == "deva"
    assert dominant_script(MARATHI_PARAGRAPH) == "deva"
    assert dominant_script(ENGLISH_PARAGRAPH) == "latin"
    assert dominant_script(hungarian_corpus()[0]) == "latin"
    assert dominant_script("धनादेश परत आला") is None  # fewer than 200 letters
    assert dominant_script("धनादेश परत आला", min_letters=5) == "deva"


# --------------------------------------------------------------------------- fragmented text layers
def test_fragmented_text_layer_is_detected() -> None:
    value = deva_fragmentation(FRAGMENTED_MARATHI)
    assert value is not None and value >= 0.3
    assert value > DEVA_FRAGMENTATION_THRESHOLD
    # a token that starts with a combining mark is always a fragment
    broken = deva_fragmentation((f"क्रमा {ANUSVARA} क धनादे श " * 6).strip())
    assert broken is not None and broken > DEVA_FRAGMENTATION_THRESHOLD


@pytest.mark.parametrize("text", [HINDI_PARAGRAPH, MARATHI_PARAGRAPH], ids=["hi", "mr"])
def test_natural_prose_is_not_fragmented(text: str) -> None:
    value = deva_fragmentation(text)
    assert value is not None and value <= 0.05


def test_abbreviations_are_not_fragments() -> None:
    # A one-cluster token right before a period (the chunker's abbreviation rule) or a listed abbreviation
    # before a number is an abbreviation; the same token cut off a word is a fragment.
    exact = " ".join(["रा. पुणे, ता. हवेली, जि. पुणे, दि १४.०९.२०२६, क्र. ००४५१२, ई-मेल"] * 3)
    assert deva_fragmentation(exact) == 0.0
    broken = " ".join(["दि नांक रो जी धना देश"] * 4)  # दि and रो are cut off दिनांक and रोजी
    assert deva_fragmentation(broken) == pytest.approx(8 / 24)


def test_fragmentation_needs_twenty_devanagari_tokens() -> None:
    assert deva_fragmentation("धना देश क्रमां क") is None
    assert deva_fragmentation(ENGLISH_PARAGRAPH * 5) is None  # no Devanagari tokens at all
    assert deva_fragmentation(" ".join(["आहे"] * 19)) is None
    assert deva_fragmentation(" ".join(["आहे"] * 20)) == 0.0


# --------------------------------------------------------------------------- token estimate
def test_token_estimate_is_unchanged_without_devanagari() -> None:
    rng = random.Random(7)
    alphabet = "aábcdeéfghiíoóöőuúüűxyz ÁÉŐŰ.,;:!?0123456789\n–„”"
    texts = [*hungarian_corpus(), "", "a", "ab", "abc", "abcd"]
    texts += ["".join(rng.choice(alphabet) for _ in range(rng.randint(0, 400))) for _ in range(200)]
    for text in texts:
        assert estimate_tokens(text) == math.ceil(len(text) / 3)


def test_token_estimate_counts_devanagari_code_points() -> None:
    assert estimate_tokens("आहे") == 3
    assert estimate_tokens("आहे.") == 3 + 1
    assert estimate_tokens("Rs. ४,५०,०००") == math.ceil(len("Rs. ,,") / 3) + 6
    assert estimate_tokens(MARATHI_PARAGRAPH) > math.ceil(len(MARATHI_PARAGRAPH) / 3)


# --------------------------------------------------------------------------- OCR danda (Hindi OCR text)
@pytest.mark.parametrize(
    ("ocr", "expected"),
    [
        ("चेक वापस आया |", "चेक वापस आया।"),  # spaces before the bar are dropped
        ("चेक वापस आया| नोटिस भेजा गया", "चेक वापस आया। नोटिस भेजा गया"),  # inside the line
        ("चेक वापस आया |\nनोटिस भेजा गया|", "चेक वापस आया।\nनोटिस भेजा गया।"),  # at the end of every line
        ("सत्यमेव जयते ||", "सत्यमेव जयते॥"),  # two bars: the double danda
        ("राशि प्राप्त हुई |)", "राशि प्राप्त हुई।)"),  # before a closing bracket
        ("“भुगतान नहीं किया |”", "“भुगतान नहीं किया।”"),  # before a closing quote
        ('उसने कहा "नहीं |"', 'उसने कहा "नहीं।"'),
        ("हाँ\t|  ठीक है", "हाँ।  ठीक है"),  # a tab before the bar is dropped, the spaces after it stay
        ("राशि मिली" + ANUSVARA + " |", "राशि मिली" + ANUSVARA + "।"),  # after a sign (anusvara)
    ],
)
def test_restore_ocr_danda_turns_a_bar_after_devanagari_into_the_danda(ocr: str, expected: str) -> None:
    assert restore_ocr_danda(ocr) == expected
    assert restore_ocr_danda(expected) == expected  # idempotent


@pytest.mark.parametrize(
    "text",
    [
        "Cheque No. 004512 | returned unpaid |",  # Latin text
        "| Date | Invoice | Amount |\n|---|---|---|\n| 10.07.2026 | MV/2026-27/0411 | 1,62,000 |",  # table
        "Date | Invoice | Amount\n10.07.2026 | MV/2026-27/0411 | 1,62,000",  # ASCII table without borders
        "| दिनांक | बिल क्रमांक | राशि |",  # a table row that starts with a border
        "नाम | पता | फोन",  # a table row without borders: two bars
        "दिनांक | बिल क्रमांक | राशि |",  # a table row that ends at a right border
        "माल का विवरण | मात्रा |",  # two cells and a right border
        "\t| माल प्राप्त हुआ |",  # a one-cell row with both borders, indented
        # Two bars on one line are read as a table row, also when the line is prose with two sentence ends:
        # those bars stay as read rather than risk a false sentence end in a table.
        "चेक वापस आया| नोटिस भेजा गया |",
        "कुल राशि ४,५०,००० |",  # after a Devanagari digit
        "कुल राशि 4,50,000/- |",  # after punctuation
        "चेक|वापस",  # a letter right after the bar
        "चेक वापस आया |||",  # three bars
        "चेक वापस आया।",  # already a danda
        "a || b",
        "",
        "Építő-Mester Kft. | 2026. október 17. |",  # Hungarian
    ],
)
def test_restore_ocr_danda_leaves_every_other_bar_alone(text: str) -> None:
    assert restore_ocr_danda(text) == text


def test_restore_ocr_danda_is_idempotent_on_mixed_text() -> None:
    text = (
        "चेक वापस आया | Cheque returned\nराशि ४,५०,००० |\n| कुल | 4,50,000 |\n"
        "दिनांक | बिल क्रमांक | राशि |\nनाम | पता | फोन\nसमाप्त ||"
    )
    once = restore_ocr_danda(text)
    assert once == (
        "चेक वापस आया। Cheque returned\nराशि ४,५०,००० |\n| कुल | 4,50,000 |\n"
        "दिनांक | बिल क्रमांक | राशि |\nनाम | पता | फोन\nसमाप्त॥"
    )
    assert restore_ocr_danda(once) == once
    assert once.count("\n") == text.count("\n")


def test_restore_ocr_danda_cannot_tell_a_two_column_row_from_a_sentence_end() -> None:
    """A recorded limitation: one bar between two cells, without borders, is read as a sentence end."""
    assert restore_ocr_danda("कुल राशि | 4,50,000") == "कुल राशि। 4,50,000"
    assert restore_ocr_danda("हाँ | ठीक है") == "हाँ। ठीक है"  # the prose line it cannot be told from

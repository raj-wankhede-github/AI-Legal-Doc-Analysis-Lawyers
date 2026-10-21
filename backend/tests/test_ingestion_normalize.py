"""Text normalisation: NFC, invisible characters, Hungarian-aware hyphenation joining, whitespace.

Devanagari: passed through unchanged apart from NFC; ZWJ/ZWNJ removed like in search queries.
"""

from __future__ import annotations

import unicodedata

import pytest

from verdictum.services.ingestion import normalize
from verdictum.services.ingestion.normalize import non_whitespace_length, normalize_text
from verdictum.text import scripts

SOFT_HYPHEN = chr(0x00AD)
NBSP = chr(0x00A0)
NARROW_NBSP = chr(0x202F)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # a word split by hyphenation (next line lowercase) is joined without the hyphen
        ("a szerző-\ndés tárgya", "a szerződés tárgya"),
        ("Vállalko-\nzó köteles", "Vállalkozó köteles"),
        # a real hyphenated compound (next line uppercase) stays hyphenated, on one line
        ("az Építő-\nMester Kft.", "az Építő-Mester Kft."),
        ("Lakóház-\nBeruházó", "Lakóház-Beruházó"),
        # Hungarian: single letters, acronyms and numbers keep their hyphen
        ("az e-\nnapló bejegyzés", "az e-napló bejegyzés"),
        ("az EU-\ntagállam", "az EU-tagállam"),
        ("2026-\nban", "2026-ban"),
        # a hyphen with spaces around the line break
        ("szerző- \n  dés", "szerződés"),
        # a dash before a blank line is not hyphenation
        ("vége -\n\nÚj bekezdés", "vége -\n\nÚj bekezdés"),
        ("EM-2026/0147 számla", "EM-2026/0147 számla"),
    ],
)
def test_hyphenation_join(raw, expected):
    assert normalize_text(raw) == expected


def test_soft_hyphens_join_at_line_end_and_vanish_elsewhere():
    assert normalize_text(f"szer{SOFT_HYPHEN}\nződés") == "szerződés"
    assert normalize_text(f"kötbér{SOFT_HYPHEN}fizetés") == "kötbérfizetés"
    assert normalize_text("szer\x02\nződés") == "szerződés"  # PDFium hyphenation marker


def test_nfc_composes_hungarian_letters():
    decomposed = unicodedata.normalize("NFD", "szerződés ű")
    assert decomposed != "szerződés ű"
    assert normalize_text(decomposed) == "szerződés ű"


def test_control_null_and_invisible_characters_are_removed():
    rlo = chr(0x202E)
    zwsp = chr(0x200B)
    bom = chr(0xFEFF)
    assert normalize_text(f"{bom}a\x00b{zwsp}c{rlo}d\x07e") == "abcde"


def test_whitespace_is_collapsed_and_line_endings_unified():
    raw = (
        f"  Első  sor\t\tvége \r\nMásodik{NBSP}sor 48{NARROW_NBSP}500{NARROW_NBSP}000 Ft"
        "\r\r\n\r\n\n\nÚj bekezdés  "
    )
    assert normalize_text(raw) == "Első sor vége\nMásodik sor 48 500 000 Ft\n\nÚj bekezdés"


def test_paragraph_breaks_are_kept_but_limited_to_one_blank_line():
    assert normalize_text("a\n\n\n\n\nb\fc") == "a\n\nb\n\nc"
    assert normalize_text(f"a{chr(0x2028)}b{chr(0x2029)}c") == "a\nb\n\nc"


def test_astral_characters_become_replacement_characters():
    emoji = chr(0x1F600)
    assert normalize_text(f"rendben {emoji} köszönöm") == f"rendben {chr(0xFFFD)} köszönöm"


def test_empty_and_whitespace_only():
    assert normalize_text("") == ""
    assert normalize_text(" \n\t \n") == ""
    assert non_whitespace_length(" a b\nc ") == 3


def test_normalisation_is_idempotent():
    raw = "  Az Építő-\nMester Kft. a szerző-\ndés  alapján\r\n\r\n\r\n48 500 000 Ft "
    once = normalize_text(raw)
    assert normalize_text(once) == once


# --------------------------------------------------------------------------- Devanagari
ZWJ = chr(0x200D)
ZWNJ = chr(0x200C)


@pytest.mark.parametrize(
    "text",
    [
        "धनादेश क्रमांक ००४५१२ हा माझ्या अशिलांनी जुलै २०२६ मध्ये केवळ सुरक्षा म्हणून कोरा व सही करून दिला होता.",
        "सारा माल अच्छी हालत में प्राप्त हुआ है और किसी भी सामान में कोई कमी या खराबी नहीं पाई गई।",
        "तीनों बिलों की कुल राशि ₹4,50,000 (चार लाख पचास हज़ार रुपये) है॥",
        "खऱ्या व्यक्ती, कंपन्या किंवा बँका यांच्याशी कोणतेही साम्य योगायोग समजावा.",
    ],
)
def test_devanagari_passes_through_unchanged(text):
    """Matras, virama, nukta, the danda and Devanagari digits are kept as written (never folded)."""
    assert normalize_text(text) == text


def test_devanagari_is_nfc_normalised():
    precomposed_qa = chr(0x0958)  # QA: a composition exclusion, NFC decomposes it into KA + NUKTA
    assert normalize_text(f"{precomposed_qa}ानून") == chr(0x0915) + chr(0x093C) + "ानून"
    eyelash_ra = chr(0x0931)  # RRA: NFC keeps it composed
    assert normalize_text(f"ख{eyelash_ra}्या") == f"ख{eyelash_ra}्या"
    assert normalize_text(chr(0x0930) + chr(0x093C)) == eyelash_ra  # RA + NUKTA composes to RRA


def test_zero_width_joiners_are_removed_from_devanagari():
    """ZWJ/ZWNJ only choose a glyph form; they are removed like in queries, so search and quotes match."""
    assert normalize_text(f"र्{ZWJ}या") == "र्या"  # Marathi eyelash ra typed with ZWJ: stored as RA + VIRAMA
    assert normalize_text(f"क्{ZWNJ}ष") == "क्ष"
    assert normalize_text(f"धना{ZWJ}देश") == scripts.normalize_query(f"धना{ZWJ}देश") == "धनादेश"


def test_invisible_codepoints_are_unchanged_and_shared_with_queries():
    before_languages = (
        0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x2060, 0xFEFF, 0x061C,
        0x202A, 0x202B, 0x202C, 0x202D, 0x202E,
        0x2066, 0x2067, 0x2068, 0x2069,
    )  # fmt: skip
    assert before_languages == normalize.INVISIBLE_CODEPOINTS
    assert normalize.INVISIBLE_CODEPOINTS is scripts.INVISIBLE_CODEPOINTS


def test_devanagari_line_end_hyphen_is_kept():
    assert normalize_text("सोम-\nवार") == "सोम-वार"  # no lowercase in Devanagari: never joined away
    assert normalize_text("दर्जा-\nचे स्टील") == "दर्जा-\nचे स्टील"

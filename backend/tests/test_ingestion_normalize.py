"""Text normalisation: NFC, invisible characters, Hungarian-aware hyphenation joining, whitespace."""

from __future__ import annotations

import unicodedata

import pytest

from verdictum.services.ingestion.normalize import non_whitespace_length, normalize_text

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

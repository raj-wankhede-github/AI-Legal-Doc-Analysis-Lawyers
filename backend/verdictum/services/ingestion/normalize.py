"""Text normalisation for extracted page text (PDF text layer, OCR output, DOCX blocks).

:func:`normalize_text` produces the canonical page text. ``DocumentPage.text`` stores it, and all chunk
offsets point into it. The steps, in order:

* unify line endings (CRLF, CR, U+2028/U+2029, NEL, form feed) to LF;
* Unicode NFC (Hungarian o/u with double acute may arrive decomposed from some PDF producers);
* soft hyphens (U+00AD, and PDFium's 0x02 / U+FFFE hyphen markers) at a line end join the word halves;
  anywhere else they are removed;
* remove NUL and other control characters (except LF) and invisible format characters (zero-width,
  BOM, bidi overrides that could visually spoof text). ZWJ and ZWNJ go too, the same way as in search
  queries (``text.scripts.normalize_query``) and quote verification. In Devanagari they only select a glyph
  form (an explicit half form, the Marathi "eyelash ra" written as RA + VIRAMA + ZWJ), never another letter.
  Unicode-correct Marathi writes the eyelash ra as U+0931, which is kept and which search and verification
  fold to RA, so both spellings still match;
* convert tabs and Unicode space separators (NBSP, narrow NBSP, ...) to plain spaces, strip each line;
* join end-of-line hyphenation the Hungarian way:

  - ``szerző-`` + newline + ``dés`` → ``szerződés`` (the next line starts in lowercase: a word split by
    hyphenation);
  - ``Építő-`` + newline + ``Mester`` → ``Építő-Mester`` (the next line starts in uppercase: a real
    hyphenated compound, kept on one line);
  - ``e-napló``, ``EU-tagállam``, ``2026-ban`` split after the hyphen keep the hyphen (single letters,
    acronyms and numbers take a real hyphen in Hungarian);

* replace characters outside the Basic Multilingual Plane (emoji, ...) with U+FFFD, so character offsets are
  identical in Python (code points) and JavaScript (UTF-16 code units). Legal text does not need them;
* collapse runs of spaces, keep paragraph breaks (at most one blank line), trim the text.

Devanagari (Hindi, Marathi) passes through unchanged apart from NFC: vowel signs, virama, nukta, the danda
and Devanagari digits are kept as written (NFC decomposes the nukta letters U+0958-U+095F into letter +
nukta). Devanagari has no case, so the hyphenation rule keeps the hyphen there.

The module source is kept ASCII-only: special characters are built with :func:`chr`.
"""

from __future__ import annotations

import re
import unicodedata

from verdictum.text.scripts import INVISIBLE_CODEPOINTS  # defined there for queries too; re-exported here

SOFT_HYPHEN = chr(0x00AD)
REPLACEMENT_CHARACTER = chr(0xFFFD)
_SPACE_CODEPOINTS: tuple[int, ...] = (0x00A0, 0x1680, 0x202F, 0x205F, 0x3000, *range(0x2000, 0x200B))

_LINE_BREAKS = str.maketrans({chr(0x2028): "\n", chr(0x0085): "\n", chr(0x000B): "\n"})
_PARAGRAPH_BREAKS = (chr(0x2029), "\f")
_SOFT_BREAK_RE = re.compile(
    "[" + SOFT_HYPHEN + chr(0x02) + chr(0xFFFE) + r"][ \t]*\n[ \t]*(?=\S)"
)  # soft hyphen / PDFium hyphenation marker at a line end, text on the next line
_SPACES_RE = re.compile("[\t" + "".join(chr(cp) for cp in _SPACE_CODEPOINTS) + "]")
_CONTROL_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f" + SOFT_HYPHEN + chr(0xFFFE) + chr(0xFFFF) + "]")
_INVISIBLE = dict.fromkeys(INVISIBLE_CODEPOINTS, None)
_ASTRAL_RE = re.compile("[" + chr(0x10000) + "-" + chr(0x10FFFF) + "]")
_TRAILING_SPACE_RE = re.compile(r" +\n")
_LEADING_SPACE_RE = re.compile(r"\n +")
# A hyphen (ASCII or U+2010) ending a line, preceded by a word and followed by a letter on the next line.
_HYPHEN_BREAK_RE = re.compile(r"(\w+)[-" + chr(0x2010) + r"]\n(?=([^\W\d_]))")
_MULTI_SPACE_RE = re.compile(r" {2,}")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def _join_hyphenated(match: re.Match[str]) -> str:
    left, first_next = match.group(1), match.group(2)
    if first_next.islower() and left.isalpha() and len(left) > 1 and not left.isupper():
        return left  # "szerző-" + newline + "dés" -> "szerződés"
    # Uppercase continuation (compound like "Építő-Mester"), single letter ("e-napló"), acronym ("EU-tag"),
    # number ("2026-ban"): keep the hyphen, drop the line break.
    return left + "-"


def normalize_text(text: str) -> str:
    """Canonical form of a page's text (see the module docstring)."""
    if not text:
        return ""
    value = text.replace("\r\n", "\n").replace("\r", "\n").translate(_LINE_BREAKS)
    for separator in _PARAGRAPH_BREAKS:
        value = value.replace(separator, "\n\n")
    value = unicodedata.normalize("NFC", value)
    value = _SOFT_BREAK_RE.sub("", value)
    value = _SPACES_RE.sub(" ", value)
    value = _CONTROL_RE.sub("", value)
    value = value.translate(_INVISIBLE)
    value = _ASTRAL_RE.sub(REPLACEMENT_CHARACTER, value)
    value = _TRAILING_SPACE_RE.sub("\n", value)
    value = _LEADING_SPACE_RE.sub("\n", value)
    value = _HYPHEN_BREAK_RE.sub(_join_hyphenated, value)
    value = _MULTI_SPACE_RE.sub(" ", value)
    value = _MULTI_NEWLINE_RE.sub("\n\n", value)
    return value.strip()


def non_whitespace_length(text: str) -> int:
    """Number of non-whitespace characters (used to decide whether a PDF page needs OCR)."""
    return sum(1 for ch in text if not ch.isspace())


__all__ = [
    "INVISIBLE_CODEPOINTS",
    "REPLACEMENT_CHARACTER",
    "SOFT_HYPHEN",
    "non_whitespace_length",
    "normalize_text",
]

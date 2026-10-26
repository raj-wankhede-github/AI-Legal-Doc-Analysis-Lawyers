"""A small Unicode -> Shree-Lipi encoder for test fixtures: Hindi and Marathi text as a Shree-Dev text layer.

Shree-Lipi (Modular Infotech, Pune) is the legacy, non-Unicode Devanagari font family that Maharashtra
offices and DTP operators still use; Shree-Dev-0714 is its common Marathi/Hindi font. Such a font draws
Devanagari glyphs on 8-bit codes, so a PDF text layer typed with it reads back as Windows-1252 characters
(what PDFium returns for a simple font without a ``/ToUnicode`` map): consonants on ASCII letters and ASCII
symbols (``H`` = क, ``_`` = म, `````` = य), half forms and conjuncts on Latin-1 letters (``Ë`` = त्,
``à`` = प्र), vowel signs and other marks on lowercase letters and Latin-1 symbols (``m`` = ा, ``§`` = ं,
``©`` = reph), the short-i sign ``p`` *before* its consonant cluster, and the Devanagari digits on ASCII
digits.

The codes were written for this repository by hand and follow the "SHREE DEV 0714 to Unicode" converter at
https://tounicode.blogspot.com (pages ``/p/shree-dev-0714-to-unicode-to-shree-dev.html`` and
``/p/shreedev-0714-to-unicode-to-shreedev.html``; no licence stated): each code here is one of its pairs,
except the reph ``©``, which its rules place after the syllable, and ``ॲ``, written ``A°`` (``A`` = अ with
its candra ``°`` = ॅ). The Shree-Lipi Marathi map of libindic's ``unicode-conversion-maps``
(``maps/shree.map``, by Praveen Arimbrathodyil; https://github.com/libindic/unicode-conversion-maps; the
repository states no licence) agrees on the consonants, the half forms, the vowel signs, the rakar and the
reph, but not everywhere: it reads ``±`` as ``ॉ`` (chandrabindu here) and ``°`` as ``ॉ`` too (the candra
here), and it has ``Î`` as the full ``त्त`` where the converter has the half form ``त्त्`` (so ``त्त`` is
``Îm`` here).

Neither table is copied. Because neither source licenses its table, this module holds only the codes that
the fixtures use (the Hindi and Marathi sample sentences of ``builders.shree_lipi_sentences``, the Marathi
OCR proof page and the hand-checked strings of ``tests/test_ingestion_extract.py``, whose test fails when a
table entry is not used): 73 table entries and 5 single codes (``«`` = ्र, ``©`` = reph, ``µ`` = nukta,
``p`` = ि, ``&`` = danda), well under half of either source. A conjunct with a code of its own is written
with it; any other conjunct as half form + consonant. Characters, half forms or conjuncts the encoder does
not know raise ``ValueError`` (no silent guesses). Text outside Devanagari (Latin words, ASCII digits and
punctuation, the en dash) is kept as typed, as in a document whose English parts are set in a Latin font.
The fonts predate the rupee sign: callers write ``रु.`` instead of ``₹``.

This is a fixture generator, not a converter: the application never decodes Shree-Lipi (a suspect layer is
read again with Tesseract). A real Shree-Lipi PDF from a Maharashtra firm should replace these synthetic
fixtures when one is available (USER_DECISIONS, answers after the phase 2 review, Q2).
"""

from __future__ import annotations

import unicodedata

VIRAMA = "्"
NUKTA = "़"
RA = "र"

# The tables below hold only entries the fixtures use (checked by a test); TABLES names them for that test.
CONSONANTS: dict[str, str] = {
    "क": "H", "ख": "I", "ग": "J", "घ": "K", "च": "M", "छ": "N", "ज": "O", "झ": "P", "ट": "Q",
    "ठ": "R", "ड": "S", "ढ": "T", "ण": "U", "त": "V", "थ": "W", "द": "X", "ध": "Y", "न": "Z",
    "प": "n", "फ": "\\", "ब": "~", "भ": "^", "म": "_", "य": "`", "र": "a", "ल": "b", "व": "d",
    "श": "e", "ष": "f", "स": "g", "ह": "h", "ळ": "i",
}  # fmt: skip
HALF_FORMS: dict[str, str] = {
    "क": "Š", "च": "À", "झ": "Â", "ण": "Ê", "त": "Ë", "थ": "Ï", "ध": "Ü", "न": "Ý", "म": "å",
    "ल": "ë", "व": "ì", "स": "ñ",
}  # fmt: skip
# Conjuncts with a code of their own (full forms, at the end of a cluster), by their Unicode spelling.
LIGATURES: dict[str, str] = {
    "क्ष": "j", "त्र": "Ì", "त्त": "Îm", "द्ध": "Õ", "प्र": "à", "प्त": "á", "ष्ट": "ï", "क्क": "¸",
}  # fmt: skip
RAKAR = "«"  # ्र after a consonant
REPH = "©"  # र् before a consonant, written after the syllable
NUKTA_CODE = "µ"  # written before its consonant
SHORT_I = "p"  # ि, written before its consonant cluster
VOWEL_SIGNS: dict[str, str] = {"ा": "m", "ी": "r", "ु": "w", "ू": "y", "े": "o", "ै": "¡", "ो": "mo"}
SIGNS: dict[str, str] = {"ं": "§", "ँ": "±", "ः": "…"}  # anusvara, chandrabindu, visarga
INDEPENDENT_VOWELS: dict[str, str] = {
    "अ": "A", "आ": "Am", "इ": "B", "ई": "B©", "उ": "C", "ए": "E", "ऐ": "Eo", "औ": "Am¡", "ॲ": "A°",
}  # fmt: skip
RA_U: dict[str, str] = {"ु": "é", "ू": "ê"}  # रु, रू
TABLES = ("CONSONANTS", "HALF_FORMS", "LIGATURES", "VOWEL_SIGNS", "SIGNS", "INDEPENDENT_VOWELS", "RA_U")
DANDA_CODE = "&"
DEVANAGARI_DIGITS = "०१२३४५६७८९"
KEPT_AS_TYPED = frozenset("–")  # the en dash (Windows-1252 0x96)


def _consonants(cluster: list[tuple[str, bool]]) -> str:
    """Codes of a consonant cluster (each consonant with its nukta flag), without vowel signs."""
    out: list[str] = []
    j = 0
    while j < len(cluster):
        rest = cluster[j:]
        spelling = VIRAMA.join(consonant for consonant, _ in rest)
        if len(rest) > 1 and not any(nukta for _, nukta in rest) and spelling in LIGATURES:
            out.append(LIGATURES[spelling])
            break
        consonant, nukta = cluster[j]
        prefix = NUKTA_CODE if nukta else ""
        if j == len(cluster) - 1:
            if consonant not in CONSONANTS:
                raise ValueError(f"no Shree-Lipi code for {consonant!r}")
            out.append(prefix + CONSONANTS[consonant])
            j += 1
        elif j + 1 == len(cluster) - 1 and cluster[j + 1] == (RA, False) and consonant in CONSONANTS:
            out.append(prefix + CONSONANTS[consonant] + RAKAR)
            j += 2
        elif consonant in HALF_FORMS:
            out.append(prefix + HALF_FORMS[consonant])
            j += 1
        else:
            raise ValueError(f"no Shree-Lipi half form for {consonant!r}")
    return "".join(out)


def _syllable(cluster: list[tuple[str, bool]], vowel_sign: str, signs: str) -> str:
    reph = len(cluster) > 1 and cluster[0] == (RA, False)
    if reph:
        cluster = cluster[1:]
    if cluster == [(RA, False)] and vowel_sign in RA_U:
        code = RA_U[vowel_sign]
    else:
        body = _consonants(cluster)
        if vowel_sign == "ि":
            code = SHORT_I + body
        elif vowel_sign:
            code = body + VOWEL_SIGNS[vowel_sign]
        else:
            code = body
    if reph:
        code += REPH
    return code + "".join(SIGNS[sign] for sign in signs)


def _is_consonant(ch: str) -> bool:
    return ch in CONSONANTS or ch in HALF_FORMS


def encode(text: str) -> str:
    """``text`` (Hindi or Marathi, any mix with Latin text) as a Shree-Dev-0714 text layer reads back."""
    text = unicodedata.normalize("NFC", text)
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if _is_consonant(ch):
            cluster: list[tuple[str, bool]] = []
            while True:
                consonant = text[i]
                i += 1
                nukta = text.startswith(NUKTA, i)
                if nukta:
                    i += 1
                cluster.append((consonant, nukta))
                if text.startswith(VIRAMA, i) and i + 1 < n and _is_consonant(text[i + 1]):
                    i += 1
                    continue
                break
            vowel_sign = ""
            if i < n and (text[i] in VOWEL_SIGNS or text[i] == "ि"):
                vowel_sign = text[i]
                i += 1
            signs = ""
            while i < n and text[i] in SIGNS:
                signs += text[i]
                i += 1
            out.append(_syllable(cluster, vowel_sign, signs))
        elif ch in INDEPENDENT_VOWELS:
            i += 1
            signs = ""
            while i < n and text[i] in SIGNS:
                signs += text[i]
                i += 1
            out.append(INDEPENDENT_VOWELS[ch] + "".join(SIGNS[sign] for sign in signs))
        elif ch in DEVANAGARI_DIGITS:
            out.append(str(DEVANAGARI_DIGITS.index(ch)))
            i += 1
        elif ch == "।":
            out.append(DANDA_CODE)
            i += 1
        elif (ch.isascii() and (ch.isprintable() or ch == "\n")) or ch in KEPT_AS_TYPED:
            out.append(ch)
            i += 1
        else:
            raise ValueError(f"no Shree-Lipi code for {ch!r} (U+{ord(ch):04X})")
    return "".join(out)


__all__ = ["TABLES", "encode"]

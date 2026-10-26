"""Hindi and Marathi word lists and the light Devanagari stemmer.

Every list here is machine-compiled and needs review by a native speaker (verify) before it is relied on
outside the demo. Words are stored in NFC, the form ingestion stores page text in.

* stopwords: skipped by search (``deva`` search profile) and by the demo Q&A;
* negations: the quote-verification guard counts them on both sides of a match;
* markers: frequent function words used by language detection (Hindi versus Marathi);
* abbreviations: a period after them does not end a sentence (chunking);
* sentence-final words: one-cluster Hindi verbs that do end a sentence before a period (chunking);
* negating prefixes: Devanagari antonyms that differ by one prefix (verification guard);
* short words: real one-cluster words, so they do not count as fragments of a broken text layer.
"""

from __future__ import annotations

from typing import Final

from verdictum.text.scripts import VIRAMA, grapheme_clusters

HI_STOPWORDS: Final[frozenset[str]] = frozenset(
    {
        "का", "के", "की", "है", "हैं", "में", "और", "से", "को", "पर", "यह", "वह", "था", "थी", "थे", "भी",
        "तो", "ही", "एक", "इस", "उस", "किया", "कर", "गया", "दिया", "जो", "कि", "लिए", "साथ", "द्वारा",
        "तथा", "एवं",
    }
)  # fmt: skip
MR_STOPWORDS: Final[frozenset[str]] = frozenset(
    {
        "आहे", "आहेत", "व", "आणि", "या", "ते", "ती", "हे", "की", "चा", "ची", "चे", "च्या", "ला", "ने", "त",
        "मध्ये", "वर", "पण", "तर", "होते", "होता", "होती", "केले", "करून", "म्हणून", "साठी", "असे", "एक",
    }
)  # fmt: skip
DEVA_STOPWORDS: Final[frozenset[str]] = (
    HI_STOPWORDS
    | MR_STOPWORDS
    | frozenset({"the", "of", "and", "to", "in", "a", "an", "for", "by", "with", "on", "at", "is", "are"})
)

# गैर also counts as a word of its own: the negating prefix written apart (गैर कानूनी, गैर-कानूनी).
HI_NEGATIONS: Final[frozenset[str]] = frozenset({"नहीं", "नही", "न", "ना", "मत", "बिना", "बगैर", "गैर"})
MR_NEGATIONS: Final[frozenset[str]] = frozenset(
    {
        "नाही", "नाहीत", "नाहीये", "न", "नको", "नये", "नव्हे", "नव्हता", "नव्हती", "नव्हते", "नसून", "नसेल",
        "नसल्यास", "नसल्याने", "नसलेला", "नसलेली", "नसलेले", "नसलेल्या", "विना",
        "नसल्याचे", "नसल्याचा", "नसल्याची", "नसल्यामुळे", "नसताना",
    }
)  # fmt: skip

HI_MARKERS: Final[frozenset[str]] = frozenset(
    {"है", "हैं", "और", "के", "की", "में", "का", "से", "को", "नहीं", "था", "थी", "यह", "किया"}
)
MR_MARKERS: Final[frozenset[str]] = frozenset(
    {"आहे", "आहेत", "आणि", "च्या", "ला", "नाही", "होते", "केले", "या", "व", "मध्ये", "असे"}
)

# Light stemmer suffixes, longest first (in code points) so a longer ending wins over its own tail. Search
# folds chandrabindu to anusvara before stemming, so each chandrabindu ending also has its anusvara spelling.
_SUFFIXES: Final[tuple[str, ...]] = (
    "ांच्या", "च्या", "ांनी", "ांना", "ाचा", "ाची", "ाचे", "ाला", "ाशी", "ाने", "ात", "ांत", "मध्ये", "साठी",
    "पर्यंत", "हून", "ियों", "ियाँ", "ियां", "ाओं", "ाएँ", "ाएं", "ों", "ें", "ीं", "ता", "ती", "ते", "ना", "ला",
    "ने", "ची", "चा", "चे", "शी", "त", "ी", "े", "ा",
)  # fmt: skip
DEVA_SUFFIXES: Final[tuple[str, ...]] = tuple(sorted(_SUFFIXES, key=len, reverse=True))  # stable for ties

# A period after one of these does not end a sentence (compared without the final period). Multi-part forms
# such as "अ.क्र" are matched against the text that ends at the period. The last line holds the Devanagari
# spellings of Latin initials with two or more clusters.
DEVA_ABBREVIATIONS: Final[frozenset[str]] = frozenset(
    {
        "दि", "क्र", "क्रं", "नं", "रु", "रू", "मा", "श्री", "श्रीमती", "डॉ", "सौ", "कु", "चि", "प्रा", "वि", "सं",
        "पृ", "जि", "ता", "ॲड", "ऍड", "एड", "अ.क्र", "पो.स्टे", "पो.नि", "स.पो.नि", "मु.पो", "ह.मु", "इ.स",
        "एस", "एम", "एन", "एल", "एच", "आर", "एफ", "आय", "वाय", "झेड", "एक्स", "डब्ल्यू", "क्यू", "व्ही",
    }
)  # fmt: skip

DEVA_NEGATING_PREFIXES: Final[tuple[str, ...]] = ("अ", "अन", "अन्", "नि", "निर्", "निस्", "बे", "गैर", "ना")

# One-cluster Hindi verbs that end a sentence. Before a period they end the sentence (Hindi text sometimes
# uses the full stop), unlike other one-cluster words, which chunking treats as abbreviations or initials.
DEVA_SENTENCE_FINAL_WORDS: Final[frozenset[str]] = frozenset(
    {"है", "हैं", "था", "थी", "थे", "हूँ", "हूं", "दी", "की", "ली"}
)

# Real one-cluster words (not fragments of a broken text layer). The last two lines extend the reviewed list
# with frequent one-cluster words, so natural prose stays below the fragmentation threshold (ई as in ई-मेल).
DEVA_SHORT_WORDS: Final[frozenset[str]] = frozenset(
    {
        "व", "न", "ना", "की", "का", "के", "है", "हैं", "में", "मैं", "से", "को", "ही", "तो", "जो", "थी", "था",
        "थे", "या", "ते", "ती", "हे", "ला", "चा", "ची", "चे", "ने", "नी", "त", "जी", "श्री", "आ", "ओ", "ए",
        "हो", "मी", "तू",
        "कि", "भी", "ये", "वे", "दो", "दे", "ले", "जा", "क्या", "हा", "जे", "त्या", "ज्या", "घे",
        "दी", "हूँ", "हूं", "ई",
    }
)  # fmt: skip


def deva_stem(token: str) -> str:
    """Strip one inflectional suffix (:data:`DEVA_SUFFIXES`, longest first) from a Devanagari token.

    The token is returned unchanged when it is all digits or shorter than 3 grapheme clusters. A suffix is
    stripped only when at least 2 grapheme clusters remain and the stem does not end in a virama (a conjunct
    is never cut). The result is used as a prefix query, so it errs on the short side.
    """
    if token.isdigit() or grapheme_clusters(token) < 3:
        return token
    for suffix in DEVA_SUFFIXES:
        if len(suffix) >= len(token) or not token.endswith(suffix):
            continue
        stem = token[: -len(suffix)]
        if stem.endswith(VIRAMA) or grapheme_clusters(stem) < 2:
            continue
        return stem
    return token


__all__ = [
    "DEVA_ABBREVIATIONS",
    "DEVA_NEGATING_PREFIXES",
    "DEVA_SENTENCE_FINAL_WORDS",
    "DEVA_SHORT_WORDS",
    "DEVA_STOPWORDS",
    "DEVA_SUFFIXES",
    "HI_MARKERS",
    "HI_NEGATIONS",
    "HI_STOPWORDS",
    "MR_MARKERS",
    "MR_NEGATIONS",
    "MR_STOPWORDS",
    "deva_stem",
]

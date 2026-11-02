"""The notes the analysis generators add, and the lawyer's guidance.

The notes say when the context was truncated and when the guidance was recorded but not used, in the
language of the demo prose (:data:`NOTE_TEXTS`: ``hu``, or ``en`` for the India profile). The issues step
moves the issues that mention a keyword of the guidance to the front (:func:`rank_by_guidance`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from verdictum.ai.demo.text import IN_STOPWORDS, is_devanagari_word, term_key, term_keys
from verdictum.ai.provider import DemoContext
from verdictum.ai.schemas.analysis import Issue
from verdictum.text.scripts import WORD_RE

DEMO_GUIDANCE_NOTE = (
    "Demó mód: az ügyvédi iránymutatás rögzítésre került, de a szabályalapú demó generátor nem dolgozza fel; "
    "valódi elemzésnél a modell ennek megfelelően súlyozna."
)
DEMO_GUIDANCE_RANKED_NOTE = (
    "Demó mód: az ügyvédi iránymutatás kulcsszavai ({keywords}) alapján az ezekhez kapcsolódó jogi kérdések "
    "kerültek előre; az iránymutatást a szabályalapú demó generátor ezen túl nem értelmezi."
)
DEMO_GUIDANCE_UNMATCHED_NOTE = (
    "Demó mód: az ügyvédi iránymutatás rögzítésre került, de egyik kulcsszava sem szerepel a jogi kérdések "
    "között, ezért a sorrend változatlan; valódi elemzésnél a modell ennek megfelelően súlyozna."
)
GUIDANCE_STEM_LENGTH = 6
GUIDANCE_MIN_WORD = 5
# Instruction words and fillers of a guidance sentence; they say how to look, not what to look at.
GUIDANCE_STOPWORDS = frozenset(
    {
        "különösen", "kiemelten", "elsősorban", "főleg", "főként", "leginkább", "vizsgáld", "vizsgálja",
        "vizsgálni", "vizsgáljuk", "elemezd", "elemezze", "elemezni", "nézd", "nézze", "nézzük", "figyelj",
        "figyeljen", "figyelembe", "tekintettel", "kérem", "kérlek", "továbbá", "valamint", "illetve",
        "mellett", "alapján", "szerint", "részletesen", "alaposan", "értékeld", "értékelje", "térj", "térjen",
        "hangsúlyt", "fektess", "fektessen", "különös", "figyelmet", "fordíts", "fordítson",
    }
)  # fmt: skip
GUIDANCE_STOPWORDS_IN: frozenset[str] = IN_STOPWORDS | frozenset(
    {
        "focus", "focusing", "especially", "particularly", "particular", "mainly", "mostly", "primarily",
        "examine", "consider", "analyse", "analyze", "review", "check", "look", "please", "attention",
        "emphasis", "detail", "detailed", "carefully", "regard", "regarding", "विशेष", "ध्यान", "विशेषतः",
        "लक्ष", "तपासा", "देखें", "कृपया", "कृपा",
    }
)  # fmt: skip
"""Instruction words of an India-profile guidance sentence: they say how to look, not what to look at."""
TRUNCATION_NOTE = (
    "Az elemzés a szövegkeret korlátja miatt csak a dokumentumok egy részét tartalmazta, ezért egyes "
    "megállapítások hiányosak lehetnek."
)
MISSING_PASSAGE_GAP = "A hivatkozott szöveghely nem szerepel az elemzett szövegrészek között."


@dataclass(frozen=True)
class NoteTexts:
    """The notes the analysis generators add, in one language of the demo prose."""

    guidance: str
    guidance_ranked: str  # {keywords}
    guidance_unmatched: str
    truncation: str
    missing_passage_gap: str
    open_quote: str
    close_quote: str


NOTE_TEXTS: dict[str, NoteTexts] = {
    "hu": NoteTexts(
        guidance=DEMO_GUIDANCE_NOTE,
        guidance_ranked=DEMO_GUIDANCE_RANKED_NOTE,
        guidance_unmatched=DEMO_GUIDANCE_UNMATCHED_NOTE,
        truncation=TRUNCATION_NOTE,
        missing_passage_gap=MISSING_PASSAGE_GAP,
        open_quote="„",
        close_quote="”",
    ),
    # India profile: the demo analysis prose is English whatever the case language (design D15).
    "en": NoteTexts(
        guidance=(
            "Demo mode: the advocate's guidance was recorded, but the rule-based demo generator does not "
            "process it; a real analysis would weigh the material accordingly."
        ),
        guidance_ranked=(
            "Demo mode: the issues related to the keywords of the advocate's guidance ({keywords}) were "
            "moved to the front; beyond that the rule-based demo generator does not interpret the guidance."
        ),
        guidance_unmatched=(
            "Demo mode: the advocate's guidance was recorded, but none of its keywords occurs among the "
            "issues, so the order is unchanged; a real analysis would weigh the material accordingly."
        ),
        truncation=(
            "Only part of the documents fitted into the analysis context, so some findings may be incomplete."
        ),
        missing_passage_gap="The cited passage is not among the analysed passages.",
        open_quote="“",
        close_quote="”",
    ),
}


# =========================================================================== lawyer's guidance
def _guidance(ctx: DemoContext) -> str:
    guidance = ctx.extras.get("lawyer_guidance")
    return guidance.strip() if isinstance(guidance, str) else ""


def _common_notes(ctx: DemoContext, texts: NoteTexts, *, guidance_note: str | None) -> list[str]:
    notes: list[str] = []
    if ctx.extras.get("truncated") is True:
        notes.append(texts.truncation)
    if _guidance(ctx) and guidance_note:
        notes.append(guidance_note)
    return notes


def guidance_keywords(guidance: str, *, language: str = "hu") -> dict[str, str]:
    """``{stem: word as written}`` of the content words of a lawyer's guidance (instruction words dropped).

    ``language="en"`` (India profile): :data:`WORD_RE` words, English and Devanagari instruction words
    dropped, keys from :func:`term_key` (so a Hindi or Marathi word matches its English glossary term).
    """
    keywords: dict[str, str] = {}
    if language != "hu":
        for match in WORD_RE.finditer(guidance):
            word = match.group()
            if word.casefold() in GUIDANCE_STOPWORDS_IN or (not is_devanagari_word(word) and len(word) < 4):
                continue
            key = term_key(word)
            if key is not None and not key.isdigit():
                keywords.setdefault(key, word)
        return keywords
    for word in re.findall(r"\w+", guidance):
        lowered = word.casefold()
        if len(lowered) < GUIDANCE_MIN_WORD or lowered.isdigit() or lowered in GUIDANCE_STOPWORDS:
            continue
        keywords.setdefault(lowered[:GUIDANCE_STEM_LENGTH], word)
    return keywords


def _stems_of(text: str, *, language: str = "hu") -> set[str]:
    if language != "hu":
        return term_keys(text)
    return {word.casefold()[:GUIDANCE_STEM_LENGTH] for word in re.findall(r"\w+", text) if len(word) >= 4}


def rank_by_guidance(
    issues: list[Issue], ctx: DemoContext, *, language: str = "hu"
) -> tuple[list[Issue], str | None]:
    """Issues mentioning the guidance keywords first (a keyword in the title counts double), otherwise in the
    original order; and the note that says truthfully what was done (``None`` without guidance). ``language``
    is the language of the issues and of the note (``hu``, or ``en`` for the India profile)."""
    guidance = _guidance(ctx)
    if not guidance:
        return issues, None
    texts = NOTE_TEXTS[language]
    keywords = guidance_keywords(guidance, language=language)
    used: set[str] = set()
    scores: list[int] = []
    for issue in issues:
        title = _stems_of(issue.title, language=language)
        description = _stems_of(issue.description, language=language)
        hits = {stem for stem in keywords if stem in title or stem in description}
        used |= hits
        scores.append(sum(2 if stem in title else 1 for stem in hits))
    if not used:
        return issues, texts.guidance_unmatched
    order = sorted(range(len(issues)), key=lambda index: (-scores[index], index))
    words = ", ".join(
        f"{texts.open_quote}{keywords[stem]}{texts.close_quote}" for stem in keywords if stem in used
    )
    return [issues[index] for index in order], texts.guidance_ranked.format(keywords=words)

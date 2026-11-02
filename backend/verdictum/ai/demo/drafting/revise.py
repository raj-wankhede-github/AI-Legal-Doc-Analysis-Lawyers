"""Revise mode of both profiles: keep the current paragraphs and visibly apply the lawyer's feedback.

The feedback adds a flagged paragraph grounded in the most relevant passage (cited by the document's
name and exhibit number, or in the draft language for the India profile), or a missing-data marker
when the documents have nothing to offer.
"""

from __future__ import annotations

from collections.abc import Mapping

from verdictum.ai.demo.drafting.corpus import collapse, stems
from verdictum.ai.demo.drafting.hu import Section, revision_source
from verdictum.ai.demo.drafting.india import InSection, _in_text_language, in_source_name
from verdictum.ai.demo.drafting.india_facts import in_dates_of, in_terms, relevant_in
from verdictum.ai.demo.drafting.writer import Writer
from verdictum.ai.provider import DemoContext
from verdictum.ai.schemas.common import SourceRef
from verdictum.ai.schemas.drafting import DraftParagraph, missing_markers
from verdictum.languages import missing_marker


# =========================================================================== kept paragraphs (both profiles)
def _keep_current_paragraphs(ctx: DemoContext, w: Writer) -> set[str]:
    """Revise mode: copy the paragraphs of the current section into ``w``; returns the quotes they cite."""
    current = ctx.extras.get("current_section") or {}
    cited: set[str] = set()
    for paragraph in current.get("paragraphs", []) if isinstance(current, Mapping) else []:
        if not isinstance(paragraph, Mapping):
            continue
        sources = [
            SourceRef(ref=str(src["ref"]), quote=str(src.get("quote", "")))
            for src in paragraph.get("sources", [])
            if isinstance(src, Mapping) and src.get("ref")
        ]
        cited.update(src.quote for src in sources)
        text = str(paragraph.get("text", ""))
        needs = bool(paragraph.get("needs_review"))
        note = paragraph.get("review_note")
        w.paragraphs.append(
            DraftParagraph(
                text=text,
                sources=sources,
                needs_review=needs,
                review_note=str(note) if needs and note else None,
            )
        )
        for marker in missing_markers(text):
            if marker not in w.missing:
                w.missing.append(marker)
    return cited


# =========================================================================== revise (Hungarian profile)
def revise(s: Section, w: Writer) -> None:
    cited = _keep_current_paragraphs(s.ctx, w)
    feedback = collapse(str(s.ctx.extras.get("feedback") or ""))
    hits = s.corpus.relevant(stems(feedback), exclude=cited, limit=1)
    if hits:
        hit = hits[0]
        w.add(
            "Az ügyvédi észrevételnek megfelelően kiegészítésként rögzítendő, hogy "
            f"{revision_source(s, hit.unit.passage)} szerint: „{hit.quote()}”",
            hit,
            needs_review=True,
            note="Az ügyvédi észrevétel alapján beillesztett kiegészítés – ellenőrizendő.",
        )
    else:
        excerpt = feedback if len(feedback) <= 80 else feedback[:77].rstrip() + "…"
        w.add(
            f"[[HIÁNYZÓ: az észrevételben („{excerpt}”) kért kiegészítéshez szükséges adat a dokumentumokban "
            "nem "
            "található]]"
        )


# =========================================================================== revise (India profile)
# Texts of revise mode, per draft language (Hindi and Marathi machine-written).
_IN_REVISION_LEAD: dict[str, str] = {
    "en": "Further, {source} records: “{quote}”",
    "hi": "इसके अतिरिक्त, {source} में दर्ज है: “{quote}”",
    "mr": "याशिवाय, {source} मध्ये नमूद आहे: “{quote}”",
}
_IN_REVISION_NOTE: dict[str, str] = {
    "en": "Added in line with the advocate's feedback – to be checked.",
    "hi": "अधिवक्ता की टिप्पणी के अनुसार जोड़ा गया – जाँच आवश्यक।",
    "mr": "वकिलांच्या सूचनेनुसार जोडले – तपासणी आवश्यक.",
}
_IN_REVISION_NOTHING: dict[str, str] = {
    "en": "the data needed for the addition requested in the feedback (“{excerpt}”) is not in the documents",
    "hi": "टिप्पणी (“{excerpt}”) में माँगी गई जानकारी दस्तावेज़ों में नहीं मिली",
    "mr": "सूचनेत (“{excerpt}”) मागितलेली माहिती कागदपत्रांत सापडली नाही",
}


def revise_in(s: InSection, w: Writer) -> None:
    """Revise mode for India-profile drafts: the current paragraphs are kept and the feedback is applied as
    a flagged paragraph quoting the passage it points at (its keywords, and a date it names), in the draft
    language; a marker when the documents have nothing to offer."""
    language = _in_text_language(s.language)
    cited = _keep_current_paragraphs(s.ctx, w)
    feedback = collapse(str(s.ctx.extras.get("feedback") or ""))
    hits = relevant_in(s.corpus, in_terms(feedback), in_dates_of(feedback), exclude=cited, limit=1)
    if hits:
        hit = hits[0]
        w.add(
            _IN_REVISION_LEAD[language].format(source=in_source_name(s, hit.unit.passage), quote=hit.quote()),
            hit,
            needs_review=True,
            note=_IN_REVISION_NOTE[language],
        )
    else:
        excerpt = feedback if len(feedback) <= 80 else feedback[:77].rstrip() + "…"
        w.add(missing_marker(language, _IN_REVISION_NOTHING[language].format(excerpt=excerpt)))

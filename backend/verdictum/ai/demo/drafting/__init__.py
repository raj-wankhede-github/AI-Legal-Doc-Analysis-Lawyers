"""Offline demo generator for template-based drafting (``DraftSectionOutput``).

Deterministic and grounded like the real model is required to be:

* the case passages are cut into units (lines and sentences, footers dropped); every source quote is a
  verbatim excerpt of one unit and is checked with :func:`verdictum.ai.verification.match_score` before it is
  emitted, so server-side verification passes;
* facts (contract, invoice, handover, set-off, deadline extension, party identifiers, bank account …) are
  extracted with patterns tuned to Hungarian legal documents, and paragraphs only state what the quoted units
  say; anything a section needs but the documents lack becomes a ``[[HIÁNYZÓ: …]]`` marker;
* the sections of the default payment-demand and statement-of-claim templates get dedicated composers
  (rich output for the sample case in ``samples/``); every other section gets a generic composer that
  quotes the most relevant passages and marks the data its instructions ask for (court, fee, case number);
* revise mode keeps the current paragraphs and visibly applies the lawyer's feedback (an added, flagged
  paragraph grounded in the most relevant passage, cited by the document's name and exhibit number, or a
  marker when the documents have nothing to offer);
* amounts are written with no-break spaces between the digit groups and before ``Ft`` (Hungarian typography;
  an amount never wraps in the middle).

India-profile firms (``extras["legal_profile"] == "in"``, design D15) take a separate path that writes the
draft's output language (``en``, ``hi``, ``mr``): :class:`InFacts` reads Indian cheque-dishonour documents in
English, Hindi and Marathi (ASCII or Devanagari digits, the danda-aware sentence split), ``IN_COMPOSERS``
write the sections of the s.138 complaint in English and Marathi (the seeded templates T4 and T5), every other
section gets the language-aware generic composer, and revise mode applies the feedback in the draft language.
Missing data becomes ``[[MISSING: …]]`` in the draft language; quotes stay verbatim in their original script.
The Hungarian path above is unchanged.

The package registers :func:`draft_section`, the entry point of both profiles, and re-exports the names its
callers and tests use. Its modules (names with a leading underscore are shared only between them):

* :mod:`~verdictum.ai.demo.drafting.corpus`: the passages as units, and the helpers both profiles share;
* :mod:`~verdictum.ai.demo.drafting.writer`: the output builder;
* :mod:`~verdictum.ai.demo.drafting.hu_facts` and :mod:`~verdictum.ai.demo.drafting.hu`: the Hungarian facts
  and section composers;
* :mod:`~verdictum.ai.demo.drafting.india_facts` and :mod:`~verdictum.ai.demo.drafting.india`: the India
  facts and section composers;
* :mod:`~verdictum.ai.demo.drafting.revise`: revise mode of both profiles.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from verdictum.ai.demo import register_structured
from verdictum.ai.demo.drafting.corpus import Corpus, split_sentences, split_sentences_in
from verdictum.ai.demo.drafting.hu import COMPOSERS, Section, generic
from verdictum.ai.demo.drafting.hu_facts import Facts, article
from verdictum.ai.demo.drafting.india import (
    _IN_NOTHING_FOUND,
    IN_COMPOSER_LANGUAGES,
    IN_COMPOSERS,
    InSection,
    _in_text_language,
    generic_in,
)
from verdictum.ai.demo.drafting.india_facts import InFacts
from verdictum.ai.demo.drafting.revise import revise, revise_in
from verdictum.ai.demo.drafting.writer import Writer
from verdictum.ai.demo.text import INDIA_PROFILE, legal_profile
from verdictum.ai.provider import DemoContext
from verdictum.ai.schemas.drafting import DraftSectionOutput
from verdictum.languages import missing_marker


# =========================================================================== entry point
def draft_section_in(
    ctx: DemoContext, section_info: Mapping[str, Any], template_info: Mapping[str, Any]
) -> DraftSectionOutput:
    """India-profile drafting: the dedicated composers for the s.138 complaint in English and Marathi, the
    generic composer otherwise, revise mode; everything written in the draft's output language."""
    language = str(ctx.extras.get("output_language") or template_info.get("language") or "en")
    key = str(section_info.get("key") or "")
    corpus = Corpus(ctx.passages, profile=INDIA_PROFILE)
    section = InSection(
        key=key,
        title=str(section_info.get("title") or key or "Section"),
        instructions=str(section_info.get("instructions") or ""),
        objective=str(template_info.get("objective")) if template_info.get("objective") else None,
        language=language,
        ctx=ctx,
        corpus=corpus,
        facts=InFacts(corpus, ctx.case),
    )
    writer = Writer(language=_in_text_language(language))
    if ctx.extras.get("mode") == "revise":
        revise_in(section, writer)
    else:
        composer = (
            IN_COMPOSERS.get((section.objective or "", key)) if language in IN_COMPOSER_LANGUAGES else None
        )
        (composer or generic_in)(section, writer)
    if not writer.paragraphs:
        text_language = _in_text_language(language)
        writer.add(
            missing_marker(text_language, _IN_NOTHING_FOUND[text_language].format(title=section.title))
        )
    return writer.output()


@register_structured(DraftSectionOutput)
def draft_section(ctx: DemoContext, instruction: str) -> DraftSectionOutput:
    """Demo output for one template section (generation or revision)."""
    raw_section = ctx.extras.get("section")
    raw_template = ctx.extras.get("template")
    section_info: Mapping[str, Any] = raw_section if isinstance(raw_section, Mapping) else {}
    template_info: Mapping[str, Any] = raw_template if isinstance(raw_template, Mapping) else {}
    if legal_profile(ctx) == INDIA_PROFILE:
        return draft_section_in(ctx, section_info, template_info)
    key = str(section_info.get("key") or "")
    corpus = Corpus(ctx.passages)
    section = Section(
        key=key,
        title=str(section_info.get("title") or key or "Szakasz"),
        instructions=str(section_info.get("instructions") or ""),
        objective=str(template_info.get("objective")) if template_info.get("objective") else None,
        ctx=ctx,
        corpus=corpus,
        facts=Facts(corpus, ctx.case),
    )
    writer = Writer()
    if ctx.extras.get("mode") == "revise":
        revise(section, writer)
    else:
        composer = COMPOSERS.get((section.objective, key)) or COMPOSERS.get((None, key)) or generic
        composer(section, writer)
    if not writer.paragraphs:
        writer.add(f"[[HIÁNYZÓ: a(z) „{section.title}” szakasz tartalma]]")
    return writer.output()


__all__ = [
    "COMPOSERS",
    "IN_COMPOSERS",
    "Corpus",
    "Facts",
    "InFacts",
    "article",
    "draft_section",
    "draft_section_in",
    "split_sentences",
    "split_sentences_in",
]

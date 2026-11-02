"""Demo generators for the guided analysis steps (FactsOutput / IssuesOutput / EvidenceOutput).

Offline and deterministic: the same passages always produce the same output. Every quote is a verbatim
substring of the passage it cites (so server-side verification behaves exactly as with the real model), and
gaps are flagged honestly instead of being papered over.

Two modes:

1. **Sample case.** When the passages contain the bundled fictional sample case of the firm's legal profile,
   the hand-authored outputs of that case are returned. There are two fixture sets (:data:`FIXTURE_SETS`),
   one per profile: the Hungarian case (``samples/``, ``fixtures/sample_case_*.json``, Hungarian prose) for
   Hungarian-profile firms and the Indian case (``samples/in``, ``fixtures/in_sample_case_*.json``, English
   prose) for India-profile firms; the other profile's sample documents get the generic heuristics. A set is
   recognised by verbatim signature sentences from its manifest (``*_documents.json``) when all its required
   documents are present. Fixtures store ``{doc, quote}`` pairs; the passage ref (``S#``) is resolved at
   runtime by locating the quote in that document's passages, so the output stays correct however the
   documents were chunked. A quote that no single passage contains (chunk boundary, passage not selected) is
   shortened to the longest verbatim prefix/suffix found in one passage, or dropped — never invented. An
   optional document that is missing (a scan without OCR) gets the open question of
   ``missing_optional_notes``.
2. **Generic heuristics** for any other documents: facts are sentences with dates, amounts and party
   markers; issues and evidence are conservative keyword-driven outlines that mark everything as
   preliminary/unverified and list what a lawyer must still examine. Hungarian-profile firms get the
   Hungarian heuristics (``generic_*``); India-profile firms (``extras["legal_profile"] == "in"``) get
   ``generic_*_in``: English prose, ``dd.mm.yyyy`` / English / Hindi / Marathi dates, rupee amounts with
   lakh grouping, Indian party roles and issue outlines whose legal bases are all "(to be verified)".

Lawyer guidance is used where a keyword generator honestly can: the issues step moves the issues whose title
or description contains a guidance keyword to the front and says which keywords it used. The other steps say
that the guidance was recorded but not processed.

The package registers the three generators below and re-exports the names its callers and tests use. Its
modules (names with a leading underscore are shared only between them):

* :mod:`~verdictum.ai.demo.analysis.fixtures`: the fixture files, their schema and loading;
* :mod:`~verdictum.ai.demo.analysis.samples`: sample case recognition and the sample-case outputs;
* :mod:`~verdictum.ai.demo.analysis.heuristics_hu` and :mod:`~verdictum.ai.demo.analysis.heuristics_in`: the
  generic heuristics of the Hungarian and the India profile;
* :mod:`~verdictum.ai.demo.analysis.guidance`: the notes the generators add and the lawyer's guidance;
* :mod:`~verdictum.ai.demo.analysis.common`: passages per document, sentences and limits shared by the others.

The text helpers (sentence splitting, verbatim matching, India keyword terms) live in
:mod:`verdictum.ai.demo.text`, shared with :mod:`verdictum.ai.demo.qa` and :mod:`verdictum.ai.demo.drafting`.
``sentence_spans(text, profile="in")`` also ends a sentence at the danda and knows English and Devanagari
abbreviations; the Hungarian split is unchanged.
"""

from __future__ import annotations

import logging

from verdictum.ai.demo import register_structured
from verdictum.ai.demo.analysis.common import (
    MAX_QUOTE_CHARS,
    DocumentPassages,
    SentenceRef,
    group_by_document,
    iter_sentences,
    locate_quote,
)
from verdictum.ai.demo.analysis.fixtures import (
    FIXTURE_SETS,
    INVOICE_NOT_PROCESSED_NOTE,
    SampleFixtures,
    fixture_sources_by_document,
    load_sample_fixtures,
)
from verdictum.ai.demo.analysis.guidance import (
    DEMO_GUIDANCE_NOTE,
    DEMO_GUIDANCE_UNMATCHED_NOTE,
    MISSING_PASSAGE_GAP,
    NOTE_TEXTS,
    TRUNCATION_NOTE,
    NoteTexts,
    guidance_keywords,
    rank_by_guidance,
)
from verdictum.ai.demo.analysis.heuristics_hu import generic_evidence, generic_facts, generic_issues
from verdictum.ai.demo.analysis.heuristics_in import generic_evidence_in, generic_facts_in, generic_issues_in
from verdictum.ai.demo.analysis.samples import (
    SampleCaseMatch,
    missing_optional_notes,
    recognize_sample_case,
    sample_evidence,
    sample_facts,
    sample_issues,
)
from verdictum.ai.demo.text import (
    DEVA_DIGITS,
    IN_STOPWORDS,
    INDIA_PROFILE,
    TERM_GLOSSARY,
    cluster_prefix,
    find_verbatim,
    legal_profile,
    sentence_spans,
    shorten,
    split_sentences,
    term_counts,
    term_key,
    term_keys,
    window_span,
)
from verdictum.ai.provider import DemoContext
from verdictum.ai.schemas.analysis import EvidenceOutput, FactsOutput, IssuesOutput

logger = logging.getLogger("verdictum.ai.demo.analysis")


# =========================================================================== registered generators
def _sample_match(ctx: DemoContext) -> SampleCaseMatch | None:
    match = recognize_sample_case(ctx.passages, legal_profile(ctx))
    if match is not None:
        logger.info(
            "ai.demo.sample_case_recognized",
            extra={"documents": len(match.by_filename), "set": match.fixtures.fixture_set},
        )
    return match


def _log_dropped(match: SampleCaseMatch, step: str) -> None:
    if match.dropped_sources:
        logger.info(
            "ai.demo.sample_sources_unresolved", extra={"step": step, "dropped": match.dropped_sources}
        )


@register_structured(FactsOutput)
def generate_facts(ctx: DemoContext, instruction: str) -> FactsOutput:
    match = _sample_match(ctx)
    if match is None:
        return generic_facts_in(ctx) if legal_profile(ctx) == INDIA_PROFILE else generic_facts(ctx)
    output = sample_facts(match, ctx)
    _log_dropped(match, "facts")
    return output


@register_structured(IssuesOutput)
def generate_issues(ctx: DemoContext, instruction: str) -> IssuesOutput:
    match = _sample_match(ctx)
    if match is None:
        return generic_issues_in(ctx) if legal_profile(ctx) == INDIA_PROFILE else generic_issues(ctx)
    output = sample_issues(match, ctx)
    _log_dropped(match, "issues")
    return output


@register_structured(EvidenceOutput)
def generate_evidence(ctx: DemoContext, instruction: str) -> EvidenceOutput:
    match = _sample_match(ctx)
    if match is None:
        return generic_evidence_in(ctx) if legal_profile(ctx) == INDIA_PROFILE else generic_evidence(ctx)
    output = sample_evidence(match, ctx)
    _log_dropped(match, "evidence")
    return output


__all__ = [
    "DEMO_GUIDANCE_NOTE",
    "DEMO_GUIDANCE_UNMATCHED_NOTE",
    "DEVA_DIGITS",
    "FIXTURE_SETS",
    "INDIA_PROFILE",
    "INVOICE_NOT_PROCESSED_NOTE",
    "IN_STOPWORDS",
    "MAX_QUOTE_CHARS",
    "MISSING_PASSAGE_GAP",
    "NOTE_TEXTS",
    "TERM_GLOSSARY",
    "TRUNCATION_NOTE",
    "DocumentPassages",
    "NoteTexts",
    "SampleCaseMatch",
    "SampleFixtures",
    "SentenceRef",
    "cluster_prefix",
    "find_verbatim",
    "fixture_sources_by_document",
    "generate_evidence",
    "generate_facts",
    "generate_issues",
    "generic_evidence",
    "generic_evidence_in",
    "generic_facts",
    "generic_facts_in",
    "generic_issues",
    "generic_issues_in",
    "group_by_document",
    "guidance_keywords",
    "iter_sentences",
    "legal_profile",
    "load_sample_fixtures",
    "locate_quote",
    "missing_optional_notes",
    "rank_by_guidance",
    "recognize_sample_case",
    "sample_evidence",
    "sample_facts",
    "sample_issues",
    "sentence_spans",
    "shorten",
    "split_sentences",
    "term_counts",
    "term_key",
    "term_keys",
    "window_span",
]

# ADR 0005: Grounding through structured outputs and server-side quote verification; native citations for Q&A

- **Status:** Accepted
- **Date:** 2026-10-17
- **Amended:** 2026-10-20, Devanagari folding, Hindi and Marathi negations, Indian digit grouping,
  [ADR 0015](0015-legal-profiles-and-per-document-content-language.md)
  ([amendment](#amendment-2026-10-20-adr-0015))

## Context

The client's central requirement is AI output that a lawyer can trust **because it can be checked**: every fact
in an analysis or a draft must point to the passage it comes from. The main failure mode of language models in
legal work is plausible but unsupported text, including quotes that do not exist or that differ in one digit or
one negation ("nem") from the original.

Two Claude API features help, but they cannot be combined in one request:

- **structured outputs** (`output_config.format` with a JSON schema) give schema-valid JSON;
- **citations** on document content blocks give API-native references to the exact blocks used.

Requesting both in one call is rejected by the API. Analysis and drafting need structured output (items,
categories, paragraphs, review flags); question answering is free text.

## Decision

**Analysis and drafting: structured outputs plus server-side verification**

1. The model receives the selected passages in an XML bundle with **request-local refs** (`D1`, `S12`,
   `backend/verdictum/ai/context.py`). All text and attributes are XML-escaped and stripped of control and
   bidirectional characters, so a document cannot forge bundle structure. Database ids never reach the model.
2. Output schemas (`backend/verdictum/ai/schemas/`) give every factual item `sources: [{ref, quote}]`; the
   field descriptions instruct the model to copy the shortest verbatim excerpt (at most 300 characters) and
   never to invent a ref or a quote. The schema is produced with the
   SDK's `anthropic.transform_schema` and sent through `messages.create` with `output_config.format`. The
   provider checks `stop_reason` **before** validating, so truncation and refusals are detected and still billed
   (`messages.parse` would raise a bare validation error and lose the usage).
3. `backend/verdictum/ai/verification.py` checks every source against the text of the passage its ref points to:
   - unknown ref → unverified;
   - after normalisation (HTML entities unescaped, NFKC, soft hyphens and invisible characters removed, quotes
     and dashes unified, hyphenation across line breaks joined, whitespace collapsed, case folded; accents
     preserved, so `ő` never matches `o`) the quote is a substring → verified;
   - quotes shorter than 12 normalised characters must match exactly; longer than 1,000 must match exactly;
   - otherwise a fuzzy match (`rapidfuzz` `partial_ratio` ≥ 90) tolerates OCR noise **only if** the matched
     region contains every number of the quote (digit-group separators ignored) and the same number of
     negation words (Hungarian and English);
   - a quote longer than its passage is compared with the full ratio, so "real sentence + invented tail" fails.
4. Each item gets `support`: `supported` (at least one source verified), `unverified` (sources given, none
   verified) or `no_source`; a model-supplied `support` value is discarded and recomputed. Each result gets
   `review` counts. Later analysis steps receive earlier results with **only verified quotes** kept.
5. The UI shows a support badge per item and opens the exact passage with the quote highlighted; the DOCX export
   lists sources and highlights flagged paragraphs with a Word comment.

**Question answering: API-native citations**

1. `backend/verdictum/services/qa.py` groups the selected passages per document into citation documents, one
   content block per passage, with citations enabled.
2. Returned `content_block_location` citations are mapped back to chunk ids through a `CitationIndex`;
   citations outside the request are dropped and logged (indexes only).
3. The stored `has_uncited_content` flag marks answers in which an uncited answer block contains a
   factual-looking sentence (digits, dates, amounts, or longer than 60 characters); the UI asks for review.

## Consequences

**Easier**

- Fabricated or altered quotes are caught deterministically, without a second model call.
- Lawyers review faster: one click from a statement to its passage.
- Every analysis run and draft stores model and prompt version, so results are traceable.

**Harder**

- Verification proves that the quoted text **exists** in the cited passage, not that it **supports** the
  statement. That judgement stays with the lawyer, which is why flags and the review notice exist.
- A correct quote from a very noisy OCR page can fail the guards and show as unverified (a false alarm, never a
  false assurance).
- Quotes cost output tokens.
- Two grounding mechanisms (sources and citations) must be maintained and rendered.

## Alternatives considered

- **Free text with post-hoc citation matching.** Weak: the model does not commit to a source, and matching is
  ambiguous.
- **Citations for everything.** Loses schema-valid structure for analysis items and draft paragraphs.
- **Tool use to obtain structure.** Unnecessary with structured outputs, and tools widen the prompt-injection
  surface.
- **A second model as judge** ("does this quote support this claim?"). Non-deterministic and doubles cost; may
  be added later as an optional review aid on top of deterministic verification, not instead of it.

## Revisit when

- The API allows citations together with structured outputs: one mechanism could then serve all features.
- Evaluation with real cases shows too many false "unverified" flags on scanned documents: tune normalisation
  or thresholds with that data.

## Amendment (2026-10-20, ADR 0015)

This section records a later change to step 3 of the analysis and drafting decision
([ADR 0015](0015-legal-profiles-and-per-document-content-language.md), decision 6); the rest of the record is
unchanged. Hungarian and English text contains none of the folded characters, so its results are unchanged.

- **Script-scoped folding.** Normalisation also folds Devanagari spelling variants that look the same to a
  reader, on both sides (`text.scripts.fold_match`): every decimal digit to its ASCII digit, the nukta removed,
  chandrabindu to anusvara, the nukta letters to their base letters. Stored text is never folded. Words are
  `WORD_RE` tokens, so a Devanagari word stays whole.
- **Numbers.** Grouping commas are ignored like the other digit-group separators, in the Indian (`4,50,000`) and
  the Western (`450,000`) form, on both sides of the comparison.
- **Negations.** Hindi and Marathi negation words (`text.lexicon`, awaiting a native speaker's review) count like
  `nem` and `not`. A negating-prefix guard also fails a fuzzy match in which a Devanagari word of the quote stands
  in the matched region with a negating prefix, or the other way round (`वैध`/`अवैध`, `उचित`/`अनुचित`,
  `दोषी`/`निर्दोष`).

## References

- `backend/verdictum/ai/context.py`, `ai/verification.py`, `ai/anthropic_provider.py`, `ai/schemas/`,
  `backend/verdictum/services/analysis.py`, `services/qa.py`, `services/drafting.py`,
  `services/docx_export.py`
- Frontend: `frontend/src/components/SupportBadge.tsx`, `frontend/src/components/SourceDrawer.tsx`
- Tests: `backend/tests/test_ai_verification.py`, `test_ai_context.py`, `test_qa_citations.py`,
  `test_ai_anthropic_provider.py`
- [ai-pipeline.md](../ai-pipeline.md), [prompts.md](../prompts.md)

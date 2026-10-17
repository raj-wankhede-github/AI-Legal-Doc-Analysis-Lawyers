# ADR 0006: Full-context-first passage selection without embeddings in v1

- **Status:** Accepted
- **Date:** 2026-10-17

## Context

Every AI call works on the documents of **one case**. A typical Hungarian commercial or employment matter for a
small firm consists of a contract, correspondence, invoices, minutes and pleadings: tens to a few hundred pages.
The default model accepts a very large context, and Verdictum budgets 150,000 estimated tokens of passages per
call (`VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`). At the conservative estimate of three characters per token that is
about 450,000 characters, or roughly 150 dense pages; larger case files are truncated as described below.

Retrieval-augmented generation (RAG) with embeddings is the common default for "chat with documents". For legal
analysis it has a specific weakness: a passage that is not retrieved is invisible to the model, so a
contradiction or a missing piece of evidence can go unnoticed, and the user cannot tell. Embeddings would also
add an embedding model (another sub-processor that receives privileged text, or a model to host), a vector
store to keep in sync and tenant-isolate, and uncertain quality on Hungarian legal language.

## Decision

`select_passages` in `backend/verdictum/ai/context.py`:

1. Load all chunks of the case's **ready** documents, in upload, page and chunk order, with a tenant filter as
   defence in depth.
2. Estimate tokens conservatively (`ceil(characters / 3)`, because Hungarian is token-dense) plus a small
   markup overhead per document and passage.
3. **If everything fits the budget, send everything.** This is the expected case.
4. Otherwise keep each document's first passage (while it fits), rank the remaining passages by lexical overlap
   with focus terms (six-character prefix stems, Hungarian and English stopwords removed), add them while they
   fit, restore document order, and set `truncated`.
5. Truncation is never silent: the prompt receives a context note ("only N of M passages…"), and analysis runs,
   Q&A answers and draft versions store `context_info` (`included_passages`, `total_passages`, `truncated`; analysis
   runs and answers also `estimated_tokens`), which the UI shows.

Focus terms come from the task: each analysis step has its own Hungarian keywords (for example `kötbér`,
`késedelem`, `beszámítás` for legal issues) plus the lawyer's guidance; Q&A uses the question; drafting uses the
section title and instructions.

The rendered bundle is **deterministic** for a given selection, so it can be cached: the system prompt and the
bundle carry `cache_control` and come before the step instruction. Drafting reuses one selection for all
sections when the case fits, so from the second AI section on, a section call can read the bundle from the cache
(as long as it starts within the 5-minute cache lifetime of the previous call). With the default model,
cache reads are priced at $0.20 per million tokens against $4.00 for uncached input
(`backend/verdictum/ai/pricing.py`).

## Consequences

**Easier**

- Maximum recall for typical cases: the model sees every passage, including the inconvenient ones.
- No embedding model, vector store or re-indexing job; nothing extra to secure, back up or tenant-isolate.
- Deterministic and unit-testable selection; the same input always yields the same bundle.
- Prompt caching makes repeated calls on the same case (three analysis steps, many draft sections, follow-up
  questions) much cheaper.

**Harder**

- Input cost per call grows with case size (mitigated by caching within the cache lifetime).
- For cases larger than the budget, lexical ranking can miss a relevant passage that shares no words with the
  focus terms (synonyms, paraphrases). The user is told, but recall is lower.
- Token estimation is approximate; it errs on the side of sending less.

## Alternatives considered

- **Embeddings and a vector database (top-k RAG).** Better for very large corpora; worse recall guarantees for
  one case, and new infrastructure and data flows. Rejected for v1.
- **`pgvector` inside PostgreSQL.** The most likely next step, because RLS and backups would still apply; not
  needed while cases fit.
- **PostgreSQL full-text ranking for selection.** Rejected for selection because it depends on the database
  dialect and the `hungarian` text-search configuration; the search endpoint still uses it.
- **Per-document summarisation (map-reduce).** Loses verbatim text, which quote verification needs.

## Revisit when

- `context_info.truncated` is common in real use, or firms routinely upload case files of thousands of pages.
- Cross-case features (a firm knowledge base, precedent search) are planned.
- Cost per analysis step becomes a concern despite caching.

## References

- `backend/verdictum/ai/context.py` (`select_passages`, `render_bundle`, `context_note`),
  `backend/verdictum/services/analysis.py` (`STEP_SPECS` focus terms), `backend/verdictum/services/drafting.py`
  (`_Run.selection_for`), `backend/verdictum/ai/pricing.py`
- Tests: `backend/tests/test_ai_context.py`
- [ai-pipeline.md](../ai-pipeline.md)

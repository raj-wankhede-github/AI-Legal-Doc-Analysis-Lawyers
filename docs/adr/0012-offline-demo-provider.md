# ADR 0012: Offline, deterministic demo provider

- **Status:** Accepted
- **Date:** 2026-10-17
- **Amended:** 2026-10-20, installable default templates and an India sample case,
  [ADR 0015](0015-legal-profiles-and-per-document-content-language.md)
  ([amendment](#amendment-2026-10-20-adr-0015)); 2026-10-27, demo fixes from the UI test campaign
  ([amendment](#amendment-2026-10-27-demo-fixes-from-the-ui-test-campaign))

## Context

Several audiences need the whole product to work without a Claude API key:

- **developers**, who should be able to run the full workflow locally, offline and for free;
- **automated tests**, which must be deterministic and must never touch the network or send document text
  anywhere;
- **the client and other evaluators**, who want to click through the finished product before any data
  processing agreement with a model provider exists.

A plain mock that returns fixed text would not exercise the most important part of the pipeline: grounding.
If demo output contained quotes that are not in the documents, verification would flag everything and the demo
would be meaningless; if verification were bypassed in demo mode, demo and production would diverge.

## Decision

`VERDICTUM_LLM_PROVIDER=demo` (the default) selects `DemoProvider` (`backend/verdictum/ai/demo/__init__.py`),
which implements the same `LLMProvider` protocol as the real provider ([ADR 0011](0011-claude-provider-abstraction-bedrock-eu.md)):

- Generators are registered per output schema (`@register_structured(FactsOutput)`, …) and for Q&A
  (`@register_qa`). They receive a `DemoContext` with **the same passages the real model would see**, plus case
  metadata and step-specific extras. Real providers ignore this hint.
- Generators must emit **verbatim quotes** from those passages, so server-side verification runs unchanged and
  behaves exactly as in production. The drafting generator even checks each quote with the production matcher
  before emitting it.
- Output is round-tripped through JSON and validated against the same Pydantic schema as real responses; Q&A
  citations must lie inside the request.
- How each generator works:
  1. **Guided analysis, sample case.** When the passages contain the required fictional sample documents in
     `samples/` (recognised by signature sentences taken verbatim from `samples/manifest.json` and stored in
     `backend/verdictum/ai/demo/fixtures/sample_case_documents.json`), the hand-authored
     Hungarian outputs in `backend/verdictum/ai/demo/fixtures/sample_case_{facts,issues,evidence}.json` are
     returned, with refs resolved at runtime by locating each quote in the passages (a quote that no single
     passage contains is shortened or dropped, never invented).
  2. **Guided analysis, any other documents:** generic heuristics. Facts are sentences with dates, amounts and
     party markers; issues and evidence are conservative keyword-driven outlines marked as preliminary.
  3. **Q&A** (any documents): keyword overlap between the question and each passage; the best passages (up to
     three) are cited, or the answer says plainly that nothing matched.
  4. **Drafting** (any documents): Hungarian pattern extraction over the passages, with dedicated composers
     keyed by template objective and section key (`COMPOSERS` in `backend/verdictum/ai/demo/drafting/hu.py`:
     payment demand, statement of claim, written defence, legal opinion) and a generic composer for every
     other section; data the documents lack becomes a `[[HIÁNYZÓ: …]]` marker.
- Usage is reported as provider `demo`, model `demo-offline`, zero tokens and zero cost. The vision OCR fallback
  was never used in demo mode; since 2026-11-12 the demo provider simulates it behind the same switches, with a
  fixed text per content language marked as demo output (`ai/demo/vision.py`,
  [FU-30](../follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)), so test stacks can show the firm's
  switch and the vision badge without a paid call.
- `GET /api/meta` reports `demo_mode: true` and the application shell shows a **demo mode** badge
  (`frontend/src/layout/AppLayout.tsx`), so nobody mistakes demo output for model output.

## Consequences

**Easier**

- Development, CI and demos run with no API key, no network and no cost.
- Every AI feature, including verification, review flags, DOCX sources and cost screens, can be shown end to end.
- Tests are deterministic; the same input always gives the same output.

**Harder**

- **Demo output says nothing about real model quality.** All AI behaviour in this build was exercised through
  the demo provider and fake SDK clients; an evaluation with the real model is still outstanding
  ([architecture.md §12](../architecture.md#12-risks-and-technical-debt)).
- The generators are a sizeable amount of code (analysis, Q&A and drafting) that must follow schema changes.
- The sample-case fixtures are tied to the sample documents; changing those documents means updating fixtures
  (guarded by `backend/tests/test_demo_sample_fixtures.py`).
- A production deployment that forgets to set `VERDICTUM_LLM_PROVIDER` runs in demo mode; startup does not block
  this, but the UI badge makes it visible.
- The default templates that the dedicated drafting composers are written for
  (`backend/verdictum/services/template_library.py`) cannot be installed by any command yet, so a fresh firm
  gets the generic composer until it creates templates with the same objective and section keys
  ([architecture.md §12](../architecture.md#12-risks-and-technical-debt)). Status note, 2026-10-19: the demo
  seed (`python -m verdictum.seed`) now installs them, but only for its fictional demo firms.

## Alternatives considered

- **Recorded API responses (cassettes).** Realistic, but requires a key to record, breaks whenever prompts or
  passages change, and cannot cover arbitrary uploaded documents in a live demo.
- **Per-test mocks only.** Sufficient for unit tests, but gives no usable product for local development or demos.
- **Requiring an API key for every environment.** Adds cost and a data flow before the client has agreed to one,
  and makes CI depend on an external service.

## Revisit when

- An evaluation set with real model outputs exists: keep the demo provider for development and tests, and add a
  separate evaluation harness against the real provider.
- Demo generators become expensive to maintain relative to their value; the generic mode could be simplified.

## Amendment (2026-10-20, ADR 0015)

This section records later changes ([ADR 0015](0015-legal-profiles-and-per-document-content-language.md)); the
rest of the record is unchanged. The last "Harder" bullet above, which says that no command can install the
default templates, is no longer true.

- **Default templates can be installed.** Since 2026-10-20 three entry points install the missing default
  categories and templates of the firm's legal profile (`services/legal_profiles.install_profile_defaults`):
  `create-admin --install-defaults`, `POST /api/admin/settings/install-defaults` and every legal-profile switch in
  `PATCH /api/admin/settings`. The install is idempotent: categories are matched by kind and key, templates by
  name, and nothing that exists is rewritten or deleted. It is audited as `firm.defaults_installed` (with
  `via: "cli"` from the command line and `via: "seed"` from the India demo seed); a profile switch records what it
  installed in `firm.legal_profile_changed`. A Hungarian-profile firm thus gets the four default templates the
  dedicated drafting composers are written for. A firm created without `--install-defaults` still starts empty.
- **An India sample case.** The generators read the firm's legal profile and the output language from the demo
  hint. For India-profile firms the demo provider recognises the India sample case (`samples/in`,
  `backend/verdictum/ai/demo/fixtures/in_sample_case_*.json`, English prose), writes Q&A and drafts in English,
  Hindi or Marathi, has dedicated composers for the sections of the cheque-dishonour complaint in English and
  Marathi (`IN_COMPOSERS` in `drafting/india.py`) and marks missing data as `[[MISSING: …]]`. A sample case is
  recognised only for firms of its own profile; the other profile's sample documents get the generic heuristics.
- **Hungarian output pinned.** The Hungarian demo output is unchanged and pinned by golden snapshots in
  `backend/tests/golden/` (`hu_demo_analysis.json`, `hu_demo_qa.json`, `hu_demo_drafts.json`).

## Amendment (2026-10-27): demo fixes from the UI test campaign

This section records changes made after a UI test campaign; the amendment above stays as written, and the golden
snapshots of the Hungarian demo output still match.

- **Language of India demo analyses.** The demo writes the analyses of India-profile firms in English whatever the
  case language (design D15; only the quotes keep their script), while its Q&A answers and drafts follow the case or
  template language. This was the behaviour before; the README and `workflows.md` now say so, and
  `test_demo_analysis.py` checks both the behaviour and that statement.
- **English questions in a Hungarian firm.** The English interface offers English example questions. For
  Hungarian-profile firms the demo Q&A maps English question words to the Hungarian words of the sample case
  (`HU_QUESTION_GLOSSARY` in `ai/demo/qa.py`; it matches words, it does not translate), so those questions get
  cited answers. Hungarian questions contain none of these words, so their answers are unchanged.
- **Generic India drafting composer.** It writes page labels in the draft language (*पृष्ठ 1* in a Hindi draft)
  and does not quote a passage again that an earlier section of the draft already quotes.

## References

- `backend/verdictum/ai/demo/` (`__init__.py`, `analysis/`, `qa.py`, `drafting/`, `text.py`, `fixtures/`), `samples/`
- `backend/verdictum/api/users.py` (`/api/meta`), `frontend/src/layout/AppLayout.tsx`
- Tests: `backend/tests/test_ai_demo.py`, `test_demo_analysis.py`, `test_demo_qa.py`, `test_drafts_demo.py`,
  `test_demo_sample_fixtures.py`
- [ai-pipeline.md](../ai-pipeline.md), [development.md](../development.md)

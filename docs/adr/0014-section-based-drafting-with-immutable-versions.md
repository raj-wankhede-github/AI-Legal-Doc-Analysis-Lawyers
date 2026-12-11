# ADR 0014: Section-based drafting with immutable versions and optimistic concurrency

- **Status:** Accepted
- **Date:** 2026-10-17
- **Amended:** 2026-10-20, draft language and `[[MISSING: …]]` markers,
  [ADR 0015](0015-legal-profiles-and-per-document-content-language.md)
  ([amendment](#amendment-2026-10-20-adr-0015))

## Context

Drafting is where lawyers spend the most time and where losing work is least acceptable. The client needs:

- drafts that follow the **firm's own templates** (for example a payment demand, a statement of claim, a written
  defence), with firm-controlled boilerplate that the model must not rewrite;
- **iterative refinement**: the lawyer reads a draft, gives feedback on specific parts, edits text by hand, and
  repeats;
- **traceability**: which version came from the model, which from a person, with which feedback, prompt and
  template version;
- the same **grounding** as analysis ([ADR 0005](0005-grounding-structured-outputs-quote-verification-citations.md)):
  every factual statement sourced, every missing datum visibly marked.

Generating a whole multi-page document in one model call makes outputs long (truncation risk), revisions
expensive (everything is regenerated) and failures all-or-nothing.

## Decision

**Templates are ordered sections** (`backend/verdictum/services/templates.py`):

- `fixed` sections hold firm boilerplate and may use only the allowlisted placeholders `{{case.title}}`,
  `{{case.reference_no}}`, `{{case.client_name}}`, `{{case.opposing_party}}`, `{{today}}` and `{{firm.name}}`.
  Rendering is single-pass string replacement: no template engine, no attribute lookup, no evaluation; anything
  else that looks like a placeholder stays literal and the paragraph is flagged.
- `ai` sections carry instructions for the model and a `required` flag.
- Templates are firm-scoped and versioned; a draft records the template version it was generated from.

**Generation is one model call per AI section** (`backend/verdictum/services/drafting.py`, job `draft.generate`):

- Each call returns `DraftSectionOutput` (paragraphs with `{ref, quote}` sources, review notes, missing
  information); sources are verified server-side; paragraphs with unverified or no sources, or with
  `[[HIÁNYZÓ: …]]` markers, are flagged for review.
- Previous sections (up to 40,000 characters) and the latest succeeded analysis result of each step (without
  sources, capped at 30,000 characters) are passed as context for coherence.
- Progress (`done` of `total`) and partial results are committed after each section; a retried job resumes after
  the last completed section. An optional section (`required: false`) whose call is refused, truncated or
  returns unusable output becomes one flagged `[[HIÁNYZÓ: …]]` paragraph instead of failing the draft; a
  temporary outage or a configuration error still retries or fails the job.

**Versions are immutable** (`draft_versions`):

- Sources: `ai_generate`, `ai_revise`, `manual_edit`. Content is JSON (sections → paragraphs with stable ids,
  sources, flags) plus generation metadata (model, prompt version, template version, context coverage).
- `drafts.current_version_no` advances only through a **compare-and-swap** (`_store_version`): the update
  succeeds only if the current version is still the one the change was based on.
- **Revision** (`draft.revise`) regenerates only the selected AI sections (all AI sections if none are selected)
  with the lawyer's feedback and copies every other section verbatim. The base version is fixed when the
  revision is requested; if a newer version appears meanwhile, the job fails with `version_conflict` instead of
  overwriting it.
- **Manual edits** (`POST /api/drafts/{draft_id}/versions`) send changed paragraphs against a `base_version_no`;
  a stale base answers `409 version_conflict`, and edits are refused while a generation or revision runs
  (`409 generation_in_progress`). Lawyers can also mark paragraphs as reviewed or flag them; a paragraph that
  still contains a `[[HIÁNYZÓ: …]]` marker stays flagged.
- Status: `draft` → `in_review` → `final`. Editors move between `draft` and `in_review`; only a case owner can
  finalise or reopen a final draft; final drafts cannot be revised or edited.
- Any version can be exported as DOCX; the UI shows a diff between versions.

## Consequences

**Easier**

- No lawyer's work is ever overwritten; every state of the document can be inspected, compared and exported.
- Bounded model calls: each section's output fits comfortably within `VERDICTUM_AI_MAX_OUTPUT_TOKENS`, and a
  failure costs one section, not the document.
- Cheaper revisions: only targeted sections are regenerated, and the passage bundle is read from the prompt
  cache across sections.
- Firm boilerplate stays exactly as the firm wrote it.
- Each version records how it was produced (model, prompt and template versions), which supports quality
  reviews and complaints handling.

**Harder**

- More model calls than a one-shot document (one per AI section); mitigated by caching.
- Cross-section coherence depends on the context passed between sections and on the templates' instructions.
- Editing is paragraph-level plain text, not rich text; formatting comes from the DOCX export.
- No simultaneous co-editing: concurrent edits are detected and rejected, not merged.

## Alternatives considered

- **One model call for the whole document.** Simpler, but long outputs risk truncation, revisions regenerate
  everything and partial failures lose all work.
- **A general template engine (for example Jinja2) for fixed text.** Rejected: firm-editable templates with an
  expression language are a server-side template injection risk; the allowlist covers the real needs.
- **A rich-text collaborative editor (CRDT or operational transforms).** Valuable for team drafting, but a large
  investment and a different content model; out of scope for v1.
- **Letting the model produce DOCX directly.** Loses control over layout, review markers and source lists, and
  makes verification impossible.

## Revisit when

- Firms want simultaneous editing by several lawyers.
- Templates need conditional sections or computed values (for example interest calculations): add explicit,
  typed features rather than a general expression language.
- Evaluation shows cross-section inconsistencies: add a final consistency-check pass that flags, but does not
  rewrite, paragraphs.

## Amendment (2026-10-20, ADR 0015)

This section records later changes ([ADR 0015](0015-legal-profiles-and-per-document-content-language.md),
decision 9); the rest of the record is unchanged. Hungarian-profile firms draft exactly as before.

- **Draft language.** India-profile firms use the `_in` prompts and draft in the template's language when the
  profile allows it, else in the case language (`languages.output_language_for`). The language is recorded in the
  version's generation metadata (`content.generation.output_language`, only for non-Hungarian drafts). Fixed
  sections are rendered in the template's language, and `{{today}}` is the firm's local date in its profile's time
  zone (`Europe/Budapest` or `Asia/Kolkata`). The placeholder allowlist is unchanged.
- **Missing-data markers per language.** Outside Hungarian the marker is `[[MISSING: …]]`; a marker the model
  writes with a Devanagari keyword is stored in that form (`normalize_missing_markers`). What this record says about
  `[[HIÁNYZÓ: …]]` applies to both forms: a paragraph with a marker is flagged and stays flagged while it still
  contains one, and a failed optional section becomes one flagged marker paragraph in the draft language.
- **Starter templates.** Templates carry an `is_starter` flag. The nine India starter templates (statutory
  references marked "verify") are installed with the profile's defaults (amendment of
  [ADR 0012](0012-offline-demo-provider.md#amendment-2026-10-20-adr-0015)).

## Amendment (2026-12-11, court papers of a DRT practice)

- **Placeholders.** The allowlist grows from six to 18: the court details of the case (`{{case.court_name}}`,
  `{{case.court_case_number}}`, `{{case.cnr_number}}`, `{{case.judge_name}}`, `{{case.filing_date}}`,
  `{{case.opposing_advocate}}`) and the details of the user who generates the draft (`{{advocate.name}}`,
  `{{advocate.designation}}`, `{{advocate.enrolment_no}}`, `{{advocate.phone}}`, `{{advocate.email}}`,
  `{{advocate.office_address}}`; `users.advocate_profile`, migration `0012`). Rendering stays single-pass
  replacement from the allowlist; an empty value becomes a missing-data marker as before.
- **Starter templates.** The India profile installs 25: the nine above and sixteen English court papers for the
  Debts Recovery Tribunal (`backend/verdictum/legal_content/in_drt_templates.py`), installed with the profile's
  defaults like the others.

## References

- `backend/verdictum/services/drafting.py`, `services/templates.py`, `services/template_library.py`,
  `services/docx_export.py`, `backend/verdictum/api/drafts.py`, `backend/verdictum/ai/schemas/drafting.py`,
  `backend/verdictum/ai/prompts/draft_section.md`, `draft_revise.md`
- Frontend: `frontend/src/features/drafts/`
- Tests: `backend/tests/test_drafts_jobs.py`, `test_drafts_lifecycle.py`, `test_drafts_api.py`,
  `test_drafts_helpers.py`, `test_templates_render.py`, `test_docx_export.py`
- [workflows.md](../workflows.md), [data-model.md](../data-model.md)

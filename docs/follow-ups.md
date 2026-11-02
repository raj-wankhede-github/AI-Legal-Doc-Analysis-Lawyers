# Follow-ups

This file lists follow-up work that came out of finished work: features and improvements that were proposed, or
found in a review or a test, but not built yet, and small clean-ups that were left for later. Each entry has a
stable id, so it can be referred to from other documents, pull requests and cards.

What goes where:

- **Here:** a follow-up of work that is already merged: something the product should do better, a missing
  safeguard, a cost saving that needs code, or a clean-up. Nothing in it gives users a wrong result today.
- **[open-bugs.md](open-bugs.md):** a concrete wrong result (something reads, shows or computes the wrong thing)
  whose fix was deferred.
- **[testing.md §13](testing.md#13-gaps-and-next-steps):** what is not tested or not measured yet. A test problem
  that also needs work is listed here as well.
- **The roadmap** ([../README.md](../README.md#status-and-roadmap),
  [requirements-traceability.md §10](requirements-traceability.md#10-not-yet-implemented-consolidated-list)):
  larger planned features of the product scope (e-mail, password reset, SSO, streaming, ...).
- **[security.md](security.md#known-gaps-and-residual-risks):** security gaps and residual risks.

## How to add an entry

1. Take the next free id: `FU-` and the next number. Ids are never reused or renumbered.
2. Add a section `### FU-n: <short title>` under "Open" with the fields below, each checked against the code.
3. Link the entry from the places that describe the gap, and list those places under "Where it is referenced".
4. When it is done, set the status to *Done (date, pull request)*, say how it was checked, and move the section to
   "Done". Keep the section, so that links and ids stay valid. A follow-up that is dropped gets *Dropped (date, who
   decided, why)* and moves to "Done" too.

Fields of an entry:

- **Status:** *Open*, *Done* or *Dropped*.
- **Raised:** the date, and in which work it came up.
- **Area:** the part of the product.
- **Priority:** *High* (needed before the related feature is used in earnest), *Medium* (users or administrators
  notice it; worth doing soon) or *Low* (cost, code or test hygiene; nobody is blocked).
- **Today:** what happens now, checked against the code.
- **Why it matters.**
- **Proposal:** what to build, and the files it touches.
- **Size:** *Small* (about a day), *Medium* (a few days) or *Large* (a week or more), a rough guess.
- **How to check it once done.**
- **Where it is referenced:** the files and documents that link to the entry.

## Open

FU-1 to FU-10 came up on 2026-10-28 in the work on the AI model and effort per feature, the separate revision and
OCR efforts, the 1-hour Q&A cache and the price fixes (pull requests #27 to #31): in the code review, the browser
test in Docker, the completeness check, and the cost analysis before it. FU-11 came from full frontend test runs.
FU-12 to FU-16 came up on 2026-10-30 in a review of the code structure with a knowledge graph of the repository
(graphify): module size, import cycles and weakly connected groups of code. They change no behaviour.

### FU-3: Check Sonnet 5.5 and Haiku 5.5 per feature before a firm moves off Opus 5.5

- **Status:** Open.
- **Raised:** 2026-10-28, cost analysis for the model choice per feature.
- **Area:** AI quality; the firm administrator's model setting.
- **Priority:** High before any firm is advised to use the cheaper models; nothing changes while every firm stays
  on the deployment default (Opus 5.5).
- **Today:** an administrator can choose Sonnet 5.5 or Haiku 5.5 for each AI feature, and
  [ai-costs.md §5.5](ai-costs.md#55-model-options-per-feature-and-their-cost) estimates the saving (recommended mix
  about 44% below all Opus, budget mix about 68% below). All AI behaviour so far was exercised with the offline demo
  provider and fake SDK clients; no feature has been compared on the real models.
- **Why it matters:** the saving is only worth it if the answers stay good enough. Weak spots named in the analysis:
  legal writing on Haiku 5.5, citation accuracy of revision and Q&A, Devanagari and Hungarian accents in vision OCR,
  and refusals on criminal-law and bail templates (Haiku 5.5 has no server-side fallback).
- **Proposal:** run all templates on the Hungarian and Indian sample cases with Opus 5.5 and with the candidate model
  of each feature, and compare: facts and issues recall, dropped citations and whether the cited text supports the
  statement, schema-valid rate, truncated and refused calls, a lawyer's blind 1–5 rating per draft section, the OCR
  character error rate on the proof pages, and the real tokens, cost and time per call. Record the result and the
  recommended model per feature in ai-costs.md. This is the AI part of the roadmap's "Evaluate with the real Claude
  API".
- **Size:** Medium, plus the cost of the real API calls and a lawyer's time.
- **How to check it once done:** a dated results table per feature and model in ai-costs.md, and the advice given to
  firms follows it.
- **Where it is referenced:** [ai-costs.md §5.5](ai-costs.md#55-model-options-per-feature-and-their-cost).

### FU-4: Raise or split the 16,000-token output cap

- **Status:** Open.
- **Raised:** 2026-10-28, cost analysis and code review of the model setting.
- **Area:** AI calls (`VERDICTUM_AI_MAX_OUTPUT_TOKENS`).
- **Priority:** Medium.
- **Today:** `ai_max_output_tokens` (`backend/verdictum/config.py`, default 16,000) is the `max_tokens` of every AI
  call, for every feature and model, and adaptive thinking counts towards it. A call that reaches it stops with
  `max_tokens`, fails with `ai_output_truncated` (`AITruncatedError`) and is still charged. In the cost estimate's
  high case the facts and issues steps need about 19,000 and 18,000 output tokens, above the cap on any model. The
  admin's model setting now also offers the efforts `xhigh` and `max`, which think longer and so reach the cap
  sooner. The calls are not streamed, and the SDK accepts non-streaming requests only up to about 21,000
  `max_tokens` (requirements-traceability.md
  [§10](requirements-traceability.md#10-not-yet-implemented-consolidated-list), "Streaming responses").
- **Why it matters:** a large case can fail its facts or issues step and still cost money; an administrator who
  picks `max` effort to get better output can get no output instead.
- **Proposal:**
  - A maximum output per feature (for example `VERDICTUM_AI_MAX_OUTPUT_TOKENS_ANALYSIS`), so analysis can get more
    than revision or Q&A.
  - Above about 21,000 tokens, stream the request and collect the final message, which is the streaming item of the
    roadmap.
  - In the admin card, a hint next to `xhigh` and `max` that answers can be cut off at the current cap.
  - Watch the share of `truncated` calls per feature in the usage report.
- **Size:** Small (per-feature cap and hint); Medium with streaming.
- **How to check it once done:** a facts step on a large sample case at high effort finishes without
  `ai_output_truncated`; the usage report shows the truncated share per feature.
- **Where it is referenced:** [ai-costs.md §2](ai-costs.md#2-model-and-effort-per-feature) ("Maximum output") and
  [§5.5](ai-costs.md#55-model-options-per-feature-and-their-cost) ("Output cap").

### FU-5: A smaller passage budget when Haiku 5.5 is chosen

- **Status:** Open.
- **Raised:** 2026-10-28, cost analysis for the model choice per feature.
- **Area:** passage selection for analysis, drafting, revision and Q&A.
- **Priority:** Medium once a firm uses Haiku 5.5 for a feature; Low before.
- **Today:** `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET` (default 150,000 tokens of case passages) applies to every
  passage-based feature (analysis, drafting, revision, Q&A) and every model of the deployment
  (`settings.ai_context_token_budget` in `services/analysis.py`, `services/drafting.py`
  and `services/qa.py`). A Haiku 5.5 request whose prompt is above 100,000 tokens (cache reads and writes included)
  pays five times every price, so on a large case a feature set to Haiku 5.5 always pays the higher rate. The admin
  card warns about this, but the administrator cannot change the budget.
- **Why it matters:** on large cases most of the saving of Haiku 5.5 is lost, without anyone seeing why.
- **Proposal:** take the passage budget from the effective model of the feature (`ai/model_choice.py`): about
  80,000 tokens for Haiku 5.5, which leaves room for the system prompt, the instructions and the answer below
  100,000, and the deployment budget for the other models. Record the budget used in the usage row or the log.
- **Size:** Small.
- **How to check it once done:** a test that a Haiku 5.5 call on a large case stays at or below 100,000 prompt
  tokens and is priced at the lower tier; the other models still get 150,000.
- **Where it is referenced:** [ai-costs.md §5.5](ai-costs.md#55-model-options-per-feature-and-their-cost)
  ("Haiku 5.5 and large cases").

### FU-6: Keep the job lock fresh during long analysis and draft jobs

- **Status:** Open (the risk is not confirmed by a test).
- **Raised:** 2026-10-28, cost notes in ai-costs.md; the review of pull request #29 touched the same path.
- **Area:** job queue (`backend/verdictum/jobs.py`), analysis and draft jobs.
- **Priority:** Medium.
- **Today:** the worker re-queues a running job whose `locked_at` is older than 15 minutes (`STALE_AFTER`,
  `requeue_stale` in `jobs.py`). The ingestion job refreshes its lock during long OCR runs
  (`services/ingestion/pipeline.py`); analysis, draft and revision jobs do not. A draft job that runs longer than
  15 minutes could therefore be picked up a second time while the first run is still going, and some sections
  could be generated, and billed, twice. Since pull request #29 a re-queued draft or revision job at least keeps
  the model and effort it started with.
- **Why it matters:** double cost and two runs writing to the same draft.
- **Proposal:** first a test that holds a draft job past `STALE_AFTER` and shows whether it is re-queued; then
  refresh `locked_at` between draft sections and around the analysis call, as the ingestion job does. If it is
  confirmed as a wrong result, also add it to [open-bugs.md](open-bugs.md).
- **Size:** Small.
- **How to check it once done:** the test above shows that a job running for longer than `STALE_AFTER` is not
  re-queued while it still makes progress, and that a really dead job still is.
- **Where it is referenced:** [ai-costs.md §3, "Retries"](ai-costs.md#retries) ("Possible double billing, not
  tested"); [testing.md §13](testing.md#13-gaps-and-next-steps).

### FU-7: Count refused attempts only when Anthropic bills them

- **Status:** Open.
- **Raised:** 2026-10-28, code review of pull requests #27 to #31.
- **Area:** usage and cost recording (`backend/verdictum/ai/pricing.py`, `services/usage.py`).
- **Priority:** Low. The error is on the safe side: the report shows more than the invoice, never less.
- **Today:** `pricing.cost()` prices every attempt of a call, including an attempt the model refused, at its token
  cost. Anthropic bills a refusal that comes before any output only in the categories `bio`, `frontier_llm` and
  `reasoning_extraction` (as of September 2026; Verdictum does not stream). Refusals in other categories
  (`cyber`, `general_harms`, or none) are not billed, but Verdictum still counts them, in the usage report and
  against the firm's budget. The category of a call that ends in a refusal is already read
  (`stop_details.category` in `ai/anthropic_provider.py`, `AIRefusalError.category`); the category of a refused
  attempt that was followed by a fallback attempt is not read, and neither is used for pricing.
- **Why it matters:** a firm with many refusals reaches its budget a little early, and the usage report does not
  match the invoice.
- **Proposal:** add the refusal category to `LLMUsage` (it already has `stop_reason`), and the stop reason and
  refusal category of each attempt to `UsageIteration`; then price a refused attempt with no output at 0 unless its
  category is in a billed set kept in `pricing.py` with its source and date. Tests for each category, with and
  without the server-side fallback.
- **Size:** Small.
- **How to check it once done:** a refused `general_harms` attempt costs 0, a refused `bio` attempt costs its tokens,
  and the fallback attempt after it is still charged at its own model's price.
- **Where it is referenced:** [ai-costs.md §2](ai-costs.md#2-model-and-effort-per-feature) ("Server-side refusal
  fallback") and [§3, "Failures and what is charged"](ai-costs.md#failures-and-what-is-charged).

### FU-8: Use the Batch API for analysis and drafting at half price

- **Status:** Open (optional; it was the optional fifth step of the plan of 2026-10-28 and not chosen then).
- **Raised:** 2026-10-28, cost analysis for the model choice per feature.
- **Area:** AI calls of analysis and drafting; job queue.
- **Priority:** Low.
- **Today:** every call goes to the Messages API at the normal price. Verdictum has no batch code.
- **Why it matters:** Anthropic's Message Batches cost half the normal price, so for work that can wait, the
  analysis and drafting part of the bill would halve.
- **Proposal:** an opt-in "overnight" mode per firm or per job: the job submits its calls as a batch and the worker
  collects the results. Limits to design around (Anthropic's documentation, read on 2026-10-28): most batches finish
  within an hour but may take up to 24 hours; a batch cannot use the server-side refusal fallback; the Batch API is
  not covered by zero data retention. The calls of a draft and of a full analysis run one after another, so one
  draft needs one batch round per AI section and a full analysis one per step. Add batch prices to `pricing.py`.
- **Size:** Large.
- **How to check it once done:** a draft and an analysis run through the batch mode give the same results as the
  normal mode and are recorded at half price.
- **Where it is referenced:** [ai-costs.md §4](ai-costs.md#4-prices) ("Not used by Verdictum") and
  [§5.5](ai-costs.md#55-model-options-per-feature-and-their-cost).

### FU-9: Native-speaker review of the new Hindi and Marathi texts

- **Status:** Open.
- **Raised:** 2026-10-28, pull request #29.
- **Area:** the Hindi and Marathi interface.
- **Priority:** Medium (part of the review already planned for the whole Hindi and Marathi interface).
- **Today:** the new texts of the AI model setting card, its audit-log entries, its warnings and confirmation
  dialog (`frontend/src/i18n/locales/{hi,mr}/admin.json`), like the rest of the Hindi and Marathi interface, are
  machine-written and marked *native review pending* in [translations.md](translations.md).
- **Proposal:** include these keys in the planned native-speaker review, and record the result in translations.md.
- **Size:** Small, within the larger review.
- **How to check it once done:** translations.md lists the reviewed keys with the date and the reviewer's role.
- **Where it is referenced:** this file only. Related: the review status in [translations.md](translations.md) and
  the planned review in the [README](../README.md#status-and-roadmap) ("Still open for Hindi, Marathi and the India
  profile").

### FU-10: Small clean-ups in the AI model settings code

- **Status:** Open.
- **Raised:** 2026-10-28, code review and completeness check of pull requests #29 and #31.
- **Area:** `backend/verdictum/ai/model_choice.py`, `services/admin.py`, `schemas/admin.py`, admin translations.
- **Priority:** Low. None of these changes what users see or pay.
- **Today and proposal:**
  - **Haiku fallback sentence:** the module docstring of `ai/model_choice.py` and a docstring in
    `tests/test_ai_anthropic_provider.py` quote Anthropic as "Claude Haiku 5.5 has no server-side fallback", and an
    inline comment in `tests/test_admin_ai_settings.py` repeats it. Anthropic's wording is "Claude Haiku 5.5 has
    neither server-side fallback nor fallback credit", as ai-costs.md quotes it. The meaning is right; use the exact
    sentence where it is quoted.
  - **`server_fallback` in `GET /api/admin/ai-settings`:** `features[].server_fallback` takes the deployment into
    account (Claude API only, `VERDICTUM_AI_FALLBACKS` on), but `models[].server_fallback` (`AIModelOption`) only
    says whether the model has a fallback at all, also on Bedrock or with fallbacks switched off. The admin card
    uses neither. Apply the same deployment check to both, or rename the model field to `has_server_fallback` and
    describe it.
  - **Unused translation key:** `ai_models.in_use` ("In use: {{choice}}") exists in all four `admin.json` files
    but no component uses it. Use it or remove it in all four.
- **Size:** Small.
- **How to check it once done:** in `backend/`, no quotation of "Claude Haiku 5.5 has no server-side fallback" is
  left (paraphrases without quotation marks are fine); a search for `ai_models.in_use`, and for the `in_use` key in
  the four `admin.json` files, finds nothing; the API test of the settings covers the agreed meaning of
  `models[].server_fallback`.
- **Where it is referenced:** this file only.

### FU-11: Make the slow template-language test reliable under load

- **Status:** Open.
- **Raised:** 2026-10-27 and again 2026-10-28, full frontend test runs.
- **Area:** frontend tests (`frontend/src/pages/__tests__/TemplatePages.test.tsx`).
- **Priority:** Low.
- **Today:** a test of `TemplatePages.test.tsx` went over its 15-second timeout in two full local Vitest runs on a
  loaded machine. On 2026-10-28 it was the India template-language test, in a run with the default number of
  workers (`maxWorkers: '50%'` in `frontend/vite.config.ts`); the suite passed with `--maxWorkers=3`, and the file
  passed alone (21 of 21 in 5.7 seconds). On 2026-10-27 one test of the file (not named in the record) timed out
  and passed when the file was run again.
- **Why it matters:** a red local run that is not a real failure costs a rerun and trust in the suite.
- **Proposal:** find what makes the test slow under load, and split it or render less; raise its own timeout only
  as the last step.
- **Size:** Small.
- **How to check it once done:** three full local runs with the default number of workers pass without a timeout.
- **Where it is referenced:** [testing.md §13](testing.md#13-gaps-and-next-steps); the two runs are recorded in the
  frontend row of the test table in [testing.md](testing.md); [testing.md §9](testing.md#9-how-to-run-the-tests)
  (practical notes) and `CLAUDE.md` (Local pitfalls).

### FU-12: Split the demo provider's drafting and analysis modules

- **Status:** Open.
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository).
- **Area:** offline demo provider (`backend/verdictum/ai/demo/drafting.py`, `ai/demo/analysis.py`).
- **Priority:** Low. Code hygiene; the demo output does not change.
- **Today:** the two largest modules of the backend. `ai/demo/drafting.py` has 3,024 lines: helpers, the corpus,
  the Hungarian facts (`Facts`), the output builder, three Hungarian composers (payment demand, statement of claim,
  defence and opinion), revise mode, the India-profile composers (`InFacts`, `InSection`; lines 1594 to 2840,
  about 1,250 lines) and the entry point. `ai/demo/analysis.py` has 2,419 lines: the sample fixtures, sample case
  recognition and outputs, the generic heuristics, the India heuristics (lines 1678 to 2314) and the registered
  generators. The knowledge graph finds the Hungarian facts, the India facts, the India sections and the date
  parsing as separate groups inside them.
- **Why it matters:** a change to one profile means reading a file that is mostly about the other, and two
  modules of this size are slow to review.
- **Proposal:** turn each module into a package with one module per part, e.g. `ai/demo/drafting/` with
  `corpus.py`, `hu.py`, `india.py`, `revise.py` and an `__init__.py` that registers the generator, and
  `ai/demo/analysis/` with `fixtures.py`, `samples.py`, `heuristics_hu.py`, `heuristics_in.py`. Keep the names the
  tests import from `verdictum.ai.demo.analysis` and `verdictum.ai.demo.drafting` (re-export them, or update the
  imports in the tests). Do FU-13 first.
- **Size:** Medium.
- **How to check it once done:** the golden snapshots `backend/tests/golden/hu_demo_analysis.json`,
  `hu_demo_drafts.json` and `hu_demo_qa.json` are unchanged; the `test_demo_*`, `test_drafts_demo.py` and
  `test_seed.py` tests pass; mypy `--strict` and ruff pass; no module of the two packages has more than about
  1,000 lines.
- **Where it is referenced:** this file only.

### FU-13: Move the shared demo text helpers out of `ai/demo/analysis.py`

- **Status:** Open.
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository; it reports the import cycle).
- **Area:** offline demo provider (`backend/verdictum/ai/demo/`).
- **Priority:** Low.
- **Today:** `ai/demo/__init__.py` imports `analysis`, `drafting` and `qa` at its end so that their generators
  register themselves; that import is intended. But `qa.py` also imports `INDIA_PROFILE`, `legal_profile`,
  `sentence_spans`, `shorten` and `term_counts` from `analysis.py`, and `drafting.py` imports `DEVA_DIGITS`,
  `INDIA_PROFILE`, `legal_profile`, `term_keys` and `split_sentences` from it. `analysis.py` marks these parts as
  shared ("text helpers (shared with qa)", "India keyword terms (shared)"). So the Q&A and drafting generators
  depend on the analysis generator's module, and the graph reports the cycle `ai/demo/__init__.py` → `qa.py` →
  `analysis.py` → `ai/demo/__init__.py`.
- **Why it matters:** a change to the analysis generator can break Q&A and drafting, and the helpers are hard to
  find.
- **Proposal:** move the shared helpers and constants into a new `ai/demo/text.py` that imports nothing from the
  three feature modules; `analysis.py`, `qa.py` and `drafting.py` import them from there. Keep the registration
  import in `__init__.py`.
- **Size:** Small.
- **How to check it once done:** `qa.py` and `drafting.py` import nothing from `analysis.py`; the golden snapshots
  are unchanged and the demo tests, mypy and ruff pass.
- **Where it is referenced:** FU-12.

### FU-14: Split `services/admin.py` by admin area

- **Status:** Open.
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository).
- **Area:** administration (`backend/verdictum/services/admin.py`, `services/legal_profiles.py`, `api/admin.py`).
- **Priority:** Low.
- **Today:** `services/admin.py` has 1,543 lines and 58 functions in eight sections: helpers, users, invitations,
  settings, AI model settings, usage, audit log, jobs and taxonomy. The tests are already split by area
  (`test_admin_users.py`, `test_admin_invitations.py`, `test_admin_settings.py`, `test_admin_ai_settings.py`,
  `test_admin_usage.py`, `test_admin_audit.py`, `test_admin_jobs.py`, `test_admin_taxonomy.py`). There is also a
  cycle: `services/legal_profiles.py` imports the private helper `_lock_firm` from `services/admin.py`, which
  imports `legal_profiles` inside two functions to avoid a circular import at load time.
- **Why it matters:** each admin change means working in one long module, and a private helper used across
  modules hides a dependency.
- **Proposal:** make `services/admin/` a package with one module per area (`users.py`, `invitations.py`,
  `settings.py`, `ai_settings.py`, `usage.py`, `audit.py`, `jobs.py`, `taxonomy.py`) and re-export the public
  functions from its `__init__.py`, so `api/admin.py` (`from verdictum.services import admin as service`),
  `seed.py` and the tests keep working. Move `_lock_firm` to a small shared module under a public name, imported
  by both the settings module and `legal_profiles.py`, and drop the two function-level imports.
- **Size:** Medium.
- **How to check it once done:** the `test_admin_*` tests, `test_seed.py` and `test_postgres_profiles.py` (on
  PostgreSQL) pass unchanged; no module imports a name that starts with `_` from another module; mypy and ruff
  pass.
- **Where it is referenced:** this file only.

### FU-15: Split `seed.py` into a package

- **Status:** Open.
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository).
- **Area:** demo seed (`backend/verdictum/seed.py`).
- **Priority:** Low.
- **Today:** `seed.py` has 1,925 lines: the fictional demo data (`UserSpec`, `CaseSpec`, `FirmSpec`; lines 179 to
  540), the preflight and sample loading (`check_password`, `load_samples`, `check_contract`; lines 541 to 803),
  the `Seeder` class with its `Timeline` (lines 805 to 1662) and the command line (`build_parser`, `main`). It runs
  as `python -m verdictum.seed` from the `Makefile` and the `seed` service of `docker-compose.yml`.
- **Why it matters:** the demo data, the safety checks and the seeding steps change for different reasons, and
  the safety checks (refusing production-like settings, password rules) are easy to miss in a long module.
- **Proposal:** make `verdictum/seed/` a package with `data.py`, `preflight.py`, `seeder.py` and `cli.py`, and a
  `__main__.py` so that `python -m verdictum.seed` keeps working; re-export the names `test_seed.py` uses.
- **Size:** Small to Medium.
- **How to check it once done:** `test_seed.py` and the demo fixture tests pass; `make seed` and the `seed`
  service of a Docker stack still load both demo firms; mypy and ruff pass.
- **Where it is referenced:** this file only.

### FU-16: Split the frontend admin API module by area

- **Status:** Open.
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository; the group of admin pages is
  one of the two least connected groups of frontend code).
- **Area:** administration screens (`frontend/src/api/admin.ts`).
- **Priority:** Low.
- **Today:** `frontend/src/api/admin.ts` has 684 lines: the types of every admin area, the query keys, the
  endpoint functions (`adminApi`), the cache helpers and the TanStack Query hooks for users and invitations,
  settings, AI model settings and taxonomy, and usage, audit and jobs. 27 files in `features/admin/` and `pages/`
  import from it.
- **Why it matters:** each admin screen pulls in the types and hooks of all the others, and the file is hard to
  review.
- **Proposal:** make `frontend/src/api/admin/` a folder with one module per area (`users.ts`, `settings.ts`,
  `aiSettings.ts`, `taxonomy.ts`, `usage.ts`, `audit.ts`, `jobs.ts`) plus `keys.ts` for `adminKeys`, and an
  `index.ts` that re-exports everything, so existing imports keep working.
- **Size:** Small.
- **How to check it once done:** `npm test`, `tsc -b --noEmit`, ESLint and `npm run build` pass; the admin pages
  behave as before.
- **Where it is referenced:** this file only.

## Done

### FU-2: Alert the firm's administrators when the AI budget is nearly or fully used

- **Status:** Done (2026-11-02, pull request #PENDING). The in-app notice was done on 2026-10-30 (pull request
  #38); the audit entry and the e-mail alert followed on 2026-11-02, at the product owner's request. Checked with
  the backend tests of `test_budget_alerts.py` (90% and then 100% give two alerts, two audit entries and two jobs;
  more usage in the month nothing more; the next UTC month starts again; a jump past both thresholds; no alert
  without a budget, with a budget of 0, or for calls that cost nothing; a budget raised in the month does not alert
  twice; the alert rolls back with the caller's transaction; a failing check keeps the usage row and logs an error
  without amounts; a second claim of the same alert gets nothing; the audit log shows the entry to the firm's own
  administrator only; one e-mail per active administrator in each one's language, with US$ in Hungarian and rupees
  with Indian grouping in English, Hindi and Marathi, and no addresses, names, amounts or the password in the logs;
  the 90% e-mail superseded by the 100% one; nothing sent and `skipped_no_smtp` with e-mail off; no administrator;
  an unreachable server retried without e-mailing anyone twice; a refused address, a refused sign-in and a server
  without STARTTLS; a retried failed job e-mails only the rest; implicit TLS; the error classes of the mail
  module), the PostgreSQL tests of `test_postgres_budget_alerts.py` as the application role (two requests that
  reach the budget at the same time give one alert, one audit entry and one job per threshold; a request that
  waits for the firm lock counts the cost of the one before it; two transactions claiming the same alert get it
  once; another firm and a session without a tenant see no alert; the e-mail job, with its commits between
  messages, under RLS), the migration tests of revision `0005` in `test_migrations.py` (offline SQL, SQLite round
  trip, PostgreSQL downgrade to the exact 0004 schema, `alembic check`), the seeded alert per firm in
  `test_postgres_rls.py`, the settings tests in `test_config.py`, and the frontend test of the audit label in four
  languages (`AdminAuditPage.test.tsx`). The PostgreSQL tests ran locally on PostgreSQL 16 (CI runs 17). The mail
  server was a fake `smtplib.SMTP` throughout: no e-mail was sent to a real server, and nothing was checked in a
  browser or in the Docker stack.
- **Raised:** 2026-10-28, completeness check of pull requests #27 to #31.
- **Area:** administration, usage and costs; outgoing e-mail.
- **Priority:** Medium.
- **Before:** from 2026-10-30 firm administrators saw a notice above every page from 90% of the monthly budget and
  once it was used up (`frontend/src/features/admin/AdminBudgetNotice.tsx`). Verdictum sent no e-mail at all, so an
  administrator who was not signed in heard of it from a lawyer or at the next sign-in, and the moment the budget
  was reached was not in the audit log. "First reached in this month" needed a per-firm marker set race-safely,
  because the spend grows in `record_usage` from several requests and worker jobs at once.
- **Why it matters:** for the firm, all AI work stops until someone notices.
- **What was built:**
  - Done on 2026-10-30 (pull request #38): the in-app notice for administrators on every page from 90% and at 100%
    of the budget, using the `budget` part of `GET /api/admin/usage`.
  - The table `firm_budget_alerts` (migration `0005`, Row-Level Security with the `tenant_isolation` policy and
    grants like every tenant table): one row per firm, UTC month and threshold (90 or 100), unique on
    `(firm_id, month, threshold)`, with the budget and the month's spend at that moment in US$ and what the e-mail
    job did (`email_status`, `emailed_at`, `emailed_user_ids`).
  - After every charged usage row, `record_usage` (`backend/verdictum/services/usage.py`) checks a budget above 0:
    it locks the firm row (`FOR NO KEY UPDATE`, until the caller commits), adds up the month's spend and claims
    each threshold reached with `INSERT … ON CONFLICT DO NOTHING … RETURNING` (`claim_budget_alert`). Only the
    request that created the row writes the audit entry `firm.ai_budget_threshold_reached` (no actor; details:
    threshold, month, budget, spend, alert and usage ids) and queues the job `budget_alert.email`, all in the
    caller's transaction. The check runs in a savepoint: if it fails it is logged and rolled back, and the AI
    request and its usage row are not affected. A budget raised later in the month does not alert a second time for
    a threshold already recorded. Changing the budget is not itself a trigger: a lowered budget is compared at the
    next charged call, and if the spend is already above it, new AI work is refused, so an alert is written only if
    a call that was already running records its cost (the administrator who lowered it sees the notice, and the
    change is audited as `settings.updated`).
  - Outgoing e-mail over SMTP (`backend/verdictum/services/mail.py`, standard library only), off unless
    `VERDICTUM_SMTP_HOST` is set; settings `VERDICTUM_SMTP_PORT`, `_SECURITY` (`starttls`, `tls`, `none`),
    `_USERNAME`, `_PASSWORD`, `_FROM` and `_TIMEOUT_SECONDS` ([deployment.md
    §5.10](deployment.md#510-outgoing-e-mail-smtp)). It is written to be reused by the roadmap item "E-mail
    delivery of invitations, and a password-reset flow", which stays open.
  - The job (`backend/verdictum/services/budget_alerts.py`) e-mails every active administrator of the firm once, in
    that administrator's interface language (en, hu, hi, mr), with the spend and the budget (US$ in Hungarian,
    rupees at `VERDICTUM_USD_INR_RATE` with Indian grouping in the others, as the interface shows them) and links
    to *Usage and costs* and the budget setting. A 90% e-mail not yet sent when the 100% alert exists is not sent
    (`superseded`). Without SMTP the job records `skipped_no_smtp`; an unreachable server is retried with the job
    queue's back-off; a refused address, sign-in or TLS fails the job (`failed`), and an administrator can retry it
    under Admin → Jobs, which e-mails only those who did not get it.
  - The audit log and the jobs page label the new action and job in all four interface languages (2 keys); the
    Hindi and Marathi texts, including the e-mails, are machine-written ([translations.md](translations.md)).
- **Size:** Small (in-app notice); Medium (audit entry, e-mail delivery and alert).
- **How to check it:** with the spend at 90% and at 100% of the budget, an administrator sees the notice on the
  dashboard and on the case screens and a lawyer does not; the audit log has one `firm.ai_budget_threshold_reached`
  per threshold and month, also when two requests reach the budget at the same time; with SMTP configured each
  active administrator gets one e-mail per threshold and month in their own language.
- **Where it is referenced:** [ai-costs.md, "When the firm's AI budget is used
  up"](ai-costs.md#when-the-firms-ai-budget-is-used-up) (updated to describe the audit entry and the e-mail);
  [requirements-traceability.md](requirements-traceability.md) (FR-23, updated; FR-32 now *Partial*). The e-mail
  part was also named in [../CLAUDE.md](../CLAUDE.md), whose list of entries an agent cannot finish alone no
  longer names FU-2.

### FU-1: Tell lawyers before they click that the AI budget is used up

- **Status:** Done (2026-10-30, pull request #39). Checked with the backend tests of `test_ai_available.py` (the
  rule against `check_budget`; the flag for lawyer, assistant and admin after sign-in, MFA verification, the profile
  update and the invitation acceptance, with no amount anywhere in `Me`; per firm; following the budget when an
  administrator raises, zeroes or removes it, while a direct `POST /api/cases/{id}/qa` still gets
  `402 ai_budget_exceeded`), the updated `test_auth_login.py`, a new PostgreSQL test
  (`test_postgres_rls.py::test_ai_available_reads_the_firms_own_usage_under_rls`: the sign-in response reads the
  firm's own usage as the application role under RLS), and the frontend tests of the notice, the disabled buttons
  with their tooltip and the reload of `me` after a 402 on the Q&A, analysis, drafts and draft-editor screens
  (`AiPaused.test.tsx`, `client.test.ts`, `QATab.test.tsx`, `AnalysisTab.test.tsx`, `DraftsTab.test.tsx`,
  `DraftEditorPage.test.tsx`). Not checked in a browser against the Docker stack.
- **Raised:** 2026-10-28, browser test of the budget stop (pull request #31).
- **Area:** case screens (Q&A, analysis, drafting, revision); `/api/auth/me`.
- **Priority:** Medium.
- **Before:** once the firm's monthly AI budget was used up, the *Send question*, *Run analysis* / *Run again*,
  *Generate draft* and *Start revision* buttons stayed enabled, and no screen a lawyer sees mentioned the budget.
  The lawyer learned of it only after clicking, from the `402 ai_budget_exceeded` error box ("The firm's monthly AI
  budget has been used up. Please contact your administrator."). The budget state was only in the administrators'
  `GET /api/admin/usage` (`budget.exceeded`); `/api/auth/me` (`Me` in `backend/verdictum/schemas/auth.py`) and
  `/api/meta` carried nothing about it.
- **Why it matters:** a lawyer may type a long question or fill in a draft dialog and only then hear that it
  cannot run. It also looks like a fault rather than a firm setting.
- **What was built:**
  - `firm.ai_available` in `Me` (`FirmBrief` in `backend/verdictum/schemas/auth.py`), for every role and without
    amounts, computed by `budget_exceeded` in `backend/verdictum/services/usage.py`, which `check_budget` now uses
    too (the rule itself is `over_budget`, also used for `budget.exceeded` of the admin usage report). The sign-in
    and invitation endpoints scope the session to the firm before building `Me`, because the usage rows are under
    RLS; `firm_brief` refuses to run unscoped. The server check and its `402` are unchanged.
  - In the case screens a notice (`common:ai_paused`: "AI features are paused until an administrator raises the
    firm's AI budget.") above the question field, in the run form of each analysis step, under the heading of the
    drafts tab and at the top of the *New draft* dialog, and in the *Revise with AI* box; the four AI buttons are
    disabled with the same text as their tooltip (`frontend/src/components/AiPaused.tsx`, `useAiPaused.ts`).
    Viewers see their usual read-only notes instead.
  - The request helper broadcasts `402 ai_budget_exceeded` like the MFA codes (`AUTH_REFRESH_EVENT` in
    `frontend/src/api/client.ts`), and the auth provider reloads `me`, so the screens follow without a reload.
  - Hindi and Marathi texts machine-written and recorded in [translations.md](translations.md).
- **Size:** Small to Medium.
- **How to check it:** with the budget at 0, a lawyer sees the notice and disabled buttons on every case tab; after
  an administrator raises the budget the buttons work again after the next refetch of `me` (window focus after a
  minute, or a reload); a direct API call still gets `402`.
- **Where it is referenced:** [ai-costs.md, "When the firm's AI budget is used
  up"](ai-costs.md#when-the-firms-ai-budget-is-used-up) (updated to describe the notice).

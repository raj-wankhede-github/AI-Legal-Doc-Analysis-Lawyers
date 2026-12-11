# CLAUDE.md

Guidance for AI coding agents working in this repository. Humans: start with [README.md](README.md) and
[docs/README.md](docs/README.md).

## What Verdictum is

A self-hosted, multi-tenant legal workspace for law firms: lawyers upload case documents (PDF, DOCX, scans with
Tesseract OCR), search them, run a guided AI analysis (facts, issues, evidence), ask questions with cited sources,
and draft documents from firm templates, with every AI statement tied to a verified quote from the case documents.
It is Hungarian-first (Hungarian legal profile, prompts and documents); a second legal profile, India, works with
English, Hindi and Marathi content, and India-profile firms also keep a hearing diary per case with a calendar,
`.ics` downloads and e-mail reminders (2026-11-16). The India profile was built in five phases and merged into
`main`; its design and the decisions taken after it are in `docs/design/indic/` (where that folder's design
documents disagree with
the code or `docs/`, the code and `docs/` are right; `USER_DECISIONS.md` is the exception: it records the product
owner's decisions, and a code or docs default that contradicts it is a defect). The AI provider is the offline
demo provider by default (no API key, no cost), or Claude through the direct API or Amazon Bedrock
([AI settings and costs](#ai-settings-and-costs)).

## Where the work is

- **Open defects:** `docs/open-bugs.md` (OB-n). **Follow-up features, improvements and clean-ups:**
  `docs/follow-ups.md` (FU-n). Each file says what goes in it and how to add an entry (next free id; ids are never
  reused). Not tested or measured yet: `docs/testing.md` §13. Larger planned features: the roadmap in `README.md`
  ("Status and roadmap") and `docs/requirements-traceability.md` §10.
- A defect you find and leave unfixed goes to `open-bugs.md`; a feature, improvement or clean-up you leave for later
  goes to `follow-ups.md`; never bury them in another document.
- **Closing an item:** set the status (*Fixed (date, PR)* for OB-n; *Done (date, PR)* or *Dropped (date, who, why)*
  for FU-n), say how it was checked, and move the section to "Closed" or "Done"; keep the section so links stay
  valid. Update the places listed under "Where it is referenced" (e.g. a `testing.md` §13 row) in the same change.
- **The product owner's decisions** are recorded verbatim in `docs/design/indic/USER_DECISIONS.md` (despite the
  folder, it also holds the rupee, AI-cost and working-instruction answers of 2026-10-28). Read it before changing
  a default; add new answers there, quoted. Fixed decisions (the efforts are quoted in `USER_DECISIONS.md`; the
  others are standing instructions): the product name stays Verdictum, the repository stays private, the
  Hungarian screenshot set is locked, and the AI efforts stay as they are (below).
- **Before starting an entry,** check its status and priority. Some cannot be finished by an agent alone: FU-3
  needs paid API calls and a lawyer, and FU-9 needs a native speaker.
- Which documents a change also touches: "Keeping the documentation current" in `docs/README.md`.

## Repository layout

| Path | What it is |
|---|---|
| `backend/verdictum/` | Python 3.12 package: FastAPI `api/` (thin routers, `deps.py` for auth, tenancy, case roles), `services/` (domain logic, `ingestion/`; `mail.py` outgoing e-mail over SMTP, off unless `VERDICTUM_SMTP_HOST` is set, used by the AI budget alerts of `budget_alerts.py`, the batch-draft e-mails of `draft_emails.py` and the hearing reminders of `hearing_reminders.py`; `hearings.py` the hearing diary of the India profile, `hearing_calendar.py` and `ics.py` its `.ics` files, `hearing_feed.py` its private calendar subscription link), `ai/` (`provider.py` interface, `anthropic_provider.py` for the Claude API and Bedrock, `batch.py` batch drafting, `demo/` offline provider, `model_choice.py` model and effort per feature, `pricing.py` US$ prices per model, `context.py` passage selection, `prompts/*.md`, `schemas/`, quote `verification.py`), `models/` (SQLAlchemy), `schemas/` (Pydantic), `security/`, `languages.py` (registry of content languages, legal profiles and UI locales) and `text/` (Unicode and Devanagari text utilities, word lists), `legal_content/` (taxonomies of both profiles, India starter templates), `ocr_selftest.py` (Tesseract check of the OCR proof pages; not a `cli.py` subcommand), `config.py` (every `VERDICTUM_*` setting and its default), `db.py` (engine, sessions, `set_tenant`), `main.py` (FastAPI app), `worker.py`, `jobs.py`, `cli.py` (`create-admin`; `expire-invitation`, `expire-lock` and `queue-hearing-reminders`, testing aids for the browser journeys), `seed/` (demo data, `python -m verdictum.seed`) |
| `backend/alembic/versions/` | Migrations (`0001_initial`, `0002_languages_and_legal_profile`, `0003_prefix_search_index`, `0004_firm_ai_model_settings`, `0005_firm_budget_alerts`, `0006_batch_drafting`, `0007_court_details_and_hearings`, `0008_user_hearing_reminders`, `0009_user_calendar_feed`, `0010_case_member_calendar`, `0011_hearing_reminder_times`; the next one is `0012`): schema, PostgreSQL RLS, grants, triggers, search indexes |
| `backend/tests/` | pytest suite; shared helpers in `factories.py` and `conftest.py`; golden snapshots in `golden/` (Hungarian demo outputs; search statements and results without Devanagari digits) |
| `frontend/` | React 19 + TypeScript SPA (Vite, Mantine, TanStack Query, i18next); `src/i18n/locales/{en,hu,hi,mr}/` |
| `frontend/e2e/` | Playwright, five projects of `frontend/playwright.config.ts`: `functional` (the default, Chromium), 51 user journeys in 20 files of `functional/` (`*.spec.ts`, helpers in `support.ts`, `support-g1.ts` to `support-g4.ts` per group, `support-cli.ts` and `support-mail.ts`; axe-core in `a11y.spec.ts`; ADR 0018), run weekly and by hand in CI by `.github/workflows/browser-journeys.yml`; `functional-firefox` and `functional-webkit` (`default: false`, by hand); `screenshots` (`default: false`), the screenshot specs, one per demo firm (`screenshots.spec.ts`, `screenshots-in.spec.ts`); `visual` (`default: false`; by hand, and in `browser-journeys.yml` before the journeys), screenshot baselines of five key screens compared with `toHaveScreenshot()` (`visual/key-screens.spec.ts`, baselines next to it in `key-screens.spec.ts-snapshots/`, `win32` and `linux`, the latter written on the CI runner; FU-26, FU-33) |
| `samples/` | Fictional Hungarian sample case; `samples/in/` and `samples/ocr-smoke/` fictional Indian documents and OCR proof pages; generators and checks in `samples/source/` |
| `docs/` | Index `docs/README.md`; work lists `open-bugs.md` and `follow-ups.md`; the pull request template `pull_request_template.md`; architecture, data model, API, security, testing, development, deployment, AI costs (`ai-costs.md`), translations, ADRs (`docs/adr/`), India design and owner decisions (`design/indic/`); screenshots in `docs/images/screenshots/` (Hungarian, locked), `screenshots-en/` and `screenshots-in/{en,hi,mr}/` (Indian demo firm) |
| `deploy/`, `docker-compose.yml`, `.github/workflows/` | Caddy, PostgreSQL roles, scripts, compose stack, CI (`ci.yml`; `browser-journeys.yml`, the Playwright journeys on every code pull request, weekly and by hand) |

## Commands

Run from the repo root in Git Bash (Windows) or a POSIX shell. `make help` lists the targets. On Windows the
backend Python is `backend/.venv/Scripts/python`; elsewhere `backend/.venv/bin/python`. GNU make is often missing
on Windows (Git for Windows does not include it): then run the target's recipe from the `Makefile` directly, e.g.
`cd backend && .venv/Scripts/python -m pytest -q`, `cd frontend && npm test`, `bash deploy/scripts/test-pg.sh`
(or install make with `winget install ezwinports.make`, with the owner's OK; see the `Makefile` header).

| Task | Command |
|---|---|
| Set up | `make venv` (Python 3.12, as in CI; on Windows with several Pythons `make venv PYTHON="py -3.12"`), then `make install` (backend editable with dev tools, `npm ci`) |
| Run locally (SQLite, demo AI) | `make dev-api`, `make dev-worker`, `make dev-web` (open `http://localhost:5173`) |
| Demo data | `make seed` (local database), `make stack-seed` (running Docker stack) |
| Lint | `make lint` (ruff check + format check, ESLint); `make format` fixes the backend only (ruff); frontend: `cd frontend && npx eslint . --fix` |
| Types | `make typecheck` (mypy `--strict`, `tsc -b --noEmit`) |
| Tests, SQLite | `make test-backend` (`ARGS="-k name"` to filter), `make test-frontend`, or `make test` for both |
| Tests, PostgreSQL 17 | `make test-pg` (whole suite) or `make test-pg ARGS="-m postgres"` (RLS, migrations); without make `bash deploy/scripts/test-pg.sh` (extra arguments go to pytest); needs Docker, uses a throwaway container |
| Frontend build | `cd frontend && npm run build` |
| Security scanners | `make security` (bandit, pip-audit, npm audit) |
| Docker stack | `make up`, `make down`, `make logs`, `make ps` (needs `.env` from `.env.example`) |
| Sample documents | in a separate virtualenv: `pip install -r samples/source/requirements.txt`, then `VERDICTUM_SAMPLES_STRICT=1 python -m pytest samples/source/tests` (without the tooling the tests skip silently; strict mode makes that an error) and `python samples/source/verify_samples.py --set hu` (or `--set in`, `--set ocr-smoke`) |
| Browser journeys | `cd frontend && npm run e2e` (or `npm run e2e:functional`: the same 51 functional Playwright journeys in Chromium; one with `-- --grep "07 switcher"`; `npm run e2e:browsers` adds Firefox and WebKit, by hand only) against a running stack with the demo provider, a worker, the demo seed and the API started with `VERDICTUM_RATE_LIMIT_ENABLED=false` (every journey invites a fresh user; never in production) (default `http://localhost:5173`, `E2E_BASE_URL` for another; `E2E_LANG`/`E2E_FIRM` unset). `E2E_CLI` (the stack's `python -m verdictum.cli`, e.g. `docker compose -p <project> --env-file <file> exec -T api python -m verdictum.cli`) runs journey 11's `expire-invitation` step, journey 15's `expire-lock` step and journey 51's `queue-hearing-reminders` step, skipped and annotated when unset; `E2E_MAIL_API` (a Mailpit catcher that receives the stack's e-mail, e.g. `http://127.0.0.1:8025`: the `mailpit` service of the compose profile `mail`, test stacks only) lets journey 38 read its batch-draft e-mails and journey 51 (with `E2E_CLI`) its hearing reminder e-mails, skipped and annotated when unset; `VERDICTUM_OCR_VISION_FALLBACK=true` on the stack (the demo provider then simulates AI vision at no cost) lets journey 50 switch firm C's AI vision and see scans read by it, skipped and annotated when off (the default and CI). They change data: use a freshly seeded stack of their own, never the one screenshots are captured from, one run at a time per stack (they change firm-wide settings and users' languages for a while), and one `--output` folder per parallel run from one checkout. See `frontend/e2e/README.md` (the defaults the owner can change are listed there). In CI on every pull request that changes code, weekly and by hand: the workflow *Browser journeys* (`gh workflow run browser-journeys.yml`) |
| Screenshots | `cd frontend && npm run screenshots` (English set of the Hungarian demo firm, against a seeded stack; `npm run screenshots:in` for the Indian demo firm in English, `screenshots:in:hi` and `screenshots:in:mr` for its Hindi and Marathi subsets; see `frontend/e2e/README.md`) |
| Screenshot baselines | `cd frontend && npm run e2e:visual` (by hand: the sign-in page, light and dark, the dashboard, the source drawer and the draft editor compared with their baselines, against the journeys' stack; it makes a fresh user and a case and cleans them up, so a test stack, not while journeys run); `npm run e2e:visual:update` writes new baselines of this platform after an intended change, to review and commit. Baselines belong to one operating system and browser build (`win32` and `linux` committed; update both in the same change, the `linux` ones with `gh workflow run browser-journeys.yml --ref <branch> -f run=update-linux-baselines` and the artifact `visual-baselines-linux`). In CI they run in *Browser journeys* before the journeys. See `frontend/e2e/README.md` |
| OCR self-test | `make ocr-smoke` (builds the api image as `verdictum-indic-verify/api:indic`, runs `python -m verdictum.ocr_selftest` on `samples/ocr-smoke` in it; deletes nothing). Without make: `docker build -t verdictum-indic-verify/api:indic backend`, then `MSYS_NO_PATHCONV=1 docker run --rm --network none --read-only --tmpfs /tmp:size=256m --cap-drop ALL --security-opt no-new-privileges:true -v "$(cd samples/ocr-smoke && pwd -W):/fixtures:ro" verdictum-indic-verify/api:indic python -m verdictum.ocr_selftest --fixtures /fixtures`; remove the image afterwards if it was not there before. With a local Tesseract (`hun`, `eng`, `hin`, `mar`, and `mar_best` for the Marathi cross-check; `docs/development.md` §9): `cd backend && .venv/Scripts/python -m verdictum.ocr_selftest --fixtures ../samples/ocr-smoke` (`--report-only`: sanity gates only; `--tessdata-dir DIR`: compare other models) |
| Language smoke test | `python deploy/scripts/smoke_languages.py --base-url http://localhost:8080 --email … --hu-email …` against a running stack (passwords from `VERDICTUM_SMOKE_PASSWORD` and `VERDICTUM_SMOKE_HU_PASSWORD`; it leaves two cases behind) |

The full backend suite takes several minutes (3,312 tests on 2026-12-11; on SQLite only the 88 PostgreSQL-only
and 7 Tesseract-only tests skip, and the real LibreOffice conversion where LibreOffice is missing; any other skip
needs a reason). Use `-k` or a test file while iterating, and
run the full suites before declaring work done.

## Non-negotiable invariants

- **Tenant isolation, twice.** Every tenant query filters by `firm_id` and case membership in the application
  (`api/deps.py`: `get_case_for_user`, `load_case_scoped`; anything outside the caller's scope returns 404). On
  PostgreSQL, Row-Level Security (`ENABLE` + `FORCE`) is the second line: `db.set_tenant` sets `app.firm_id` per
  transaction. A new tenant table needs `firm_id`, an RLS policy (`tenant_isolation`) and grants in its migration
  (pattern: `backend/alembic/versions/0001_initial.py`) and an entry in `RLS_TABLES` (or, for a table that is not
  per tenant, `RLS_EXEMPT_TABLES`) in `backend/tests/test_migrations.py`. Never rely on only one of the two layers.
- **Every schema change has an Alembic migration** (a new revision; never edit a released one), with a working
  `downgrade()`. Update `HEAD` in `backend/tests/test_migrations.py` and add the revision's own tests there,
  following those of `0005` to `0007` (`test_offline_sql_of_0007_…`, `test_sqlite_0007_round_trip_…`,
  `test_postgres_downgrade_0007_…`). The `-m postgres` tests of `test_migrations.py` and the CI Backend job run
  upgrade, check and downgrade on PostgreSQL, so `make test-pg ARGS="-m postgres"` is the minimum. For a manual
  run from `backend/` (`alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head`, `alembic check`
  for drift against the ORM), point `VERDICTUM_MIGRATION_DATABASE_URL` at a throwaway PostgreSQL database
  (without it Alembic uses `VERDICTUM_DATABASE_URL`, else the local SQLite dev database
  `backend/data/verdictum.db`); start your own container (`docker run -d --rm --name <name> -e
  POSTGRES_PASSWORD=<pw> -p 127.0.0.1::5432 postgres:17-alpine`, port from `docker port <name> 5432`) and remove
  it afterwards. PostgreSQL databases must be UTF-8. A new setting follows the checklist in
  `docs/development.md` §13.6 (`config.py`, `.env.example`, `docker-compose.yml`, `deployment.md`).
- **Hungarian behaviour does not change by accident.** The Hungarian prompt files in
  `backend/verdictum/ai/prompts/` are pinned by a SHA-256 snapshot (`test_hungarian_prompt_files_are_unchanged`):
  changing one is a deliberate act with a version bump and an updated snapshot, never a side effect. The same holds
  for the Hungarian sample files (`samples/*.pdf`, `samples/*.docx`, `samples/manifest.json`), the Hungarian
  demo fixtures in `backend/verdictum/ai/demo/fixtures/` and the Hungarian demo outputs, pinned by golden snapshots
  in `backend/tests/golden/`. Search statements are pinned the same way: a case with only Hungarian documents
  compiles to the recorded Hungarian statement (`GOLDEN_HU_SQL`), and every query without Devanagari digits keeps
  its recorded PostgreSQL statement and SQLite results (`test_search_service.py`, golden
  `search_without_devanagari_digits.json`). They change only on purpose: the stem-prefix match added on
  2026-10-27 regenerated the recorded statements and left the SQLite results unchanged.
- **The Hungarian screenshot set `docs/images/screenshots/` is write-locked.** `npm run screenshots:hu` refuses to
  overwrite it unless `E2E_OVERWRITE_HU_SET=1` is set; do not set it unless the user asks for a new HU set.
- **Interface bundles stay in step.** Every key exists in all four locale bundles (`parity.test.ts`), and the
  `en`, `hi` and `mr` bundles contain no Hungarian interface text (`englishDefault.test.ts`; the only exceptions
  are the language name *Magyar* and the `[[HIÁNYZÓ: …]]` marker named next to `[[MISSING: …]]`).
- **Grounding.** AI output cites its sources; every quote is verified against the stored chunk text
  (`ai/verification.py`), unverified content is flagged, and missing facts become explicit markers
  (`[[HIÁNYZÓ: …]]` in Hungarian, `[[MISSING: …]]` in English, Hindi and Marathi) instead of invented text. Never
  weaken these checks (including the number, negation and Devanagari negating-prefix guards) to make a test pass.
- **Money is stored in US$.** AI costs and budgets (`firms.monthly_ai_budget_usd`) are stored, billed and exported
  in US$. The `en`, `hi` and `mr` interface shows rupees at `VERDICTUM_USD_INR_RATE` (default 95.95, sent as
  `usd_inr_rate` by `/api/meta`; `frontend/src/i18n/useMoney.ts`), the `hu` interface shows US$, and the budget is
  typed in whole rupees and saved in US$. Never store rupees.
- **No secrets in the repository.** No `.env` files, keys, tokens or real client documents; `.env.example` holds
  placeholders only. All sample data is fictional. Logs never contain document text, passwords, tokens or keys.
- **Tests are not weakened or deleted to make them pass.** Fix the cause; change a test only when the intended
  behaviour changes, and say so.
- **Every feature has its tests and a browser journey** (the owner, 2026-11-17: "make it a rule that every feature added
  should have a test included along with playwright. every code change should trigger this test/playwright."). A new
  feature ships with unit tests (pytest for the backend, Vitest for the frontend) and a functional Playwright journey,
  or a step of an existing one, that drives it in the browser (`frontend/e2e/functional/`); a feature without a screen
  of its own (a worker job, an e-mail, a CLI testing aid) gets a journey step that checks its visible effect (an e-mail
  in the Mailpit catcher, a page that shows the result, an audit entry). Every code change runs the affected unit tests
  and the full functional journeys on a freshly seeded stack of its own before its push, and the pull request's *Browser
  journeys* run must pass before the merge. What cannot be driven in a browser is named in the pull request, with the
  reason.

## Languages model

Three independent notions; never derive one from another:

- **UI locale** (`users.locale`: `en`, `hu`, `hi`, `mr`; default `en`): interface language only. It never changes
  documents, OCR, search or AI output. Hindi and Marathi bundles are machine-translated and lazy-loaded; every key
  exists in all four bundles (parity test). Translation rules and review status: `docs/translations.md`.
- **Content language** (`hu`, `en`, `hi`, `mr` on cases, documents and chunks): the language of a document's text.
  It selects the Tesseract models (hu `hun+eng`, en `eng`, hi `hin+eng`, mr `mar+eng`), the stored page label and
  the search configuration. It is chosen explicitly at upload (default: the case, then the firm) and is never
  changed by ingestion; a disagreement only adds the `language_mismatch` warning. A scanned `mr` page with a ब is
  read a second time with `mar_best+eng`, which only turns a ब it reads as व into व (`VERDICTUM_OCR_CROSS_CHECK`,
  `OCR_CROSS_CHECKS` in `languages.py`, OB-33); `hu`, `en` and `hi` pages are read once.
- **Legal profile** (`firms.legal_profile`: `hu` or `in`): the jurisdiction pack (taxonomy, templates, prompts,
  allowed languages, timezone).

Punctuation: Marathi text ends sentences with the full stop `.` (never the danda), Hindi text with the danda `।`.

The registry for all three is code in `backend/verdictum/languages.py` (`PROFILES`, `profile_spec`); rows store only
the codes. Shared Unicode handling (invisible code points, Devanagari folding) lives in `backend/verdictum/text/`;
reuse it instead of writing new normalisation. Existing data is Hungarian (`hu`) everywhere, and a `hu` firm must
behave exactly as before any multilingual change.

## AI settings and costs

- `VERDICTUM_LLM_PROVIDER` is `demo` by default (offline, deterministic, free), else `anthropic` (direct API) or
  `bedrock`. **No paid Claude API call** (API, Bedrock, token counting) without the product owner's go-ahead;
  tests and gates use the demo provider or fake SDK clients.
- **Model and effort per AI feature** (analysis, draft, revise, qa, ocr): a deployment default
  (`VERDICTUM_AI_MODEL_<FEATURE>`, empty means `VERDICTUM_ANTHROPIC_MODEL` = `claude-opus-5-5`, and
  `VERDICTUM_AI_EFFORT_<FEATURE>`), which **only a firm administrator** can override with Opus 5.5, Sonnet 5.5 or
  Haiku 5.5 (Admin > Settings; `GET`/`PATCH /api/admin/ai-settings`; `firms.ai_model_settings`, migration `0004`;
  audited as `firm.ai_model_settings_changed`). `backend/verdictum/ai/model_choice.py` (`resolve`) is the only
  place that decides. Haiku 5.5 is sent without the server-side fallback.
- **The default efforts stay as they are:** analysis, draft and revise `high`, qa `medium`, ocr `low` (the owner:
  "use these effort as usual please. do not change all to HIGH."). Q&A uses the 1-hour prompt cache
  (`VERDICTUM_AI_QA_CACHE_TTL=1h`); analysis, drafting and revision the 5-minute one.
- **Batch drafting** (FU-8, the owner's decision of 2026-11-03: drafting only, admin only, an e-mail to the lawyer):
  where a firm administrator switched it on (`firms.ai_batch_drafting`, migration `0006`; `batch_drafting` of
  `PATCH /api/admin/ai-settings`), draft generation submits each AI section to the Message Batches API at half
  price (`ai/batch.py`, `ai_usage.batch`, `pricing.BATCH_PRICE_FACTOR`, the 1-hour cache) and the job waits with
  `jobs.JobDeferred`; `services/draft_emails.py` mails the lawyer. Not on Bedrock; `VERDICTUM_AI_BATCH_ENABLED`
  forbids it per deployment; the demo provider simulates batches. Analysis and revisions never use batches.
- Prices per model are in `ai/pricing.py`; costs, budgets and model trade-offs in `docs/ai-costs.md`; the admin
  setting in the README section "AI model and effort per feature (firm admins only)".

## Pull requests and CI

- One branch per change, from an up-to-date `main` (`fix/…`, `feature/…`, `docs/…`). Split dependent work into
  small stacked PRs: one branch per PR, each true and tested on its own. Run lint, types and the affected tests
  before pushing (`docs/development.md` §14).
- A PR description follows the template `docs/pull_request_template.md` (title with the OB or FU ids at the end,
  What changed, Why, How it was tested, Checklist). GitHub fills it in only on the website: with
  `gh pr create --body`, write the same sections yourself.
- CI (`.github/workflows/ci.yml`) runs on every pull request, stacked ones included. GitHub Actions minutes are
  limited (private repository, 2,000 free minutes a month; the owner's choice of 2026-11-02 is in
  `USER_DECISIONS.md`): a pull request runs `Changes`, `Backend` (SQLite suite in parallel, then the
  PostgreSQL-only tests), `Frontend`, `Sample documents` and `Container images`; one that touches only `docs/` or
  top-level `*.md` files runs `Changes` and `Docs check` (about a minute); the full suite on PostgreSQL
  (`Backend (full suite on PostgreSQL)`) runs only on pushes to `main`. The functional Playwright journeys have a
  workflow of their own, `.github/workflows/browser-journeys.yml`: on every pull request that changes code (anything
  outside `docs/` and top-level `*.md` files; the owner's rule of 2026-11-17, which replaced the choice of 2026-11-05
  to run them weekly and by hand only), weekly on Monday and by hand; about 19 minutes a run, so a code pull request
  costs about 19 more Actions minutes. Since 2026-11-13 it also compares the five key screens with their Linux
  baselines (FU-33). Push as few times as possible: every push
  starts a run, and a cancelled run still costs the minutes it used. A commit that only records a pull request
  number carries `[skip ci]` in its message. Do not change `.github/` in a feature PR.
- The product owner (2026-10-28): "merge all the PRs as well yourself if you are raising it after CI passes. Do not wait
  for me to merge." Merge with a merge commit (`gh pr merge N --merge`), bottom-up, once every job that ran is green,
  the *Browser journeys* run of a code pull request included (skipped jobs are expected; after a `[skip ci]` commit, the
  run of the commit before it counts). After the merge, check that the full PostgreSQL suite of the `main` run passes,
  and fix a failure at once. This covers the PRs you raise, not the open Dependabot PRs. There is no branch protection
  (private repository, free plan), so nothing stops a red merge: check CI yourself.
- **Stacked-PR trap:** before merging an upper PR, retarget it to `main` (`gh pr edit N --base main`); otherwise it
  merges into the lower branch, not `main` (#22 and #23 did, and needed the landing PR #24). Order: merge the
  lowest PR, retarget the next one to `main`, delete the merged branch (`git push origin --delete <branch>`;
  GitHub also retargets on deletion, but do not rely on it), then merge the next. Retargeting starts no CI run; if
  `main` changed in between, push a commit to the upper branch so CI runs against `main` again.
- A push to `main` cancels the earlier `main` runs (`concurrency`); after several merges wait for the last one.
- Details: `docs/development.md` §14.1.

## Local pitfalls

- **Git worktrees** (`docs/development.md` §14.3): the backend is installed editable from the main checkout; run
  a worktree's tests from `<worktree>/backend` with the main checkout's Python and set
  `PYTHONPATH=<worktree>/backend` so that nothing falls back to the main checkout's editable install. The `make`
  targets and `test-pg.sh` use the checkout's own `.venv`: run the PostgreSQL suite from the main checkout. A
  worktree's `frontend/node_modules` can be a junction to the main checkout's, created from Git Bash with
  `cmd //c mklink //J "<worktree>\frontend\node_modules" "<main>\frontend\node_modules"` (`//J`, quoted paths).
  Before `git worktree remove`, delete only the link: Git Bash `rm <worktree>/frontend/node_modules` (no `-r`,
  no trailing slash), `cmd //c rmdir "<path>"`, or PowerShell `(Get-Item <path>).Delete()`. Never run
  `rm -rf .../node_modules/` (trailing slash) or any recursive delete aimed at the link: it empties the main
  checkout's `node_modules`.
- **No Prettier** in this repository: never run `npx prettier` (it would reformat every file). Python is 110
  columns (ruff); Markdown in `README.md`, `CLAUDE.md` and `docs/` is wrapped at 120 columns, tables excepted.
- **Vitest** runs with `maxWorkers: '50%'` and a 15-second timeout per test (`frontend/vite.config.ts`). In a
  component test, enter text with `enterText(user, field, text)` from `frontend/src/test/utils.tsx` (one input
  event: it clicks the field, then pastes) rather than with `user.type`, which re-renders the form, usually the
  whole page, once per character (FU-11, FU-18); keep `user.type` only where the keys themselves are tested
  (Enter that submits, a code or number field that reacts to each key). If a test still times out on a loaded
  machine, rerun its file alone or the suite with `npx vitest run --maxWorkers=3` before calling it a failure.
- **Dated test counts** live in `README.md`, `docs/testing.md` §1, `docs/requirements-traceability.md` (NF-13) and
  `docs/vision.md`; update them together, after a full run, in a commit of their own.
- **Local SQLite dev database:** `create_dev_schema` adds missing tables, not columns. A `backend/data/verdictum.db`
  older than a migration fails with `no such column` (e.g. `firms.ai_model_settings`); delete it, or stamp and
  upgrade it (`docs/development.md` §4).
- **Devanagari on Windows:** piped Python output is cp1252, so printing Hindi or Marathi text needs
  `python -X utf8`. Hindi and Marathi texts are machine-written; record new ones in `docs/translations.md`.
- **Docker checks:** note what exists first (images, volumes, networks, containers, `docker system df`), build one
  image at a time, use your own compose project name (`docker compose -p <name>`; the default is `verdictum`), and
  afterwards remove only the images, volumes, networks and build cache the check created.
- Demo stack logins (seeded accounts, public demo password): README "Demo data (evaluation only)" and
  `docs/development.md` §7.1.

## Working conventions

- Match the surrounding code: naming, docstrings, comment density. Backend is `mypy --strict` and ruff; frontend is
  strict TypeScript and ESLint. Every user-visible string goes through i18n in all four locale bundles.
- Use the test factories in `backend/tests/factories.py` (`make_firm`, `make_case`, `make_document`,
  `make_template`, ...) rather than building rows by hand.
- Keep documentation true: when a change makes a statement in `README.md` or `docs/` false, fix it in the same
  change. Statutory or linguistic statements that need expert review carry a "verify" tag.
- Commit messages are short and descriptive; do not commit generated files, local databases (`backend/data/`) or
  build output.

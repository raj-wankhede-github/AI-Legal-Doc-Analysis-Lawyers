# CLAUDE.md

Guidance for AI coding agents working in this repository. Humans: start with [README.md](README.md) and
[docs/README.md](docs/README.md).

## What Verdictum is

A self-hosted, multi-tenant legal workspace for law firms: lawyers upload case documents (PDF, DOCX, scans with
Tesseract OCR), search them, run a guided AI analysis (facts, issues, evidence), ask questions with cited sources,
and draft documents from firm templates, with every AI statement tied to a verified quote from the case documents.
It is Hungarian-first (Hungarian legal profile, prompts and documents); a second legal profile, India, works with
English, Hindi and Marathi content. The India profile was built in five phases and merged into `main`; its design
and the decisions taken after it are in `docs/design/indic/` (where that folder disagrees with the code or
`docs/`, the code and `docs/` are right). The AI provider is Claude (direct API or Amazon Bedrock) or an offline
demo provider that needs no API key.

## Repository layout

| Path | What it is |
|---|---|
| `backend/verdictum/` | Python 3.12 package: FastAPI `api/` (thin routers, `deps.py` for auth, tenancy, case roles), `services/` (domain logic, `ingestion/`), `ai/` (provider, `demo/`, `prompts/*.md`, `schemas/`, quote `verification.py`), `models/` (SQLAlchemy), `schemas/` (Pydantic), `security/`, `languages.py` (registry of content languages, legal profiles and UI locales) and `text/` (Unicode and Devanagari text utilities, word lists), `legal_content/` (taxonomies of both profiles, India starter templates), `ocr_selftest.py` (Tesseract check of the OCR proof pages; not a `cli.py` subcommand), `worker.py`, `jobs.py`, `cli.py`, `seed.py` |
| `backend/alembic/versions/` | Migrations (`0001_initial`, `0002_languages_and_legal_profile`, `0003_prefix_search_index`, `0004_firm_ai_model_settings`, ...): schema, PostgreSQL RLS, grants, triggers, search indexes |
| `backend/tests/` | pytest suite; shared helpers in `factories.py` and `conftest.py`; golden snapshots in `golden/` (Hungarian demo outputs; search statements and results without Devanagari digits) |
| `frontend/` | React 19 + TypeScript SPA (Vite, Mantine, TanStack Query, i18next); `src/i18n/locales/{en,hu,hi,mr}/` |
| `frontend/e2e/` | Playwright screenshot specs, one per demo firm (`screenshots.spec.ts`, `screenshots-in.spec.ts`; not a functional suite; not run in CI) |
| `samples/` | Fictional Hungarian sample case; `samples/in/` and `samples/ocr-smoke/` fictional Indian documents and OCR proof pages; generators and checks in `samples/source/` |
| `docs/` | Architecture, data model, API, security, testing, deployment, ADRs (`docs/adr/`); screenshots in `docs/images/screenshots/` (Hungarian, locked), `screenshots-en/` and `screenshots-in/{en,hi,mr}/` (Indian demo firm) |
| `deploy/`, `docker-compose.yml`, `.github/workflows/ci.yml` | Caddy, PostgreSQL roles, scripts, compose stack, CI |

## Commands

Run from the repo root in Git Bash (Windows) or a POSIX shell. `make help` lists the targets. On Windows the
backend Python is `backend/.venv/Scripts/python`; elsewhere `backend/.venv/bin/python`.

| Task | Command |
|---|---|
| Set up | `make venv`, then `make install` (backend editable with dev tools, `npm ci`) |
| Run locally (SQLite, demo AI) | `make dev-api`, `make dev-worker`, `make dev-web` (open `http://localhost:5173`) |
| Demo data | `make seed` (local database), `make stack-seed` (running Docker stack) |
| Lint | `make lint` (ruff check + format check, ESLint); fix with `make format` |
| Types | `make typecheck` (mypy `--strict`, `tsc -b --noEmit`) |
| Tests, SQLite | `make test-backend` (`ARGS="-k name"` to filter), `make test-frontend`, or `make test` for both |
| Tests, PostgreSQL 17 | `make test-pg` (whole suite) or `make test-pg ARGS="-m postgres"` (RLS, migrations); without make `bash deploy/scripts/test-pg.sh` (extra arguments go to pytest); needs Docker, uses a throwaway container |
| Frontend build | `cd frontend && npm run build` |
| Security scanners | `make security` (bandit, pip-audit, npm audit) |
| Docker stack | `make up`, `make down`, `make logs`, `make ps` (needs `.env` from `.env.example`) |
| Sample documents | in a separate virtualenv: `pip install -r samples/source/requirements.txt`, then `VERDICTUM_SAMPLES_STRICT=1 python -m pytest samples/source/tests` (without the tooling the tests skip silently; strict mode makes that an error) and `python samples/source/verify_samples.py --set hu` (or `--set in`, `--set ocr-smoke`) |
| Screenshots | `cd frontend && npm run screenshots` (English set, against a seeded stack; `npm run screenshots:in` for the Indian demo firm in English, `screenshots:in:hi` and `screenshots:in:mr` for its Hindi and Marathi subsets; see `frontend/e2e/README.md`) |
| OCR self-test | `make ocr-smoke` (builds the api image as `verdictum-indic-verify/api:indic`, runs `python -m verdictum.ocr_selftest` on `samples/ocr-smoke` in it; deletes nothing). With a local Tesseract (`hun`, `eng`, `hin`, `mar`): `cd backend && .venv/Scripts/python -m verdictum.ocr_selftest --fixtures ../samples/ocr-smoke` (`--report-only`: sanity gates only; `--tessdata-dir DIR`: compare other models) |
| Language smoke test | `python deploy/scripts/smoke_languages.py --base-url http://localhost:8080 --email … --hu-email …` against a running stack (passwords from `VERDICTUM_SMOKE_PASSWORD` and `VERDICTUM_SMOKE_HU_PASSWORD`; it leaves two cases behind) |

Without GNU make, run the recipe from the `Makefile` directly. The full backend suite takes several minutes; use
`-k` or a test file while iterating, and run the full suites before declaring work done.

## Non-negotiable invariants

- **Tenant isolation, twice.** Every tenant query filters by `firm_id` and case membership in the application
  (`api/deps.py`: `get_case_for_user`, `load_case_scoped`; anything outside the caller's scope returns 404). On
  PostgreSQL, Row-Level Security (`ENABLE` + `FORCE`) is the second line: `db.set_tenant` sets `app.firm_id` per
  transaction. A new tenant table needs an RLS policy and grants in its migration and an entry in `RLS_TABLES` in
  `tests/test_migrations.py`. Never rely on only one of the two layers.
- **Every schema change has an Alembic migration** (a new revision; never edit a released one), with a working
  `downgrade()`. Check with `alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head` and
  `alembic check` (no drift against the ORM), and run `make test-pg ARGS="-m postgres"`. PostgreSQL databases must
  be UTF-8.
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
- **No secrets in the repository.** No `.env` files, keys, tokens or real client documents; `.env.example` holds
  placeholders only. All sample data is fictional. Logs never contain document text, passwords, tokens or keys.
- **Tests are not weakened or deleted to make them pass.** Fix the cause; change a test only when the intended
  behaviour changes, and say so.

## Languages model

Three independent notions; never derive one from another:

- **UI locale** (`users.locale`: `en`, `hu`, `hi`, `mr`; default `en`): interface language only. It never changes
  documents, OCR, search or AI output. Hindi and Marathi bundles are machine-translated and lazy-loaded; every key
  exists in all four bundles (parity test). Translation rules and review status: `docs/translations.md`.
- **Content language** (`hu`, `en`, `hi`, `mr` on cases, documents and chunks): the language of a document's text.
  It selects the Tesseract models (hu `hun+eng`, en `eng`, hi `hin+eng`, mr `mar+eng`), the stored page label and
  the search configuration. It is chosen explicitly at upload (default: the case, then the firm) and is never
  changed by ingestion; a disagreement only adds the `language_mismatch` warning.
- **Legal profile** (`firms.legal_profile`: `hu` or `in`): the jurisdiction pack (taxonomy, templates, prompts,
  allowed languages, timezone).

Punctuation: Marathi text ends sentences with the full stop `.` (never the danda), Hindi text with the danda `।`.

The registry for all three is code in `backend/verdictum/languages.py` (`PROFILES`, `profile_spec`); rows store only
the codes. Shared Unicode handling (invisible code points, Devanagari folding) lives in `backend/verdictum/text/`;
reuse it instead of writing new normalisation. Existing data is Hungarian (`hu`) everywhere, and a `hu` firm must
behave exactly as before any multilingual change.

## Working conventions

- Match the surrounding code: naming, docstrings, comment density. Backend is `mypy --strict` and ruff; frontend is
  strict TypeScript and ESLint. Every user-visible string goes through i18n in all four locale bundles.
- Use the test factories in `backend/tests/factories.py` (`make_firm`, `make_case`, `make_document`,
  `make_template`, ...) rather than building rows by hand.
- Keep documentation true: when a change makes a statement in `README.md` or `docs/` false, fix it in the same
  change. Statutory or linguistic statements that need expert review carry a "verify" tag.
- Commit messages are short and descriptive; do not commit generated files, local databases (`backend/data/`) or
  build output.

# Verdictum – end-to-end tests (Playwright)

End-to-end specs live in this folder (`*.spec.ts`). They drive the real UI against a running
stack; nothing is mocked.

So far the only spec is `screenshots.spec.ts`. It signs in and captures the screenshots shown in
the [README](../../README.md#screenshots) and in [docs/screenshots.md](../../docs/screenshots.md);
it does not carry out the workflows (upload, analysis, Q&A, drafting, export). Functional
end-to-end tests are not written yet, and Playwright does not run in CI.

| File | Purpose |
|---|---|
| `screenshots.spec.ts` | Captures the README screenshots (`docs/images/screenshots/01-login.png` … `22-english-ui.png`) |
| `support/app.ts` | Worker-scoped signed-in page, navigation, "page is settled" checks, screenshot writer |
| `support/demo.ts` | The demo seed contract (sample case, file names) and read-only id lookups |
| `support/i18n.ts` | Reads UI labels from `src/i18n/locales/*` so selectors match the app's own texts |

## Prerequisites

The specs need the demo seed (`python -m verdictum.seed`) and the offline `demo` LLM provider
(no Claude API calls, deterministic output). Either stack works:

**Docker (local evaluation profile of `.env.example`, Caddy on <http://localhost:8080>):**

```bash
cp .env.example .env              # fill in the secrets as described in docs/deployment.md
docker compose up -d --build      # VERDICTUM_LLM_PROVIDER=demo is the .env.example default
make stack-seed                   # = docker compose --profile demo run --rm seed
```

**Local development:**

1. Backend on `http://localhost:8000` with the demo seed loaded:

   ```bash
   cd backend
   .venv/Scripts/python.exe -m verdictum.seed
   VERDICTUM_LLM_PROVIDER=demo VERDICTUM_WORKER_EMBEDDED=true .venv/Scripts/python.exe -m uvicorn verdictum.main:app --port 8000
   ```

2. Frontend on `http://localhost:5173` (`npm run dev`, or `npm run build && npm run preview` —
   both proxy `/api` to the backend and use port 5173, which is in the backend's default
   `VERDICTUM_ALLOWED_ORIGINS`).

Browsers (once per machine): `npx playwright install chromium`.

## Running

```bash
npm run e2e                                          # all specs (default target: http://localhost:5173)
npm run screenshots                                  # e2e/screenshots.spec.ts only
E2E_BASE_URL=http://localhost:8080 npm run screenshots   # against the docker-compose stack (Caddy)
```

PowerShell: `$env:E2E_BASE_URL='http://localhost:8080'; npm run screenshots`.

| Variable | Default | Meaning |
|---|---|---|
| `E2E_BASE_URL` | `http://localhost:5173` | Stack under test |
| `E2E_PASSWORD` | `Verdictum-Demo-2026!` | Password of the demo accounts (set it when the seed ran with its own password) |

Artifacts (traces, failure screenshots) go to `frontend/test-results/` (git-ignored). The README
screenshots are written to `docs/images/screenshots/` and are meant to be committed.

## Demo accounts (seed)

All firms, people and companies are fictional; the addresses use the reserved `.example` domain.
The password comes from `--password-stdin` or `VERDICTUM_SEED_PASSWORD`; the default
`Verdictum-Demo-2026!` applies outside production and only for a localhost `VERDICTUM_PUBLIC_URL`
(the local evaluation profile uses `http://localhost:8080`). In Docker the variable reaches the
seed container only when handed over with
`docker compose --profile demo run --rm -e VERDICTUM_SEED_PASSWORD seed` (see
[docs/development.md §7.1](../../docs/development.md#71-demo-data)).

| Firm | Role | E-mail | Name |
|---|---|---|---|
| Kovács & Társai Ügyvédi Iroda | Admin | `admin@kovacs-tarsai.example` | Dr. Kovács Anna |
| Kovács & Társai Ügyvédi Iroda | Lawyer | `lawyer@kovacs-tarsai.example` | Dr. Szabó Péter |
| Kovács & Társai Ügyvédi Iroda | Assistant | `assistant@kovacs-tarsai.example` | Nagy Eszter |
| Kovács & Társai Ügyvédi Iroda | Lawyer, MFA on (display only, cannot sign in) | `toth.marton@kovacs-tarsai.example` | Dr. Tóth Márton |
| Horváth Legal Kft. (tenant-isolation checks) | Admin | `admin@horvath-legal.example` | Dr. Horváth Gábor |

Firm A also has a pending invitation for `gyakornok@kovacs-tarsai.example` and the sample case
"Építő-Mester Kft. kontra Lakóház Beruházó Zrt." (`KT/2026/0412`, the five files of `samples/`)
with analyses, Q&A and drafts. The screenshot spec signs in as `admin@kovacs-tarsai.example`.

## Screenshot spec

- One test per image; every test starts with a full page load, so a failure does not block the
  others (a failed test restarts the worker, which signs in again).
- Shots are 1440 px wide. `snap()` in `support/app.ts` takes the size per shot:
  - the 900 px viewport by default;
  - `fullPage` (`04`, `05`, `06`, `18`, `21`): the viewport is grown to the page height (instead
    of Playwright's `fullPage` stitching), so the fixed header and the navigation are laid out
    for the full height;
  - `clipTo` (`07`, `13`, `19`, `22`): the same, then the image ends just below a given element
    (the search card, the drafts table, the purpose breakdown, the workflow steps);
  - `height` (`08`–`10` at 1600 px, `15` sized to the comparison dialog): a taller viewport at the
    current scroll position. `12` sizes the viewport so the last two answers and the question box
    fit exactly.
- `11` scrolls the source drawer back to its top after it centred the quote, so the document name,
  the verification badge and the highlighted quote are all in view, and tries the next verified
  source if the quote would be below the fold. `20` filters the audit log to the lawyer who did
  the seeded work, so the screenshot runs' own sign-ins and language switches are not shown.
  `22` shows the case overview in English.
- The project starts Chromium with `--lang=hu-HU`: `locale` sets only `navigator.language`, while
  native controls such as the audit log's date inputs follow the browser's UI language (the field
  order becomes Hungarian; the placeholder letters may still be English, depending on the browser
  build).
- The signed-in UI follows the language saved on the account. Every page load re-applies
  Hungarian (another browser signed in as the same demo user may have switched it), and each
  shot asserts `<html lang>` before it is written (`22-english-ui.png` expects English).
- Before each shot the page must be settled: no loading indicators or skeletons, no toasts, no
  tooltips, fonts and images loaded, no scrolling in progress. Animations are disabled
  (`reducedMotion: 'reduce'`, `animations: 'disabled'`).
- Content that depends on the seed (document count, OCR badge, three Q&A exchanges, v1–v3 of the
  Keresetlevél draft …) is checked with soft assertions: the image is still written and the
  test is reported as failed.
- Side effects on the demo account: the UI language is switched to English and back (it is saved
  on the account), and the MFA setup is opened and cancelled without enrolment. For
  `21-account-security.png` the TOTP QR code and secret are hidden (`visibility: hidden`) and
  covered by opaque, labelled boxes while the image is taken (`cover` option of `snap()`), so
  neither is ever captured; both are restored afterwards.
- Reseed before a final capture (`docker compose down -v`, `up -d`, the seed): the seed's
  invitation expires 72 hours after the seed, and a fresh database has no sessions or audit
  entries from other browsers.

## Conventions

- The UI defaults to Hungarian; the Playwright config sets `locale: 'hu-HU'` and
  `timezoneId: 'Europe/Budapest'`. Select elements by role and accessible name
  (`page.getByRole('button', { name: tr('auth:login.submit') })`) rather than CSS classes
  (Mantine component classes come from CSS modules). Take the names from the locale bundles with
  `tr()` from `support/i18n.ts` instead of hard-coding Hungarian strings.
- Useful stable hooks: `data-testid="user-menu"`, `data-testid="demo-badge"`,
  `data-testid="passage-text"`, `[data-support]` on grounding badges, `[data-status]` on
  status badges, `[data-error-code]` on error alerts, `[data-step]`/`[data-state]` on workflow
  and analysis steps, `[data-chunk-id]`/`[data-highlighted]` in the document viewer.
- Log in through the real login form (`signIn()` in `support/app.ts`; cookies are HttpOnly and
  SameSite=Strict — do not try to inject session cookies).
- Background work (ingestion, analysis, drafting) is asynchronous: wait for UI state
  (`StatusBadge` "Feldolgozva" / "Sikeres", polling indicators gone) with
  `expect(...).toBeVisible({ timeout })`, never with fixed sleeps.

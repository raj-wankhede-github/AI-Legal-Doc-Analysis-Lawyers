# Verdictum – end-to-end tests (Playwright)

End-to-end specs live in this folder (`*.spec.ts`). They drive the real UI against a running
stack; nothing is mocked.

So far the only spec is `screenshots.spec.ts`. It signs in and captures the screenshots shown in
the [README](../../README.md#screenshots) and in [docs/screenshots.md](../../docs/screenshots.md),
in English or in Hungarian (`E2E_LANG`); it does not carry out the workflows (upload, analysis,
Q&A, drafting, export). Functional end-to-end tests are not written yet, and Playwright does not
run in CI.

| File | Purpose |
|---|---|
| `screenshots.spec.ts` | Captures the README screenshots: English set in `docs/images/screenshots-en/` (`01-login.png` … `23-language-menu.png`), Hungarian set in `docs/images/screenshots/` (`01-login.png` … `22-english-ui.png`) |
| `support/app.ts` | Worker-scoped signed-in page, navigation, language dropdown, "page is settled" checks, screenshot writer |
| `support/demo.ts` | The demo seed contract (sample case, file names) and read-only id lookups |
| `support/i18n.ts` | Run language (`E2E_LANG`); reads UI labels from `src/i18n/locales/*` so selectors match the app's own texts |
| `run-screenshots.js` | Launcher behind `npm run screenshots` / `screenshots:hu`: runs the screenshot spec with `E2E_LANG` set by the script |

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
npm run screenshots                                  # e2e/screenshots.spec.ts only, English set
E2E_OVERWRITE_HU_SET=1 npm run screenshots:hu        # Hungarian set (overwrites docs/images/screenshots/)
E2E_BASE_URL=http://localhost:8080 npm run screenshots     # against the docker-compose stack (Caddy)
npm run screenshots -- --grep "19 admin"             # extra arguments go to Playwright
```

PowerShell: `$env:E2E_BASE_URL='http://localhost:8080'; npm run screenshots`.

The two npm scripts set `E2E_LANG` themselves through `e2e/run-screenshots.js` (no shell; it also
works in `cmd.exe`, where npm runs scripts on Windows), and they override an `E2E_LANG` left in
the shell: the script name alone decides which folder is written. Run directly
(`npx playwright test e2e/screenshots.spec.ts`), the spec reads `E2E_LANG` from the environment.

| Variable | Default | Meaning |
|---|---|---|
| `E2E_BASE_URL` | `http://localhost:5173` | Stack under test |
| `E2E_LANG` | `en` | UI language of the run and output folder: `en` → `docs/images/screenshots-en/`, `hu` → `docs/images/screenshots/`; any other value fails at start-up (set by the `screenshots` / `screenshots:hu` scripts) |
| `E2E_OVERWRITE_HU_SET` | unset | `1` allows a Hungarian run to overwrite the published Hungarian set in `docs/images/screenshots/`; without it `npm run screenshots:hu` stops before Playwright starts and `snap()` refuses to write there |
| `E2E_PASSWORD` | `Verdictum-Demo-2026!` | Password of the demo accounts (set it when the seed ran with its own password) |

Artifacts (traces, failure screenshots) go to `frontend/test-results/` (git-ignored). The README
screenshots are meant to be committed. Each run writes only into its own language's folder:
`snap()` refuses any path outside it, and an English run refuses to write into
`docs/images/screenshots/`, so capturing the English set never touches the Hungarian one. The
Hungarian set is kept as published (it predates the language dropdown): a Hungarian run writes
there only with `E2E_OVERWRITE_HU_SET=1` (PowerShell: `$env:E2E_OVERWRITE_HU_SET='1'`), and
re-capturing it replaces all 22 images, including the old HU/EN switch with the dropdown.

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
- Shots are 1440 px wide (except the `23` crop). `snap()` in `support/app.ts` takes the size per
  shot:
  - the 900 px viewport by default;
  - `fullPage` (`04`, `05`, `06`, `18`, `21`): the viewport is grown to the page height (instead
    of Playwright's `fullPage` stitching), so the fixed header and the navigation are laid out
    for the full height;
  - `clipTo` (`07`, `13`, `19`, Hungarian `22`): the same, then the image ends just below a given
    element (the search card, the drafts table, the purpose breakdown, the workflow steps);
  - `region` (`23`): only the box around a few elements (the right-hand part of the header and
    the open language list), padded by `regionMargin`; `hide` makes elements invisible for the shot
    (`23` hides the page content behind the list, which the small crop would cut through) and
    `scale: 'device'` keeps the device pixels of a high-DPI context;
  - `height` (`08`–`10` at 1600 px, `15` sized to the comparison dialog): a taller viewport at the
    current scroll position. `12` sizes the viewport so the last two answers and the question box
    fit exactly.
- `11` scrolls the source drawer back to its top after it centred the quote, so the document name,
  the verification badge and the highlighted quote are all in view, and tries the next verified
  source if the quote would be below the fold. `20` filters the audit log to the lawyer who did
  the seeded work, so the screenshot runs' own sign-ins and language switches are not shown.
- `22` shows the UI in the other language, switched with the header dropdown and switched back
  afterwards: the English set has `22-hungarian-ui.png` (the dashboard after picking Magyar), the
  Hungarian set `22-english-ui.png` (the case overview in English).
- `23-language-menu.png` (English set only) shows the open language dropdown: English (selected),
  Magyar, Hindi and Marathi. It is captured at 2× in its own browser context
  (`newSignedInPage(..., 2)`, a second session of the demo admin that is signed out afterwards), so
  the small crop stays sharp in a gallery. The test checks that Hindi and Marathi are selectable
  (not `aria-disabled`) and carry the *MT* badge. The committed image was taken on 2026-10-19,
  when they were still greyed out as *Coming soon*; it has not been retaken since.
- `19` checks the amount format of the UI language (English `US$50.00`, Hungarian `50,00 USD`).
- Chromium starts with `--lang` and `locale` set to `en-GB` or `hu-HU` (the app's own `Intl`
  locales). `locale` sets only `navigator.language`, while native controls such as the audit
  log's date inputs follow the browser's UI language. With `hu-HU` the field order becomes
  Hungarian (the placeholder letters may still be English, depending on the browser build); on
  Windows, Chromium shows every English locale as `mm/dd/yyyy`.
- A new browser starts in English, the app's default. The Hungarian run picks Magyar in the
  dropdown on the sign-in page (`01`, stored on the device) and after signing in (saved on the
  account). The signed-in UI follows the language saved on the account, so every page load
  re-applies the run's language (another browser signed in as the same demo user may have
  switched it), and each shot asserts `<html lang>` before it is written (`22` expects the other
  language).
- Before each shot the page must be settled: no loading indicators or skeletons, no toasts, no
  tooltips, fonts and images loaded, no scrolling in progress. Animations are disabled
  (`reducedMotion: 'reduce'`, `animations: 'disabled'`).
- Content that depends on the seed (document count, OCR badge, three Q&A exchanges, v1–v3 of the
  Keresetlevél draft …) is checked with soft assertions: the image is still written and the
  test is reported as failed.
- Side effects on the demo account: the UI language is set to the run's language, switched to
  the other one for `22` and back (it is saved on the account), and the MFA setup is opened and
  cancelled without enrolment. For `21-account-security.png` the TOTP QR code and secret are
  hidden (`visibility: hidden`) and covered by opaque, labelled boxes while the image is taken
  (`cover` option of `snap()`), so neither is ever captured; both are restored afterwards.
- Reseed before a final capture (`docker compose down -v`, `up -d`, the seed): the seed's
  invitation expires 72 hours after the seed, and a fresh database has no sessions or audit
  entries from other browsers.

## Conventions

- The UI defaults to English; Hungarian is picked in the language dropdown
  (`ensureLanguage()` in `support/app.ts`). The Playwright config sets the browser locale from
  `E2E_LANG` and `timezoneId: 'Europe/Budapest'`. Select elements by role and accessible name
  (`page.getByRole('button', { name: tr('auth:login.submit') })`) rather than CSS classes
  (Mantine component classes come from CSS modules). Take the names from the locale bundles with
  `tr()` from `support/i18n.ts` (the run's language unless one is passed) instead of hard-coding
  UI strings, so the same selectors work in both languages.
- Useful stable hooks: `data-testid="user-menu"`, `data-testid="demo-badge"`,
  `data-testid="language-switch"` (the language dropdown's input; its accessible name is
  `tr('nav.language')`), `data-testid="passage-text"`, `[data-support]` on grounding badges,
  `[data-status]` on
  status badges, `[data-error-code]` on error alerts, `[data-step]`/`[data-state]` on workflow
  and analysis steps, `[data-chunk-id]`/`[data-highlighted]` in the document viewer.
- Log in through the real login form (`signIn()` in `support/app.ts`; cookies are HttpOnly and
  SameSite=Strict — do not try to inject session cookies).
- Background work (ingestion, analysis, drafting) is asynchronous: wait for UI state
  (`StatusBadge` "Processed" / "Succeeded", in Hungarian "Feldolgozva" / "Sikeres", polling
  indicators gone) with `expect(...).toBeVisible({ timeout })`, never with fixed sleeps.

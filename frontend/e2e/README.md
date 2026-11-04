# Verdictum – end-to-end tests (Playwright)

End-to-end specs live in this folder (`*.spec.ts`). They drive the real UI against a running
stack; nothing is mocked.

So far the specs are the two screenshot specs. They sign in and capture the screenshots shown in
the [README](../../README.md#screenshots) and in [docs/screenshots.md](../../docs/screenshots.md):
the Hungarian demo firm in English or Hungarian, the Indian demo firm in English, Hindi or Marathi
(`E2E_FIRM`, `E2E_LANG`). They do not carry out the workflows (upload, analysis, Q&A, drafting,
export). Functional end-to-end tests are not written yet, and Playwright does not run in CI.

| File | Purpose |
|---|---|
| `screenshots.spec.ts` | Hungarian demo firm (`E2E_FIRM=hu`, default): English set in `docs/images/screenshots-en/` (`01-login.png` … `26-account-switched.png`), Hungarian set in `docs/images/screenshots/` (`01-login.png` … `22-english-ui.png`) |
| `screenshots-in.spec.ts` | Indian demo firm (`E2E_FIRM=in`): `docs/images/screenshots-in/en/` (`01-cases-list.png` … `13-language-menu.png`), `hi/` (01, 09, 13) and `mr/` (04, 06, 11) |
| `support/app.ts` | Worker-scoped signed-in page, navigation, language dropdown, "page is settled" checks, screenshot writer |
| `support/demo.ts` | The demo seed contract of both firms (sample cases, file names, `DEMO_IN`) and read-only id lookups |
| `support/firm.ts` | Demo firm of the run (`E2E_FIRM`), its screenshot languages and time zone |
| `support/i18n.ts` | Run language (`E2E_LANG`); reads UI labels from `src/i18n/locales/*` so selectors match the app's own texts |
| `run-screenshots.js` | Launcher behind the `screenshots*` npm scripts: runs the firm's screenshot spec with `E2E_LANG` and `E2E_FIRM` set by the script (`--only` picks screenshots by number) |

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

The Indian spec (`E2E_FIRM=in`) also needs the India demo set of the seed, which the seed loads by default when
`samples/in/` is present (`--only in` loads it alone), and Tesseract with the Marathi model (`mar`) for the
scanned return memo (document 03, screenshot `05`). The Docker image has the Hindi and Marathi models; for a
local backend, install them as described in [docs/development.md](../../docs/development.md).

Browsers (once per machine): `npx playwright install chromium`.

## Running

```bash
npm run e2e                                          # all specs (default target: http://localhost:5173)
npm run screenshots                                  # e2e/screenshots.spec.ts only, English set
E2E_OVERWRITE_HU_SET=1 npm run screenshots:hu        # Hungarian set (overwrites docs/images/screenshots/)
E2E_BASE_URL=http://localhost:8080 npm run screenshots     # against the docker-compose stack (Caddy)
npm run screenshots -- --grep "19 admin"             # extra arguments go to Playwright
npm run screenshots:in                               # Indian demo firm, English (full set)
npm run screenshots:in:hi                            # Indian demo firm, Hindi (01, 09, 13)
npm run screenshots:in:mr                            # Indian demo firm, Marathi (04, 06, 11)
node e2e/run-screenshots.js en --firm in --only 03,05   # a few shots of a set
```

PowerShell: `$env:E2E_BASE_URL='http://localhost:8080'; npm run screenshots`.

The npm scripts set `E2E_LANG` and `E2E_FIRM` themselves through `e2e/run-screenshots.js` (no
shell; it also works in `cmd.exe`, where npm runs scripts on Windows), and they override values
left in the shell: the script name alone decides which folder is written. Run directly
(`npx playwright test e2e/screenshots.spec.ts`), the specs read both from the environment, and each
spec skips itself for the other firm.

| Variable | Default | Meaning |
|---|---|---|
| `E2E_BASE_URL` | `http://localhost:5173` | Stack under test |
| `E2E_FIRM` | `hu` | Demo firm: `hu` (Kovács & Társai, `screenshots.spec.ts`, time zone Europe/Budapest) or `in` (Deshpande & Associates, `screenshots-in.spec.ts`, time zone Asia/Kolkata); any other value fails at start-up |
| `E2E_LANG` | `en` | UI language of the run and output folder. Hungarian firm: `en` → `docs/images/screenshots-en/`, `hu` → `docs/images/screenshots/`. Indian firm: `en`, `hi` or `mr` → `docs/images/screenshots-in/<lang>/`. Any other value or combination fails at start-up |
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

The Indian demo firm (India legal profile) is "Deshpande & Associates, Advocates" (Pune,
`admin@`, `advocate@` and `clerk@deshpande-advocates.example`; Adv. Meera Deshpande, admin, English
UI; Adv. Rohan Patil, lawyer, Marathi UI; Sunita Jadhav, assistant, Hindi UI; a pending invitation
for `junior@deshpande-advocates.example`), with the cheque dishonour case "Mulshi Valley Building
Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)" (`DA/2026/0138`, the five files of
`samples/in/` in English, Hindi and Marathi). `screenshots-in.spec.ts` signs in as
`admin@deshpande-advocates.example`, who must be a member of that case.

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
  (not `aria-disabled`) and carry the *MT* badge. The committed English set was captured on 2026-10-28
  (all 23 shots, together with the Indian set); the Hungarian set is from 2026-10-19.
- `24` to `26` (English set only) show switching between signed-in accounts: `24-add-account.png` (the
  *Add another account* page), `25-account-switcher.png` (the open user menu with *Switch account*, a 2×
  close-up like `23`) and `26-account-switched.png` (the Indian firm's dashboard with the switch notice; the
  pointer rests on the notice, which pauses its auto-close timer, and `snap(..., { keepNotifications: true })`
  keeps it). They share one browser context of their own (`test.describe.serial`; the second account is
  added in `beforeAll`, so `--only 25` works too) and sign out of both accounts at the end. The second account
  is the Indian demo firm's admin, so these three shots need the India demo set of the seed. Added on
  2026-11-04, captured from the local development stack.
- `19` checks the amount format of the UI language (English in rupees, `₹4,797.50` for the demo budget of
  US$50.00 at the default rate; Hungarian `50,00 USD`).
- Chromium starts with `--lang` and `locale` set to `en-GB` or `hu-HU` (the app's own `Intl`
  locales; the Hindi and Marathi runs of the Indian spec use `hi-IN` and `mr-IN`). `locale` sets
  only `navigator.language`; native browser controls would follow the browser's UI language instead.
  The app has none left where this shows: the date fields of the audit log and the usage page are
  the app's own calendar fields (`DayInput`), which write the day in the UI language (*1 Oct 2026*,
  *2026. okt. 1.*). The Hungarian set of 2026-10-19 predates them and still shows the browser's
  native date inputs.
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

## Screenshot spec of the Indian demo firm

- `screenshots-in.spec.ts` registers only the shots of the run language's set (English: 01–13;
  Hindi: 01, 09, 13; Marathi: 04, 06, 11), so `--list` shows exactly the set. The Hindi and
  Marathi runs switch the UI with the header dropdown (saved on the demo admin's account).
- The case data keeps its own language in every set: the Marathi reply (`04`, its last block page
  `¶ 25–30` with the signature and the full fictional-data notice, which page 1 lacks), the scanned
  Marathi return memo read by Tesseract `mar+eng` (`05`, needs the `mar` pack; vision is off for
  new Indian firms), the search for `धनादेश` (`06`), the Marathi complaint (`11`).
- Sizes: the 900 px viewport for `01` and `11`; `fullPage` for `02`–`05` and `10`; `clipTo` for
  `06` (to the end of the results) and `12` (the firm settings card); `height` 1600 px for `07`
  and `08`; `09` sized like the English `12` (the last two answers and the question box); `13` a
  `region` at 2× like the English `23`.
- Fonts: the app renders Devanagari with the bundled Noto Sans Devanagari, so no system font is
  needed for it. That includes the document viewer's serif page text (`04`, `05`), whose font stack
  lists Noto Sans Devanagari before the generic `serif` since 2026-10-27 (`fontStacks.test.ts`
  checks every stack); the committed shots were captured after that change.
- The committed set was captured on 2026-10-28 (Playwright 1.64.1, its Chromium on Windows) from
  the Docker stack with the demo seed; see [docs/screenshots.md](../../docs/screenshots.md#indian-demo-firm-india-legal-profile).
- Soft checks follow the seed: five documents with their languages and the OCR badge on the memo
  (`03`), four Q&A exchanges (`09`), starter templates with their language (`10`), the legal
  profile `in` with the default language `en` (`12`).
- The output folders `docs/images/screenshots-in/<lang>/` are outside the Hungarian set's write
  lock; an Indian run never writes into `docs/images/screenshots/` or `screenshots-en/`.

## Conventions

- The UI defaults to English; the other languages are picked in the language dropdown
  (`ensureLanguage()` in `support/app.ts`). The Playwright config sets the browser locale from
  `E2E_LANG` (`en-GB`, `hu-HU`, `hi-IN`, `mr-IN`) and `timezoneId` from `E2E_FIRM`
  (`Europe/Budapest` or `Asia/Kolkata`). Select elements by role and accessible name
  (`page.getByRole('button', { name: tr('auth:login.submit') })`) rather than CSS classes
  (Mantine component classes come from CSS modules). Take the names from the locale bundles with
  `tr()` from `support/i18n.ts` (the run's language unless one is passed) instead of hard-coding
  UI strings, so the same selectors work in every run language.
- Useful stable hooks: `data-testid="user-menu"`, `data-testid="demo-badge"`,
  `data-testid="language-switch"` (the language dropdown's input; its accessible name is
  `tr('nav.language')`), `data-testid="passage-text"`, `[data-support]` on grounding badges,
  `[data-status]` on
  status badges, `[data-error-code]` on error alerts, `[data-step]`/`[data-state]` on workflow
  and analysis steps, `[data-chunk-id]`/`[data-highlighted]` in the document viewer.
- Log in through the real login form (`signIn()` in `support/app.ts`; the session cookie `vd_session`
  is HttpOnly, and it and the CSRF cookie `vd_csrf` are SameSite=Strict — do not try to inject
  session cookies).
- Background work (ingestion, analysis, drafting) is asynchronous: wait for UI state
  (`StatusBadge` "Processed" / "Succeeded", in Hungarian "Feldolgozva" / "Sikeres", polling
  indicators gone) with `expect(...).toBeVisible({ timeout })`, never with fixed sleeps.

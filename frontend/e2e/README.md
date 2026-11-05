# Verdictum – end-to-end tests (Playwright)

End-to-end specs live in this folder (`*.spec.ts`). They drive the real UI in Chromium against a
running stack; nothing is mocked. `../playwright.config.ts` has two projects:

- **`functional`** (the default): ten user journeys in `functional/`, from sign-in with two-step
  verification to the language switch ([Functional journeys](#functional-journeys)). They carry out
  the workflows (upload, search, analysis, Q&A, drafting, the Word download, the account switcher),
  change data, and write no screenshots. `npm run e2e` and `npm run e2e:functional` run this project
  only.
- **`screenshots`**: the two screenshot specs. They sign in and capture the screenshots shown in the
  [README](../../README.md#screenshots) and in [docs/screenshots.md](../../docs/screenshots.md): the
  Hungarian demo firm in English or Hungarian, the Indian demo firm in English, Hindi or Marathi
  (`E2E_FIRM`, `E2E_LANG`). They check the seeded content of each screen and carry out no workflow.
  The project has `default: false`: it runs only when selected with `--project=screenshots`, which
  the `screenshots*` npm scripts do, so a plain `playwright test` never writes into `docs/images/`.

In CI only the functional journeys run, weekly and by hand: the workflow *Browser journeys*
(`.github/workflows/browser-journeys.yml`, [below](#in-ci-weekly-and-by-hand);
[FU-24](../../docs/follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)). What the
journeys could cover next is
[FU-23](../../docs/follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite).
Why the suite looks the way it does:
[ADR 0018](../../docs/adr/0018-functional-end-to-end-tests-with-playwright.md).

| File | Purpose |
|---|---|
| `functional/mfa.spec.ts` | Journey 01 (sign-in with two-step verification); a file of its own because it keeps no trace and no failure screenshot (Playwright allows these two options only per file) |
| `functional/auth.spec.ts` | Journey 07 (the account switcher across tabs, including the stale tab) |
| `functional/documents.spec.ts` | Journeys 02 (a PDF, a Word file and a scan uploaded until processed), 03 (search) and 04 (the facts analysis step) |
| `functional/ai.spec.ts` | Journeys 05 (Q&A with the source drawer), 06 (drafting, a hand-edited version and the Word download) and 08 (the AI budget switched off and used up) |
| `functional/access.spec.ts` | Journeys 09 (an admin page refused to a lawyer) and 10 (the language switch) |
| `functional/support.ts` | Helpers of the journeys: signing in as any account (`signInAs`, `submitLogin`, `newSignedInPage`), unique names per run (`RUN_STAMP`, `uniqueName`), sample files (`samplePath`), clean-ups of firm-wide or account-wide state that also run after a timeout (`deferCleanup`, `settleCleanup`, `runDeferredCleanups`), notifications and the user menu, API calls from the page with the CSRF header (`api`, `apiJson`, `apiResponse`, `errorCodeOf`, `me`), clear failures on a used-up rate limit (`failOnRateLimit`), TOTP codes (`freshTotp`, `invalidTotp`), opening a case by its reference (`openCase`). Importing it fails unless the run is English against the Hungarian demo firm |
| `screenshots.spec.ts` | Hungarian demo firm (`E2E_FIRM=hu`, default): English set in `docs/images/screenshots-en/` (`01-login.png` … `26-account-switched.png`), Hungarian set in `docs/images/screenshots/` (`01-login.png` … `22-english-ui.png`) |
| `screenshots-in.spec.ts` | Indian demo firm (`E2E_FIRM=in`): `docs/images/screenshots-in/en/` (`01-cases-list.png` … `13-language-menu.png`), `hi/` (01, 09, 13) and `mr/` (04, 06, 11) |
| `support/app.ts` | Worker-scoped signed-in page, navigation, language dropdown, "page is settled" checks, screenshot writer; the demo password (`demoPassword()`) and `CONTENT_TIMEOUT`, which the journeys use too |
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

The functional journeys need a worker for uploads, analyses and drafts (the compose `worker` service,
or `VERDICTUM_WORKER_EMBEDDED=true` as above), the Hungarian demo firm with its sample case and the
second Hungarian firm (Horváth Legal Kft.), which the default seed loads, and a stack nobody uses for
the screenshots ([Data policy](#data-policy)). They do not need the India demo set, and Tesseract is
optional ([the scan journey's two branches](#the-scan-journeys-two-branches)).

The Indian spec (`E2E_FIRM=in`) also needs the India demo set of the seed, which the seed loads by default when
`samples/in/` is present (`--only in` loads it alone), and Tesseract with the Marathi model (`mar`) for the
scanned return memo (document 03, screenshot `05`). The Docker image has the Hindi and Marathi models; for a
local backend, install them as described in [docs/development.md](../../docs/development.md).

Browsers (once per machine): `npx playwright install chromium`.

## Running

```bash
npm run e2e                                          # the functional journeys (default target: http://localhost:5173)
npm run e2e:functional                               # the same, by its explicit name
npm run e2e -- --grep "07 switcher"                  # one journey (the title starts with its number)
E2E_BASE_URL=http://localhost:8080 npm run e2e       # the journeys against the docker-compose stack (Caddy)
npm run e2e -- --list                                # list the journeys without running them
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
left in the shell: the script name alone decides which folder is written. They also pass
`--project screenshots`. Run directly, a screenshot spec needs its project
(`npx playwright test --project=screenshots e2e/screenshots.spec.ts`; without `--project` Playwright
finds no test in it); the specs then read both variables from the environment, and each spec skips
itself for the other firm.

A journey is picked with `--grep` and its number and title (`--grep "10 language switch"`). An
anchored pattern such as `--grep "^10 "` finds nothing, because Playwright matches the pattern
against the project name, the file and the title together.

| Variable | Default | Meaning |
|---|---|---|
| `E2E_BASE_URL` | `http://localhost:5173` | Stack under test |
| `E2E_FIRM` | `hu` | Demo firm: `hu` (Kovács & Társai, `screenshots.spec.ts`, time zone Europe/Budapest) or `in` (Deshpande & Associates, `screenshots-in.spec.ts`, time zone Asia/Kolkata); any other value fails at start-up. The functional journeys need `hu` |
| `E2E_LANG` | `en` | UI language of the run and output folder. Hungarian firm: `en` → `docs/images/screenshots-en/`, `hu` → `docs/images/screenshots/`. Indian firm: `en`, `hi` or `mr` → `docs/images/screenshots-in/<lang>/`. Any other value or combination fails at start-up. The functional journeys need `en`: with another value their files fail to load |
| `E2E_OVERWRITE_HU_SET` | unset | `1` allows a Hungarian run to overwrite the published Hungarian set in `docs/images/screenshots/`; without it `npm run screenshots:hu` stops before Playwright starts and `snap()` refuses to write there |
| `E2E_PASSWORD` | `Verdictum-Demo-2026!` | Password of the demo accounts (set it when the seed ran with its own password) |

Artifacts (traces, failure screenshots, Playwright's `error-context.md`) go to
`frontend/test-results/` (git-ignored; `--output <dir>` picks another folder, so two screenshot runs
at the same time do not clear each other's). The functional journeys write nothing else. The traces
hold what a failed journey typed and saw (the demo accounts' public password, session cookies of the
stack); journey 01 keeps no trace and no screenshot, because they would hold the invitee's password,
TOTP codes and key and the recovery codes, but its `error-context.md` (an accessibility snapshot of
a page at the failure) can still show the key or the codes if it fails while they are on screen.
Treat the folder as secret-bearing for a throwaway stack: do not share it, delete it after use. The
README screenshots are meant to be committed. Each screenshot run writes only into its own
language's folder: `snap()` refuses any path outside it, and an English run refuses to write into
`docs/images/screenshots/`, so capturing the English set never touches the Hungarian one. The
Hungarian set is kept as published (it predates the language dropdown): a Hungarian run writes there
only with `E2E_OVERWRITE_HU_SET=1` (PowerShell: `$env:E2E_OVERWRITE_HU_SET='1'`), and re-capturing
it replaces all 22 images, including the old HU/EN switch with the dropdown.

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

## Functional journeys

The ten journeys follow the product owner's list of 2026-11-04
([USER_DECISIONS.md](../../docs/design/indic/USER_DECISIONS.md#functional-playwright-suite-2026-11-04)).
Each is one test whose title starts with its number, signs in on its own and can run alone with
`--grep`. What each one checks, in detail:
[docs/testing.md §6.1](../../docs/testing.md#61-functional-browser-journeys-playwright).

| # | Journey | Signs in as |
|---|---|---|
| 01 | Sign-in with two-step verification: an invitation accepted, TOTP enrolment with the recovery codes, a wrong code refused, the enrolment's code refused again (replay guard), a fresh code accepted | Firm B's admin, then the invited lawyer |
| 02 | A PDF, a Word file and a scan uploaded on a new case until processed; the scan in the viewer | Firm A's admin |
| 03 | Search of the sample case: hits, page labels and highlights as the API returns them; the empty state | Firm A's admin |
| 04 | The facts analysis step on a new case: refused without documents, then run with guidance; the source verification summary, the parties table and the source drawer | Firm A's admin |
| 05 | Q&A on the sample case with verified citations and the source drawer | Firm A's lawyer |
| 06 | A draft from a firm template, a hand-edited version 2, version 1 kept read-only, the Word download of version 2 | Firm A's lawyer |
| 07 | The account switcher across two tabs, and a stale tab without `BroadcastChannel` refused with `409 account_changed`; sign-out of all accounts | Firm A's admin and firm B's admin |
| 08 | The "AI budget used up" screens. Firm B's budget set to 0 on *Admin > Settings* (AI switched off): the Q&A, facts step and new-draft buttons paused with the notice, `402 ai_budget_exceeded` past the UI. Firm A's budget set to US$0.01, used up by the month's spend: the administrators' "used up" notice on every page and the usage card, the issues and evidence steps and *Start revision* paused. Both budgets restored | Firm B's admin, then firm A's admin |
| 09 | An admin page refused to a lawyer, in the navigation, the page and the API | Firm A's lawyer |
| 10 | A language switch to Magyar saved on the account, kept after a reload, then back to English | Firm A's assistant |

Firm A is Kovács & Társai, firm B Horváth Legal Kft. (the accounts are in the table above).

### The stack

- **Development stack:** the API with the embedded worker on `http://localhost:8000` (SQLite, the
  demo provider, usually without Tesseract) and Vite on `http://localhost:5173`, seeded with
  `python -m verdictum.seed` (see Prerequisites).
- **Docker stack:** PostgreSQL 17, the worker with Tesseract, Caddy on `http://localhost:8080`
  (`E2E_BASE_URL=http://localhost:8080`), seeded with `make stack-seed`.
- The offline demo provider is required: journeys 04 to 06 rely on its outputs for the sample case
  (the facts step recognises the sample case by four of its documents, `required` in
  `backend/verdictum/ai/demo/fixtures/sample_case_documents.json`). No Claude API call is made.
- Rate limiting can stay on (the default); the limits that repeated runs use up are listed under
  [Data policy](#data-policy).
- The project runs one test at a time (`workers: 1`) with 180 seconds per test; the background jobs
  (ingestion, analysis, a draft) are waited for up to 120 seconds each, on what the page shows, never
  with fixed sleeps. A whole run takes about 2½ minutes on a warm development stack.

### Data policy

The journeys **change data**: they create cases, documents, an analysis run, a question, a draft and
a user per run, sign in and out, and change two firms' budgets and a user's language for a while.

- Run them against **their own freshly seeded stack**, never against a stack used to capture the
  published screenshots: the screenshot specs check the seeded content (for example three Q&A
  exchanges on the sample case, or the audit log), and a run of the journeys adds to it. Reseed a
  fresh database before capturing screenshots again.
- **One run at a time per stack.** Journeys 08 and 10 change firm-wide and account-wide state for a
  while (two firms' AI budgets, the assistant's language), so a second run against the same stack at
  the same time can find AI paused, or reset a budget the first run is using, and fail. The firm split
  below keeps the journeys of one run apart, not two runs.
- Each journey changes as little as it can and puts back what it changes, with a soft check, so that
  a failed clean-up does not hide the error that stopped the journey:
  - 02 and 04 delete the case they created (with its documents and run), in `finally`;
  - 06 deletes its draft, in `finally`;
  - 08 restores firm B's monthly AI budget, read before the change (the seed: unlimited), then firm
    A's (the seed: US$50.00), and deletes the case it had to create if firm B had no case with a
    reference number that its admin may start AI work in (the seed has `HL/2026/0007`). A budget of 0
    in firm B or of US$0.01 in firm A found at the start is taken as left over from a killed run,
    reset to the seed's and noted as the annotation `cleanup`;
  - 10 restores the assistant's interface language (English);
  - 01 deactivates the user it invited, or revokes the invitation if it was never accepted, in
    `finally`.
- The restores of 08 and 10 are kept with `deferCleanup` (`functional/support.ts`) until the journey
  has made them itself. Whatever is left runs in the spec file's `afterEach`, which Playwright runs
  after a failure, a timeout and a first Ctrl+C alike: it closes the test's browsers (a timed-out
  test body keeps running until then), signs in as the firm's admin or the assistant in a browser of
  its own, and restores. A timed-out test's own `finally` comes too late for that: Playwright has
  closed its page by then. Only a run killed outright (a second Ctrl+C, a closed terminal) can leave
  firm B's budget at 0, firm A's at US$0.01 or the assistant in Hungarian. The next run of journey 08
  resets both budgets and journey 10 starts by switching to English; until then journeys 04 to 06
  find AI paused in firm A.
- What stays behind after a run: one question on the sample case (05; questions cannot be deleted),
  one deactivated user and its accepted invitation in firm B (01, `e2e-mfa-<stamp>-<n>@horvath-legal.example`),
  audit entries, ended sign-in sessions and AI usage rows (US$0 with the demo provider). After a
  timeout a `finally` comes too late (Playwright has closed the page), so a case of 02 or 04, the
  draft of 06 or the still active invitee of 01 can stay behind as well; their names are unique to
  their run, and no later run counts them.
- The firms are split so that the journeys of one run keep apart: firm B for the two-step sign-in (a
  new user per run) and the switched-off budget; firm A for documents, search, analysis, Q&A,
  drafting, the switcher (with firm B's admin as the second account), the refused lawyer and the
  language switch. Firm A's used-up budget of journey 08 lasts a few seconds, one test at a time
  (`workers: 1`); firm A has the seed's illustrative AI spend of the month, which firm B lacks.
- Re-runnable on a used stack: names are unique per run (`RUN_STAMP`, `Date.now()` in base 36 per
  worker process, so a retry gets a new one), and no journey expects an exact global count.
- **Limits that carry over between runs** (the counters are kept in the database, so restarting the
  API does not reset them): 30 AI requests per hour and user. A run uses 2 of firm A's admin (04: the
  refused start and the run), 2 of firm A's lawyer (05 and 06) and 2 of firm B's admin (08), so about 15
  full runs fit in an hour on one stack; firm A's admin also uploads 7 files per run (the limit is 100
  per hour). A journey refused with `429` fails with a message that names the limit and when it resets
  (`failOnRateLimit`): wait, use a freshly seeded stack, or start a test stack's API with
  `VERDICTUM_RATE_LIMIT_ENABLED=false`.

### The scan journey's two branches

Journey 02 never assumes whether the stack has Tesseract. It reads the branch from the processed
scan (`samples/03_vegszamla_szkennelt.pdf`), asserts it, and records it as the test annotation `ocr`
(in the HTML and JSON reports):

- **With Tesseract** (the Docker stack): the page was read by OCR, its text in the API and in the
  viewer contains the invoice number `EM-2026/0147`, the confidence badge shows the API's rounded
  confidence, the viewer and the documents table show the OCR badge, and there is no
  `ocr_unavailable` warning.
- **Without Tesseract** (a development stack without it): the scan is processed with the translated
  *Text recognition unavailable* warning in the viewer and the table (its tooltip shows the hint), the
  page shows *This page has no extractable text.*, and there is no page text and no OCR badge.
- Anything else (neither read by OCR nor flagged) fails with the scan's warnings; the journey never
  skips.

### Other annotations

- `budget` (08): whether firm A's used-up state was reached. It needs AI spend in the current UTC
  month, which the seed's illustrative usage of the last working days gives; a stack seeded with
  `--no-history`, on the first working day of a month or in an earlier month has none, and then
  only firm B's switched-off budget is checked (`used-up notice NOT checked`).
- `replay-guard` (01): `checked` when the server's clock (the `Date` header of its answer) still had
  the enrolment's time step inside its ±1-step window, so that only the replay guard can have
  refused the reused code; `not conclusive` otherwise (a very slow run, or a server clock ahead).
- `facts` (04): the counts of the facts run; `cleanup` (08): a budget left by a killed run was reset.

### Results

On 2026-11-04 all ten journeys passed twice in a row against the local development stack (SQLite,
the embedded worker, the demo provider, no Tesseract, so journey 02 took the branch without it), in
2.6 and 2.3 minutes, and each one passed alone (5.5 to 34 seconds); Playwright 1.64.1 with its
Chromium on Windows. Journey 08 reached firm A's used-up state (annotation `budget`), and journey
01's replay check ran inside the server's window (annotation `replay-guard`: checked).
The same day all ten passed twice in a row against a freshly built and seeded Docker stack
(`E2E_BASE_URL=http://localhost:8080`: PostgreSQL 17, Caddy, the worker with Tesseract), in 1.4
and 1.5 minutes; journey 02 took the Tesseract branch (annotation `ocr`: Tesseract read the scan,
no warnings), and the annotations of 08, 04 and 01 were as above. No
application file was changed for them (no new test ids). `npx eslint .` and `npx tsc -b --noEmit`
are clean.

### In CI (weekly and by hand)

Since 2026-11-05 the workflow `.github/workflows/browser-journeys.yml` (*Browser journeys*) runs
the journeys against the Docker Compose stack, as above, with the demo seed and fresh random
secrets: weekly on Monday at 03:17 UTC on `main`, by hand, and on a pull request that changes the
workflow file (the product owner's choice of 2026-11-05). It does not run on other pull requests,
so run the journeys before merging a change to a screen they cover: locally, or in CI on the
branch (about 10 Actions minutes):

```bash
gh workflow run browser-journeys.yml --ref <branch>   # or Actions > Browser journeys > Run workflow
gh run watch                                         # follow it
```

A failed run keeps the HTML report and the traces of the failed journeys as the artifact
`browser-journeys-report` for 5 days (`gh run download <run-id>`); open a trace with
`npx playwright show-trace <trace.zip>`. The artifact holds the demo accounts' public password and
the throwaway stack's session cookies, and never journey 01's trace or screenshots.

### Writing a journey

- Import `test` and `expect` from `./support` (it refuses a run in another language or firm), sign in
  with `signInAs()`, and open further browsers with `newPage()` or `newSignedInPage()`.
- Check the server's side with `api()` / `apiJson()` from the page: they send the session's cookies
  and, on unsafe methods, the `X-CSRF-Token` header, and refuse paths outside `/api/`.
- Open the user menu with `openUserMenu()`: a notification can lie over the menu until it closes by
  itself (about 8 seconds), and `dismissNotifications()` closes it the way a user would.
- Give every name `uniqueName()`, delete what the journey made in `finally`, and turn a `429` into a
  clear failure with `failOnRateLimit()`.
- Never print passwords, TOTP secrets, codes or invitation links (no `console.log`, no value in an
  assertion message); the TOTP code is computed in the test (RFC 6238 with `node:crypto`,
  `freshTotp()` waits for a time step the server has not seen yet). Playwright's traces record typed
  values: a journey that types or shows a real secret goes in a file with
  `test.use({ trace: 'off', screenshot: 'off' })` at its top, like `mfa.spec.ts` (Playwright refuses
  these two options inside a `describe`).
- Firm-wide or account-wide state (a budget, a language, a firm setting) is restored with
  `deferCleanup()` before the change and `settleCleanup()` after the journey's own restore, with
  `test.afterEach(({ browser }) => runDeferredCleanups(browser))` in the file.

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
- Log in through the real login form (`signIn()` in `support/app.ts`, `signInAs()` in
  `functional/support.ts`; the session cookie `vd_session` is HttpOnly, and it and the CSRF cookie
  `vd_csrf` are SameSite=Strict — do not try to inject session cookies).
- Background work (ingestion, analysis, drafting) is asynchronous: wait for UI state
  (`StatusBadge` "Processed" / "Succeeded", in Hungarian "Feldolgozva" / "Sikeres", polling
  indicators gone) with `expect(...).toBeVisible({ timeout })`, never with fixed sleeps.

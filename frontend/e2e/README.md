# Verdictum – end-to-end tests (Playwright)

End-to-end specs live in this folder (`*.spec.ts`). They drive the real UI against a running stack;
nothing is mocked. `../playwright.config.ts` has five projects:

- **`functional`** (the default, desktop Chromium): 51 user journeys in 20 spec files of `functional/`,
  53 tests in all, because the two phone journeys run at two sizes ([Functional
  journeys](#functional-journeys)). They carry out the workflows of accounts and sign-in,
  administration, cases, documents, analysis, Q&A, drafting, the Indian demo firm and the Hindi and
  Marathi interface, and check phone widths and accessibility; they change data and write no
  screenshots. `npm run e2e` and `npm run e2e:functional` run this project only.
- **`functional-firefox`** and **`functional-webkit`** (`default: false`): the same journeys in desktop
  Firefox and WebKit, run by hand only with `npm run e2e:browsers`, which runs all three engines one
  after the other ([Firefox and WebKit](#firefox-and-webkit-by-hand)).
- **`screenshots`** (`default: false`): the two screenshot specs. They sign in and capture the
  screenshots shown in the [README](../../README.md#screenshots) and in
  [docs/screenshots.md](../../docs/screenshots.md): the Hungarian demo firm in English or Hungarian, the
  Indian demo firm in English, Hindi or Marathi (`E2E_FIRM`, `E2E_LANG`). They check the seeded content
  of each screen and carry out no workflow. The project runs only when selected with
  `--project=screenshots`, which the `screenshots*` npm scripts do, so a plain `playwright test` never
  writes into `docs/images/`.
- **`visual`** (`default: false`; since 2026-11-12,
  [FU-26](../../docs/follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines), by hand, and in CI
  since 2026-11-13, [FU-33](../../docs/follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)):
  screenshot baselines of five key screens in `visual/`, compared with `toHaveScreenshot()`, in English (leave
  `E2E_LANG` and `E2E_FIRM` unset, as for the journeys) and Chromium. `npm run e2e:visual` compares, `npm run
  e2e:visual:update` writes new baselines
  ([Screenshot baselines](#screenshot-baselines-visual)). It writes nothing into `docs/images/`.

In CI the `functional` and `visual` projects run, in Chromium, on every pull request that changes code (since
2026-11-17, the owner's rule of 2026-11-17), weekly and by hand: the workflow *Browser journeys*
(`.github/workflows/browser-journeys.yml`, [below](#in-ci);
[FU-24](../../docs/follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci), and FU-33 for the `visual`
project). Every new feature ships with unit tests and a journey, or a step in one ([Writing a
journey](#writing-a-journey)). The journeys of 11
onwards came with
[FU-23](../../docs/follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite)
and the product owner's answers of 2026-11-05
([USER_DECISIONS.md](../../docs/design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05)).
Why the suite looks the way it does: [ADR
0018](../../docs/adr/0018-functional-end-to-end-tests-with-playwright.md).

| File | Purpose |
|---|---|
| `functional/mfa.spec.ts` | Journey 01 (sign-in with two-step verification); a file of its own because it keeps no trace and no failure screenshot (Playwright allows these two options only per file) |
| `functional/documents.spec.ts` | Journeys 02 (a PDF, a Word file and a scan uploaded until processed), 03 (search) and 04 (the facts analysis step) |
| `functional/ai.spec.ts` | Journeys 05 (Q&A with the source drawer), 06 (drafting, a hand-edited version and the Word download) and 08 (the AI budget switched off and used up) |
| `functional/auth.spec.ts` | Journey 07 (the account switcher across tabs, including the stale tab) |
| `functional/access.spec.ts` | Journeys 09 (an admin page refused to a lawyer) and 10 (the language switch) |
| `functional/accounts.spec.ts` | Journeys 11 to 15 and 19 (invitation links, password change, sessions, recovery codes, lockout, the sign-in's return address and the profile); no trace and no failure screenshot |
| `functional/users.spec.ts` | Journeys 16 and 17 (*Admin > Users*: roles and the last admin, deactivation and the two-step reset); no trace and no failure screenshot |
| `functional/switcher.spec.ts` | Journey 18 (*Continue as* and the three-account limit) |
| `functional/admin.spec.ts` | Journeys 20 (legal profile and *Install missing defaults*), 22 (AI model and effort, batch drafting), 23 (budget in rupees and US$) and 29 (categories) |
| `functional/admin-mfa.spec.ts` | Journey 21 (two-step verification required for every user); no trace and no failure screenshot |
| `functional/admin-reports.spec.ts` | Journeys 24 (the "nearly used" budget notice), 25 (audit log and CSV export), 26 (usage and costs) and 27 (job monitor and *Retry*) |
| `functional/isolation.spec.ts` | Journey 28 (another firm's case, document, draft and template stay hidden) |
| `functional/cases.spec.ts` | Journeys 30 (case lifecycle and the case list), 31 (the case team) and 32 (a viewer of a draft, an administrator outside a case) |
| `functional/case-documents.spec.ts` | Journeys 33 (document language and processing again) and 34 (refused uploads, a duplicate, the download, deleted documents) |
| `functional/analysis.spec.ts` | Journey 35 (analysis steps 2 and 3, the run history, a re-run) |
| `functional/drafting.spec.ts` | Journeys 36 (a firm template), 37 (draft review, revision, word diff, statuses, deletion) and 38 (batch drafting) |
| `functional/india.spec.ts` | Journeys 40 (India documents and Devanagari search), 41 (Q&A, facts and a draft in Marathi), 42 (India starter templates, filters and rupee amounts), 49 (Q&A and a draft in Hindi on a Hindi case), 50 (the firm's AI vision switch, the upload hints and scans read by AI vision), 51 (the hearing diary and calendar) and 52 (a Marathi scan with spread ink whose व is read as व) |
| `functional/languages.spec.ts` | Journeys 43 (the Hindi interface loaded on demand) and 44 (the Marathi interface and the language picked on the sign-in page) |
| `functional/phone.spec.ts` | Journeys 45 (the navigation drawer, the user menu and the main pages without sideways scrolling) and 46 (a case, the document viewer and the drawer's account entries), each at every size of `PHONE_SIZES` |
| `functional/a11y.spec.ts` | Journeys 47 (accessibility of the main pages in English) and 48 (in Hungarian, Hindi and Marathi), light and dark, with axe-core and the journeys' own checks |
| `functional/support.ts` | Shared helpers: signing in as any account, with a TOTP code too (`signInAs`, `submitLogin`, `newSignedInPage`, `addAccount`), unique names per run (`RUN_STAMP`, `uniqueName`), sample files (`samplePath`), clean-ups of firm-wide or account-wide state that also run after a timeout (`deferCleanup`, `settleCleanup`, `runCleanup`, `runDeferredCleanups`), notifications and the user menu, page helpers that several groups use (`nextFrames`, `flipSwitch`, `caseTab`, `selectCaseTab`, `documentRow`, `displayPageLabel`, `asciiDigits`), the requests a page sends (`recordRequests`, `countRequests`), API calls from the page with the CSRF header, JSON and multipart (`api`, `apiJson`, `apiResponse`, `errorCodeOf`, `me`), clear failures on a used-up rate limit (`failOnRateLimit`), TOTP codes (`freshTotp`, `invalidTotp`, `completeMfa`), accounts (`inviteUser`, `acceptInvitation`, `enrolMfa`, `createUser`, `deactivateUserByEmail`), cases and documents through the API (`createCaseViaApi`, `uploadDocuments`, `waitForDocuments`, `openCase`), the checks of a scanned page AI vision read with the demo provider's text from `backend/verdictum/ai/demo/vision_texts.json` (`expectVisionPage`, `demoVisionText`), downloads and ZIP reading, and firm settings, AI settings and the budget, each change with its restore (`changeFirmSettings`, `changeAiSettings`). Importing it fails unless the run is English against the Hungarian demo firm |
| `functional/support-g1.ts` | Helpers of journeys 11 to 19: the account user of a journey (`accountUser`, one fresh firm B lawyer each while `SHARE_ACCOUNT_USER` is false), the rows, menus and dialogs of *Admin > Users*, the audit log from a mark, sign-in attempts, a browser whose session the server ended |
| `functional/support-g2.ts` | Helpers of journeys 20 to 29: opening an administration page, the audit log, CSV parsing, a Word file that passes the upload checks but cannot be read (`unreadableDocx`), money and dates written as the app writes them, picking a day in a date field |
| `functional/support-g3.ts` | Helpers of journeys 30 to 38: confirmation dialogs, a case deleted by a deferred clean-up (`caseWithDocuments`), Word and PDF files made in the test (a macro project, a compression bomb, a remote template, a password-protected PDF, blank pages over the page limit), why the server refused a request (`recordRefusals`), drafts and templates through the API, a journey's template deleted permanently by a deferred clean-up (`deferTemplateDeletion`, also used by journey 28) |
| `functional/support-g4.ts` | Helpers of journeys 40 to 52: the Indian demo firm's accounts and their seeded interface languages, showing a page inside the running app (`openInApp`), the recorder of the Hindi and Marathi bundles a page downloads, Devanagari checks, the horizontal overflow at phone width, whether the cases list fits its card (`expectCaseListFits`, OB-28; journey 51) |
| `functional/support-cli.ts` | The stack's command line (`E2E_CLI`, [below](#the-test-only-cli-step-e2e_cli)): `cliAvailable`, `runCli` |
| `functional/support-mail.ts` | The stack's mail catcher (`E2E_MAIL_API`, [below](#the-mail-catcher-e2e_mail_api)): `mailCatcherAvailable`, `checkMailCatcher`, `waitForMessagesTo`, `deleteMessages`, and the backend's texts of the batch-draft e-mail read from `backend/verdictum/services/draft_emails.py` (`draftEmailTexts`, `readyDraftEmail`) |
| `visual/key-screens.spec.ts` | The `visual` project: the sign-in page (light and dark), the dashboard, the source drawer and the draft editor compared with their baselines ([Screenshot baselines](#screenshot-baselines-visual)) |
| `visual/key-screens.spec.ts-snapshots/` | The baselines, `<name>-<platform>.png` (`sign-in`, `sign-in-dark`, `dashboard`, `source-drawer`, `draft-editor`; `win32` and `linux` committed), written by `npm run e2e:visual:update` (`linux`: by the CI workflow's run by hand `update-linux-baselines`) |
| `screenshots.spec.ts` | Hungarian demo firm (`E2E_FIRM=hu`, default): English set in `docs/images/screenshots-en/` (`01-login.png` … `26-account-switched.png`), Hungarian set in `docs/images/screenshots/` (`01-login.png` … `22-english-ui.png`) |
| `screenshots-in.spec.ts` | Indian demo firm (`E2E_FIRM=in`): `docs/images/screenshots-in/en/` (`01-cases-list.png` … `13-language-menu.png`), `hi/` (01, 09, 13) and `mr/` (04, 06, 11) |
| `support/app.ts` | Worker-scoped signed-in page, navigation, language dropdown, "page is settled" checks, screenshot writer; the demo password (`demoPassword()`) and `CONTENT_TIMEOUT`, which the journeys use too |
| `support/demo.ts` | The demo seed contract of both firms (sample cases, file names, `DEMO_IN`) and read-only id lookups |
| `support/firm.ts` | Demo firm of the run (`E2E_FIRM`), its screenshot languages and time zone |
| `support/i18n.ts` | Run language (`E2E_LANG`); reads UI labels from `src/i18n/locales/*` so selectors match the app's own texts |
| `run-screenshots.js` | Launcher behind the `screenshots*` npm scripts: runs the firm's screenshot spec with `E2E_LANG` and `E2E_FIRM` set by the script (`--only` picks screenshots by number) |

## Prerequisites

The specs need the demo seed (`python -m verdictum.seed`) and the offline `demo` LLM provider (no Claude
API calls, deterministic output). Either stack works:

**Docker (local evaluation profile of `.env.example`, Caddy on <http://localhost:8080>):**

```bash
cp .env.example .env              # fill in the secrets as described in docs/deployment.md
# for the functional journeys also: VERDICTUM_RATE_LIMIT_ENABLED=false in .env (a test stack only)
docker compose up -d --build      # VERDICTUM_LLM_PROVIDER=demo is the .env.example default
make stack-seed                   # = docker compose --profile demo run --rm seed
```

**Local development:**

1. Backend on `http://localhost:8000` with the demo seed loaded:

   ```bash
   cd backend
   .venv/Scripts/python.exe -m verdictum.seed
   VERDICTUM_LLM_PROVIDER=demo VERDICTUM_WORKER_EMBEDDED=true VERDICTUM_RATE_LIMIT_ENABLED=false \
       .venv/Scripts/python.exe -m uvicorn verdictum.main:app --port 8000
   ```

2. Frontend on `http://localhost:5173` (`npm run dev`, or `npm run build && npm run preview` — both
   proxy `/api` to the backend and use port 5173, which is in the backend's default
   `VERDICTUM_ALLOWED_ORIGINS`).

The functional journeys need a worker for uploads, analyses and drafts (the compose `worker` service, or
`VERDICTUM_WORKER_EMBEDDED=true` as above), all three demo firms of the default seed (the Hungarian demo
firm with its sample case, the second Hungarian firm Horváth Legal Kft., and the Indian demo firm with
the India demo set, which the seed loads when `samples/in/` is present), an API started with
`VERDICTUM_RATE_LIMIT_ENABLED=false` ([The stack](#the-stack)), and a stack nobody uses for the
screenshots ([Data policy](#data-policy)). The steps that need the stack's command line run only when
`E2E_CLI` is set ([The test-only CLI step](#the-test-only-cli-step-e2e_cli)), and journey 38's e-mail step only
when `E2E_MAIL_API` names a mail catcher that receives the stack's e-mail ([The mail
catcher](#the-mail-catcher-e2e_mail_api)). Tesseract and AI vision are optional
([the scan journeys' branches](#the-scan-journeys-branches)).

The Indian spec (`E2E_FIRM=in`) also needs the India demo set of the seed (`--only in` loads it alone)
and Tesseract with the Marathi model (`mar`) for the scanned return memo (document 03, screenshot `05`).
The Docker image has the Hindi and Marathi models; for a local backend, install them as described in
[docs/development.md](../../docs/development.md).

Browsers (once per machine): `npx playwright install chromium`, and `npx playwright install firefox
webkit` for `npm run e2e:browsers`.

## Running

```bash
npm run e2e                                          # the functional journeys in Chromium (default target: http://localhost:5173)
npm run e2e:functional                               # the same, by its explicit name
npm run e2e -- --grep "07 switcher"                  # one journey (the title starts with its number)
npm run e2e -- --grep "45 phone.*360"                # one size of a phone journey
E2E_BASE_URL=http://localhost:8080 npm run e2e       # the journeys against the docker-compose stack (Caddy)
E2E_CLI="docker compose -p verdictum --env-file ../.env exec -T api python -m verdictum.cli" \
  E2E_BASE_URL=http://localhost:8080 npm run e2e     # with the test-only CLI steps of journeys 11 and 15
E2E_MAIL_API=http://127.0.0.1:8025 \
  npm run e2e -- --grep "38 batch"                   # with journey 38's e-mail step (a stack with a mail catcher)
npm run e2e:browsers                                 # the journeys in Chromium, Firefox and WebKit, one after the other
npm run e2e -- --output=<folder>                     # artifacts in a folder of this run's own
npm run e2e -- --list                                # list the journeys without running them
npm run e2e:visual                                   # the key screens compared with this platform's baselines
npm run e2e:visual -- --grep "draft editor"          # one screen
npm run e2e:visual:update                            # write new baselines (review them, then commit)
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

The npm scripts set `E2E_LANG` and `E2E_FIRM` themselves through `e2e/run-screenshots.js` (no shell; it
also works in `cmd.exe`, where npm runs scripts on Windows), and they override values left in the shell:
the script name alone decides which folder is written. They also pass `--project screenshots`. Run
directly, a screenshot spec needs its project (`npx playwright test --project=screenshots
e2e/screenshots.spec.ts`; without `--project` Playwright finds no test in it); the specs then read both
variables from the environment, and each spec skips itself for the other firm.

A journey is picked with `--grep` and its number and title (`--grep "10 language switch"`). An anchored
pattern such as `--grep "^10 "` finds nothing, because Playwright matches the pattern against the
project name, the file and the title together. A spec file named on the command line is a pattern too:
`mfa.spec.ts` also runs `admin-mfa.spec.ts`, and `documents.spec.ts` also `case-documents.spec.ts`;
anchor it to run one file only (`'[/\\]mfa\.spec\.ts'`).

**One `--output` per parallel run.** Every run empties its output folder (`frontend/test-results/`
unless `--output` names another) when it starts. Two runs started from the same checkout at the same
time, even against different stacks, therefore clear each other's traces, and a run can fail with
`ENOENT` on a trace file although its steps passed. Give each parallel run its own `--output` folder
(outside `docs/`), or run one at a time.

| Variable | Default | Meaning |
|---|---|---|
| `E2E_BASE_URL` | `http://localhost:5173` | Stack under test |
| `E2E_CLI` | unset | The command that runs `python -m verdictum.cli` against the stack under test; the journeys append the subcommand and its arguments. Unset: the steps that need it are skipped with the annotation `E2E_CLI`, and the journey still passes ([below](#the-test-only-cli-step-e2e_cli)) |
| `E2E_FIRM` | `hu` | Demo firm: `hu` (Kovács & Társai, `screenshots.spec.ts`, time zone Europe/Budapest) or `in` (Deshpande & Associates, `screenshots-in.spec.ts`, time zone Asia/Kolkata); any other value fails at start-up. The functional journeys need `hu` (they sign in to the Indian demo firm's accounts by name) |
| `E2E_LANG` | `en` | UI language of the run and output folder. Hungarian firm: `en` → `docs/images/screenshots-en/`, `hu` → `docs/images/screenshots/`. Indian firm: `en`, `hi` or `mr` → `docs/images/screenshots-in/<lang>/`. Any other value or combination fails at start-up. The functional journeys need `en`: with another value their files fail to load |
| `E2E_MAIL_API` | unset | The address of the mail catcher's web page and API (Mailpit) that receives the stack's e-mail, e.g. `http://127.0.0.1:8025`. Journey 38 then reads its batch-draft e-mails there. Unset: that step is skipped with the annotation `E2E_MAIL_API`, and the journey still passes ([below](#the-mail-catcher-e2e_mail_api)) |
| `E2E_OVERWRITE_HU_SET` | unset | `1` allows a Hungarian run to overwrite the published Hungarian set in `docs/images/screenshots/`; without it `npm run screenshots:hu` stops before Playwright starts and `snap()` refuses to write there |
| `E2E_PASSWORD` | `Verdictum-Demo-2026!` | Password of the demo accounts (set it when the seed ran with its own password) |

Artifacts (traces, failure screenshots, Playwright's `error-context.md`) go to `frontend/test-results/`
(git-ignored; `--output <dir>` picks another folder). The functional journeys write nothing else; the `visual`
project also writes its actual and diff images there on a failure, and its baselines next to its spec only with
`npm run e2e:visual:update` (or a first run without a baseline). The
traces hold what a failed journey typed and saw (the demo accounts' public password, session cookies of
the stack). The files that type or show a fresh user's password, a TOTP key or code or recovery codes
(`mfa.spec.ts`, `accounts.spec.ts`, `users.spec.ts`, `admin-mfa.spec.ts`) keep no trace and no
screenshot, but their `error-context.md` (an accessibility snapshot of a page at the failure) can still
show a key or codes if a journey fails while they are on screen. Treat the folder as secret-bearing for
a throwaway stack: do not share it, delete it after use. The README screenshots are meant to be
committed. Each screenshot run writes only into its own language's folder: `snap()` refuses any path
outside it, and an English run refuses to write into `docs/images/screenshots/`, so capturing the
English set never touches the Hungarian one. The Hungarian set is kept as published (it predates the
language dropdown): a Hungarian run writes there only with `E2E_OVERWRITE_HU_SET=1` (PowerShell:
`$env:E2E_OVERWRITE_HU_SET='1'`), and re-capturing it replaces all 22 images, including the old HU/EN
switch with the dropdown.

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
| Horváth Legal Kft. (firm B of the functional journeys) | Admin | `admin@horvath-legal.example` | Dr. Horváth Gábor |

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

Journeys 01 to 10 follow the product owner's list of 2026-11-04
([USER_DECISIONS.md](../../docs/design/indic/USER_DECISIONS.md#functional-playwright-suite-2026-11-04));
journeys 11 to 48 came on 2026-11-05 with FU-23, to cover as many features of the application as
possible, in four groups, and were shaped by the owner's answers of that day
([USER_DECISIONS.md](../../docs/design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05);
the place of each answer: [Defaults you can change](#defaults-you-can-change)); journey 49 came on
2026-11-12 with [FU-32](../../docs/follow-ups.md#fu-32-ai-output-on-a-hindi-case), the next free number of
the India group, and journey 50 the same day with
[FU-30](../../docs/follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack), in firm C because the AI
vision hints show only for Hindi and Marathi uploads; journey 51 came on 2026-11-16 with
[FU-45](../../docs/follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar), the
hearing diary of the India profile; journey 52 came on 2026-12-11 with
[OB-33](../../docs/open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans), a Marathi scan on
which the Debian model reads व as ब. Each journey is one test whose title starts with its number, signs in on its own
and can run alone with `--grep`; it proves its positive path and at least one negative or boundary check, and checks the
server's side through the API where the page alone could mislead. What each one checks, in detail: [docs/testing.md
§6.1](../../docs/testing.md#61-functional-browser-journeys-playwright).

Firm A is Kovács & Társai (Hungarian profile), firm B Horváth Legal Kft., firm C Deshpande & Associates
(India profile); the seeded accounts are in the table above. "A fresh user" is a user the journey
invites itself and deactivates at the end.

**The first ten (the owner's list of 2026-11-04)**

| # | Journey | Signs in as |
|---|---|---|
| 01 | Sign-in with two-step verification: an invitation accepted, TOTP enrolment with the recovery codes, a wrong code refused, the enrolment's code refused again (replay guard), a fresh code accepted | Firm B's admin, then the invited lawyer |
| 02 | A PDF, a Word file and a scan uploaded on a new case until processed; the scan in the viewer, read by Tesseract or with the "unreadable page" explanation | Firm A's admin |
| 03 | Search of the sample case: hits, page labels and highlights as the API returns them; the empty state | Firm A's admin |
| 04 | The facts analysis step on a new case: refused without documents, then run with guidance; the source verification summary, the parties table and the source drawer | Firm A's admin |
| 05 | Q&A on the sample case with verified citations and the source drawer | Firm A's lawyer |
| 06 | A draft from a firm template, a hand-edited version 2, version 1 kept read-only, the Word download of version 2 | Firm A's lawyer |
| 07 | The account switcher across two tabs, and a stale tab without `BroadcastChannel` refused with `409 account_changed`; sign-out of all accounts | Firm A's admin and firm B's admin |
| 08 | The "AI budget used up" screens: firm B's budget set to 0 (AI switched off) and firm A's used up by the month's spend; the paused AI buttons, the administrators' notice, `402 ai_budget_exceeded` past the UI; both budgets restored | Firm B's admin, then firm A's admin |
| 09 | An admin page refused to a lawyer, in the navigation, the page and the API | Firm A's lawyer |
| 10 | A language switch to Magyar saved on the account, kept after a reload, then back to English | Firm A's assistant |

**Accounts and sign-in (11 to 19)**

| # | Journey | Signs in as |
|---|---|---|
| 11 | Invitation links and the password rules: the invite form's checks; a revoked, a replaced, an expired (the CLI step) and a used link show the invalid-invitation page; the accept page's own password rules and the server's refusal of a common password, translated; the language picked on the accept page kept with the account; the used invitation not looked up again after the accept | Firm B's admin, then the invitee |
| 12 | Password change: a wrong current, a common and an unchanged new password refused; the change keeps this browser signed in and ends the user's other one; the old password refused at sign-in | A fresh firm B lawyer |
| 13 | The sessions list: *Sign out all other devices*, then one session ended from the list; each of those browsers signed out by the server | A fresh firm B lawyer |
| 14 | Two-step verification: a wrong enrolment code, *Cancel and sign out* on the two-step page, a recovery code refused the second time, *Make new recovery codes* (bad input refused, ten codes shown once and downloaded, the user's other sessions kept), the old codes refused at sign-in, two-step verification turned off | A fresh firm B lawyer |
| 15 | Lockout (Chromium only): five wrong passwords lock the account, the correct one gets the translated 15-minute wait; with `E2E_CLI` each lock is ended with `expire-lock` (the count kept) and each further wrong password doubles it, up to 4 hours ("Please try again in 30 minutes.", then "… in 4 hours." past the cap); the admin's *Unlock sign-in* lets the user in at once | A fresh firm B lawyer, firm B's admin |
| 16 | Roles on *Admin > Users*, each audited and in effect at the user's next page load; the last administrator kept (`409 last_admin`); *Revoke sessions* | Firm B's admin, a fresh firm B lawyer |
| 17 | Deactivation, reactivation and *Reset two-step verification*, each with its effect at the next sign-in and its audit entry; none of them offered for the admin's own account | Firm B's admin, a fresh firm B lawyer |
| 18 | *Continue as* and the three-account limit: a fourth sign-in refused with `409 account_limit_reached`, *Sign out* handing over to the next account, *Continue as* after the active session ended elsewhere, *Sign out of all accounts* | Firm A's lawyer, assistant and admin |
| 19 | The sign-in's return address and the language picked on the sign-in page; *Sign out* on a deep page leaves no return address, also after Back, and a link typed in afterwards takes only that account back to the page; the profile's name and interface language | A fresh firm B lawyer, firm B's admin |

**Administration (20 to 29)**

| # | Journey | Signs in as |
|---|---|---|
| 20 | The legal profile switch to India and back, with exactly the missing India categories and starter templates installed and audited; *Install missing defaults* then installing nothing, and reinstalling a renamed Hungarian default template | Firm B's admin |
| 21 | *Require two-step verification for every user*: a user without it is held on *Account security* (the API answers `403 mfa_enrollment_required`) until enrolled; disabling refused while the firm requires it; switched off again | Firm B's admin, a fresh firm B admin |
| 22 | AI model and effort per feature (the audit entry with the previous and new values, invalid choices `422` past the UI) and the batch drafting switch | Firm B's admin |
| 23 | The firm name's limits and the AI budget typed in whole rupees in English and saved in US$, shown in US$ in Hungarian; invalid budgets `422` past the UI | Firm B's admin |
| 24 | The "nearly used" AI budget notice at 95 % of the budget (none at 85 %), while AI still works for the lawyer | Firm A's admin, firm A's lawyer |
| 25 | The audit log's pages, filters (action, person, days) and *Export CSV* with exactly the filtered rows, the export itself audited | Firm A's admin |
| 26 | Usage and costs per user, case and purpose (₹0.00 with the demo provider), the period picker, US$ in Hungarian | Firm A's lawyer, firm A's admin |
| 27 | The job monitor: a processing job that fails for good, *Retry* (audited), a succeeded job not retryable, and the job of a deleted document (`404` and its notice) | Firm A's admin |
| 28 | Tenant isolation: firm A's case, document, draft and template opened by firm B's admin show only "not found", and the API answers `404 not_found` as for an unknown id | Firm B's admin, firm A's admin |
| 29 | Categories: a case type validated, added, offered in the new-case dialog, edited, deactivated | Firm B's admin |

**Cases, documents, analysis and drafting (30 to 38)**

| # | Journey | Signs in as |
|---|---|---|
| 30 | A case created, edited, closed, reopened and archived, found through the case list's search and status filters, deleted | Firm A's lawyer |
| 31 | The case team: a viewer, then an editor, then removed (`404`), each role's screens and the API's `403`; the last owner kept; *Leave the case* | Firm A's lawyer and assistant |
| 32 | A viewer of a draft reads and compares but cannot edit, revise, export or delete it (`403`); an administrator outside a case adds themselves (audited) | Firm A's assistant, firm A's admin |
| 33 | A document's language: the `language_mismatch` warning, *Re-run OCR as English* with the labels and search following, back to Hungarian, Hindi refused in a Hungarian-profile firm | Firm A's lawyer |
| 34 | Upload refusals in the browser and by the server (type, size, empty, macros; since 2026-11-12 also a password-protected PDF, a PDF one page over the page limit, a compression bomb and a remote template, made in the test), a duplicate, the download's bytes, deleted documents leaving the list and the search | Firm A's lawyer |
| 35 | Analysis steps 2 and 3, the run history and a re-run of step 2 with other guidance | Firm A's lawyer |
| 36 | A firm template with an AI section and fixed text: created, offered for its case type and stage, edited, deactivated (`409 template_inactive`) and deleted permanently, which a template that drafts use does not offer | Firm A's admin, firm A's lawyer |
| 37 | Draft review: flagged paragraphs, *Revise with AI*, the word diff, the statuses (final locks it, the owner reopens it), a version conflict, rename and deletion | Firm A's admin, firm A's lawyer |
| 38 | Batch drafting: a fresh lawyer's draft waits for its simulated batch until version 1 is ready; with `E2E_MAIL_API` the batch-draft e-mails of an English and a Hungarian lawyer read in the mail catcher (recipient, language, link, no document text); the switch restored | Firm A's admin, a fresh firm A lawyer (with `E2E_MAIL_API` also a fresh one in the Hungarian interface) |

**India, languages and platforms (40 to 52)**

| # | Journey | Signs in as |
|---|---|---|
| 40 | The documents of `samples/in/` in English, Hindi and Marathi, the upload hints, the scanned Marathi memo in its branches, Devanagari search (`धनादेश`, `००४५१२`) | Firm C's admin |
| 41 | A Marathi question answered in Marathi with verified citations, the facts step across three languages, a draft in Marathi | Firm C's advocate (Marathi interface) |
| 42 | The India starter templates and taxonomy filters, rupee amounts with lakh grouping | Firm C's admin |
| 43 | The Hindi interface loaded on demand, with the *MT* badge and Devanagari titles; restored to Hindi | Firm C's clerk (Hindi interface) |
| 44 | The Marathi interface, and a language picked on the sign-in page saved after sign-in; restored to Marathi | Firm C's advocate |
| 45 | Phone width (390 × 844 and 360 × 740): the navigation drawer, the user menu and the main pages without sideways scrolling | Firm A's admin |
| 46 | Phone width (both sizes): a case, the document viewer and the drawer's account entries | Firm A's lawyer, firm B's admin |
| 47 | Accessibility of the main pages in English, light and dark: axe-core and the journeys' own checks | Firm A's admin |
| 48 | The same audit in Hungarian, Hindi and Marathi | Firm A's admin, firm C's clerk and advocate |
| 49 | On a Hindi case: a Hindi question answered in Hindi, ending with the danda, with verified citations; an unanswerable one asked in the Marathi interface gets the Hindi "no answer"; a draft from the Hindi s.138 legal notice written in Hindi (`lang="hi"`) | Firm C's advocate (Marathi interface) and clerk (Hindi interface) |
| 51 | The hearing diary on the seeded case DA/2026/0121: the court details with *Check on eCourts* (its two links, not followed), a past hearing added with the date and time pickers, its outcome recorded with the next date, which is then the next hearing on the diary, the overview, the cases list and the calendar (the case is in the admin's own calendar, FU-50), the cases list fitting its card at 1440 and 1366 px (OB-28); the details from eCourts on a case of the run (FU-47: a fictional eCourts page served at the eCourts address, the small window, the *Send to Verdictum* bookmark's script run on it, the review and the applied details; nothing reaches eCourts); the `.ics` files of every upcoming hearing and of the next one; the clerk as a viewer finds no edit action (the API refuses with 403) and the hearing not in their calendar until they choose *Add to my calendar*; with `E2E_CLI` and `E2E_MAIL_API` the reminder e-mails of a hearing of tomorrow, queued at once by `queue-hearing-reminders`, and the morning e-mail of a hearing of today (`--morning`, FU-51), read in the catcher; the *Hearing reminders* card of *Admin › Settings* and the two switches on *Account security*, read only | Firm C's admin, firm C's clerk (Hindi interface) |
| 50 | *AI vision for low-confidence scans*: read-only while the deployment has it off (the rest skipped with the annotation `vision`); otherwise switched on in the page (audited), the Hindi and Marathi upload hints follow, a Hindi and a Marathi proof scan read by AI vision (the demo provider's simulated text, *AI transcription*, one $0 call each), switched off again (audited) and a third scan not read by it | Firm C's admin |
| 52 | A Marathi scan with spread ink (`samples/ocr-smoke/mr_inkspread.pdf`) on a new Marathi case: where Tesseract reads it, the API and the viewer have पावती, वाहनाची and सुनावणीचे with व (the Marathi cross-check, OB-33), the real ब of जबाब, थकबाकी and बोजा stays, and a search for पावती finds the scan; without Tesseract the `ocr_unavailable` warning | Firm C's admin |

### The stack

- **Development stack:** the API with the embedded worker on `http://localhost:8000` (SQLite, the demo
  provider, usually without Tesseract) and Vite on `http://localhost:5173`, seeded with `python -m
  verdictum.seed` (see Prerequisites).
- **Docker stack:** PostgreSQL 17, the worker with Tesseract, Caddy on `http://localhost:8080`
  (`E2E_BASE_URL=http://localhost:8080`), seeded with `make stack-seed`.
- **The offline demo provider is required:** journeys 04 to 06, 35, 37 and 41 rely on its outputs for
  the sample cases (the facts step recognises the Hungarian sample case by four of its documents,
  `required` in `backend/verdictum/ai/demo/fixtures/sample_case_documents.json`), journey 49 on its Hindi
  answer texts (`ANSWER_TEXTS["hi"]` of `backend/verdictum/ai/demo/qa.py`), journey 38 on its
  simulated batches, and journeys 02, 40 and 50 on its simulated AI vision where the stack has it on
  (`backend/verdictum/ai/demo/vision_texts.json`). No Claude API call is made.
- **The demo seed with all three demo firms** (the default): the journeys sign in to firm A's, firm B's
  and firm C's seeded accounts and use both sample cases.
- **Rate limits off: `VERDICTUM_RATE_LIMIT_ENABLED=false`** on the API of the test stack (never in
  production). Every journey makes its own fresh user (the owner's answer "6b", `SHARE_ACCOUNT_USER =
  false`), so a run accepts about 13 invitations (14 with `E2E_MAIL_API`), more than the 10 per 15 minutes per IP
  allow (and firm B's admin creates about 13 of the 30 an hour). The per-account lockout (journey 15) is stored on
  the user row and stays on. With the limits on, set `SHARE_ACCOUNT_USER = true`
  ([Limits](#limits-when-the-rate-limits-are-on)).
- **`E2E_CLI`** for journey 11's expired link and journey 15's doubled lock up to the 4-hour cap
  ([below](#the-test-only-cli-step-e2e_cli)); without it those steps are skipped and annotated.
- **`E2E_MAIL_API`** for journey 38's batch-draft e-mails, with the stack's e-mail sent to a mail catcher
  ([below](#the-mail-catcher-e2e_mail_api)); without it that step is skipped and annotated. Journey 38 reads
  whether the stack sends e-mail from the app (`email_enabled`) and passes either way.
- **Tesseract is optional:** journeys 02, 40 and 52 read which branch applies
  ([below](#the-scan-journeys-branches)).
- **AI vision is optional:** with `VERDICTUM_OCR_VISION_FALLBACK=true` on the API (and the worker) the demo
  provider simulates AI vision (a fixed demo text per language, no image leaves the host, cost $0; since
  2026-11-12, [FU-30](../../docs/follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)); the
  default and the CI stack have it off. Journeys 02, 40 and 50 read it from `/api/meta` (and the firm's own
  switch from `/api/auth/me` or the settings) and pass either way: journey 50 changes firm C's switch only
  while the deployment's is on and otherwise skips those steps with the annotation `vision`.
- **The batch poll may be the default:** journey 38 waits for up to three polls of
  `VERDICTUM_AI_BATCH_POLL_SECONDS` (60 seconds on the Docker stack and in CI, often 5 on a development
  stack) plus 120 seconds, but never longer than its 360 seconds leave after keeping 90 seconds for what
  follows (`AFTER_BATCH_DRAFT`; 100 more for the e-mail step with `E2E_MAIL_API`, `MAIL_STEP_RESERVE`), so a
  batch that does not arrive fails with the wait's own message.
- **Timing:** one test at a time (`workers: 1`) with 180 seconds per test; 300 seconds for journeys 35
  and 37, 360 for 38, twice the project's timeout for 47 and 48, and 360 seconds per test in the Firefox
  and WebKit projects. Background jobs are waited for on what the page shows, never with fixed sleeps.
  A whole run takes about 15 minutes on the Docker stack ([Results](#results)).

### Data policy

The journeys **change data**: they create cases, documents, analysis runs, questions, drafts, templates,
categories and fresh users, sign in and out, and change firm-wide settings (budgets, the legal profile,
the two-step policy, the AI model, batch drafting) and users' interface languages for a while.

- Run them against **their own freshly seeded stack**, never against a stack used to capture the
  published screenshots: the screenshot specs check the seeded content (for example three Q&A exchanges
  on the sample case, or the audit log), and a run of the journeys adds to it. Reseed a fresh database
  before capturing screenshots again.
- **One run at a time per stack.** Journeys change firm-wide and account-wide state for a while (firm
  B's settings, firm A's budget and batch drafting, users' languages), so a second run against the same
  stack at the same time can find AI paused, a firm requiring two-step verification or a budget reset
  under it, and fail. The firm split below keeps the journeys of one run apart, not two runs. Two runs
  against two stacks from one checkout need an `--output` folder each ([Running](#running)).
- **The firm split:**
  - **firm A** (Kovács & Társai): documents, search, analysis, Q&A, drafting, templates, cases and case
    teams, the switcher (with firm B's admin as a second account), the refused lawyer, the language
    switch, the audit log, usage, the job monitor, the 90 % and 100 % budget notices, batch drafting,
    the phone journeys and the English accessibility audit. Nothing changes the sample case
    `KT/2026/0412` in a way journeys 03 to 06 depend on: every destructive journey makes its own case.
  - **firm B** (Horváth Legal): sign-in and account self-service on fresh invited users, user management
    on fresh users, the firm settings that change the whole firm (the legal profile and *Install missing
    defaults*, the two-step policy, the AI model and batch switch, the budget, categories), the
    switched-off budget (08) and the isolation journey's outsider. Every journey restores firm B's
    settings before it ends, for 01, 07 and 08.
  - **firm C** (Deshpande & Associates): the India journeys and the Hindi and Marathi interface, on the
    seeded accounts; each user's **seeded** interface language is restored (the clerk Hindi, the
    advocate Marathi), not English. Journey 50 switches firm C's *AI vision for low-confidence scans* on
    for a while (only where the deployment has AI vision on) and back off, as the seed has it; journey 40
    reads that switch instead of assuming it. Journey 52 makes a case of its own and deletes it, also after
    a timeout. Journey 51 adds hearings (purposes starting `E2E 51`) to the
    seeded case DA/2026/0121 and makes the clerk a viewer of it for a while (who then adds the case to their
    own calendar, which goes with the membership); both are undone through `deferCleanup`, and a run killed
    outright is repaired at the next start (the annotation `cleanup`). The diary case stays in the admin's own
    calendar, where the seed puts it; were it not there at the start, the clean-up takes it out again.
- **Restores:** each journey changes as little as it can and puts back what it changes, with a soft
  check, so that a failed clean-up does not hide the error that stopped the journey. What it made (a
  case, a draft) it deletes at the end, in `finally` or through `deferCleanup`; firm-wide and
  account-wide state (a budget, a setting, a language, a user to deactivate) is registered with
  `deferCleanup` (`functional/support.ts`) before the change and settled after the journey's own
  restore. Whatever is left runs in the spec file's `afterEach`, which Playwright runs after a failure,
  a timeout and a first Ctrl+C alike: it closes the test's browsers, signs in as the account the restore
  needs (a seeded account, or a fresh admin with its TOTP key) in a browser of its own, and restores.
  Only a run killed outright (a second Ctrl+C, a closed terminal) can leave state behind; journeys 08,
  16, 20 to 24, 29 and 38 repair what such a run left at their next start and note it as the annotation
  `cleanup`.
- **What stays behind after a run** (names unique to their run; no later run counts them):
  - firm A: one question on the sample case (05; questions cannot be deleted), one ended session of
    the seeded assistant (18), and since 2026-11-12 journey 38's deactivated fresh lawyer (two with
    `E2E_MAIL_API`) with the accepted invitation. No test template: since 2026-11-12 journeys 28, 36 and 38 delete their
    `E2E template <stamp>-<n>` permanently at the end
    ([FU-25](../../docs/follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)), 28 and 38 after the
    case that holds the template's draft, also from the spec file's `afterEach`;
  - firm B: the deactivated fresh users with their accepted invitations (01, 11 to 17, 19 and 21), two
    revoked invitations and one expired one (11), one more inactive renamed copy of the Hungarian
    default template *Munkajogi jogi vélemény* (20) and one inactive case type (29) per run; after the
    first run also the India categories and starter templates of journey 20's profile switch, which the
    API cannot remove (the owner's answer "8a");
  - every firm: audit entries, ended sign-in sessions and AI usage rows (US$0 with the demo provider);
  - in a mail catcher that receives the stack's e-mail: the batch-draft e-mail of a run of journey 38 without
    `E2E_MAIL_API` (the journey deletes only the messages it read).

  After a timeout a `finally` comes too late (Playwright has closed the page), so a case of 02, 04, 19,
  24 to 27, 40 or 41, the draft of 06 or a still active invitee of 01 can stay behind as well; journeys
  28, 30 to 38 and 49 delete their cases (and 28, 36 and 38 their templates; 28 and 38 after the case)
  through `deferCleanup` and so clean up after a timeout too.
- **Re-runnable on a used stack:** names are unique per run (`RUN_STAMP`, `Date.now()` in base 36 per
  worker process, so a retry gets a new one), no journey expects an exact global count, and each journey
  that needs a starting state checks it first.

### Limits when the rate limits are on

The counters are kept in the database, so restarting the API does not reset them. On a stack with
`VERDICTUM_RATE_LIMIT_ENABLED=true`:

- **Invitations** (10 acceptances, refused ones included, and 30 page views per 15 minutes per IP; 30
  invitations per hour per admin): with `SHARE_ACCOUNT_USER = false` a run needs more than that. With
  `true`, journeys 12 to 17 and 19 share one fresh lawyer per worker process, a run accepts about 7
  invitations (01: 1, 11: 3 with the refused and the expired attempt, the shared user: 1, 21: 1, 38: 1; 8
  with `E2E_MAIL_API`, whose step adds journey 38's Hungarian lawyer), and **one Chromium run per 15
  minutes** fits.
- **Failed password sign-ins:** at most 15 per Chromium run (12: 1, 15: 13 with `E2E_CLI` and 6 without,
  17: 1), against 20 per 15 minutes per IP. Journey 15 runs in Chromium only, so `npm run e2e:browsers`
  adds 2 per extra browser (19 in all). `LAST_FAILED_COUNT` and `WAIT_SHOWN_AT` in
  `functional/accounts.spec.ts` set journey 15's share ([Defaults](#defaults-you-can-change)).
- **AI requests** (30 per hour and user, refused starts included): per run firm A's lawyer makes 9 (05,
  06, 24, 26, 32 and the four steps of 35), firm A's admin 6 (04, 28, 36, 37), firm C's advocate 5
  (41 and 49), firm B's admin 2 (08), firm C's clerk 2 (49), firm A's assistant 1 (32's refused
  revision), and journey 38's fresh lawyers 1 each, so about three runs an hour fit on one stack.
- **Uploads** (100 per hour and user, language changes included): about 25 per run of firm A's lawyer,
  15 of firm A's admin, 9 of firm C's admin (3 of them in journey 50, only where the deployment has AI vision
  on) and 7 of its advocate.
- **Two-step attempts** (20 per user and 10 per session per 15 minutes) and password changes (5 per 15
  minutes per user) are spent on fresh users only; the audit CSV export (30 per hour per admin) once per
  run.

A journey refused with `429` fails with a message that names the limit and when it resets
(`failOnRateLimit`): wait, use a freshly seeded stack, or start the test stack's API with
`VERDICTUM_RATE_LIMIT_ENABLED=false`.

### The test-only CLI step (`E2E_CLI`)

Three journeys use a test-only command of `python -m verdictum.cli`:

- Journey 11 checks an **expired** invitation link with `expire-invitation` ([docs/development.md
  §7.2](../../docs/development.md#72-testing-aid-expire-an-invitation); the owner's answers "4b" and
  "19a"); it appends `expire-invitation --invitation-id <id>`.
- Journey 15 checks the **doubled sign-in lock and its 4-hour cap** with `expire-lock` ([docs/development.md
  §7.3](../../docs/development.md#73-testing-aid-end-a-sign-in-lock); since 2026-11-12,
  [FU-29](../../docs/follow-ups.md#fu-29-the-second-lockout-and-the-4-hour-cap-in-a-browser)); it appends
  `expire-lock --email <address>` after each lock. The command ends the lock now and keeps the count of
  failed sign-ins, so one more wrong password locks for 30 minutes, then 60, 2 hours and 4 hours; the
  journey goes on to `LAST_FAILED_COUNT` (10, the first count past the cap: still 4 hours, not 8) and lets
  the user see the translated wait at the counts of `WAIT_SHOWN_AT` (6 and 10: "Please try again in 30
  minutes." and "… in 4 hours."). The other locks are checked in their audit entries (`lock_seconds`).
- Journey 51 has the **hearing reminders of tomorrow** sent at once with `queue-hearing-reminders` ([docs/development.md
  §7.4](../../docs/development.md#74-testing-aid-queue-the-hearing-reminders-now); since 2026-11-16,
  [FU-45](../../docs/follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar)); it
  appends `queue-hearing-reminders --firm-slug deshpande-advocates`, and reads the e-mails only with `E2E_MAIL_API` as
  well (below).

`E2E_CLI` holds the command that runs the CLI against the stack under test; the journeys append the
subcommand and its arguments:

- **Docker stack:** `docker compose -p <project> --env-file <file> exec -T api python -m verdictum.cli`
  (the default project is `verdictum`, the env file the repository's `.env`).
- **Development stack:** a command that runs the backend's Python with `-m verdictum.cli` and the API's
  settings (its `VERDICTUM_DATABASE_URL` above all), for example `bash <script>` with a script of two
  lines, `cd <repository>/backend` and `exec .venv/Scripts/python -m verdictum.cli "$@"` (macOS and
  Linux: `.venv/bin/python`), for the default SQLite database `backend/data/verdictum.db`.

`functional/support-cli.ts` splits the variable into words at white space (single or double quotes keep
a word together; nothing else is special, a backslash stays a backslash) and starts the first word
without a shell, with every argument as a word of its own, the same in Git Bash on Windows and on Linux.
On Windows the program must be an executable that `PATH` finds (`bash`, `docker`, `python`), not a
`.cmd` file. A call has `CLI_TIMEOUT` (120 seconds). When `E2E_CLI` is unset or blank, each step is
skipped with the annotation `E2E_CLI` naming it, and the journey still passes. `expire-invitation`
prints the invitation's id and address, never its link; `expire-lock` the account's address, its firm and
its count of failed sign-ins; `queue-hearing-reminders` the number of hearings, their day and the firm.

### The mail catcher (`E2E_MAIL_API`)

Journey 38 reads the batch-draft e-mail (since 2026-11-12,
[FU-27](../../docs/follow-ups.md#fu-27-check-the-batch-draft-e-mail-in-a-mail-catcher)) through the REST API of a
[Mailpit](https://mailpit.axllent.org) catcher that receives the stack's e-mail. A test stack only: the catcher
keeps every message, delivers none, and shows them to anyone who reaches its port.

- **Docker stack:** set `VERDICTUM_SMTP_HOST=mailpit`, `VERDICTUM_SMTP_PORT=1025`,
  `VERDICTUM_SMTP_SECURITY=none` and a `VERDICTUM_SMTP_FROM` in `.env` (the commented lines of `.env.example`),
  start the stack with `docker compose --profile mail up -d` (the service `mailpit`, Mailpit 1.32.0 pinned by
  digest, run as `nobody`, not started by a plain `docker compose up`), and run with
  `E2E_MAIL_API=http://127.0.0.1:8025` (the port is `VERDICTUM_MAIL_CATCHER_PORT`; SMTP stays inside the compose
  network).
- **Development stack:** one Mailpit container with both ports on `127.0.0.1` (the image and digest of the
  `mailpit` service; [docs/development.md §8.3](../../docs/development.md#83-functional-browser-journeys)), the API
  started with `VERDICTUM_SMTP_HOST=127.0.0.1`, `VERDICTUM_SMTP_PORT=1025`, `VERDICTUM_SMTP_SECURITY=none` and
  `VERDICTUM_SMTP_FROM="Verdictum <noreply@verdictum.test>"`, and `E2E_MAIL_API=http://127.0.0.1:8025`.

With the variable set, journey 38 checks at its start that the catcher answers and that the stack sends e-mail
(`email_enabled` of the AI settings; a stack that sends none fails at once, before the batch wait). A second fresh
lawyer, who picks Hungarian on the invitation page, starts a second batch draft through the API, and after both
drafts are ready the step reads each lawyer's messages (`waitForMessagesTo()` in `functional/support-mail.ts`,
up to `MAIL_TIMEOUT`, 60 seconds): exactly one, to that lawyer only (no copy), plain text marked
`Auto-Submitted: auto-generated`; the subject and the whole text exactly the backend's own in the lawyer's
interface language, English and Hungarian (`TEXTS` of `backend/verdictum/services/draft_emails.py`, read from the
source as `tr()` reads the locale bundles, filled with the name, the firm, the draft's day and the link); the link
the draft's page with ids only, which opens the draft's editor in the lawyer's signed-in page (its path is
followed, with the annotation `mail`, when `VERDICTUM_PUBLIC_URL` names another host than the journeys use); and
none of the case's title and reference, the template's and the drafts' names, the document's file name and lines,
or the drafts' paragraphs. It reads only messages to the fresh lawyers' addresses, which are unique to the run, so
other runs' messages never confuse it, and it deletes the messages it read, no others. Unset (as in CI), the step
is skipped with the annotation `E2E_MAIL_API`, and the journey still passes; the editor's line that says whether an
e-mail will be sent follows the stack in both cases. The budget alert e-mails cannot be reached this way: they need
a charged usage row, and the demo provider costs nothing.

Journey 51 (since 2026-11-16) reads the hearing reminder e-mails, with `E2E_CLI` too: it adds a hearing of tomorrow
(Kolkata) at a time unique to the run to the seeded case DA/2026/0121, queues the reminders at once with
`queue-hearing-reminders`, and then reads the messages to the firm's admin, clerk and advocate that hold that time
and day: the admin's English e-mail (the subject and the opening sentence of `TEXTS` in
`backend/verdictum/services/hearing_reminders.py`, the time, court and court hall, the links to the case's hearings
and to *Account security*, and none of the case's title, the client or the purposes), the clerk's Hindi one (a
viewer of the case during the journey, who added it to their own calendar; FU-50) and the advocate's (whose calendar
holds the case as the author of its seeded hearings), and deletes those, no others. It then adds a hearing of today
without a time, queues the morning reminders at once with `queue-hearing-reminders --morning` (FU-51), reads the
admin's *Hearings today* e-mail (the opening sentence and closing line of `MORNING_TEXTS`, none of the case's title or
purposes) and deletes it; while firm C's administrator has switched the morning reminder off, that part is skipped
with an annotation. Without one of the two
variables the step is skipped with its annotation.

### The scan journeys' branches

Journeys 02 and 40 never assume whether the stack has Tesseract or AI vision. Each reads the branch from the
processed scan (`samples/03_vegszamla_szkennelt.pdf`; the Marathi cheque return memo of `samples/in/`),
asserts it, and records it as the test annotation `ocr` (in the HTML and JSON reports):

- **With Tesseract** (the Docker stack): the page was read by OCR, its text in the API and in the viewer
  contains the invoice number `EM-2026/0147` (02) or the cheque number `004512` with `lang=mr` (40), the
  confidence badge shows the API's rounded confidence, the viewer and the documents table show the OCR
  badge, there is no `ocr_unavailable` warning and no "unreadable page" explanation; in 40 the memo is
  also a hit of the `००४५१२` search.
- **Without Tesseract** (a development stack without it): the scan is processed with the translated
  *Text recognition unavailable* warning in the viewer and the table (its tooltip shows the hint), and
  the page shows *This page has no extractable text.* together with the explanation *The text of this
  scanned page could not be recognised, so the page is not included in analyses.*; there is no page text
  and no OCR badge.
- **Read by AI vision** (since 2026-11-12,
  [FU-30](../../docs/follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)): only where `/api/meta`
  reports AI vision on (`VERDICTUM_OCR_VISION_FALLBACK=true`) and the firm's own switch is on (firm A's is, in
  the seed; firm C's only while journey 50 or someone has switched it on, which journey 40 reads from
  `/api/auth/me`), and Tesseract is missing or reads the page below the language's threshold: the page's
  method is `vision`, its text with the demo provider exactly the simulated text of the document's language
  (`backend/verdictum/ai/demo/vision_texts.json`, marked `[DEMO]` in its first line), shown with `lang`, the
  viewer names the method *AI transcription* without a confidence badge, and the viewer and the table show the
  OCR badge without a warning. The demo text holds no invoice or cheque number, so in 40 the memo is no hit of
  the `००४५१२` search then.
- Anything else (read neither by OCR nor by AI vision, nor flagged) fails with the scan's warnings; the
  journeys never skip.

Journey 52 (since 2026-12-11,
[OB-33](../../docs/open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)) uploads the fictional
proof page `samples/ocr-smoke/mr_inkspread.pdf` as Marathi to a new case of firm C and reads the branch the same way.
**With Tesseract** (the Docker stack, whose image holds the cross-check model `mar_best`): the page was read by OCR with
the OCR badge, and its text in the API and in the viewer has पावती, वाहनाची and सुनावणीचे (never पाबती, बाहनाची or
सुनाबणीचे, the main model's reading before the cross-check) and keeps the real ब of जबाब, थकबाकी and बोजा; a case search
for पावती finds the scan. **Without Tesseract** it checks the `ocr_unavailable` warning and records the annotation
`ocr`. On a stack with Tesseract but without `mar_best`, or with `VERDICTUM_OCR_CROSS_CHECK=false`, the journey
fails: there the main model reads the three words with ब (the self-test with the cross-check off, 2026-12-11).

Journey 50 reads the deployment's switch from `/api/meta` and the scans of `samples/ocr-smoke/` the same way: AI
vision where it read them, or, on a stack whose Tesseract reads a proof page at or above 83 (the Docker stack
reads them at about 92), the annotation `vision` that AI vision was not called for that page. No committed scan
reads below the threshold, so on a Docker stack only the switch, its audit entries and the hints are checked.

### The India journeys

Journeys 40 to 44 sign in to the Indian demo firm's own accounts (firm C, India legal profile) in a run
that is still English against the Hungarian demo firm (`E2E_LANG=en`, `E2E_FIRM=hu`): the admin in
English (40, 42), the advocate in the seeded Marathi interface (41, 44) and the clerk in Hindi (43);
journey 48 audits the Hindi and Marathi pages with the same two accounts. A journey that changes an
account's language restores the seeded one (the clerk Hindi, the advocate Marathi), never English. They need the India demo set of
the seed (`samples/in/`, the sample case `DA/2026/0138`). Journey 40 uploads the five files of
`samples/in/` with their own document languages and compares the Devanagari searches with the API;
journey 41 asks in Marathi, runs the facts step and drafts from the Marathi starter complaint (4 AI
requests of the advocate per run). The demo provider writes analysis prose in English whatever the case
language, so 41 checks the facts' sources and amounts, not the prose language. The scanned Marathi memo
takes one of the branches above. Journey 50 (firm C's admin) changes the firm's AI vision switch and puts it back
off. Journey 51 (firm C's admin, and the clerk in Hindi) works on the seeded consumer case DA/2026/0121, which has
court details and two hearings at 11:00, and needs the India seed's hearings as the seed writes them.

### Accessibility (axe)

Journeys 47 and 48 audit the main pages, a few open dialogs and menus, in the light and the dark colour
scheme, in English (47) and in Hungarian, Hindi and Marathi (48). Each audit has two parts:

- **axe-core** through `@axe-core/playwright` 4.14 (a development dependency, MPL-2.0; the owner's
  answer "11a"), with its WCAG 2.0 to 2.2 A and AA rules, colour contrast included. The package is
  loaded at run time (`AXE_PACKAGE`) and required (`REQUIRE_AXE = true`): a missing or broken install
  fails both journeys at their start with the reason. With `REQUIRE_AXE = false` they would instead
  record the annotation `axe` ("could not be loaded") and run their own checks only.
- **The journeys' own checks,** each named after the axe rule it stands for: `<html lang>` equals the
  interface language, the tab title, one `main` landmark, a banner and the named main navigation, a skip
  link that Tab reaches first and that moves the focus into the main content (WebKit, which leaves links
  out of the Tab order like Safari, focuses it directly), an accessible name for every control, image
  alternatives, id references that resolve to exactly one element, nothing focusable inside
  `aria-hidden`, and zoom allowed.

A violation fails the journey when its impact is in `FAIL_IMPACTS` (critical, serious and moderate; the
owner's answer "12b"; minor ones are recorded as annotations `a11y`) and `ALLOW_LIST` does not accept
it. The allow-list is per rule and, where an entry names one, per element (matched against the element
as the page has it, since axe shortens long attributes), each entry with its reason; every entry is an
open defect ([open-bugs.md](../../docs/open-bugs.md#open)). Since 2026-11-12 it is empty. The user menu's
entry is gone since its avatar shows a person icon instead of the initials (2026-11-12,
[OB-16](../../docs/open-bugs.md#ob-16-the-user-menus-visible-text-starts-with-initials-that-its-accessible-name-leaves-out)),
the analysis steps' since they have no `aria-label` and are named by the text they show, "2. Legal
issues Completed" (2026-11-12,
[OB-17](../../docs/open-bugs.md#ob-17-the-analysis-steps-accessible-names-leave-out-the-step-number-their-icon-shows)),
the draft history's version buttons' since their names start with the version and source they show,
"v3, Manual edit: view this version" (2026-11-12,
[OB-18](../../docs/open-bugs.md#ob-18-the-version-buttons-of-a-drafts-history-are-named-view-vn-but-show-vn-and-the-source)),
and the last one, the Hungarian *Törlés* of the documents table, since its name starts with the word it
shows, "Törlés: 01_vallalkozasi_szerzodes.pdf", like three more Hungarian names that used another form of
the visible word (2026-11-12,
[OB-19](../../docs/open-bugs.md#ob-19-hungarian-törlés-in-the-documents-table-is-named-with-another-word-form)).
Failures are soft: every page is audited and all violations are reported together. A new entry needs its
reason and an open defect; removing it makes the violation fail again.

### Phone width

Journeys 45 and 46 run at every size of `PHONE_SIZES` in `functional/phone.spec.ts`: 390 × 844 and the
small 360 × 740 CSS pixels (the owner's answer "14b"); the test title ends with the size, so `--grep "45
phone.*360"` picks one. They use touch and a mobile viewport (`isMobile`) where the browser has one
(Firefox has none and runs at the same size). They show most pages inside the running app (`openInApp`,
as Back and Forward do) after a first full page load, which keeps them fast on the development server.

### Firefox and WebKit (by hand)

`npm run e2e:browsers` runs the journeys in Chromium (`functional`), then in desktop Firefox
(`functional-firefox`) and WebKit (`functional-webkit`, Safari's engine; on Windows and Linux it is not
Safari). Both extra projects have `default: false`, so neither `npm run e2e` nor a CI run
starts them (the owner's answer "13a"); install their browsers once with `npx playwright install firefox
webkit`. One project alone: `npx playwright test --project=functional-firefox`.

- Journey 15 (the lockout) runs in Chromium only (`test.skip` at its top; the owner's answer "5a"): it
  uses 13 of the 20 failed sign-ins per IP per 15 minutes with `E2E_CLI`, 6 without.
- The Firefox project sets `network.http.fast-fallback-to-IPv4` to false: the development server listens
  on `localhost` as IPv6 only, and Firefox's IPv4 race failed requests on a busy machine with
  `NS_ERROR_CONNECTION_REFUSED`.
- Three engines one after the other use three times the shared limits: run them against a stack with the
  rate limits off.

### Other annotations

- `budget` (08, 24): whether firm A's used-up or nearly-used state was reached. It needs AI spend in the
  current UTC month, which the seed's illustrative usage of the last working days gives; a stack seeded
  with `--no-history`, on the first working day of a month or in an earlier month has none. Journey 08
  then checks firm B's part only and says so here; journey 24, whose whole subject is the nearly-used
  notice, is reported as **skipped** (below US$0.50 spent this month), with the spend in the reason.
- `replay-guard` (01): `checked` when the server's clock (the `Date` header of its answer) still had the
  enrolment's time step inside its ±1-step window, so that only the replay guard can have refused the
  reused code; `not conclusive` otherwise.
- `facts` (04): the counts of the facts run; `batch` (38): the batch poll interval the journey waited
  for; `reinstall` (20): the reinstall step left out (`RENAMED_TEMPLATE` is null); `account-user` (12 to
  17, 19): a shared account user replaced (only with `SHARE_ACCOUNT_USER = true`); `cleanup`: state left
  by a killed run was repaired; `mail` (38): the e-mail's link named another host than the journeys use, so
  its path was followed; `E2E_CLI`, `E2E_MAIL_API`, `axe` and `a11y`: above.

### Results

On 2026-11-04 the first ten journeys passed twice in a row against the local development stack (SQLite,
the embedded worker, the demo provider, no Tesseract, so journey 02 took the branch without it), in 2.6
and 2.3 minutes, and each one passed alone (5.5 to 34 seconds); Playwright 1.64.1 with its Chromium on
Windows. The same day all ten passed twice in a row against a freshly built and seeded Docker stack
(PostgreSQL 17, Caddy, the worker with Tesseract), in 1.4 and 1.5 minutes; journey 02 took the Tesseract
branch.

On 2026-11-05 each group's journeys passed twice in a row on a development stack of its own (SQLite, the
embedded worker, the demo provider, no Tesseract, a batch poll of 5 seconds) and each journey passed
alone with `--grep`; the journeys changed after the owner's answers passed again alone and together, and
journeys 11 to 19 also passed with `SHARE_ACCOUNT_USER = true` on a stack with the rate limits on.
Journeys 01 to 10, 21, 33, 34 and 40 to 48 also passed in Firefox and WebKit, before the changes that
followed the answers, and journey 19 after them and after the fix of OB-21 (its Back pressed at once); on
2026-11-13 all of them did (below). On 2026-11-06 the whole suite of 49 tests ran on the Docker
stack (PostgreSQL 17, the worker with Tesseract, a batch poll of 60 seconds, the rate limits off): on a
freshly seeded stack 48 passed in 14.9 minutes and journey 43 failed, because its bundle count included a
page load whose bundles the browser took from its cache (see `trackLanguageBundles` in `support-g4.ts`);
changed to stay within one page load, it passed twice alone, and all 49 then passed in 15.4 minutes on the
same stack. On the development stack the suite has run per group only.

On 2026-11-12 journey 49 passed twice in a row and alone on a development stack (26 and 36 seconds), and
failed there while the demo provider's Hindi closing line, and then its Hindi "no answer", ended with a full
stop instead of the danda. The same day journey 38 with its e-mail step passed twice in a row and alone on a
development stack with a Mailpit catcher and `E2E_MAIL_API` (58 and 59 seconds), once without the variable (the
step skipped and annotated) and once with e-mail off on the stack, and failed at the Hungarian lawyer's subject
while the backend wrote every e-mail in English. Also that day journey 50 passed twice in a row and alone on a
development stack (no Tesseract) with `VERDICTUM_OCR_VISION_FALLBACK=true` (22 and 20 seconds, both proof scans
read by the simulated AI vision, the third flagged *Text recognition unavailable*), and once with it off (5
seconds, the read-only switch, the rest skipped); it failed while the demo provider returned the English text for
every language (`language_mismatch` on the Hindi scan). Journeys 02, 03, 20, 26, 33, 34, 40 and 46 passed on that
stack with AI vision on (02 and 40 in their AI vision branch, 40 with firm C's switch on as well, then also with it
off) and 02, 20 and 40 again with it off.

On 2026-11-13 the whole suite of 51 tests ran once per engine on a development stack with AI vision on, a Mailpit
catcher, `E2E_MAIL_API` and `E2E_CLI`, freshly seeded before each run: all 51 passed in Chromium (21.5 minutes),
and 50 passed in Firefox (38.1 minutes) and in WebKit (37.0 minutes), journey 15 skipped there as intended. No
difference between the engines was found; Safari itself on macOS has not run them (FU-28 in
`docs/follow-ups.md`). The same day all 51 passed in Chromium in 21.0 minutes on a freshly built and seeded
Docker stack (PostgreSQL 17, the worker with Tesseract, AI vision on, the profile `mail` with `E2E_MAIL_API`,
`E2E_CLI`).

### In CI

The workflow `.github/workflows/browser-journeys.yml` (*Browser journeys*, since 2026-11-05) runs the
`functional` project, and since 2026-11-13 the `visual` project before it
([FU-33](../../docs/follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)), in Chromium, against
the Docker Compose stack with the demo seed and fresh random secrets:

- on every pull request that changes code, that is a change outside `docs/` and top-level `*.md` files, the same
  rule as the `Changes` job of `ci.yml` (since 2026-11-17, the owner's rule of 2026-11-17: "every code change should
  trigger this test/playwright",
  [USER_DECISIONS.md](../../docs/design/indic/USER_DECISIONS.md)); a docs-only pull request does not run it;
- weekly on Monday at 03:17 UTC on `main`;
- by hand (*Run workflow* on any branch, or `gh workflow run browser-journeys.yml`).

It does not run on pushes to `main`: the pull request ran it on the same code. From 2026-11-05 to 2026-11-17 it ran
only weekly, by hand and on a pull request that changed the workflow file (the product owner's choice of
2026-11-05). A run takes about 19 minutes (2026-11-13), so each code pull request costs about 19 GitHub Actions
minutes more. The five key screens are compared with their Linux baselines first, on the freshly seeded stack, and
the journeys then run also when a screen differs; either failing fails the run. A run by hand chooses what it runs
with the input `run`: `journeys-and-screenshots` (the default, as the weekly run and pull requests),
`screenshots-only` (a few minutes, e.g. a layout change on a branch), or `update-linux-baselines` ([Screenshot
baselines](#screenshot-baselines-visual)). Since pull request #62 its stack runs with
`VERDICTUM_RATE_LIMIT_ENABLED=false` and sets `E2E_CLI` to the stack's `docker compose … exec -T api
python -m verdictum.cli`, so the CLI steps of journeys 11 and 15 run too (journey 15's since 2026-11-12). It has
no mail catcher, so journey 38's e-mail step is skipped there with its annotation, and it has AI vision off
(`VERDICTUM_OCR_VISION_FALLBACK=false` of `.env.example`), so journey 50 checks only the read-only switch there.
Firefox and WebKit do not run there. The pull request's run does not replace the local one: every code change
runs the full journeys on a freshly seeded stack of its own before its push ([Writing a
journey](#writing-a-journey)). A branch without a pull request, or a second look at one, runs them in CI by hand:

```bash
gh workflow run browser-journeys.yml --ref <branch>   # or Actions > Browser journeys > Run workflow
gh workflow run browser-journeys.yml --ref <branch> -f run=screenshots-only   # the five key screens only
gh run watch                                         # follow it
```

A failed run keeps the HTML report and the traces of the failed journeys as the artifact
`browser-journeys-report` for 5 days (`gh run download <run-id>`); open a trace with `npx playwright
show-trace <trace.zip>`. A screen that differs adds its expected, actual and diff images in
`test-results-visual/` and its own HTML report, `playwright-report-visual/`, to the same artifact (each Playwright
run empties its output folder and rewrites its report, so the two runs keep theirs apart). The artifact holds the
demo accounts' public password and the throwaway stack's session cookies, and never a trace or screenshot of the
four files that keep none (above).

### Writing a journey

Every new feature ships with unit tests (pytest for the backend, Vitest for the frontend) and a journey, or a step
in an existing one, that drives it in the browser. A feature without a screen of its own (a worker job, an e-mail,
a CLI testing aid) gets a journey step that checks its visible effect: an e-mail in the mail catcher
(`E2E_MAIL_API`), a page that shows the result, an audit entry. Every code change runs the affected unit tests and
the full journeys (`npm run e2e`) on a freshly seeded stack of its own before its push; CI then runs the journeys
on its pull request ([In CI](#in-ci)). This is the owner's rule of 2026-11-17
([USER_DECISIONS.md](../../docs/design/indic/USER_DECISIONS.md)).

- Import `test` and `expect` from `./support` (it refuses a run in another language or firm), sign in
  with `signInAs()` (with `totpSecret` for a user with two-step verification), and open further browsers
  with `newPage()` or `newSignedInPage()`. Put helpers that only one group needs in its
  `support-g<n>.ts`, and a helper a second group needs in `support.ts` (one copy, not one per file).
- Check the server's side with `api()` / `apiJson()` from the page: they send the session's cookies and,
  on unsafe methods, the `X-CSRF-Token` header (multipart bodies too), and refuse paths outside `/api/`.
- Open the user menu with `openUserMenu()`: a notification can lie over the menu until it closes by
  itself (about 8 seconds), and `dismissNotifications()` closes it the way a user would.
- Give every name `uniqueName()`, make users with `createUser()` (it registers the deactivation at
  once), delete what the journey made in `finally` or through `deferCleanup`, and turn a `429` into a
  clear failure with `failOnRateLimit()`.
- Never print passwords, TOTP secrets, codes, recovery codes or invitation links (no `console.log`, no
  value in an assertion message); the TOTP code is computed in the test (RFC 6238 with `node:crypto`;
  `completeMfa()` uses a time step the server has not seen yet). Playwright's traces record typed
  values: a journey that types or shows a real secret goes in a file with `test.use({ trace: 'off',
  screenshot: 'off' })` at its top, like `mfa.spec.ts` (Playwright refuses these two options inside a
  `describe`).
- Firm-wide or account-wide state (a budget, a language, a firm setting, the AI settings) is changed
  with `changeFirmSettings()`, `changeAiSettings()` or `deferCleanup()` before the change, with
  `test.afterEach(({ browser }) => runDeferredCleanups(browser))` in the file; `runCleanup()` restores
  early, `settleCleanup()` marks a restore the journey made itself.
- A step that needs the stack's command line checks `cliAvailable()` first and calls `runCli()`; one that reads
  the mail catcher checks `mailCatcherAvailable()` first, reads only messages to its own fresh users
  (`waitForMessagesTo()`) and deletes only those (`deleteMessages()`).
- Keep the shared limits, so that the suite still runs on a stack with the rate limits on: at most 15
  failed password sign-ins per Chromium run for the whole suite and at most 15 AI requests of one user
  per run ([Limits](#limits-when-the-rate-limits-are-on)), and spend lockouts, password changes and
  two-step attempts only on a fresh user of the journey's own.

### Defaults you can change

Every choice the product owner made on 2026-11-05 and 2026-11-06 (the answer in the last column,
[USER_DECISIONS.md](../../docs/design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05))
and every default the journeys took is one place to change, except where a row says otherwise:

| Default | Where | What a change does | Set by |
|---|---|---|---|
| Every journey makes its own fresh user | `export const SHARE_ACCOUNT_USER = false;` in `functional/support-g1.ts` | `true`: journeys 12 to 17 and 19 share one fresh firm B lawyer per worker process (a run then fits a stack with the rate limits on, one Chromium run per 15 minutes) | 6b |
| Journey 21 holds a fresh administrator, not firm B's own | journey 21 in `functional/admin-mfa.spec.ts`; **not a one-line change** and not covered by `SHARE_ACCOUNT_USER`: holding firm B's own admin would rewrite the journey (that admin enrols, the restore signs in with the demo password and a TOTP key, nobody is deactivated) | none needed to undo 6b: the fresh admin costs one invitation acceptance per run, which a stack with the rate limits on allows ([Limits](#limits-when-the-rate-limits-are-on)) | 6b |
| The lockout journey 15 runs in Chromium only | `test.skip(test.info().project.name !== 'functional', …)` at the top of journey 15 in `functional/accounts.spec.ts` | delete the line to run it in Firefox and WebKit too (6 more failed sign-ins per IP and browser, 13 with `E2E_CLI`) | 5a |
| Journey 38 (batch drafting switched on for firm A for a few minutes) is in the default run and the CI runs | `test('38 batch drafting…` in `functional/drafting.spec.ts` | `test.skip(` leaves it out | 7a |
| Journey 20 switches firm B to India and back on every run | journey 20 in `functional/admin.spec.ts` | `test.skip` leaves it out (firm B then never gets the India categories and templates) | 8a |
| One Hungarian default template is renamed and deactivated per run, so that *Install missing defaults* has something to reinstall | `const RENAMED_TEMPLATE = 'Munkajogi jogi vélemény';` in `functional/admin.spec.ts` | `null` leaves that step out (no more inactive renamed copies) | 8a |
| Journeys 28, 36 and 38 delete their test templates permanently at the end (since 2026-11-12, [FU-25](../../docs/follow-ups.md#fu-25-delete-a-template-that-no-draft-uses); before, each left one inactive template, as 3a and 22a accepted) | `deferTemplateDeletion()` in `functional/support-g3.ts`, called by journey 28 (`functional/isolation.spec.ts`) and journeys 36 and 38 (`functional/drafting.spec.ts`), in 28 and 38 registered after the case that holds the template's draft; journey 36 deletes its template in the editor in its last step | leaving out a journey's `deferTemplateDeletion(…)` call (and journey 36's last step) keeps that template, deactivated in 36 and active in 28 and 38 | 3a, 22a |
| Longer timeouts of journeys 35, 37 (300 s) and 38 (360 s) | the first line of the test body of 35 (`functional/analysis.spec.ts`) and 37 (`functional/drafting.spec.ts`); `const BATCH_JOURNEY_TIMEOUT = 360_000;` for 38 in `functional/drafting.spec.ts` | the project's 180 s otherwise | 9 |
| The AI work of 37 runs as firm A's admin, of 35 as firm A's lawyer; 38's batch draft as a fresh firm A lawyer, an editor of the admin's case (since 2026-11-12, [FU-27](../../docs/follow-ups.md#fu-27-check-the-batch-draft-e-mail-in-a-mail-catcher), so that its e-mail goes to an address of the run's own; before, as firm A's admin) | `signInAs(page, FIRM_A_ADMIN)` in journey 37 of `functional/drafting.spec.ts`; `createUser(browser, page, { prefix: 'e2e-batch-lawyer' })` and the step that starts the draft in journey 38 there | 37: another owner of the case (37's editor is firm A's lawyer: swap the two); 38 as the admin again saves an invitation, but its e-mail then goes to a seeded address that other runs share | 10 (38's fresh lawyer: default) |
| Journey 38's e-mail step, its wait, and its Hungarian lawyer (since 2026-11-12) | the environment variable `E2E_MAIL_API`; `MAIL_TIMEOUT = 60_000` in `functional/support-mail.ts`; `createUser(…, { prefix: 'e2e-batch-hu', language: 'hu' })` in journey 38 of `functional/drafting.spec.ts` | unset: the step is skipped and annotated; without the Hungarian lawyer (one invitation and one AI request less) the Hungarian e-mail is left to the backend tests | default |
| The test stack's mail catcher | `image:` (Mailpit 1.32.0, pinned by digest) and `VERDICTUM_MAIL_CATCHER_PORT` (8025) of the `mailpit` service in `docker-compose.yml`, profile `mail` | another released version with its digest; another host port (then `E2E_MAIL_API` names it) | default |
| The expired-link step of journey 11 and the doubled-lock step of journey 15 | the environment variable `E2E_CLI`; `CLI_TIMEOUT = 120_000` in `functional/support-cli.ts` | unset: the steps are skipped and annotated | 4b (journey 15's step: [FU-29](../../docs/follow-ups.md#fu-29-the-second-lockout-and-the-4-hour-cap-in-a-browser)) |
| How far journey 15 doubles the lock, and where the user sees the wait (since 2026-11-12) | `const LAST_FAILED_COUNT = 10;` and `const WAIT_SHOWN_AT = [LOCKOUT_THRESHOLD + 1, LAST_FAILED_COUNT];` in `functional/accounts.spec.ts` | `LAST_FAILED_COUNT` 9 stops when the 4-hour cap is reached (one failed sign-in less), 6 after the 30-minute lock; each count in `WAIT_SHOWN_AT` adds one failed sign-in of the IP; the other locks are checked in the audit only | default |
| The page limit per PDF of the stack, for journey 34's PDF with one page more (since 2026-11-12, [FU-31](../../docs/follow-ups.md#fu-31-upload-refusals-that-need-special-files)) | `const STACK_MAX_PAGES = 500;` in `functional/case-documents.spec.ts`: the default of `VERDICTUM_MAX_PAGES`, which `/api/meta` does not expose | set it to the stack's `VERDICTUM_MAX_PAGES` when that differs; otherwise the journey fails at that file (a higher limit accepts it, a lower one names another `max_pages`) | default |
| Old recovery codes tried at sign-in after new ones were made | `OLD_CODES_TRIED_AT_SIGN_IN` in `functional/accounts.spec.ts` (7 of the 8 with fresh users, so that journey 14 makes at most the 20 two-step attempts allowed per user, the authenticator code's one retry included; 2 with a shared user) | fewer: fewer two-step attempts; `Number.POSITIVE_INFINITY` tries all 8 (up to 21 attempts, only on a stack with the rate limits off) | 2b, 21b |
| axe-core runs, and must | the devDependency `@axe-core/playwright` in `package.json`; `const REQUIRE_AXE = true;` in `functional/a11y.spec.ts` | `false`: where the package cannot be loaded, the journeys run their own checks only instead of failing | 11a |
| axe impacts that fail | `const FAIL_IMPACTS = ['critical', 'serious', 'moderate'];` in `functional/a11y.spec.ts` | without `moderate`, moderate violations are only reported | 12b |
| Accepted violations | `ALLOW_LIST` in `functional/a11y.spec.ts` (empty since 2026-11-12; its four element-targeted entries, OB-16 to OB-19, were fixed) | an entry removed fails again; a new entry needs a reason and an open bug | 11a |
| Firefox and WebKit by hand only | `default: false` of `EXTRA_BROWSERS` in `playwright.config.ts`; the npm script `e2e:browsers` in `package.json` | `default: true` runs them with `npm run e2e` (and in CI, whose command is in `.github/workflows/browser-journeys.yml`) | 13a |
| Their timeout | `timeout: 360_000` of the extra projects in `playwright.config.ts` | – | default |
| Phone sizes 390 × 844 and 360 × 740 | `PHONE_SIZES` in `functional/phone.spec.ts` | one entry per size; each adds two tests | 14b |
| Rate limits off on the test stack | `VERDICTUM_RATE_LIMIT_ENABLED=false` on the stack's API (CI: in `browser-journeys.yml` since pull request #62) | on: set `SHARE_ACCOUNT_USER = true` and run once per 15 minutes | 6b |
| The application's side of the answers: the sign-out fixes (1a, 16a, 17b), new recovery codes that keep the other sessions (2b, 18a), `expire-invitation` in every deployment (19a), the unreadable scan's explanation (15a), no blank page after Sign out then Back (20a) | `markSignedOutHere`, `signedOutHere`, `returnPathOwner` in `src/api/auth.ts`; `mfa_recovery_codes` in `backend/verdictum/api/auth.py`; `expire-invitation` in `backend/verdictum/cli.py`; `PageTextView` in `src/features/documents/DocumentViewer.tsx`; `key={location.key}` of the redirects in `src/auth/RequireAuth.tsx` and `flushSync` of `useSignOut` in `src/layout/AppLayout.tsx` | application behaviour, with its own tests ([USER_DECISIONS.md](../../docs/design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05)) | 1a, 2b, 15a, 16a, 17b, 18a, 19a, 20a |
| Journey 49 asks the Hindi question and drafts as firm C's clerk (Hindi interface), and asks the unanswerable question as the advocate (Marathi interface), who opens the Hindi case and adds the clerk as an editor (since 2026-11-12, [FU-32](../../docs/follow-ups.md#fu-32-ai-output-on-a-hindi-case), which allowed either account) | journey 49 in `functional/india.spec.ts`; **not a one-line change**: the question texts, the template and the case's files are the constants `HI_QUESTION`, `HI_UNANSWERABLE`, `HI_NOTICE_TEMPLATE` and `HI_CASE_FILES` there | everything as the advocate: one account and no member to add, but no Hindi interface, and the check that the interface language does not decide the answer's language is lost | default |
| Journey 19 presses Back at once after signing out, without waiting for the Documents tab or the sign-in page | the step after the sign-out in journey 19 of `functional/accounts.spec.ts` | waiting there again would no longer check the fix of [OB-21](../../docs/open-bugs.md#ob-21-back-pressed-right-after-sign-out-left-a-blank-page-at-the-previous-pages-address) | 20a |
| Journey 50 (since 2026-11-12, [FU-30](../../docs/follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)) runs in firm C (the AI vision hints show only for Hindi and Marathi uploads), with the proof scans `hi_clean.pdf` and `mr_degraded.pdf` while the switch is on and `mr_clean.pdf` after it is off, and puts firm C's switch back to the seed's value | `FIRM_C_SEED_VISION`, `VISION_ON_SCANS` and `VISION_OFF_SCAN` in `functional/india.spec.ts` (files under `samples/ocr-smoke/`) | other scans of `samples/` with no text layer (a Hungarian one needs a Hungarian firm, and the hints are not shown there); a seed with firm C's switch on needs `FIRM_C_SEED_VISION = true` | default |
| The demo provider's simulated AI vision text per language (since 2026-11-12, FU-30) | `texts` of `backend/verdictum/ai/demo/vision_texts.json`, read by the backend and by `demoVisionText()` in `functional/support.ts` | another text: the journeys follow it (the backend tests check its form, its marker and its detected language) | default |
| The weekly CI run of all the journeys (49 on 2026-11-13, 50 since 2026-11-16) and the five key screens (19 minutes on 2026-11-13: the screens 21 seconds, the journeys' 51 tests 14.3 minutes; the 47 journeys of 2026-11-06 took 16 minutes) | `cron: "17 3 * * 1"` (Monday) and `timeout-minutes` (60 since pull request #62) in `.github/workflows/browser-journeys.yml` | another schedule, e.g. monthly `"17 3 1 * *"` (about 76 to 95 of the 2,000 free minutes a month when weekly) | 23a |
| The CI run on every pull request that changes code, not on a docs-only one (since 2026-11-17; about 19 Actions minutes a run) | the `pull_request` trigger of `.github/workflows/browser-journeys.yml` with `paths-ignore` (`docs/**`, `*.md`) | `paths: [.github/workflows/browser-journeys.yml]` instead: only on a pull request that changes the workflow file, as from 2026-11-05 to 2026-11-17 (the journeys then run weekly and by hand) | the owner's rule of 2026-11-17 |
| The screenshot baselines run by hand (since 2026-11-12, [FU-26](../../docs/follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines)) and in CI with the journeys, before them (since 2026-11-13, [FU-33](../../docs/follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)) | `default: false` of the `visual` project in `playwright.config.ts`; the npm scripts `e2e:visual` and `e2e:visual:update` in `package.json`; the step "Compare the five key screens with their Linux baselines" and the input `run` in `.github/workflows/browser-journeys.yml` | `default: true` runs them with every plain `playwright test`, which then needs baselines of that platform; without the CI step they run by hand only again; after the journeys instead of before, a budget or setting a journey left changed would show on the screens | default |
| The CI runner image of *Browser journeys*, which the Linux baselines belong to | `runs-on: ubuntu-26.04` in `.github/workflows/browser-journeys.yml` (pinned, not `ubuntu-latest`, since 2026-11-13) | another image: write the Linux baselines anew on it (`update-linux-baselines`) in the same change | default |
| Their tolerance | `VISUAL_MAX_DIFF_PIXEL_RATIO = 0.00002` (about 26 pixels of a shot) and `VISUAL_THRESHOLD = 0.1` in `playwright.config.ts` | higher: small changes pass unnoticed (at 0.001 one more word in a title, 419 pixels, passed, and a missing 18 px icon, 74 pixels, would; at Playwright's default threshold of 0.2 the brand navy's buttons one shade lighter passed); lower: closer to the noise (no pixel at a threshold of 0.1, 4 at 0) | default |
| Their screens and fixed content | `visual/key-screens.spec.ts`: one test per screen; `DASHBOARD_USER` and `DASHBOARD_CASE` (the dashboard's fresh lawyer and case), `DATE_TIME` and `MASK_COLOR` (the masks) | another screen: a test with its own baseline; another name or case: new baselines | default |
| Their language, size, locale and time zone | the `visual` project in `playwright.config.ts` (English, 1440 × 900, `VISUAL_LOCALE` en-GB, `VISUAL_TIMEZONE` Europe/Budapest, light, reduced motion) and its `snapshotPathTemplate` | new baselines | default |

## Screenshot baselines (`visual`)

Since 2026-11-12 ([FU-26](../../docs/follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines))
the project `visual` compares a few key screens with baselines committed next to its spec, so that a broken layout
that keeps every label and role (an overlapping panel, a missing icon, a theme colour gone wrong) fails a test. The
journeys check roles, texts and the server's answers; the screenshot specs above write `docs/images/` and compare
nothing.

- **The screens** (`visual/key-screens.spec.ts`, one test each, baselines in `visual/key-screens.spec.ts-snapshots/`):
  the sign-in page (`sign-in`) and the same in the dark scheme (`sign-in-dark`), a fresh browser, signed out; the
  dashboard (`dashboard`) of a fresh firm A lawyer named `Visual Baseline`, an editor of one case the test makes
  (*Minta Kft. kontra Példa Zrt.*, `VB/2026/0001`, commercial law, first instance); the source drawer
  (`source-drawer`) of the sample case's facts step, its first verified source, scrolled to its top; the draft editor
  (`draft-editor`) of the sample case's Keresetlevél (v3). The last two are seeded and only read, as firm A's admin.
  Each shot is the 1440 × 900 viewport.
- **The same image on every run and seed:** the project fixes English (the spec imports `functional/support.ts`,
  which refuses another `E2E_LANG` or `E2E_FIRM`), Chromium, the viewport, `deviceScaleFactor` 1, the locale en-GB
  (also `--lang`), the time zone Europe/Budapest, the light scheme (the dark shot sets it on the device, as the app's
  switch does) and reduced motion; `toHaveScreenshot` disables animations and hides the caret. Before each shot the
  page settles (`settle()` of `support/app.ts`: no spinner, skeleton, toast or tooltip, the pointer parked, fonts and
  images loaded, no scrolling), and Playwright waits for two identical screenshots in a row.
- **Masks** (grey boxes, `MASK_COLOR`): every date and time the app writes in English (`DATE_TIME`, e.g. "12 Nov
  2026, 10:15", masked as the line that holds it: the case card's *Updated*, the version history), the draft editor's
  version picker (its options carry the dates) and the dashboard's greeting, which follows the time of day. Names,
  counts and ids on these screens are fixed: the seed's, or the test's own (the lawyer's name, the case, its
  0 documents). A new screen masks whatever differs between runs or seeds the same way.
- **Tolerance:** at most 0.002 % of the pixels, about 26 of a shot, may differ (`VISUAL_MAX_DIFF_PIXEL_RATIO`), and a
  pixel counts as different past a colour distance of 0.1 (`VISUAL_THRESHOLD`; Playwright's default is 0.2). Runs on
  the same machine differed by no pixel at that threshold, and by 4 at a threshold of 0 (the corners of the sign-in
  page's focused e-mail field in the dark scheme). A missing 18 px icon differs by 74 pixels, one more word in a
  title by 419: so a text change can fail a baseline too, and the journeys stay the check of texts.
- **The stack:** the journeys' ([The stack](#the-stack)): the demo seed and the demo provider (the header shows its
  *Demo mode* badge). The dashboard's test costs one invitation and one acceptance (it also runs with the rate limits
  on). It changes data like a journey: run it against a test stack, never at the same time as the journeys (a budget
  or a setting they change for a while shows on these screens), and not on a stack the README screenshots are
  captured from ([Data policy](#data-policy)). What stays behind: per run a deactivated lawyer `Visual Baseline`
  (`e2e-visual-<stamp>-<n>@kovacs-tarsai.example`) with the accepted invitation; the case is deleted at the end, also
  after a failure or a timeout (through `deferCleanup`), and only a run killed outright can leave it with firm A's
  admin. The trace of a failed dashboard test holds the fresh lawyer's random password (typed on the invitation
  page), like journey 38's.
- **A failure** names the three images in the output folder (`frontend/test-results/` or `--output`):
  `<name>-expected.png` (the baseline), `<name>-actual.png` and `<name>-diff.png` (the differing pixels in red);
  with `--reporter=line,html` the HTML report (`frontend/playwright-report/`, git-ignored; `PLAYWRIGHT_HTML_OPEN=never`
  keeps it from starting a server after a failure) shows them side by side and as a slider (`npx playwright
  show-report`). In CI the same images and report are in the artifact `browser-journeys-report`
  (`test-results-visual/`, `playwright-report-visual/`; [In CI](#in-ci)).
- **When to update the baselines:** after an intended change of a covered screen (the theme, the layout, a text, an
  icon, the version in the navigation, the seed's or the demo provider's content shown there) and after a new
  Playwright version (a new Chromium build). Look at the diff images first, then write new ones with `npm run
  e2e:visual:update` (`--update-snapshots`; one screen with `-- --grep "<title>"`), look at the new PNGs and commit
  them with the change. Update both committed sets in the same change: the `win32` set on Windows that way, the
  `linux` set on the CI runner (below). A failure nobody intended is a defect: fix the cause, not the baseline.
- **One operating system and browser build per baseline:** the file name ends with the platform (`win32`, `linux`,
  `darwin`); fonts, anti-aliasing and Chromium's rendering differ between them, so a baseline of one never checks
  another. The committed `win32` baselines were made on Windows 10 with the Chromium of Playwright 1.64.1 against
  the development stack; the committed `linux` baselines (since 2026-11-13,
  [FU-33](../../docs/follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)) belong to the CI runner:
  the image `ubuntu-26.04` of *Browser journeys* (pinned in the workflow), the Chromium of the same Playwright version
  installed there, and the Docker Compose stack. A Linux machine of your own may render them differently (other
  fonts); compare there only with baselines of your own, not committed. To write new Linux baselines, run the
  workflow by hand with `update-linux-baselines` on the branch of the change (it runs the five screens with
  `--update-snapshots` instead of the journeys and uploads all five `*-linux.png` as the artifact
  `visual-baselines-linux` for 5 days), look at them, then take them over and commit them:

  ```bash
  gh workflow run browser-journeys.yml --ref <branch> -f run=update-linux-baselines
  gh run download <run-id> -n visual-baselines-linux -D frontend/e2e/visual/key-screens.spec.ts-snapshots
  ```

  The run's summary prints the second command with its id. A run by hand with `screenshots-only` then checks them.
- **Results (2026-11-12):** on the development stack (SQLite, the demo provider, no Tesseract) two unchanged runs in a
  row passed (27 and 29 seconds), two more on a freshly reseeded stack and two with the final tolerance; each test
  passed alone. The brand navy's buttons one shade lighter (`primaryShade` 6 instead of 7 in `src/theme.ts`) failed
  the sign-in page, the dashboard and the draft editor (15,124, 4,627 and 6,561 pixels) with a diff image in the
  report, a quote highlight 3 pixels wider (`padding` of `mark.vd-quote-highlight` in `src/styles/global.css`) the
  source drawer (3,136 pixels), and a dashboard tile without its icon (`src/pages/DashboardPage.tsx`) the dashboard
  (74 pixels); each change reverted exactly, the runs passed again. A failed dashboard test still deleted its case
  and deactivated its lawyer (the file's `afterEach`).
- **Results in CI (2026-11-13, the Linux baselines):** the run by hand `update-linux-baselines` passed in 3 min 20 s
  (the five screens in 14.2 seconds); `journeys-and-screenshots` with the new baselines, on another runner and a
  freshly seeded stack, passed the five screens in 21.1 seconds and then the 51 journey tests in 14.3 minutes (18 min
  56 s in all). On a throwaway branch with the brand navy one shade lighter, `screenshots-only` failed the sign-in
  page (15,150 pixels), the dashboard (4,663), the source drawer (580: the logo under the drawer's overlay, which the
  Windows run let pass) and the draft editor (6,843), each on both attempts, with the expected, actual and diff
  images and the HTML report in the artifact; the dark sign-in page passed.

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
  (not `aria-disabled`) and carry the *MT* badge. The committed English set was captured again on 2026-11-17
  (all 26 shots, together with the Indian English set, from a freshly seeded Docker stack); the Hungarian
  set is from 2026-10-19. The Hungarian set and the Hindi and Marathi images of 2026-10-28 predate the
  darker colours of 2026-11-05 (OB-15: the sign-out entries in `25`, the current page's method in the
  viewers, the selected version in `15`) and the person icon of 2026-11-12 in the user menu's avatar
  (OB-16: they show the initials); see
  [docs/screenshots.md](../../docs/screenshots.md#screenshots).
- `24` to `26` (English set only) show switching between signed-in accounts: `24-add-account.png` (the
  *Add another account* page), `25-account-switcher.png` (the open user menu with *Switch account*, a 2×
  close-up like `23`) and `26-account-switched.png` (the Indian firm's dashboard with the switch notice; the
  pointer rests on the notice, which pauses its auto-close timer, and `snap(..., { keepNotifications: true })`
  keeps it). They share one browser context of their own (`test.describe.serial`; the second account is
  added in `beforeAll`, so `--only 25` works too) and sign out of both accounts at the end. The second account
  is the Indian demo firm's admin, so these three shots need the India demo set of the seed. Added on
  2026-11-04, captured from the local development stack; since 2026-11-17 from the Docker stack with
  the rest of the set.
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

- `screenshots-in.spec.ts` registers only the shots of the run language's set (English: 01–15;
  Hindi: 01, 09, 13, 15; Marathi: 04, 06, 11, 14), so `--list` shows exactly the set. The Hindi and
  Marathi runs switch the UI with the header dropdown (saved on the demo admin's account).
- The case data keeps its own language in every set: the Marathi reply (`04`, its last block page
  `¶ 25–30` with the signature and the full fictional-data notice, which page 1 lacks), the scanned
  Marathi return memo read by Tesseract `mar+eng` (`05`, needs the `mar` pack; vision is off for
  new Indian firms), the search for `धनादेश` (`06`), the Marathi complaint (`11`).
- Sizes: the 900 px viewport for `01` and `11`; `fullPage` for `02`–`05`, `10`, `14` and `15`; `clipTo` for
  `06` (to the end of the results) and `12` (the firm settings card); `height` 1600 px for `07`
  and `08`; `09` sized like the English `12` (the last two answers and the question box); `13` a
  `region` at 2× like the English `23`.
- Fonts: the app renders Devanagari with the bundled Noto Sans Devanagari, so no system font is
  needed for it. That includes the document viewer's serif page text (`04`, `05`), whose font stack
  lists Noto Sans Devanagari before the generic `serif` since 2026-10-27 (`fontStacks.test.ts`
  checks every stack); the committed shots were captured after that change.
- The committed English set was captured on 2026-11-17 (Playwright 1.64.1, its Chromium on Windows) from the Docker
  stack with the demo seed and AI vision OCR switched off, with `14` (the *Hearings* tab of the bail application
  DA/2026/0129) and `15` (the *Calendar* page of the month), added to the spec on 2026-11-16
  ([FU-45](../../docs/follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar)); so
  were the Hindi `15` and the Marathi `14`, the other Hindi and Marathi shots on 2026-10-28. The pages' titles are
  matched exactly, as the *Cases* page also has the heading of the search across cases; see
  [docs/screenshots.md](../../docs/screenshots.md#indian-demo-firm-india-legal-profile).
- Soft checks follow the seed: five documents with their languages and the OCR badge on the memo
  (`03`), four Q&A exchanges (`09`), starter templates with their language (`10`), the legal
  profile `in` with the default language `en` (`12`), the bail application's three hearings with one
  outcome (`14`) and at least one hearing in the month's agenda (`15`). The seed dates its hearings
  around the seed day, so capture `14` and `15` from a freshly seeded stack.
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
  and analysis steps, `[data-chunk-id]`/`[data-highlighted]` in the document viewer; on *Account security*
  `data-testid="mfa-card"`, the forms `mfa-disable-form` and `mfa-new-codes-form`, the panel `mfa-recovery-codes`
  with its notice `mfa-old-codes-invalid`, and `mfa-required-by-firm`.
- Log in through the real login form (`signIn()` in `support/app.ts`, `signInAs()` in
  `functional/support.ts`; the session cookie `vd_session` is HttpOnly, and it and the CSRF cookie
  `vd_csrf` are SameSite=Strict — do not try to inject session cookies).
- Background work (ingestion, analysis, drafting) is asynchronous: wait for UI state
  (`StatusBadge` "Processed" / "Succeeded", in Hungarian "Feldolgozva" / "Sikeres", polling
  indicators gone) with `expect(...).toBeVisible({ timeout })`, never with fixed sleeps.

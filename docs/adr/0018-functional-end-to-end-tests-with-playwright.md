# ADR 0018: Functional end-to-end tests with Playwright

- **Status:** Accepted
- **Date:** 2026-11-04

## Context

Until 2026-11-04 no test drove a workflow through a real browser. The backend suites call the API through
FastAPI's `TestClient`, and the Vitest suite renders components in jsdom with a mocked `fetch` and an in-memory
`BroadcastChannel`. Playwright (now 1.64.1, a development dependency since the screenshot spec of 2026-10-19) ran
only the two screenshot specs, which sign in and check the seeded content of each screen before they write
`docs/images/`, and carry out no workflow ([ADR 0009](0009-frontend-react-mantine-tanstack-i18next.md) recorded
"functional specs not yet written").
The gap was listed in [testing.md §13](../testing.md#13-gaps-and-next-steps), as risk 4 of
[architecture.md §12](../architecture.md#12-risks-and-technical-debt), as NF-14 *Partial* in
[requirements-traceability.md](../requirements-traceability.md) and as item 2 of the README's roadmap.

Some behaviour exists only in a browser against the real server: the `HttpOnly` and `SameSite=Strict` cookies and
the `vd_accounts` cookie with `Path=/api`, the CSRF header taken from the `vd_csrf` cookie, messages between real
tabs ([ADR 0017](0017-multiple-signed-in-accounts-per-browser.md)), uploads processed by the worker, a real
download, two-step enrolment from the QR step to the second sign-in, and the route guards of the SPA.

On 2026-11-04 the product owner asked for "a small functional Playwright suite of about 10 journeys" and named them
([USER_DECISIONS.md](../design/indic/USER_DECISIONS.md#functional-playwright-suite-2026-11-04)).

Constraints:

- No paid Claude API call without the owner's go-ahead: the offline demo provider
  ([ADR 0012](0012-offline-demo-provider.md)) is the only provider tests may use.
- The published screenshots must not change by accident, and the Hungarian set is write-locked.
- GitHub Actions minutes are limited (private repository, 2,000 free minutes a month; the owner's choice of
  2026-11-02), and `.github/` does not change in a feature pull request.
- Several developers and agents may run tests against one development stack at the same time.

## Decision

- **Playwright with TypeScript, in the existing set-up.** The journeys live in `frontend/e2e/functional/` (one test
  per journey, the title starting with its two-digit number) with their helpers in `functional/support.ts`, and
  reuse `e2e/support/`: `tr()` reads the interface's own locale bundles, so selectors follow the labels.
- **Two projects in `frontend/playwright.config.ts`,** with the same desktop Chromium (1440×900, the browser locale
  and time zone of the run): `functional` (the default, 180 seconds per test) and `screenshots` (`default: false`,
  selected only with `--project=screenshots`, which `e2e/run-screenshots.js` passes). `npm run e2e` and
  `npm run e2e:functional` run the journeys only, so a plain run can never write into `docs/images/`.
- **Serial.** One worker (`workers: 1`, `fullyParallel: false`): the journeys share demo accounts and firm-wide
  state (the two firms' budgets, a user's language, the per-user rate limits).
- **The real stack, nothing mocked.** The journeys sign in through the real form (no injected cookies), wait for
  the real worker and use the offline demo provider. Both stacks are supported: the development stack (SQLite, the
  embedded worker, usually no Tesseract) and the Docker stack (PostgreSQL, Tesseract, Caddy). Where the two differ,
  the journey reads which case applies and checks it (the scan of journey 02 with or without Tesseract, recorded as
  an annotation); it never skips.
- **English against the Hungarian demo firm.** `functional/support.ts` refuses another `E2E_LANG` or `E2E_FIRM`.
  The Hungarian behaviour is exercised in the data (Hungarian documents, templates and search terms) and in the
  language switch of journey 10.
- **Each journey stands alone and can run again.** It signs in itself, makes the data it needs with names unique
  to the run (`RUN_STAMP`), checks the server's side with API calls from the page, and puts back what it changes
  with soft checks: what it made in `finally`, and firm-wide or account-wide state (journey 08's budgets, journey
  10's language) through `deferCleanup`, which the spec file's `afterEach` runs in a browser of its own after a
  failure, a timeout or a first Ctrl+C (a timed-out test's `finally` runs only after Playwright closed its page).
  Data is split between the firms of the seed (firm B for the two-step sign-in and the switched-off budget, firm A
  for the rest, including the few seconds of journey 08 in which firm A's budget is used up), so the journeys of
  one run do not disturb each other.
- **One run at a time per stack.** Journeys 08 and 10 change two firms' budgets and a user's language for a while,
  so two runs against one stack at the same time can disturb each other. Several developers or agents sharing a
  development stack take turns, or each use a stack of their own.
- **Its own stack.** The journeys change data, so they run against a freshly seeded stack of their own, never the
  one used to capture the published screenshots ([frontend/e2e/README.md](../../frontend/e2e/README.md#data-policy)).
- **No new dependency and no new test id.** TOTP codes are computed with `node:crypto` (RFC 6238), the Word file is
  checked by its ZIP bytes with `node:zlib`, and the selectors use roles, accessible names and the existing
  `data-testid`s.
- **No trace of secrets.** Traces and screenshots are kept on failure, except for journey 01, which types the
  invitee's password and TOTP codes and shows the TOTP key and the recovery codes: its file `mfa.spec.ts` turns both
  off (Playwright allows these options only per file).
- **Not in CI for now.** The suite is run by hand before merging changes to the screens it covers. A CI job needs
  the owner's OK for the minutes and a pull request of its own
  ([FU-24](../follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)). Changed on 2026-11-05: weekly and
  by hand in CI ([amendment](#amendment-2026-11-05-weekly-and-by-hand-in-ci)); and the same day: 47 journeys, Firefox
  and WebKit by hand, axe-core, two phone sizes and a CLI step ([second
  amendment](#amendment-2026-11-05-more-journeys-the-owners-answers-extra-browsers-axe-phone-sizes-the-cli-step)).

## Consequences

**Easier**

- The ten workflows of the owner's list are checked through the browser, the API, the worker and the database
  together, including the cookies, the CSRF header, cross-tab messages, uploads, a download and two-step sign-in.
- A renamed label changes the selectors with it (they come from the locale bundles); a removed key fails.
- The screenshot specs and the journeys are separated: a plain `playwright test` cannot overwrite the published
  screenshots.
- The suite runs against the stack a developer already has, in about 2½ minutes on a warm development stack (the
  ten journeys of 2026-11-04; see the second amendment for the 47 of 2026-11-05).

**Harder**

- Without CI, a broken journey is found only when someone runs the suite.
- Every run leaves traces in the database: one question on the sample case, one deactivated user with its accepted
  invitation in firm B, audit entries and ended sessions. The stack used for the screenshots must be reseeded after
  a run, or never used for one.
- The per-user AI limit (30 requests an hour, kept in the database) allows about 15 full runs an hour on one stack;
  a used-up limit fails with a message that says so.
- The journeys depend on the demo seed (accounts, the sample case `KT/2026/0412`, firm B's case `HL/2026/0007`, the
  template *Fizetési felszólítás (ügyvédi)*) and on the demo provider's fixtures: changing them means updating the
  journeys.
- Desktop Chromium only, in English only; the rest of the application is still covered only below the browser
  ([FU-23](../follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite)).

## Alternatives considered

- **Cypress.** Rejected: a second browser-test tool next to the Playwright already used for the screenshots, and it
  drives one tab only, while journey 07 needs three tabs of one browser and a second browser context.
- **Extending the screenshot specs.** Rejected: they write `docs/images/`, check with soft assertions so that an
  image is still written, and must leave the seeded content as published.
- **Only more API tests.** They exist (`TestClient`, permission matrices) and stay the main safety net, but they
  cannot see the browser's cookie rules, `BroadcastChannel`, the route guards, the drawers or a download.
- **Mocking the API in the browser (`page.route`).** Rejected: the point is the real stack; Vitest already tests
  the interface against a mocked API.
- **Parallel workers.** Rejected for now: the journeys share accounts and firm-wide state. One firm or one seeded
  stack per worker would be needed.
- **Running the journeys on every pull request.** Rejected for now because of the Actions minutes (estimates in
  FU-24).

## Revisit when

- The weekly run misses breakages too often, or the Actions minutes allow more: run the journeys on pushes to
  `main` with code, or nightly (the options of FU-24).
- The suite grows past about 20 journeys or about 10 minutes a run: parallel workers with one firm per worker, or a
  stack per worker.
- Phone widths, other browsers or the Indian demo firm need to be covered (FU-23): more projects in the same config.

## Amendment (2026-11-05): weekly and by hand in CI

(Changed on 2026-11-17: on every pull request that changes code, see the
[amendment of 2026-11-17](#amendment-2026-11-17-on-every-code-pull-request).)

The product owner chose "Weekly and by hand please"
([USER_DECISIONS.md](../design/indic/USER_DECISIONS.md#browser-journeys-in-ci-2026-11-05)). A workflow of its own,
`.github/workflows/browser-journeys.yml` (*Browser journeys*), builds both images, starts the Docker Compose stack
in the local evaluation profile of `.env.example` with fresh secrets, loads the demo seed and runs `npm run e2e`
against it: weekly on Monday at 03:17 UTC on `main`, by hand on any branch, and on a pull request that changes the
workflow file. `ci.yml` is unchanged, so a pull request still does not run the journeys: they are run by hand
before merging a change to a screen they cover, and the weekly run catches what was missed. A failed run keeps
the Playwright report and the traces as an artifact for 5 days (journey 01 keeps none of its secrets in them,
above). Details: [testing.md §10](../testing.md#10-ci-pipeline),
[FU-24](../follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci).

## Amendment (2026-11-05): more journeys, the owner's answers, extra browsers, axe, phone sizes, the CLI step

At the product owner's request of 2026-11-05 to "cover maximum of features available in the application"
([FU-23](../follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite)), the suite grew
from 10 to 47 journeys (49 tests) in 20 spec files, and the owner answered the questions it raised
([USER_DECISIONS.md](../design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05)). The decision above
stands, with these changes:

- **More journeys, grouped by number:** 11 to 19 accounts and sign-in, 20 to 29 administration, 30 to 38 cases,
  documents, analysis and drafting, 40 to 48 the India profile, the Hindi and Marathi interface, phone width and
  accessibility; since 2026-11-12 also 49, AI output on a Hindi case, the next free number of that group
  ([FU-32](../follow-ups.md#fu-32-ai-output-on-a-hindi-case)), and 50, the firm's AI vision switch with scans read by
  the demo provider's simulated AI vision, in firm C
  ([FU-30](../follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack); 49 journeys, 51 tests), and since
  2026-11-16 51, the hearing diary of the India profile
  ([FU-45](../follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar); 50 journeys, 52
  tests). A journey that needs something a stack may lack (`E2E_CLI`; `E2E_MAIL_API` and
  `VERDICTUM_OCR_VISION_FALLBACK=true`, which the CI stack lacks) reads it from the app or its environment and skips
  only those steps, with an annotation. Each group has a helper module of its own (`functional/support-g1.ts` to
  `support-g4.ts`); the shared helpers in `functional/support.ts` grew (two-step sign-in, accounts, cases and documents
  through the API, the firm and AI settings with their restores).
  Four files keep no trace and no screenshot, because their journeys type or show a fresh user's secrets
  (`mfa.spec.ts`, `accounts.spec.ts`, `users.spec.ts`, `admin-mfa.spec.ts`).
- **English against the Hungarian demo firm, now with three firms:** the run language and firm stay `en` and `hu`, but
  journeys 40 to 44, 48 and 49 sign in to the Indian demo firm's own accounts, in their seeded interface languages
  (Hindi, Marathi), and restore those languages; the default seed's three firms are needed.
- **A fresh user for every journey that changes an account** (the answer "6b"): with the invitations this needs, a run
  no longer fits the per-IP limits, so a test stack of the journeys runs with `VERDICTUM_RATE_LIMIT_ENABLED=false`
  (never production; the per-account lockout stays on), the weekly CI run too since pull request #62. A one-line
  switch (`SHARE_ACCOUNT_USER` in `support-g1.ts`) shares one fresh user per worker instead, and the suite then fits a
  stack with the limits on, one run per 15 minutes.
- **A test-only CLI step** (the answers "4b" and "19a"): journey 11 expires an invitation with `python -m
  verdictum.cli expire-invitation` through the environment variable `E2E_CLI`, the command that runs the stack's CLI
  (in CI the stack's `docker compose … exec -T api`); unset, the step is skipped with an annotation and the journey
  passes. It is spawned without a shell, the same on Windows and Linux. Since 2026-11-12
  ([FU-29](../follow-ups.md#fu-29-the-second-lockout-and-the-4-hour-cap-in-a-browser)) journey 15 uses a second
  command the same way, `expire-lock`, which ends a sign-in lock now and keeps the count of failed sign-ins, to check
  the doubled lock up to its 4-hour cap, and since 2026-11-16 journey 51 a third, `queue-hearing-reminders`, which
  queues the next day's hearing reminders now instead of at the reminder hour.
- **A mail catcher step** (since 2026-11-12,
  [FU-27](../follow-ups.md#fu-27-check-the-batch-draft-e-mail-in-a-mail-catcher)): journey 38 reads its batch-draft
  e-mails through the API of a Mailpit catcher that receives the stack's e-mail (the compose service `mailpit`,
  profile `mail`, a test stack only), named by the environment variable `E2E_MAIL_API`; unset, as in the weekly CI
  run, the step is skipped with an annotation and the journey passes. It compares each message with the backend's own
  texts (`services/draft_emails.py`), as `tr()` reads the locale bundles, and its drafts are started by fresh firm A
  lawyers, so that their addresses are the run's own.
- **Firefox and WebKit:** two more projects, `functional-firefox` and `functional-webkit`, with `default: false` and a
  timeout of 360 seconds, started by hand with `npm run e2e:browsers` (the answer "13a"); neither `npm run e2e` nor
  the weekly CI run starts them. The lockout journey runs in Chromium only ("5a").
- **Screenshot baselines** (since 2026-11-12,
  [FU-26](../follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines)): a fifth project, `visual`
  (Chromium, `default: false`, by hand with `npm run e2e:visual`, and since 2026-11-13 in the CI workflow before the
  journeys, [FU-33](../follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)), compares five key
  screens with baselines through
  `toHaveScreenshot()`, in English at 1440×900, with the locale en-GB and the time zone Europe/Budapest fixed by the
  project, with dates and the greeting masked and a tolerance of about 26 pixels (0.002 %) at a colour distance of
  0.1. Its spec and baselines live in `frontend/e2e/visual/`, never in `docs/images/`, so the screenshot specs keep
  writing and the journeys keep checking behaviour; a baseline belongs to one operating system and browser build
  (`win32` committed, and `linux`, written on the CI runner, whose image the workflow pins: `ubuntu-26.04`).
- **A new development dependency:** `@axe-core/playwright` 4.14.0 (MPL-2.0, [third-party.md](../third-party.md); the
  answer "11a"), which revises "no new dependency" above. Journeys 47 and 48 run its WCAG 2.0 to 2.2 A and AA rules
  next to their own checks, and fail on critical, serious and moderate violations ("12b") unless a documented
  `ALLOW_LIST` entry accepts one; each entry is an open defect (OB-16 to OB-19 at first).
- **Phone sizes:** journeys 45 and 46 run at 390 × 844 and at 360 × 740 (`PHONE_SIZES`, "14b") with touch and a mobile
  viewport.
- **Application changes with the journeys:** the defects the journeys found were fixed in the same pull request with
  their own tests ("1a", "15a"; OB-8 to OB-15), and new recovery codes were built ("2b"); test ids came only with the
  new recovery-code form.
- **Longer timeouts** for the journeys with the longest background work (35 and 37: 300 seconds; 38, which waits for
  up to three batch polls of 60 seconds: 360 seconds; 47 and 48: twice the project's), the owner's "fine as of now"
  ("9").
- **Parallel runs:** Playwright empties its output folder at the start of a run, so two runs from one checkout need an
  `--output` folder each.

Consequences: the suite covers most workflows of the application in a browser, and the work on it found fourteen defects
(OB-8 to OB-21, [open-bugs.md](../open-bugs.md)); a run takes far longer than the ten journeys' 2½ minutes (the 49 tests
12.0 minutes in CI and 15.4 locally on the Docker stack on 2026-11-06) and changes more data on its stack (fresh users,
inactive templates and categories, firm B's India categories); the stack of the journeys must run without rate limits,
so it must never be a shared or production stack. What the journeys still leave out is in [testing.md
§13](../testing.md#13-gaps-and-next-steps) and follow-up FU-28. The "Revisit when"
item on the size of the suite applies now: parallel workers with one firm per worker, or a stack per worker, would
shorten a run.

## Amendment (2026-11-17): on every code pull request

The product owner set a rule ("make it a rule that every feature added should have a test included along with
playwright. every code change should trigger this test/playwright.",
[USER_DECISIONS.md](../design/indic/USER_DECISIONS.md)): every new feature ships with unit tests and a functional
journey, or a step of an existing one, that drives it in the browser, and every code change runs them.
`.github/workflows/browser-journeys.yml` therefore runs on every pull request that changes code (`paths-ignore` of
`docs/**` and top-level `*.md`, the rule of the `Changes` job of `ci.yml`), besides the weekly run on `main` and runs by
hand; a push to `main` does not run it, the pull request ran it on the same code. A run takes about 19 minutes (the five
key screens and the 52 tests of 50 journeys), so a code pull request costs about 19 GitHub Actions minutes more; the
owner was told the cost before the change (pull request #79). The local run before a push stays: a pull request's run
confirms it on a fresh Linux runner, it does not replace it.

## References

- `frontend/playwright.config.ts`, `frontend/package.json` (`e2e`, `e2e:functional`, `e2e:browsers`, `e2e:visual`,
  `e2e:visual:update`, `screenshots*`; the devDependency `@axe-core/playwright`), `frontend/e2e/run-screenshots.js`,
  `.github/workflows/browser-journeys.yml`, `frontend/e2e/visual/key-screens.spec.ts` and its baselines
- `frontend/e2e/functional/mfa.spec.ts` (01), `auth.spec.ts` (07), `documents.spec.ts` (02 to 04), `ai.spec.ts` (05, 06,
  08), `access.spec.ts` (09, 10), `accounts.spec.ts` (11 to 15, 19), `users.spec.ts` (16, 17), `switcher.spec.ts` (18),
  `admin.spec.ts` (20, 22, 23, 29), `admin-mfa.spec.ts` (21), `admin-reports.spec.ts` (24 to 27), `isolation.spec.ts`
  (28), `cases.spec.ts` (30 to 32), `case-documents.spec.ts` (33, 34), `analysis.spec.ts` (35), `drafting.spec.ts` (36
  to 38), `india.spec.ts` (40 to 42, 49 to 51), `languages.spec.ts` (43, 44), `phone.spec.ts` (45, 46), `a11y.spec.ts`
  (47, 48), `support.ts`, `support-g1.ts` to `support-g4.ts`, `support-cli.ts`, `support-mail.ts`;
  `frontend/e2e/support/`; `backend/verdictum/cli.py` (`expire-invitation`, `expire-lock`, `queue-hearing-reminders`);
  the `mailpit` service of `docker-compose.yml` (profile `mail`)
- [frontend/e2e/README.md](../../frontend/e2e/README.md#functional-journeys),
  [testing.md §6.1](../testing.md#61-functional-browser-journeys-playwright),
  [ADR 0012](0012-offline-demo-provider.md), [ADR 0017](0017-multiple-signed-in-accounts-per-browser.md),
  [FU-23](../follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite),
  [FU-24](../follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)

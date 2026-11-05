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
  by hand in CI ([amendment](#amendment-2026-11-05-weekly-and-by-hand-in-ci)).

## Consequences

**Easier**

- The ten workflows of the owner's list are checked through the browser, the API, the worker and the database
  together, including the cookies, the CSRF header, cross-tab messages, uploads, a download and two-step sign-in.
- A renamed label changes the selectors with it (they come from the locale bundles); a removed key fails.
- The screenshot specs and the journeys are separated: a plain `playwright test` cannot overwrite the published
  screenshots.
- The suite runs against the stack a developer already has, in about 2½ minutes on a warm development stack.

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

## References

- `frontend/playwright.config.ts`, `frontend/package.json` (`e2e`, `e2e:functional`, `screenshots*`),
  `frontend/e2e/run-screenshots.js`, `.github/workflows/browser-journeys.yml`
- `frontend/e2e/functional/mfa.spec.ts` (01), `auth.spec.ts` (07), `documents.spec.ts` (02 to 04), `ai.spec.ts`
  (05, 06, 08), `access.spec.ts` (09, 10), `support.ts`; `frontend/e2e/support/`
- [frontend/e2e/README.md](../../frontend/e2e/README.md#functional-journeys),
  [testing.md §6.1](../testing.md#61-functional-browser-journeys-playwright),
  [ADR 0012](0012-offline-demo-provider.md), [ADR 0017](0017-multiple-signed-in-accounts-per-browser.md),
  [FU-23](../follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite),
  [FU-24](../follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)

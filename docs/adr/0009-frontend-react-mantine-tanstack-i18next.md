# ADR 0009: React, Mantine, TanStack Query and i18next, Hungarian first

- **Status:** Accepted
- **Date:** 2026-10-17
- **Amended:** 2026-10-19, English as the default UI language
  ([amendment](#amendment-2026-10-19-english-as-the-default-ui-language)); 2026-10-20, Hindi and Marathi interface
  ([amendment](#amendment-2026-10-20-hindi-and-marathi-interface)); 2026-10-20, legal profiles and document
  languages, [ADR 0015](0015-legal-profiles-and-per-document-content-language.md)
  ([amendment](#amendment-2026-10-20-adr-0015)); 2026-10-27, fixes from the UI test campaign
  ([amendment](#amendment-2026-10-27-fixes-from-the-ui-test-campaign))

## Context

The users are Hungarian lawyers and assistants. The UI must be Hungarian by default (English is useful for
international colleagues and for the maintainers), dense with information (document viewer with highlighted
quotes, analysis results with support badges, a draft editor with version diffs, admin tables and charts), and
safe: it displays untrusted text from documents and model output on every screen.

Much of the server state changes in the background (document ingestion, analysis runs, draft generation), so
the UI needs reliable polling and cache invalidation. The frontend must be maintainable by a generalist
developer after handover.

## Decision

| Concern | Choice | Notes |
|---|---|---|
| Language and build | TypeScript (strict) with React 19 and Vite | `frontend/package.json`, `frontend/vite.config.ts` |
| Components | Mantine 9 (`core`, `dropzone`, `modals`, `notifications`, `charts`), Tabler icons | Accessible components, consistent theming (`frontend/src/theme.ts`) |
| Server state | TanStack Query 5 | Query hooks per API area in `frontend/src/api/`; `refetchInterval` polls job-backed resources every 2 s while they are pending (5 s for the admin job monitor) and stops when they settle; no global client store |
| Routing | React Router 7, every page lazy-loaded | `frontend/src/router.tsx`; guards `RequireAuth` (login, MFA and enrolment redirects) and `RequireRole` (admin pages) |
| i18n | i18next with react-i18next | `hu` default and fallback, `en` full translation, 11 namespaces bundled statically (`frontend/src/i18n/`); backend error codes are translated in the `errors` namespace |
| API client | `fetch` wrapper | `frontend/src/api/client.ts`: same-origin cookies, `X-CSRF-Token` on unsafe methods, `apiPath` template tag that percent-encodes ids and rejects `.`/`..` segments, normalised `ApiError` with the error code |
| Untrusted text | Rendered as text only | No `dangerouslySetInnerHTML` anywhere; search snippets and quote highlights use offsets, not markup |
| Other libraries | `diff` (version comparison), `qrcode` (MFA QR code rendered locally), `dayjs` (dates), `@fontsource/inter` (self-hosted font) | No third-party CDN requests; CSP `connect-src 'self'` and `font-src 'self'` hold |
| Tests | Vitest and Testing Library (493 tests as of 2026-10-17); Playwright with one spec that captures the screenshots (2026-10-19), functional specs not yet written | `frontend/src/**/__tests__/`, `frontend/e2e/` |

## Consequences

**Easier**

- A large, well-documented ecosystem; most React developers can maintain it.
- Polling, caching, retries and invalidation are declarative; screens reflect background progress without
  custom state machines.
- Hungarian-first with a complete English fallback; adding a language is adding JSON bundles.
- The strict CSP (`script-src 'self'`) works because nothing is loaded from third parties and no inline scripts
  are used in production.

**Harder**

- A single-page app needs JavaScript and a separate build step (the `web` image builds it with Node 24 and serves
  it with Caddy).
- Mantine and React major upgrades need attention (Dependabot opens the pull requests).
- Polling at 2 s is simple but chatty; it is bounded to resources that are actually pending.

## Alternatives considered

- **Server-side rendering (Next.js or similar).** Adds a Node server to production and a second runtime to secure,
  for little benefit in an authenticated, internal application.
- **Server-rendered HTML with HTMX or templates.** Fewer moving parts, but the draft editor, version diffs, source
  drawer and charts are interaction-heavy and would become hard to maintain.
- **Angular or Vue.** Viable; React was chosen for the size of the hiring and maintenance pool.
- **MUI or Ant Design.** Viable; Mantine was chosen for its theming and for dropzone, modal, notification
  and chart packages on the same design system.
- **Redux or another global store.** Unnecessary: almost all state is server state, which TanStack Query owns.
- **WebSockets or server-sent events for progress.** Would need connection handling through Caddy and the API;
  polling of a few pending resources is sufficient at this scale.

## Revisit when

- Real-time collaboration on drafts is required (would also require a different draft content model).
- The number of concurrently polling clients makes server load noticeable: switch progress to server-sent events.
- Accessibility or design-system requirements of the client call for a different component library.

## Amendment (2026-10-19): English as the default UI language

This section records a later change to the i18n row of the decision; the rest of the record is unchanged.

- English (`en`) is now the default and fallback UI language: on the sign-in page, in a browser with no stored
  choice, and for new accounts (`DEFAULT_LOCALE = "en"` in `backend/verdictum/models/tenancy.py`, used by
  `create-admin`, invitation acceptance and the demo seed).
- Hungarian (`hu`) remains a complete translation of every screen. Each user's choice is still saved on the
  account (`users.locale`) and on the device (`localStorage` key `verdictum.lang`). Existing accounts keep
  their saved language. A language picked on a sign-in page (login, MFA, invitation) is no longer replaced by
  the account's language after sign-in: it is saved to the account (an invitation is accepted with it).
- The HU/EN switch was replaced by a language dropdown (`frontend/src/components/LanguageSwitch.tsx`, choices
  in `frontend/src/i18n/languages.ts`). It also lists Hindi (हिन्दी) and Marathi (मराठी) as *coming soon*:
  visible but disabled, because there are no translations, backend locale values or OCR language data for
  them.
- The legal work stays Hungarian-first: Hungarian documents, OCR (`hun+eng`), search, prompts and DOCX output.

## Amendment (2026-10-20): Hindi and Marathi interface

This section records a later change; the amendment above describes the state of 2026-10-19.

- Hindi (`hi`) and Marathi (`mr`) are selectable UI languages. Their texts are machine translations awaiting review
  by a native speaker, so the dropdown marks them with an *MT* badge. Review status, rules and glossary:
  [translations.md](../translations.md).
- `en` and `hu` stay static imports. `hi` and `mr` are lazy chunks (`import.meta.glob`), loaded by
  `ensureLanguageLoaded` before every language switch, so English and Hungarian users do not download them.
- Devanagari text uses the self-hosted Noto Sans Devanagari font (`@fontsource/noto-sans-devanagari`, OFL-1.1),
  declared with a `unicode-range`, so it is fetched only for Devanagari text and CSP `font-src 'self'` still holds.
- The backend accepts the four values in `users.locale` (migration `0002`).
- The UI language still never changes the language of documents, OCR, search or AI output.

## Amendment (2026-10-20, ADR 0015)

This section records how [ADR 0015](0015-legal-profiles-and-per-document-content-language.md) changes this record;
the two amendments above describe the states of 2026-10-19 and 2026-10-20 and stay as written.

- The sentence of the 2026-10-19 amendment that shows Hindi and Marathi as visible but disabled dropdown entries is
  superseded: both are selectable UI languages (amendment "Hindi and Marathi interface" above), and the
  translations, backend locale values and OCR models that were missing then now exist. The sentence stays as
  history.
- Its last point, that the legal work stays Hungarian-first, now holds for firms of the Hungarian legal profile.
  A firm of the India profile works on English, Hindi and Marathi documents with Indian prompts, categories and
  starter templates. The UI language stays independent of all of this.
- The i18n row of the decision table is superseded: `en` is the default and fallback, `hu` a full translation,
  `en` and `hu` are bundled statically and `hi` and `mr` are lazy chunks; each of the four locales has the same
  11 namespaces and 1,442 keys (`frontend/src/i18n/__tests__/parity.test.ts` checks the key parity). The Hindi and
  Marathi texts are machine translations of 2026-10-20 with an *MT* badge; as of 2026-10-21 the review by native
  speakers and an Indian advocate had not started ([translations.md](../translations.md)).
- The screens follow the firm's legal profile: the upload dialog asks for the document language (the case language
  is preselected when the profile allows it), a document can be switched to another language and processed again,
  the firm settings hold the legal profile, the default document language, the vision-OCR switch and an action that
  installs the profile's defaults, and the template language column, filter and picker badge appear when the
  profile has several output languages or a template has a language the profile does not offer (kept from an
  earlier profile). Page labels, stored in the document language, are shown in the UI language
  (`frontend/src/i18n/pageLabel.ts`); draft paragraphs carry their language as the `lang` attribute; firm
  categories fall back from the UI language to English, then Hungarian.

## Amendment (2026-10-27): fixes from the UI test campaign

This section records changes made after a UI test campaign; the amendments above stay as written.

- **`@mantine/dates`** joins the Mantine packages of the Components row: `frontend/src/features/admin/DayInput.tsx`
  replaces the browser's date inputs in the audit-log filters and the usage report's custom period, so a day is
  shown in the UI language's format (`2026. okt. 27.`, `27 Oct 2026`) with a translated calendar, not in the
  browser's own format.
- **The theme is built in the UI language** (`localizedTheme` in `frontend/src/theme.ts`, provided by
  `frontend/src/components/AppMantineProvider.tsx` in the app and in the tests): the close buttons of dialogs and
  drawers, the password show/hide toggle and the pagination arrows are named in it; menus no longer render
  Mantine's focus placeholder inside `role="menu"`; dimmed, gold and red text reach at least 4.5:1 contrast. Every
  font stack names Noto Sans Devanagari (`src/__tests__/fontStacks.test.ts`).
- **Tab titles.** Every page sets the browser tab title `<page> – Verdictum` in the UI language
  (`frontend/src/components/useDocumentTitle.ts`); pages about one case, document or draft use a generic name, so
  client names do not end up in the browser history.
- **Bundles.** The four locales have 1,503 keys each in the same 11 namespaces (the 1,442 above are the count of
  2026-10-20). Vitest runs about 920 tests in 58 files (493 in the decision table are the count of 2026-10-17);
  Playwright has two screenshot specs, one per demo firm (`screenshots.spec.ts`, `screenshots-in.spec.ts`), and
  still no functional spec.

## Amendment (2026-10-28): amounts in rupees in the English, Hindi and Marathi interface

The product owner asked for rupees instead of US$ in the English, Hindi and Marathi interface and chose a fixed
rate set per deployment ([USER_DECISIONS](../design/indic/USER_DECISIONS.md#answers-on-rupee-amounts-2026-10-28)).

- **One money formatter.** `formatMoney` and the `useMoney` hook (`frontend/src/i18n/format.ts`,
  `frontend/src/i18n/useMoney.ts`) format every AI cost and budget: in Hungarian exactly as `formatUsd` did
  (`22,29 USD`); in English, Hindi and Marathi as the US$ amount times the rate in rupees with Indian (lakh)
  grouping, Latin digits and two decimals (`₹2,138.56`, `₹12,34,627.03`). The rupee format uses the `en-IN`
  locale in all three languages, because `mr-IN-u-nu-latn` groups in thousands.
- **Rate.** `VERDICTUM_USD_INR_RATE` (default 95.95, verify), passed to the SPA as `usd_inr_rate` in
  `GET /api/meta`. Costs, budgets, API amounts and CSV exports stay in US$; no data changes. While `/api/meta`
  loads, rupee screens wait (skeleton, or no cost in the run footer) instead of showing US$ first; if it fails,
  they fall back to US$, the billing currency.
- **Budget input.** Hungarian keeps the US$ input with cents. English, Hindi and Marathi take whole rupees
  (`₹12,34,567`), save `round(rupees / rate, 2)` US$ (at least US$0.01 for a positive amount) and show the
  stored budget rounded to whole rupees, so it reads back as typed while the rate is below 100; the maximum is
  `floor(100,000 × rate)` rupees. The usage page and the budget setting name the rate and that AI costs are billed
  in US$ (`admin:money.rate_hint`).
- **Bundles.** Four `admin` keys were added (`money.rate_hint`, `settings.budget.label_inr`,
  `settings.budget.errors.budget_range_inr`, `settings.budget.errors.budget_whole_rupees`), so the locales have
  1,507 keys each (with `drafts:review.deleted_sources` of open bug OB-3, added the same day).

## Amendment (2026-11-04, ADR 0018): functional end-to-end journeys

The Tests row of the decision ("functional specs not yet written") and the *Bundles* note of the 2026-10-27
amendment ("still no functional spec") describe Playwright before 2026-11-04. Since then
`frontend/playwright.config.ts` has two projects: `functional` (the default, `npm run e2e`), ten user journeys in
`frontend/e2e/functional/` that drive the SPA in Chromium against a running, seeded stack with the demo provider,
and `screenshots` (`default: false`, run only by the `screenshots*` npm scripts), the two screenshot specs. The
frontend stack of this decision is unchanged by them: no new dependency and no new test id. The reasons and the
set-up are in [ADR 0018](0018-functional-end-to-end-tests-with-playwright.md). Since 2026-11-05 the config has four
projects (the journeys also in Firefox and WebKit, by hand), the journeys number 47, and one development dependency
was added for them, `@axe-core/playwright` (MPL-2.0); the application's runtime dependencies are unchanged
([ADR 0018, second
amendment](0018-functional-end-to-end-tests-with-playwright.md#amendment-2026-11-05-more-journeys-the-owners-answers-extra-browsers-axe-phone-sizes-the-cli-step)).

## References

- `frontend/src/router.tsx`, `frontend/src/api/client.ts`, `frontend/src/api/queryClient.ts`,
  `frontend/src/i18n/index.ts`, `frontend/src/auth/`, `frontend/vite.config.ts`
- Tests: `frontend/src/**/__tests__/`
- [development.md](../development.md), [third-party.md](../third-party.md)

# ADR 0009: React, Mantine, TanStack Query and i18next, Hungarian first

- **Status:** Accepted
- **Date:** 2026-10-17
- **Amended:** 2026-10-19, English as the default UI language
  ([amendment](#amendment-2026-10-19-english-as-the-default-ui-language))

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

## References

- `frontend/src/router.tsx`, `frontend/src/api/client.ts`, `frontend/src/api/queryClient.ts`,
  `frontend/src/i18n/index.ts`, `frontend/src/auth/`, `frontend/vite.config.ts`
- Tests: `frontend/src/**/__tests__/`
- [development.md](../development.md), [third-party.md](../third-party.md)

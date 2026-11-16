# Verdictum – web client

React 19 + TypeScript (strict) + Vite 8 single-page app for Verdictum. UI kit: Mantine 9;
data fetching: TanStack Query 5; routing: React Router 7 (library mode); i18n: i18next
(English default, full Hungarian translation; Hindi and Marathi as machine translations awaiting native review,
lazy-loaded; see [docs/translations.md](../docs/translations.md)). Fonts are self-hosted with `@fontsource`
(no font CDN): Inter, and Noto Sans Devanagari (SIL OFL 1.1) for Hindi and Marathi text, which the browser
downloads only for text with Devanagari characters.

## Commands

| Command | Purpose |
|---|---|
| `npm install` | install dependencies (Node ≥ 22.12) |
| `npm run dev` | dev server on http://localhost:5173, proxies `/api` → `http://localhost:8000` (`VITE_API_PROXY_TARGET` overrides) |
| `npm run build` | type-check (`tsc -b`) + production build to `dist/` |
| `npm run preview` | serve `dist/` on port 5173 with the same `/api` proxy |
| `npm test` / `npm run test:watch` | Vitest + Testing Library (jsdom) |
| `npm run lint` | ESLint (typescript-eslint, react-hooks, react-refresh, security rules) |
| `npm run typecheck` | TypeScript only |
| `npm run e2e` / `npm run e2e:functional` | Playwright, the 50 functional journeys of `e2e/functional/` in Chromium (both scripts run the `functional` project only) against a running, freshly seeded stack with the rate limits off; they change data, so never against the stack the screenshots are captured from; see `e2e/README.md` |
| `npm run e2e:browsers` | the same journeys in Chromium, Firefox and WebKit one after the other (by hand; `npx playwright install firefox webkit` once) |
| `npm run e2e:visual` / `npm run e2e:visual:update` | Playwright, the `visual` project (by hand, and in the CI workflow *Browser journeys* with Linux baselines): five key screens compared with their screenshot baselines in `e2e/visual/key-screens.spec.ts-snapshots/` / new baselines of this platform written after an intended change (review and commit them); see `e2e/README.md` |
| `npm run screenshots` / `npm run screenshots:hu` | Playwright, the `screenshots` project (English screenshot set / Hungarian set, which is only overwritten with `E2E_OVERWRITE_HU_SET=1`), see `e2e/README.md` |
| `npm run screenshots:in` / `screenshots:in:hi` / `screenshots:in:mr` | the Indian demo firm's screenshot sets (`E2E_FIRM=in`, set by the script; English; the Hindi and Marathi subsets) in `docs/images/screenshots-in/`, see `e2e/README.md` |

## Layout

```
src/
  main.tsx, App.tsx          entry + providers (i18n → Mantine → Query → modals/notifications → auth → router)
  router.tsx                 all routes, lazy pages, RequireAuth / RequireRole guards
  theme.ts                   navy (#1B2A4A) + gold (#B8964E) Mantine theme, Inter, then Noto Sans Devanagari;
                             localizedTheme (close, password and pagination controls named in the UI language)
                             and contrast-safe text colours, applied by components/AppMantineProvider.tsx
  api/                       client.ts (fetch wrapper), types.ts, auth.ts, sources.ts, queryClient.ts, <feature>.ts
  auth/                      AuthProvider, context (useAuth), RequireAuth, RequireRole, redirect/codes/password helpers
  components/                shared UI (PageHeader, EmptyState, StatusBadge, SupportBadge, SourceChip, SourceDrawer, …)
  i18n/                      i18next setup, format helpers, locales/{en,hu,hi,mr}/<namespace>.json (hi, mr lazy)
  layout/AppLayout.tsx       authenticated shell
  pages/                     route components (default exports)
  features/<feature>/        feature-specific components
  test/                      setup, renderWithProviders, enterText, fetch mock, fixtures, calendar helper (dates.ts)
```

## Security rules for contributors

- Never use `dangerouslySetInnerHTML`, `innerHTML`, `insertAdjacentHTML`, `eval` — ESLint fails the
  build. Document text and AI output are rendered as plain React text; quote highlighting is done
  with string slices (`components/highlight.ts`).
- All requests go through `src/api/client.ts` (cookies, CSRF header, error normalisation). Build
  paths with ``apiPath`/api/cases/${id}` `` so ids are percent-encoded.
- Show errors via `ErrorAlert` / `useNotifyError` — they translate backend error codes; never show
  raw server messages.
- Role-based hiding (`RoleGate`, `RequireRole`) is UX only; the API is the authority.
- Every user-visible string goes through i18n, in all four locales `en`, `hu`, `hi` and `mr` (the parity test
  enforces it). New Hindi and Marathi strings follow the rules in
  [docs/translations.md](../docs/translations.md#3-translation-rules).

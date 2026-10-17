# Verdictum – end-to-end tests (Playwright)

End-to-end specs live in this folder (`*.spec.ts`). They drive the real UI against a running
stack; nothing is mocked.

## Prerequisites

1. Backend running on `http://localhost:8000` with the demo seed loaded and the offline
   `demo` LLM provider (no Claude API calls, deterministic output):

   ```bash
   cd backend
   .venv/Scripts/python.exe -m verdictum.seed
   VERDICTUM_LLM_PROVIDER=demo VERDICTUM_WORKER_EMBEDDED=true .venv/Scripts/python.exe -m uvicorn verdictum.main:app --port 8000
   ```

2. Frontend on `http://localhost:5173` (`npm run dev`, or `npm run build && npm run preview` —
   both proxy `/api` to the backend and use port 5173, which is in the backend's default
   `VERDICTUM_ALLOWED_ORIGINS`).

3. Browsers (once per machine): `npx playwright install chromium`.

## Running

```bash
npm run e2e                                   # all specs
npm run screenshots                           # e2e/screenshots.spec.ts only
E2E_BASE_URL=http://localhost:8080 npm run e2e   # against the docker-compose stack (Caddy)
```

Artifacts (traces, failure screenshots) go to `frontend/test-results/` (git-ignored).

## Demo accounts (seed, spec §10)

| Role | E-mail | Password |
|---|---|---|
| Admin | `admin@kovacs-tarsai.hu` | `Verdictum-Demo-2026!` |
| Lawyer | `lawyer@kovacs-tarsai.hu` | `Verdictum-Demo-2026!` |
| Assistant | `assistant@kovacs-tarsai.hu` | `Verdictum-Demo-2026!` |

A second firm ("Horváth Legal Kft.") exists for tenant-isolation checks.

## Conventions

- The UI defaults to Hungarian; the Playwright config sets `locale: 'hu-HU'` and
  `timezoneId: 'Europe/Budapest'`. Select elements by role and accessible name
  (`page.getByRole('button', { name: 'Bejelentkezés' })`, `page.getByLabel('E-mail-cím')`)
  rather than CSS classes (Mantine class names are generated).
- Useful stable hooks: `data-testid="user-menu"`, `data-testid="demo-badge"`,
  `data-testid="passage-text"`, `[data-support]` on grounding badges, `[data-status]` on
  status badges, `[data-error-code]` on error alerts.
- Log in through the real login form in a `beforeEach`/fixture (cookies are HttpOnly and
  SameSite=Strict; do not try to inject session cookies).
- Background work (ingestion, analysis, drafting) is asynchronous: wait for UI state
  (`StatusBadge` "Feldolgozva" / "Sikeres") with `expect(...).toBeVisible({ timeout })`,
  never with fixed sleeps.
- Screenshot specs write PNGs used by the README to `../docs/images/` with
  `page.screenshot({ path, fullPage: true })` at the configured 1440×900 viewport.

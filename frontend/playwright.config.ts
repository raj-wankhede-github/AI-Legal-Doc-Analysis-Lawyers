import { defineConfig, devices } from '@playwright/test';
import { assertFirmLanguage, FIRM_TIMEZONE, RUN_FIRM } from './e2e/support/firm';
import { BROWSER_LOCALE, RUN_LANGUAGE } from './e2e/support/i18n';

/**
 * End-to-end tests run against an already running stack (Vite dev/preview server on :5173
 * proxying to the FastAPI backend with seeded demo data). Override the target with E2E_BASE_URL.
 * Browsers are installed separately: `npx playwright install chromium` (and `firefox webkit` for the
 * extra browser projects).
 *
 * Projects:
 * - `functional` (the default; `npm run e2e`, `npm run e2e:functional`): the user journeys in
 *   `e2e/functional/`, which change data (see e2e/README.md) and write no screenshots;
 * - `screenshots` (`default: false`, so a plain `playwright test` never runs it): the two
 *   screenshot specs, started by the `screenshots*` npm scripts (`e2e/run-screenshots.js` passes
 *   `--project=screenshots`); they write `docs/images/`;
 * - `functional-firefox` and `functional-webkit` (`default: false`): the same journeys in desktop
 *   Firefox and WebKit, started by `npm run e2e:browsers` together with `functional`.
 *
 * E2E_FIRM picks the demo firm (`hu`, the default, or `in`, the Indian firm) and with it the time
 * zone (Europe/Budapest / Asia/Kolkata). E2E_LANG picks the UI language of the run: `en` (default)
 * or `hu` for the Hungarian firm, `en`, `hi` or `mr` for the Indian firm. The browser locale
 * follows it (en-GB / hu-HU / hi-IN / mr-IN). The functional journeys run in English against the
 * Hungarian demo firm (the defaults).
 */
assertFirmLanguage(RUN_FIRM, RUN_LANGUAGE);
const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:5173';
const browserLocale = BROWSER_LOCALE[RUN_LANGUAGE];

/** Desktop Chromium of both projects. */
const desktopChromium = {
  ...devices['Desktop Chrome'],
  viewport: { width: 1440, height: 900 },
  // `locale` sets navigator.language only; native controls such as date inputs follow the
  // browser's UI language (`--lang`): Hungarian field order with hu-HU, while Chromium on
  // Windows shows every English locale, en-GB included, as "mm/dd/yyyy" (see e2e/README.md).
  launchOptions: { args: [`--lang=${browserLocale}`] },
};

/**
 * The functional journeys in two more engines, desktop Firefox and WebKit (Safari's engine), at the
 * same size: opt-in projects (`default: false`), so neither `npm run e2e` nor the weekly CI workflow
 * runs them; `npm run e2e:browsers` runs the journeys in all three. Install the browsers once with
 * `npx playwright install firefox webkit`. To run them by default, set `default: true` here.
 */
const EXTRA_BROWSERS = [
  {
    name: 'functional-firefox',
    device: {
      ...devices['Desktop Firefox'],
      // The development server listens on `localhost` as IPv6 (`[::1]`) only. Firefox races an IPv4
      // attempt when IPv6 is slow (a busy machine) and then fails a request with
      // NS_ERROR_CONNECTION_REFUSED; without the race it tries the addresses one after the other.
      launchOptions: { firefoxUserPrefs: { 'network.http.fast-fallback-to-IPv4': false } },
    },
  },
  { name: 'functional-webkit', device: devices['Desktop Safari'] },
] as const;

export default defineConfig({
  testDir: './e2e',
  outputDir: 'test-results',
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : [['list']],
  use: {
    baseURL,
    locale: browserLocale,
    timezoneId: FIRM_TIMEZONE[RUN_FIRM],
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'off',
  },
  projects: [
    {
      name: 'functional',
      testDir: './e2e/functional',
      // Journeys wait for background jobs (ingestion, analysis, drafting: up to ~2 min on a cold stack).
      timeout: 180_000,
      use: desktopChromium,
    },
    {
      name: 'screenshots',
      testDir: './e2e',
      testMatch: ['screenshots.spec.ts', 'screenshots-in.spec.ts'],
      testIgnore: ['functional/**'],
      // Runs only when selected with `--project=screenshots` (the `screenshots*` npm scripts).
      default: false,
      use: desktopChromium,
    },
    ...EXTRA_BROWSERS.map(({ name, device }) => ({
      name,
      testDir: './e2e/functional',
      // Twice Chromium's: both engines load the development server's hundreds of modules more slowly.
      timeout: 360_000,
      // Runs only when selected with `--project=<name>` (`npm run e2e:browsers`).
      default: false,
      use: { ...device, viewport: { width: 1440, height: 900 } },
    })),
  ],
});

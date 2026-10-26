import { defineConfig, devices } from '@playwright/test';
import { assertFirmLanguage, FIRM_TIMEZONE, RUN_FIRM } from './e2e/support/firm';
import { BROWSER_LOCALE, RUN_LANGUAGE } from './e2e/support/i18n';

/**
 * End-to-end tests run against an already running stack (Vite dev/preview server on :5173
 * proxying to the FastAPI backend with seeded demo data). Override the target with E2E_BASE_URL.
 * Browsers are installed separately: `npx playwright install chromium`.
 *
 * E2E_FIRM picks the demo firm (`hu`, the default, or `in`, the Indian firm) and with it the time
 * zone (Europe/Budapest / Asia/Kolkata). E2E_LANG picks the UI language of the run: `en` (default)
 * or `hu` for the Hungarian firm, `en`, `hi` or `mr` for the Indian firm. The browser locale
 * follows it (en-GB / hu-HU / hi-IN / mr-IN).
 */
assertFirmLanguage(RUN_FIRM, RUN_LANGUAGE);
const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:5173';
const browserLocale = BROWSER_LOCALE[RUN_LANGUAGE];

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
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 900 },
        // `locale` sets navigator.language only; native controls such as date inputs follow the
        // browser's UI language (`--lang`): Hungarian field order with hu-HU, while Chromium on
        // Windows shows every English locale, en-GB included, as "mm/dd/yyyy" (see e2e/README.md).
        launchOptions: { args: [`--lang=${browserLocale}`] },
      },
    },
  ],
});

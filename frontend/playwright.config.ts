import { defineConfig, devices } from '@playwright/test';

/**
 * End-to-end tests run against an already running stack (Vite dev/preview server on :5173
 * proxying to the FastAPI backend with seeded demo data). Override the target with E2E_BASE_URL.
 * Browsers are installed separately: `npx playwright install chromium`.
 */
const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:5173';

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
    locale: 'hu-HU',
    timezoneId: 'Europe/Budapest',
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
        // `locale` sets navigator.language only; native controls (date inputs: "éééé. hh. nn.")
        // follow the browser's UI language.
        launchOptions: { args: ['--lang=hu-HU'] },
      },
    },
  ],
});

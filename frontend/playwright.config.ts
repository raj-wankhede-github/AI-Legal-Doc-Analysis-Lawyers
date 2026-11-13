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
 *   Firefox and WebKit, started by `npm run e2e:browsers` together with `functional`;
 * - `visual` (`default: false`, so `npm run e2e` does not run it; by hand, and in the CI workflow
 *   *Browser journeys* before the journeys): screenshot baselines of a few key screens in
 *   `e2e/visual/`, compared with `toHaveScreenshot()` (`npm run e2e:visual`;
 *   `npm run e2e:visual:update` writes new baselines). It runs in English
 *   only (E2E_LANG and E2E_FIRM unset, as for the journeys), in Chromium at 1440 × 900 with the
 *   locale en-GB and the time zone Europe/Budapest fixed, and keeps its
 *   baselines next to its spec (`e2e/visual/<spec>-snapshots/<name>-<platform>.png`, never
 *   `docs/images/`). A baseline belongs to one operating system and browser build: the committed
 *   ones are `win32` (Windows) and `linux` (the CI runner, written there by the workflow's run by
 *   hand `update-linux-baselines`).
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

/**
 * Tolerance of the screenshot baselines (`visual`): the share of pixels that may differ (0.002 % of a
 * 1440 × 900 shot, about 26 pixels), and how far a pixel's colour may move before it counts as different
 * (`threshold`, 0 strict to 1 lax). Runs on the same machine differed by no pixel at a threshold of
 * 0.1 (by 4 at 0, the corners of a focused field); a missing 18 px icon differed by 74 pixels and one
 * more word in a case title by 419, which 0.1 % (about 1,300 pixels) would have let pass. Playwright's
 * default threshold of 0.2 let the brand navy's buttons pass in the next lighter shade (navy-6 instead
 * of navy-7); 0.1 does not.
 */
const VISUAL_MAX_DIFF_PIXEL_RATIO = 0.00002;
const VISUAL_THRESHOLD = 0.1;

/** The browser locale and time zone of the baselines (`visual`), fixed whatever E2E_LANG and E2E_FIRM say. */
const VISUAL_LOCALE = BROWSER_LOCALE.en;
const VISUAL_TIMEZONE = FIRM_TIMEZONE.hu;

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
      testIgnore: ['functional/**', 'visual/**'],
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
    {
      name: 'visual',
      testDir: './e2e/visual',
      // Next to the spec: e2e/visual/key-screens.spec.ts-snapshots/dashboard-win32.png (and -linux.png).
      snapshotPathTemplate: '{testDir}/{testFileName}-snapshots/{arg}-{platform}{ext}',
      // Runs only when selected with `--project=visual` (`npm run e2e:visual`).
      default: false,
      // A fresh user and a case are made for the dashboard (a cold stack needs more than 60 s).
      timeout: 120_000,
      // A project's `expect` replaces the config's, so the timeout is repeated here.
      expect: {
        timeout: 10_000,
        toHaveScreenshot: {
          maxDiffPixelRatio: VISUAL_MAX_DIFF_PIXEL_RATIO,
          threshold: VISUAL_THRESHOLD,
          animations: 'disabled',
          caret: 'hide',
          scale: 'css',
        },
      },
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 900 },
        deviceScaleFactor: 1,
        locale: VISUAL_LOCALE,
        timezoneId: VISUAL_TIMEZONE,
        colorScheme: 'light',
        reducedMotion: 'reduce',
        launchOptions: { args: [`--lang=${VISUAL_LOCALE}`] },
      },
    },
  ],
});

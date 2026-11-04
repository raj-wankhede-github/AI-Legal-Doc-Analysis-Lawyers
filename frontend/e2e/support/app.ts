/**
 * Shared Playwright helpers: a worker-scoped signed-in page, navigation that survives an expired
 * session, "page is settled" checks and the screenshot writer.
 *
 * Sign-in always goes through the real login form (cookies are HttpOnly + SameSite=Strict and are
 * never injected). Nothing here waits with fixed sleeps: every wait is tied to UI state.
 */
import {
  test as base,
  expect,
  type Browser,
  type FullProject,
  type Locator,
  type Page,
  type Response,
} from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { isAbsolute, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { DEMO_ADMIN_EMAIL } from './demo';
import { RUN_FIRM, type Firm } from './firm';
import { escapeRegExp, isLanguage, RUN_LANGUAGE, tr, type Language } from './i18n';

/**
 * Demo seed account used for screenshots: the admin of the run's demo firm (`E2E_FIRM`), a member
 * of the firm's sample case.
 */
export const DEMO_EMAIL = DEMO_ADMIN_EMAIL[RUN_FIRM];
const DEFAULT_DEMO_PASSWORD = 'Verdictum-Demo-2026!';

/** Generous timeout for first content after navigation (cold Docker stack, OCR-heavy pages). */
export const CONTENT_TIMEOUT = 20_000;

/** Height of the fixed application header (60 px) plus breathing room above scrolled-to content. */
const HEADER_OFFSET = 76;

/** `<repo>/docs/images/<folder>/` as an absolute path. */
function imagesDir(folder: string): string {
  return resolve(fileURLToPath(new URL(`../../../docs/images/${folder}/`, import.meta.url)));
}

/**
 * Output folders of the Hungarian demo firm per UI language: the English set in
 * `<repo>/docs/images/screenshots-en/`, the Hungarian set in `<repo>/docs/images/screenshots/`.
 */
const SCREENSHOT_DIRS: Readonly<Record<'en' | 'hu', string>> = {
  en: imagesDir('screenshots-en'),
  hu: imagesDir('screenshots'),
};

/**
 * Output folder of a run: the Hungarian firm's sets above; the Indian firm writes one folder per
 * language under `<repo>/docs/images/screenshots-in/` (`en`, `hi`, `mr`). Each run writes only into
 * its own folder.
 */
function screenshotDir(firm: Firm, language: Language): string {
  if (firm === 'in') return imagesDir(`screenshots-in/${language}`);
  if (language === 'en' || language === 'hu') return SCREENSHOT_DIRS[language];
  throw new Error(`The Hungarian demo firm has no ${language} screenshot set`);
}

/** Output folder of this run (see {@link screenshotDir}). */
export const SCREENSHOT_DIR = screenshotDir(RUN_FIRM, RUN_LANGUAGE);

/** Neutral fill for masked regions (Mantine gray-3). */
const MASK_COLOR = '#DEE2E6';

/** Text colour of the label on a covered region (Mantine gray-7). */
const COVER_TEXT_COLOR = '#495057';

export function demoPassword(): string {
  return process.env.E2E_PASSWORD || DEFAULT_DEMO_PASSWORD;
}

// ---------------------------------------------------------------------------------------------
// Sign-in / language
// ---------------------------------------------------------------------------------------------

/** Signs in through the login form. Selectors are language independent (`name` attributes). */
export async function signIn(page: Page): Promise<void> {
  await page.goto('/login');
  const email = page.locator('input[name="email"]');
  await expect(email).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await email.fill(DEMO_EMAIL);
  await page.locator('input[name="password"]').fill(demoPassword());
  await page.locator('form button[type="submit"]').click();
  await expect(
    page.getByTestId('user-menu'),
    `Sign-in as ${DEMO_EMAIL} failed: is the demo seed loaded, is E2E_PASSWORD correct and is MFA off for this account?`,
  ).toBeVisible({ timeout: CONTENT_TIMEOUT });
}

/** Current UI language (`<html lang>`, kept in sync by the i18n module; English before it is set). */
export async function currentLanguage(page: Page): Promise<Language> {
  const lang = await page.locator('html').getAttribute('lang');
  return isLanguage(lang) ? lang : 'en';
}

/**
 * The language dropdown (header of the signed-in app, top right of the sign-in pages): a select
 * whose accessible name is "Language" / "Nyelv" in the current UI language. The returned locator
 * uses only the test id, so it still matches after the name changed with the language.
 */
export async function languageSwitch(page: Page): Promise<Locator> {
  const input = page.getByTestId('language-switch');
  const name = tr('nav.language', {}, await currentLanguage(page));
  await expect(input.and(page.getByRole('combobox', { name, exact: true }))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  return input;
}

/** Opens the language dropdown and returns its option list. */
export async function openLanguageMenu(page: Page): Promise<{ input: Locator; listbox: Locator }> {
  const input = await languageSwitch(page);
  await input.click();
  await expect(input).toHaveAttribute('aria-expanded', 'true');
  const listbox = page.getByRole('listbox').filter({ visible: true });
  await expect(listbox).toHaveCount(1);
  return { input, listbox };
}

/**
 * Picks `language` in the language dropdown (a no-op when already active) and waits until the
 * UI has switched. Signed in, the dropdown also saves the choice to the account
 * (`PATCH /api/auth/me`), which must succeed; on the sign-in pages it is stored on the device only.
 */
export async function ensureLanguage(page: Page, language: Language): Promise<void> {
  const current = await currentLanguage(page);
  if (current === language) return;
  const signedIn = await page.getByTestId('user-menu').isVisible();
  const { input, listbox } = await openLanguageMenu(page);
  // The option labels are native names ("English", "Magyar", "हिन्दी (Hindi)"), the same in every UI
  // language; Hindi and Marathi end with the "MT" badge, so the name is matched as a prefix.
  const option = listbox.getByRole('option', {
    name: new RegExp(`^${escapeRegExp(tr(`languages.${language}`, {}, current))}`),
  });
  if (signedIn) {
    const [response] = await Promise.all([
      page.waitForResponse(
        (candidate: Response) =>
          candidate.request().method() === 'PATCH' && new URL(candidate.url()).pathname === '/api/auth/me',
      ),
      option.click(),
    ]);
    expect(response.ok(), `Saving the UI language failed with HTTP ${response.status()}`).toBe(true);
  } else {
    await option.click();
  }
  await expect(page.locator('html')).toHaveAttribute('lang', language);
  await expect(listbox).toHaveCount(0);
  // No focus ring on the dropdown in later shots of the same page.
  await input.blur();
}

/** Best-effort sign-out through the user menu (keeps the demo account's session list short). */
async function signOut(page: Page): Promise<void> {
  try {
    await page.goto('/');
    await page.getByTestId('user-menu').click({ timeout: 5_000 });
    const language = await currentLanguage(page);
    await page.getByRole('menuitem', { name: tr('nav.logout', {}, language) }).click({ timeout: 5_000 });
    await page.waitForURL(/\/login/, { timeout: 10_000 });
  } catch {
    // The session expires on its own; a failed sign-out must not fail the run.
  }
}

// ---------------------------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------------------------

interface WorkerFixtures {
  /** One signed-in page per worker (re-created, and signed in again, after a failed test). */
  app: Page;
}

/**
 * A page in a new browser context (the project's options, light colour scheme, reduced motion),
 * signed in as the demo admin in the run's UI language. Close it with {@link closeSignedInPage}.
 * `deviceScaleFactor` overrides the project's (e.g. 2 for a sharp detail shot).
 */
export async function newSignedInPage(
  browser: Browser,
  options: FullProject['use'],
  deviceScaleFactor = options.deviceScaleFactor,
): Promise<Page> {
  const context = await browser.newContext({
    baseURL: options.baseURL,
    locale: options.locale,
    timezoneId: options.timezoneId,
    viewport: options.viewport ?? { width: 1440, height: 900 },
    deviceScaleFactor,
    userAgent: options.userAgent,
    colorScheme: 'light',
    reducedMotion: 'reduce',
  });
  const page = await context.newPage();
  await signIn(page);
  await ensureLanguage(page, RUN_LANGUAGE);
  return page;
}

/** Signs out (best effort) and closes the page's browser context. */
export async function closeSignedInPage(page: Page): Promise<void> {
  await signOut(page);
  await page.context().close();
}

export const test = base.extend<object, WorkerFixtures>({
  app: [
    async ({ browser }, provide, workerInfo) => {
      const page = await newSignedInPage(browser, workerInfo.project.use);
      await provide(page);
      await closeSignedInPage(page);
    },
    { scope: 'worker', timeout: 60_000 },
  ],
});

export { expect };

// ---------------------------------------------------------------------------------------------
// Navigation and waiting
// ---------------------------------------------------------------------------------------------

/**
 * Loads an in-app URL with a full page load (resets client state between screenshots) and waits
 * for the authenticated shell. Signs in again once if the session has expired meanwhile.
 *
 * The signed-in UI follows the language saved on the account, which another browser signed in
 * as the same demo user may have switched in the meantime, so the wanted language (default: the
 * run's language) is re-applied.
 */
export async function open(page: Page, url: string, language: Language = RUN_LANGUAGE): Promise<void> {
  await page.goto(url, { waitUntil: 'networkidle' });
  const shell = page.getByTestId('user-menu');
  const loginEmail = page.locator('input[name="email"]');
  await expect(shell.or(loginEmail)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  if (await loginEmail.isVisible()) {
    await signIn(page);
    await page.goto(url, { waitUntil: 'networkidle' });
    await expect(shell).toBeVisible({ timeout: CONTENT_TIMEOUT });
  }
  await ensureLanguage(page, language);
}

/** Resolves once neither the window nor any scroll container moved between two frames. */
export async function waitForScrollIdle(page: Page): Promise<void> {
  await expect
    .poll(
      () =>
        page.evaluate(
          () =>
            new Promise<boolean>((resolve) => {
              const positions = (): string =>
                [
                  window.scrollY,
                  ...Array.from(document.querySelectorAll<HTMLElement>('*'))
                    .filter((element) => element.scrollTop > 0)
                    .map((element) => element.scrollTop),
                ].join(',');
              const before = positions();
              requestAnimationFrame(() => requestAnimationFrame(() => resolve(positions() === before)));
            }),
        ),
      { message: 'the page is still scrolling' },
    )
    .toBe(true);
}

/** Scrolls the window so that `target` starts just below the fixed header. */
export async function scrollToTop(page: Page, target: Locator): Promise<void> {
  await expect(target).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await waitForScrollIdle(page);
  await target.evaluate((element, offset) => {
    const top = element.getBoundingClientRect().top + window.scrollY - offset;
    window.scrollTo({ top: Math.max(0, top), behavior: 'instant' });
  }, HEADER_OFFSET);
  await waitForScrollIdle(page);
}

/** Scrolls the window back to the top (after the app scrolled a target into view). */
export async function scrollPageToTop(page: Page): Promise<void> {
  await waitForScrollIdle(page);
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await waitForScrollIdle(page);
}

/** Closes every visible notification toast and waits until none is left. */
async function dismissNotifications(page: Page): Promise<void> {
  const toasts = page.locator('.mantine-Notification-root');
  for (let attempt = 0; attempt < 10 && (await toasts.count()) > 0; attempt += 1) {
    await toasts
      .first()
      .locator('.mantine-Notification-closeButton')
      .click({ timeout: 2_000 })
      .catch(() => undefined);
  }
  await expect(toasts, 'a notification toast is still visible').toHaveCount(0);
}

/**
 * Waits until the page is visually stable: no loading spinners or skeletons, no toasts, no
 * tooltips (the pointer is parked on an empty part of the navigation), fonts and images loaded,
 * no scrolling in progress. With `keepNotifications` the toasts stay and the pointer is left where
 * it is (a shot of a notification parks the pointer on it, which pauses its auto-close timer).
 */
export async function settle(page: Page, options: { keepNotifications?: boolean } = {}): Promise<void> {
  await expect(page.locator('[aria-busy="true"]'), 'a loading indicator is still visible').toHaveCount(0, {
    timeout: CONTENT_TIMEOUT,
  });
  await expect(page.locator('.mantine-Skeleton-root[data-visible]'), 'a skeleton is still visible').toHaveCount(0, {
    timeout: CONTENT_TIMEOUT,
  });
  if (!options.keepNotifications) {
    await dismissNotifications(page);
    await page.mouse.move(130, 640);
  }
  await expect(page.locator('.mantine-Tooltip-tooltip'), 'a tooltip is still open').toHaveCount(0);
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
  await expect
    .poll(() => page.evaluate(() => Array.from(document.images).every((image) => image.complete)), {
      message: 'images are still loading',
    })
    .toBe(true);
  await waitForScrollIdle(page);
}

/** A secret region: hidden, then covered by an opaque box that says what was removed. */
export interface Cover {
  locator: Locator;
  label: string;
}

export interface SnapOptions {
  /** Capture the whole page height instead of the 1440×900 viewport. */
  fullPage?: boolean;
  /**
   * Capture from the top of the page down to this element's bottom edge plus `clipMargin`
   * (the viewport grows to the page height first, like `fullPage`).
   */
  clipTo?: Locator;
  /** Space kept below `clipTo` (default 24 px). */
  clipMargin?: number;
  /** Viewport height for this shot (keeps the current scroll position; restored afterwards). */
  height?: number;
  /**
   * Capture only the box around these elements (their union, padded by `regionMargin` and kept
   * inside the viewport), e.g. a corner of the header with an open dropdown.
   */
  region?: Locator[];
  /** Space kept around `region` (default 24 px). */
  regionMargin?: number;
  /** Regions painted over with a neutral colour by Playwright (secrets). */
  mask?: Locator[];
  /**
   * Elements made invisible (`visibility: hidden`, the layout does not move) while the screenshot
   * is taken, e.g. page content that a small `region` crop would otherwise cut through.
   */
  hide?: Locator[];
  /** `device`: one image pixel per device pixel (2× in a `deviceScaleFactor: 2` context); default `css`. */
  scale?: 'css' | 'device';
  /**
   * Secret regions made invisible (`visibility: hidden`) and covered by an opaque, labelled box
   * while the screenshot is taken; both are undone afterwards.
   */
  cover?: Cover[];
  /** Expected UI language of the shot (default: the run's language, `E2E_LANG`). */
  language?: Language;
  /**
   * Keep the notification toasts (by default they are closed first) and leave the pointer where it
   * is, e.g. on the toast the shot is about, so that its auto-close timer stays paused.
   */
  keepNotifications?: boolean;
}

const SCREENSHOT_NAME = /^\d{2}-[a-z0-9-]+\.png$/;

/** Whether `path` lies inside `directory` (not the directory itself). */
function isInside(directory: string, path: string): boolean {
  const inside = relative(directory, path);
  return inside !== '' && !inside.startsWith('..') && !isAbsolute(inside);
}

/**
 * Opt-in for overwriting the published Hungarian set: `E2E_OVERWRITE_HU_SET=1`. Without it a
 * Hungarian run stops before writing anything (the set in `docs/images/screenshots/` is kept as
 * published).
 */
const OVERWRITE_HU_SET = process.env.E2E_OVERWRITE_HU_SET === '1';

/**
 * Absolute path of screenshot `name` in this run's folder. Refuses anything that would end up
 * outside it. An English run never writes into the Hungarian set (`docs/images/screenshots/`), and
 * a Hungarian run only does so with the explicit opt-in {@link OVERWRITE_HU_SET}.
 */
function screenshotPath(name: string): string {
  if (!SCREENSHOT_NAME.test(name)) throw new Error(`Unexpected screenshot name: ${name}`);
  const path = resolve(SCREENSHOT_DIR, name);
  if (!isInside(SCREENSHOT_DIR, path)) throw new Error(`Refusing to write ${path}: outside ${SCREENSHOT_DIR}`);
  if (isInside(SCREENSHOT_DIRS.hu, path)) {
    if (RUN_LANGUAGE !== 'hu') {
      throw new Error(`Refusing to write ${path}: an ${RUN_LANGUAGE} run must not touch the Hungarian screenshots`);
    }
    if (!OVERWRITE_HU_SET) {
      throw new Error(
        `Refusing to overwrite the Hungarian screenshot set (${SCREENSHOT_DIRS.hu}). It is kept as ` +
          'published; to replace it on purpose, set E2E_OVERWRITE_HU_SET=1 for this run, e.g. ' +
          '`E2E_OVERWRITE_HU_SET=1 npm run screenshots:hu` (PowerShell: ' +
          "`$env:E2E_OVERWRITE_HU_SET='1'; npm run screenshots:hu`).",
      );
    }
  }
  mkdirSync(SCREENSHOT_DIR, { recursive: true });
  return path;
}

/** Union of the elements' boxes, padded by `margin` and clipped to the viewport. */
async function regionClip(
  page: Page,
  locators: readonly Locator[],
  margin: number,
): Promise<{ x: number; y: number; width: number; height: number }> {
  const viewport = page.viewportSize() ?? { width: 1440, height: 900 };
  let left = Infinity;
  let top = Infinity;
  let right = -Infinity;
  let bottom = -Infinity;
  for (const locator of locators) {
    const box = await locator.boundingBox();
    if (!box) throw new Error('A screenshot region element is not visible');
    left = Math.min(left, box.x);
    top = Math.min(top, box.y);
    right = Math.max(right, box.x + box.width);
    bottom = Math.max(bottom, box.y + box.height);
  }
  const x = Math.max(0, Math.floor(left - margin));
  const y = Math.max(0, Math.floor(top - margin));
  return {
    x,
    y,
    width: Math.min(viewport.width, Math.ceil(right + margin)) - x,
    height: Math.min(viewport.height, Math.ceil(bottom + margin)) - y,
  };
}

/** Upper bound for tall captures (keeps README images reasonable). */
const MAX_TALL_HEIGHT = 4_000;

/** Document height of the page scrolled to the top. */
async function documentHeight(page: Page): Promise<number> {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  return page.evaluate(() => Math.ceil(document.documentElement.scrollHeight));
}

/**
 * Grows the viewport to the page height so that a plain viewport capture shows the whole page.
 * Unlike Playwright's `fullPage` stitching, the fixed header and the full-height navigation are
 * laid out for that height (no navigation that ends at 900 px, no header offset when the page
 * was scrolled). Returns the original viewport to restore.
 */
async function growViewportToPage(page: Page): Promise<{ width: number; height: number }> {
  const original = page.viewportSize() ?? { width: 1440, height: 900 };
  let height = original.height;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const needed = Math.min(await documentHeight(page), MAX_TALL_HEIGHT);
    if (needed <= height) break;
    height = needed;
    await page.setViewportSize({ width: original.width, height });
  }
  return original;
}

const COVER_ATTRIBUTE = 'data-e2e-cover';

/**
 * Hides each secret element (`visibility: hidden`, so the layout does not move) and puts an opaque
 * box with a short label over it. Two independent measures: the value is neither rendered nor
 * visible through the box. Returns the undo function.
 */
async function coverSecrets(page: Page, covers: readonly Cover[]): Promise<() => Promise<void>> {
  for (const { locator, label } of covers) {
    await expect(locator).toBeVisible();
    await locator.evaluate(
      (element, args) => {
        const rect = element.getBoundingClientRect();
        const box = document.createElement('div');
        box.setAttribute(args.attribute, '');
        box.textContent = args.label;
        Object.assign(box.style, {
          position: 'absolute',
          top: `${rect.top + window.scrollY}px`,
          left: `${rect.left + window.scrollX}px`,
          width: `${rect.width}px`,
          height: `${rect.height}px`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          textAlign: 'center',
          padding: '4px',
          boxSizing: 'border-box',
          background: args.background,
          color: args.color,
          font: '600 13px/1.3 Inter, system-ui, sans-serif',
          borderRadius: '6px',
          zIndex: '2147483647',
        });
        (element as HTMLElement).style.visibility = 'hidden';
        document.body.appendChild(box);
      },
      { label, attribute: COVER_ATTRIBUTE, background: MASK_COLOR, color: COVER_TEXT_COLOR },
    );
    await expect(locator, 'a secret is still visible').toBeHidden();
  }
  return async () => {
    await page.evaluate((attribute) => {
      document.querySelectorAll(`[${attribute}]`).forEach((box) => box.remove());
    }, COVER_ATTRIBUTE);
    for (const { locator } of covers) {
      await locator.evaluate((element) => {
        (element as HTMLElement).style.visibility = '';
      });
    }
  };
}

const HIDDEN_ATTRIBUTE = 'data-e2e-hidden';

/** Makes the elements invisible without moving the layout; returns the undo function. */
async function hideElements(locators: readonly Locator[]): Promise<() => Promise<void>> {
  for (const locator of locators) {
    await locator.evaluateAll((elements, attribute) => {
      for (const element of elements as HTMLElement[]) {
        element.setAttribute(attribute, element.style.visibility);
        element.style.visibility = 'hidden';
      }
    }, HIDDEN_ATTRIBUTE);
  }
  return async () => {
    for (const locator of locators) {
      await locator.evaluateAll((elements, attribute) => {
        for (const element of elements as HTMLElement[]) {
          element.style.visibility = element.getAttribute(attribute) ?? '';
          element.removeAttribute(attribute);
        }
      }, HIDDEN_ATTRIBUTE);
    }
  };
}


/** Settles the page and writes `<name>` into this run's folder ({@link SCREENSHOT_DIR}). */
export async function snap(page: Page, name: string, options: SnapOptions = {}): Promise<void> {
  const path = screenshotPath(name);
  await expect(page.locator('html'), 'the UI is not in the expected language').toHaveAttribute(
    'lang',
    options.language ?? RUN_LANGUAGE,
  );
  const settleOptions = { keepNotifications: options.keepNotifications };
  await settle(page, settleOptions);
  const before = page.viewportSize() ?? { width: 1440, height: 900 };
  let resized = false;
  let uncover: (() => Promise<void>) | null = null;
  let unhide: (() => Promise<void>) | null = null;
  try {
    if (options.fullPage || options.clipTo) {
      await growViewportToPage(page);
      resized = true;
    } else if (options.height && options.height !== before.height) {
      await page.setViewportSize({ width: before.width, height: options.height });
      resized = true;
    }
    if (resized) await settle(page, settleOptions);
    let clip: { x: number; y: number; width: number; height: number } | undefined;
    if (options.clipTo) {
      const box = await options.clipTo.boundingBox();
      const viewport = page.viewportSize() ?? before;
      if (!box) throw new Error(`${name}: the clip element is not visible`);
      const bottom = Math.ceil(box.y + box.height + (options.clipMargin ?? 24));
      clip = { x: 0, y: 0, width: viewport.width, height: Math.min(viewport.height, bottom) };
    } else if (options.region?.length) {
      clip = await regionClip(page, options.region, options.regionMargin ?? 24);
    }
    if (options.cover?.length) uncover = await coverSecrets(page, options.cover);
    if (options.hide?.length) unhide = await hideElements(options.hide);
    await page.screenshot({
      path,
      clip,
      animations: 'disabled',
      caret: 'hide',
      scale: options.scale ?? 'css',
      mask: options.mask,
      maskColor: MASK_COLOR,
    });
  } finally {
    if (unhide) await unhide();
    if (uncover) await uncover();
    if (resized) await page.setViewportSize(before);
  }
  await test.info().attach(name, { path, contentType: 'image/png' });
}

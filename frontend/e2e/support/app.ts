/**
 * Shared Playwright helpers: a worker-scoped signed-in page, navigation that survives an expired
 * session, "page is settled" checks and the screenshot writer.
 *
 * Sign-in always goes through the real login form (cookies are HttpOnly + SameSite=Strict and are
 * never injected). Nothing here waits with fixed sleeps: every wait is tied to UI state.
 */
import { test as base, expect, type Locator, type Page, type Response } from '@playwright/test';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { tr, type Language } from './i18n';

/** Demo seed account used for screenshots (admin of the demo firm and owner of the sample case). */
export const DEMO_EMAIL = 'admin@kovacs-tarsai.example';
const DEFAULT_DEMO_PASSWORD = 'Verdictum-Demo-2026!';

/** Generous timeout for first content after navigation (cold Docker stack, OCR-heavy pages). */
export const CONTENT_TIMEOUT = 20_000;

/** Height of the fixed application header (60 px) plus breathing room above scrolled-to content. */
const HEADER_OFFSET = 76;

/** Output folder of the README screenshots: `<repo>/docs/images/screenshots/`. */
export const SCREENSHOT_DIR = fileURLToPath(new URL('../../../docs/images/screenshots/', import.meta.url));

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

/** Current UI language (`<html lang>`, kept in sync by the i18n module). */
export async function currentLanguage(page: Page): Promise<Language> {
  return (await page.locator('html').getAttribute('lang')) === 'en' ? 'en' : 'hu';
}

/**
 * Switches the UI language with the header HU/EN switch (which also saves the choice to the
 * account) and waits until the switch is applied and saved. No-op when already active.
 */
export async function ensureLanguage(page: Page, language: Language): Promise<void> {
  if ((await currentLanguage(page)) === language) return;
  const header = page.locator('header').filter({ has: page.getByTestId('user-menu') });
  const [response] = await Promise.all([
    page.waitForResponse(
      (candidate: Response) =>
        candidate.request().method() === 'PATCH' && new URL(candidate.url()).pathname === '/api/auth/me',
    ),
    header.getByText(language.toUpperCase(), { exact: true }).click(),
  ]);
  await expect(page.locator('html')).toHaveAttribute('lang', language);
  expect(response.ok(), `Saving the UI language failed with HTTP ${response.status()}`).toBe(true);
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

export const test = base.extend<object, WorkerFixtures>({
  app: [
    async ({ browser }, provide, workerInfo) => {
      const options = workerInfo.project.use;
      const context = await browser.newContext({
        baseURL: options.baseURL,
        locale: options.locale,
        timezoneId: options.timezoneId,
        viewport: options.viewport ?? { width: 1440, height: 900 },
        deviceScaleFactor: options.deviceScaleFactor,
        userAgent: options.userAgent,
        colorScheme: 'light',
        reducedMotion: 'reduce',
      });
      const page = await context.newPage();
      await signIn(page);
      await ensureLanguage(page, 'hu');
      await provide(page);
      await signOut(page);
      await context.close();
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
 * as the same demo user may have switched in the meantime, so the wanted language is re-applied.
 */
export async function open(page: Page, url: string, language: Language = 'hu'): Promise<void> {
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
 * no scrolling in progress.
 */
export async function settle(page: Page): Promise<void> {
  await expect(page.locator('[aria-busy="true"]'), 'a loading indicator is still visible').toHaveCount(0, {
    timeout: CONTENT_TIMEOUT,
  });
  await expect(page.locator('.mantine-Skeleton-root[data-visible]'), 'a skeleton is still visible').toHaveCount(0, {
    timeout: CONTENT_TIMEOUT,
  });
  await dismissNotifications(page);
  await page.mouse.move(130, 640);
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
  /** Regions painted over with a neutral colour by Playwright (secrets). */
  mask?: Locator[];
  /**
   * Secret regions made invisible (`visibility: hidden`) and covered by an opaque, labelled box
   * while the screenshot is taken; both are undone afterwards.
   */
  cover?: Cover[];
  /** Expected UI language of the shot (default: Hungarian). */
  language?: Language;
}

const SCREENSHOT_NAME = /^\d{2}-[a-z0-9-]+\.png$/;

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

/** Settles the page and writes `<repo>/docs/images/screenshots/<name>`. */
export async function snap(page: Page, name: string, options: SnapOptions = {}): Promise<void> {
  if (!SCREENSHOT_NAME.test(name)) throw new Error(`Unexpected screenshot name: ${name}`);
  await expect(page.locator('html'), 'the UI is not in the expected language').toHaveAttribute(
    'lang',
    options.language ?? 'hu',
  );
  await settle(page);
  const path = join(SCREENSHOT_DIR, name);
  const before = page.viewportSize() ?? { width: 1440, height: 900 };
  let resized = false;
  let uncover: (() => Promise<void>) | null = null;
  try {
    if (options.fullPage || options.clipTo) {
      await growViewportToPage(page);
      resized = true;
    } else if (options.height && options.height !== before.height) {
      await page.setViewportSize({ width: before.width, height: options.height });
      resized = true;
    }
    if (resized) await settle(page);
    let clip: { x: number; y: number; width: number; height: number } | undefined;
    if (options.clipTo) {
      const box = await options.clipTo.boundingBox();
      const viewport = page.viewportSize() ?? before;
      if (!box) throw new Error(`${name}: the clip element is not visible`);
      const bottom = Math.ceil(box.y + box.height + (options.clipMargin ?? 24));
      clip = { x: 0, y: 0, width: viewport.width, height: Math.min(viewport.height, bottom) };
    }
    if (options.cover?.length) uncover = await coverSecrets(page, options.cover);
    await page.screenshot({
      path,
      clip,
      animations: 'disabled',
      caret: 'hide',
      scale: 'css',
      mask: options.mask,
      maskColor: MASK_COLOR,
    });
  } finally {
    if (uncover) await uncover();
    if (resized) await page.setViewportSize(before);
  }
  await test.info().attach(name, { path, contentType: 'image/png' });
}

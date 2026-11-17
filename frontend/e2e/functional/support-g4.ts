/**
 * Helpers of journeys 40 to 49 (the Indian demo firm, the Hindi and Marathi interface, phone width and
 * accessibility), on top of `./support`:
 *
 * - the Indian demo firm's accounts and their seeded UI languages;
 * - the case tabs in any UI language, and showing a page inside the running app (no full page load);
 * - a recorder of the Hindi and Marathi interface bundles a page downloads (the app loads them on first
 *   use: `ensureLanguageLoaded` in `src/i18n/index.ts`);
 * - Devanagari text checks;
 * - the page's horizontal overflow (phone width), and whether the cases list fits its card (OB-28).
 *
 * Nothing here signs in, changes data or prints a secret.
 */
import type { Page, Response } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { CONTENT_TIMEOUT } from '../support/app';
import { type Language } from '../support/i18n';
import { expect } from './support';

// ---------------------------------------------------------------------------------------------
// The Indian demo firm (firm C of the data policy; `FIRM_C` of `backend/verdictum/seed/data.py`)
// ---------------------------------------------------------------------------------------------

/** Adv. Meera Deshpande, the firm's admin (English interface), an owner of the sample case. */
export const IN_ADMIN = 'admin@deshpande-advocates.example';
/** Adv. Rohan Patil, a lawyer (Marathi interface), who opened the sample case. */
export const IN_ADVOCATE = 'advocate@deshpande-advocates.example';
/** Sunita Jadhav, an assistant (Hindi interface), a viewer of the sample case. */
export const IN_CLERK = 'clerk@deshpande-advocates.example';

/** The UI language each account has in the seed: a journey that changes one restores this, not English. */
export const SEEDED_LOCALE: Readonly<Record<string, Language>> = {
  [IN_ADMIN]: 'en',
  [IN_ADVOCATE]: 'mr',
  [IN_CLERK]: 'hi',
};

/** The seeded UI language of a firm C account (throws for any other account). */
export function seededLocale(email: string): Language {
  const locale = SEEDED_LOCALE[email];
  if (!locale) throw new Error(`No seeded UI language is known for ${email}`);
  return locale;
}

// ---------------------------------------------------------------------------------------------
// Case tabs
// ---------------------------------------------------------------------------------------------

// ---------------------------------------------------------------------------------------------
// Navigation inside the running app
// ---------------------------------------------------------------------------------------------

const IN_APP_PATH = /^\/[A-Za-z0-9/_.?=&%-]*$/;

/**
 * Shows the app's page at `path` without a full page load, the way the browser's Back and Forward
 * buttons do (the router follows `popstate`): on the development server every full load fetches
 * hundreds of modules again, which makes a journey that visits many pages slow, most of all in Firefox
 * and WebKit. The page must show the app already; wait for the new page's content afterwards.
 */
export async function openInApp(page: Page, path: string): Promise<void> {
  if (!IN_APP_PATH.test(path)) throw new Error(`Refusing an unexpected app path: ${path}`);
  await page.evaluate((target) => {
    window.history.pushState(null, '', target);
    window.dispatchEvent(new PopStateEvent('popstate', { state: null }));
  }, path);
  const pathname = path.split('?')[0] ?? path;
  await expect(page).toHaveURL((url) => url.pathname === pathname);
}

// ---------------------------------------------------------------------------------------------
// Devanagari
// ---------------------------------------------------------------------------------------------

/** Devanagari letters and signs (U+0900 to U+097F), digits excluded. */
const DEVANAGARI_LETTER = /[\u0900-\u0965\u0970-\u097f]/u;
/** Devanagari digits ० to ९. */
export const DEVANAGARI_DIGIT = /[\u0966-\u096f]/u;
/** The danda `।` (U+0964), the Hindi full stop; Marathi ends sentences with `.` (CLAUDE.md, "Languages model"). */
export const DANDA = '\u0964';

/** Whether `text` contains a Devanagari letter. */
export function hasDevanagari(text: string): boolean {
  return DEVANAGARI_LETTER.test(text);
}

// ---------------------------------------------------------------------------------------------
// The lazily loaded Hindi and Marathi interface bundles
// ---------------------------------------------------------------------------------------------

/** The interface languages whose bundles the app loads on first use (`src/i18n/index.ts`). */
export type LazyLanguage = 'hi' | 'mr';

/** The i18next namespaces, one bundle file (and one downloaded chunk) each (`NAMESPACES` of `src/i18n/index.ts`). */
export const NAMESPACES = [
  'common',
  'auth',
  'errors',
  'cases',
  'documents',
  'analysis',
  'qa',
  'drafts',
  'templates',
  'admin',
  'account',
] as const;
export type Namespace = (typeof NAMESPACES)[number];

const LOCALES_DIR = new URL('../../src/i18n/locales/', import.meta.url);

function leafStrings(node: unknown, out: string[] = []): string[] {
  if (typeof node === 'string') out.push(node);
  else if (node !== null && typeof node === 'object') for (const value of Object.values(node)) leafStrings(value, out);
  return out;
}

function bundleStrings(language: Language, namespace: Namespace): string[] {
  return leafStrings(JSON.parse(readFileSync(new URL(`${language}/${namespace}.json`, LOCALES_DIR), 'utf8')));
}

/**
 * Per lazy language and namespace, a translation that occurs in that one bundle file only: no other
 * namespace of the language and no bundle of the other languages contains it, so a downloaded script
 * that contains it is that bundle (the development server serves it as a module, a production build as
 * a chunk of its own; either way the text is in the response as written).
 */
function bundleProbes(): Record<LazyLanguage, Map<Namespace, string>> {
  const all = new Map<string, string[]>();
  for (const language of ['en', 'hu', 'hi', 'mr'] as const) {
    for (const namespace of NAMESPACES) all.set(`${language}/${namespace}`, bundleStrings(language, namespace));
  }
  const probes: Record<LazyLanguage, Map<Namespace, string>> = { hi: new Map(), mr: new Map() };
  for (const language of ['hi', 'mr'] as const) {
    for (const namespace of NAMESPACES) {
      const own = `${language}/${namespace}`;
      const others = [...all.entries()].filter(([key]) => key !== own).flatMap(([, strings]) => strings);
      // Plain text only (Devanagari, Latin letters, digits, spaces and basic punctuation), which a
      // production build keeps as written instead of escaping it.
      const probe = (all.get(own) ?? []).find(
        (text) =>
          text.length >= 8 &&
          hasDevanagari(text) &&
          /^[ऀ-ॿ A-Za-z0-9.,:;?!()-]+$/u.test(text) &&
          !others.some((other) => other.includes(text)),
      );
      if (!probe) throw new Error(`No text identifies the ${language} bundle of the "${namespace}" namespace`);
      probes[language].set(namespace, probe);
    }
  }
  return probes;
}

let cachedProbes: Record<LazyLanguage, Map<Namespace, string>> | null = null;

/** What {@link trackLanguageBundles} returns. */
export interface LanguageBundles {
  /** The namespaces of `language` whose bundle the page has downloaded since tracking began (sorted, once each). */
  loaded(language: LazyLanguage): Promise<Namespace[]>;
  /** How many responses carried a bundle of `language` (a second download of one counts again). */
  downloads(language: LazyLanguage): Promise<number>;
  /** Stops recording. */
  stop(): void;
}

/** A response that may carry a bundle: a script (a module or chunk) or a JSON module of the development server. */
function mayCarryBundle(response: Response): boolean {
  const type = response.request().resourceType();
  if (type !== 'script' && type !== 'fetch' && type !== 'other') return false;
  const path = new URL(response.url()).pathname;
  return /\.(?:m?js|json)$/.test(path) && !path.startsWith('/api/');
}

/**
 * Records, from now on, which Hindi and Marathi interface bundles `page` downloads, by reading the
 * scripts it receives. Start it before the page's first navigation to see everything it loads.
 *
 * Every page load of a signed-in Hindi or Marathi account loads that language's bundles again. With the
 * built application (the Docker stack, CI) the browser takes them from its cache, since Caddy serves the
 * content-hashed files as `immutable`, and each still counts in {@link LanguageBundles.downloads}; the
 * development server answers `304` without a body, which counts nothing. A check that nothing is
 * downloaded again therefore stays within one page load (in-app navigation only).
 */
export function trackLanguageBundles(page: Page): LanguageBundles {
  cachedProbes ??= bundleProbes();
  const probes = cachedProbes;
  const seen: Record<LazyLanguage, Namespace[]> = { hi: [], mr: [] };
  const reads: Promise<void>[] = [];
  const onResponse = (response: Response): void => {
    if (!mayCarryBundle(response)) return;
    reads.push(
      response
        .text()
        .then((body) => {
          for (const language of ['hi', 'mr'] as const) {
            for (const [namespace, probe] of probes[language]) if (body.includes(probe)) seen[language].push(namespace);
          }
        })
        // A response whose body is gone (a navigation away) carried nothing the journey waits for.
        .catch(() => undefined),
    );
  };
  page.on('response', onResponse);
  const settled = async (): Promise<void> => {
    let count = -1;
    while (count !== reads.length) {
      count = reads.length;
      await Promise.all(reads);
    }
  };
  return {
    async loaded(language) {
      await settled();
      return [...new Set(seen[language])].sort();
    },
    async downloads(language) {
      await settled();
      return seen[language].length;
    },
    stop() {
      page.off('response', onResponse);
    },
  };
}

/** Every namespace, sorted, as {@link LanguageBundles.loaded} lists them once all are downloaded. */
export const ALL_NAMESPACES: readonly Namespace[] = [...NAMESPACES].sort();

/** Waits until the page has downloaded every bundle of `language`. */
export async function expectBundlesLoaded(bundles: LanguageBundles, language: LazyLanguage): Promise<void> {
  await expect
    .poll(() => bundles.loaded(language), {
      message: `the ${language} interface bundles were not all downloaded`,
      timeout: CONTENT_TIMEOUT,
    })
    .toEqual(ALL_NAMESPACES);
}

// ---------------------------------------------------------------------------------------------
// Horizontal overflow (phone width)
// ---------------------------------------------------------------------------------------------

/** The page's horizontal overflow in CSS pixels (0: none) and up to five elements that stick out, for the message. */
export async function horizontalOverflow(page: Page): Promise<{ overflow: number; culprits: string[] }> {
  return page.evaluate(() => {
    const root = document.documentElement;
    const width = root.clientWidth;
    const overflow = Math.max(root.scrollWidth, document.body.scrollWidth) - width;
    const culprits: string[] = [];
    if (overflow > 0) {
      const clipped = (element: Element): boolean => {
        for (let parent = element.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
          const style = getComputedStyle(parent);
          if (style.overflowX !== 'visible' || style.position === 'fixed') return true;
        }
        return false;
      };
      for (const element of Array.from(document.body.querySelectorAll('*'))) {
        const rect = element.getBoundingClientRect();
        if (rect.width === 0 || rect.right <= width + 1 || clipped(element)) continue;
        const testId = element.getAttribute('data-testid');
        const classes = (element.getAttribute('class') ?? '').split(/\s+/).filter(Boolean).slice(0, 2).join('.');
        culprits.push(
          `${element.tagName.toLowerCase()}${testId ? `[data-testid=${testId}]` : ''}${classes ? `.${classes}` : ''}` +
            ` (right edge ${Math.round(rect.right)} px)`,
        );
        if (culprits.length >= 5) break;
      }
    }
    return { overflow, culprits };
  });
}

/** Asserts that the page does not scroll sideways (its content fits the viewport's width). */
export async function expectNoHorizontalScroll(page: Page, what: string): Promise<void> {
  try {
    await expect
      .poll(async () => (await horizontalOverflow(page)).overflow, { timeout: 5_000 })
      .toBeLessThanOrEqual(0);
  } catch {
    const { overflow, culprits } = await horizontalOverflow(page);
    throw new Error(`${what} scrolls sideways by ${overflow} px at ${page.viewportSize()?.width ?? '?'} px: ${culprits.join('; ')}`);
  }
}

/**
 * How far the cases list sticks out of its card in CSS pixels (0 or less: it fits): the table's width beyond that of
 * the sideways scroll container around it (OB-28).
 */
export async function caseListOverflow(page: Page): Promise<number> {
  const table = page.locator('table').filter({ has: page.getByTestId('case-row') }).first();
  await expect(table).toBeVisible();
  return table.evaluate((element) => {
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
      const overflowX = getComputedStyle(parent).overflowX;
      if (overflowX !== 'visible') return parent.scrollWidth - parent.clientWidth;
    }
    return element.getBoundingClientRect().right - document.documentElement.clientWidth;
  });
}

/** Asserts that the cases list fits its card at the page's width, without a sideways scroll of the table (OB-28). */
export async function expectCaseListFits(page: Page, what: string): Promise<void> {
  const width = page.viewportSize()?.width ?? '?';
  await expect
    .poll(() => caseListOverflow(page), { message: `${what} is wider than its card at ${width} px`, timeout: 5_000 })
    .toBeLessThanOrEqual(0);
}

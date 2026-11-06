/**
 * Journeys 47 and 48: accessibility of the main pages, in the light and the dark colour scheme.
 *
 * Every page (and a few open dialogs and menus) is audited twice, once per colour scheme: the header's
 * switch changes the scheme in place, so each page is shown once. The audit has two parts:
 *
 * - **axe-core** through `@axe-core/playwright` (WCAG 2.0 to 2.2 A and AA rules; a devDependency,
 *   MPL-2.0; see {@link AXE_PACKAGE}). A package that cannot be loaded fails the journeys
 *   ({@link REQUIRE_AXE}); with `REQUIRE_AXE = false` they record the annotation `axe` ("could not be
 *   loaded") and run the checks below only.
 * - **the journey's own checks**, each named after the axe rule it stands for: the page language
 *   (`html-has-lang`, `html-lang-valid` against the UI language), the tab title (`document-title`, the
 *   page's own title), a way past the header (`bypass`: the skip link is the first thing Tab reaches
 *   and moves the focus to the main content), the landmarks (one `main`, the banner, the named main
 *   navigation: `landmark-one-main`), accessible names of every control in the accessibility tree
 *   (`button-name`, `link-name`, `label`, `select-name`, `aria-input-field-name`,
 *   `aria-toggle-field-name`), images with a text alternative (`image-alt`), id references that resolve
 *   to exactly one element (`aria-valid-attr-value`, `duplicate-id-aria`), nothing focusable inside
 *   `aria-hidden` (`aria-hidden-focus`) and zooming allowed (`meta-viewport`).
 *
 * A violation fails the journey when its impact is one of {@link FAIL_IMPACTS} (`critical`, `serious`
 * and `moderate`), unless {@link ALLOW_LIST} accepts it (by rule and, where an entry names one, by element)
 * with a reason; each allow-listed violation is a known defect (`docs/open-bugs.md`). Accepted and minor
 * violations are recorded as annotations `a11y`. Failures are soft: every page is audited and all of them
 * are reported together.
 *
 * - 47 (firm A's admin, English): the sign-in page, the dashboard, the cases list and the new-case
 *   dialog, the sample case's six tabs, the document viewer, a draft, the templates and a template,
 *   account security with the user menu open, and the five administration pages.
 * - 48: firm A's admin in Hungarian (the sign-in page, the dashboard, the case documents and the
 *   settings), firm C's clerk in Hindi (the clerk's seeded language: the dashboard, the cases list, the
 *   sample case's documents and Q&A, the language menu open) and firm C's advocate in Marathi (the
 *   advocate's seeded language: the dashboard, the Marathi draft, the templates).
 *
 * Data: 48 switches firm A's admin to Hungarian and back to English (kept with `deferCleanup`); the
 * colour scheme is the device's (the test's own browser context). Nothing else changes.
 */
import type { Locator, Page } from '@playwright/test';
import { CONTENT_TIMEOUT, ensureLanguage, openLanguageMenu } from '../support/app';
import { caseDocuments, DEMO_ADMIN_EMAIL, DEMO_IN, revisedDraftId, SAMPLE_CASE_REFERENCE, sampleCaseId } from '../support/demo';
import { escapeRegExp, tr, type Language } from '../support/i18n';
import {
  apiJson,
  closePage,
  deferCleanup,
  documentTitle,
  expect,
  findCase,
  mainNavigation,
  me,
  newPage,
  newSignedInPage,
  openUserMenu,
  pageHeading,
  restoreUiLanguage,
  runDeferredCleanups,
  settleCleanup,
  signInAs,
  test,
  trySignOut,
} from './support';
import { IN_ADVOCATE, IN_CLERK, openInApp } from './support-g4';

test.afterEach(({ browser }) => runDeferredCleanups(browser));

// ---------------------------------------------------------------------------------------------
// The owner's settings (one line each)
// ---------------------------------------------------------------------------------------------

/**
 * The axe-core impacts that fail a journey; `minor` is only reported as an annotation. `moderate` is
 * included by the product owner's answer of 2026-11-05 ("12b", `docs/design/indic/USER_DECISIONS.md`);
 * remove it to report moderate violations without failing.
 */
const FAIL_IMPACTS: readonly string[] = ['critical', 'serious', 'moderate'];

/** A violation accepted for now ({@link ALLOW_LIST}). */
interface AllowedViolation {
  /** Why it is accepted, and where the defect is recorded. */
  reason: string;
  /**
   * Only the elements that match, written as {@link describeElements} writes them (`<button aria-label="…">`);
   * every element of the rule when absent.
   */
  element?: RegExp;
}

/**
 * `aria-label="…"` with the UI text `key` in any of the four interface languages; each value in `wildcards`
 * (e.g. `{ name: '[^"]+' }`) stands for its placeholder, so one pattern matches every file or version.
 */
function ariaLabelOf(key: string, wildcards: Record<string, string>): RegExp {
  const marks = Object.fromEntries(Object.keys(wildcards).map((name) => [name, `WILDCARD${name.toUpperCase()}`]));
  const texts = (['en', 'hu', 'hi', 'mr'] as const).map((language) => {
    let text = escapeRegExp(tr(key, marks, language));
    for (const [name, pattern] of Object.entries(wildcards)) text = text.replace(marks[name] ?? '', pattern);
    return text;
  });
  return new RegExp(`aria-label="(?:${texts.join('|')})"`);
}

/**
 * Known violations, by rule id, with the reason they are accepted for now and, where it can be narrowed,
 * the elements they are accepted for (any other element breaking the rule still fails). Each entry is a
 * defect recorded in `docs/open-bugs.md` (or to fix in the app). Remove an entry to make it fail again.
 */
const ALLOW_LIST: Readonly<Record<string, readonly AllowedViolation[]>> = {
  // WCAG 2.5.3 "label in name": the accessible name must contain the text the control shows.
  'label-content-name-mismatch': [
    {
      element: /data-testid="user-menu"/,
      reason:
        "the header's user menu: its visible text starts with the avatar's initials (e.g. DK), which axe counts as " +
        'text on screen and the accessible name ("<name>, <firm>: user menu") does not repeat; a fix changes the ' +
        "avatar's look or reads the initials out (open bug)",
    },
    {
      element: /data-step="(?:facts|issues|evidence)"/,
      reason:
        'the analysis steps: the name ("2. Legal issues: Completed") leaves out the step number its icon shows ' +
        '(open bug)',
    },
    {
      element: ariaLabelOf('drafts:history.show', { version: '\\d+' }),
      reason:
        'the version buttons of a draft\'s history: the name ("View v3") leaves out the source badge the button ' +
        'shows ("Manual edit"), and in Marathi the words are in another order (open bug)',
    },
    {
      element: ariaLabelOf('documents:list.delete_label', { name: '[^"]+' }),
      reason:
        'the documents table\'s Delete in Hungarian: the button shows "Törlés", its name says "<file> törlése" ' +
        '(another word form; open bug)',
    },
  ],
};

/** The allow-list entry that accepts `violation`, if any. */
function allowance(violation: Violation): AllowedViolation | undefined {
  return (ALLOW_LIST[violation.rule] ?? []).find(
    (entry) => entry.element === undefined || (violation.html !== undefined && entry.element.test(violation.html)),
  );
}

/**
 * The axe-core binding for Playwright (devDependency `@axe-core/playwright`, MPL-2.0), loaded at run
 * time ({@link REQUIRE_AXE} decides what happens when that fails).
 */
const AXE_PACKAGE: string = '@axe-core/playwright';

/**
 * Whether axe-core must run: with `true` (the product owner's answer "11a" made the package a
 * devDependency) a missing or broken install, or a version that exports no `AxeBuilder`, fails the
 * journeys at their start with the reason. `false` lets them run their own checks only where the
 * package cannot be loaded, with the annotation `axe` saying so.
 */
const REQUIRE_AXE = true;

/** The WCAG rule sets axe runs. */
const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

// ---------------------------------------------------------------------------------------------
// The audit
// ---------------------------------------------------------------------------------------------

/** A violation found on a page (one per element for axe's). */
interface Violation {
  rule: string;
  impact: string;
  detail: string;
  /** The element: `<tag aria-label="…" data-testid="…" data-step="…">` ({@link describeElements}), else axe's HTML. */
  html?: string;
}

interface AxeViolation {
  id: string;
  impact?: string | null;
  help: string;
  nodes: { target: unknown[]; html: string }[];
}

interface AxeBuilderLike {
  withTags(tags: string[]): AxeBuilderLike;
  analyze(): Promise<{ violations: AxeViolation[] }>;
}

type AxeBuilderClass = new (options: { page: Page }) => AxeBuilderLike;

let axeBuilder: AxeBuilderClass | null | undefined;
/** Why {@link AXE_PACKAGE} could not be loaded. */
let axeProblem = '';

/**
 * The `AxeBuilder` class of {@link AXE_PACKAGE}. When it cannot be loaded: throws with the reason when
 * {@link REQUIRE_AXE} is set, else `null`.
 */
async function loadAxe(): Promise<AxeBuilderClass | null> {
  if (axeBuilder === undefined) {
    try {
      const module = (await import(AXE_PACKAGE)) as { default?: AxeBuilderClass; AxeBuilder?: AxeBuilderClass };
      axeBuilder = module.AxeBuilder ?? module.default ?? null;
      if (axeBuilder === null) axeProblem = 'it exports neither AxeBuilder nor a default export';
    } catch (error) {
      axeBuilder = null;
      axeProblem = error instanceof Error ? error.message : String(error);
    }
  }
  if (axeBuilder === null && REQUIRE_AXE) {
    throw new Error(
      `${AXE_PACKAGE} could not be loaded (${axeProblem}): run npm ci, or set REQUIRE_AXE = false in ` +
        "a11y.spec.ts to run the journeys' own checks only",
    );
  }
  return axeBuilder;
}

/** Records once per test whether axe ran. */
async function noteAxe(): Promise<void> {
  const loaded = (await loadAxe()) !== null;
  const annotations = test.info().annotations;
  if (!annotations.some((annotation) => annotation.type === 'axe')) {
    annotations.push({
      type: 'axe',
      description: loaded
        ? `axe-core (${AXE_TAGS.join(', ')}) and the journey's own checks`
        : `${AXE_PACKAGE} could not be loaded (${axeProblem}): the journey's own checks only (REQUIRE_AXE is false)`,
    });
  }
}

/** Roles of the accessibility tree that need an accessible name, with the axe rule each stands for. */
const NAMED_ROLES: Readonly<Record<string, string>> = {
  button: 'button-name',
  link: 'link-name',
  textbox: 'label',
  searchbox: 'label',
  spinbutton: 'label',
  combobox: 'select-name',
  listbox: 'aria-input-field-name',
  checkbox: 'aria-toggle-field-name',
  radio: 'aria-toggle-field-name',
  switch: 'aria-toggle-field-name',
  slider: 'aria-input-field-name',
  menuitem: 'aria-command-name',
  tab: 'aria-command-name',
  dialog: 'aria-dialog-name',
};

/** Controls without an accessible name in the page's accessibility tree (Playwright's ARIA snapshot). */
async function unnamedControls(page: Page): Promise<Violation[]> {
  const snapshot = await page.locator('body').ariaSnapshot();
  const found: Violation[] = [];
  for (const line of snapshot.split('\n')) {
    const match = /^\s*- ([a-z]+)(?=\s*(?:\[[^\]]*\]\s*)*(?::|$))/.exec(line);
    const rule = match?.[1] ? NAMED_ROLES[match[1]] : undefined;
    if (match?.[1] && rule) found.push({ rule, impact: 'critical', detail: `a ${match[1]} without a name: ${line.trim()}` });
  }
  return found;
}

/** The checks that run inside the page (DOM structure and id references). */
async function domChecks(page: Page): Promise<Violation[]> {
  return page.evaluate(() => {
    const found: { rule: string; impact: string; detail: string }[] = [];
    const describe = (element: Element): string => {
      const testId = element.getAttribute('data-testid');
      const id = element.id ? `#${element.id}` : '';
      return `<${element.tagName.toLowerCase()}${id}${testId ? ` data-testid=${testId}` : ''}>`;
    };
    // Images need a text alternative (or alt="" when decorative).
    for (const image of Array.from(document.querySelectorAll('img:not([alt])'))) {
      if (image.closest('[aria-hidden="true"]')) continue;
      found.push({ rule: 'image-alt', impact: 'critical', detail: `${describe(image)} has no alt` });
    }
    // Id references resolve to exactly one element.
    const references: [string, string][] = [];
    for (const attribute of ['aria-labelledby', 'aria-describedby']) {
      for (const element of Array.from(document.querySelectorAll(`[${attribute}]`))) {
        for (const id of (element.getAttribute(attribute) ?? '').split(/\s+/).filter(Boolean)) {
          references.push([`${describe(element)} ${attribute}`, id]);
        }
      }
    }
    for (const label of Array.from(document.querySelectorAll('label[for]'))) {
      references.push([`${describe(label)} for`, label.getAttribute('for') ?? '']);
    }
    for (const [what, id] of references) {
      const count = document.querySelectorAll(`[id="${CSS.escape(id)}"]`).length;
      if (count === 0) found.push({ rule: 'aria-valid-attr-value', impact: 'critical', detail: `${what} names a missing id ${id}` });
      if (count > 1) found.push({ rule: 'duplicate-id-aria', impact: 'critical', detail: `${what} names the id ${id} of ${count} elements` });
    }
    // Nothing focusable inside aria-hidden.
    const focusable = 'a[href], button, input, select, textarea, [tabindex]';
    for (const hidden of Array.from(document.querySelectorAll('[aria-hidden="true"]'))) {
      for (const element of [hidden, ...Array.from(hidden.querySelectorAll(focusable))]) {
        if (!element.matches(focusable)) continue;
        if (element.getAttribute('tabindex') === '-1' || (element as HTMLInputElement).disabled) continue;
        if ((element as HTMLInputElement).type === 'hidden') continue;
        found.push({ rule: 'aria-hidden-focus', impact: 'serious', detail: `${describe(element)} is focusable inside aria-hidden` });
      }
    }
    // Zooming allowed.
    const viewport = document.querySelector('meta[name="viewport"]')?.getAttribute('content') ?? '';
    const maximum = /maximum-scale\s*=\s*([\d.]+)/.exec(viewport);
    if (/user-scalable\s*=\s*(no|0)/.test(viewport) || (maximum && Number(maximum[1]) < 2)) {
      found.push({ rule: 'meta-viewport', impact: 'critical', detail: `the viewport meta blocks zooming: ${viewport}` });
    }
    return found;
  });
}

/** What {@link auditPage} expects of the page. */
interface PageExpectation {
  /** The UI language: `<html lang>` and the translations. */
  language: Language;
  /** The page's own title (the tab title is `<title> – Verdictum`), or `null` to skip the check (an open dialog). */
  title: string | null;
  /** The signed-in app (the landmarks and the skip link), not a sign-in page. */
  signedIn: boolean;
}

/** All violations of the page as it is now: axe-core (when installed) and the journey's own checks. */
async function violations(page: Page, expected: PageExpectation): Promise<Violation[]> {
  const found: Violation[] = [];
  const lang = await page.locator('html').getAttribute('lang');
  if (lang !== expected.language) {
    found.push({ rule: 'html-lang-valid', impact: 'serious', detail: `<html lang="${lang ?? ''}">, expected ${expected.language}` });
  }
  if (expected.title !== null) {
    const title = await page.title();
    const wanted = documentTitle(expected.title, expected.language);
    if (title !== wanted) found.push({ rule: 'document-title', impact: 'serious', detail: `the tab title is "${title}", expected "${wanted}"` });
  }
  if (expected.signedIn) {
    const mains = await page.getByRole('main').count();
    if (mains !== 1) found.push({ rule: 'landmark-one-main', impact: 'moderate', detail: `${mains} main landmarks` });
    if ((await page.getByRole('banner').count()) !== 1) found.push({ rule: 'landmark-one-main', impact: 'moderate', detail: 'no single banner' });
    if ((await mainNavigation(page, expected.language).count()) !== 1) {
      found.push({ rule: 'landmark-unique', impact: 'moderate', detail: 'the main navigation is not named in the UI language' });
    }
    const skip = page.getByRole('link', { name: tr('nav.skip_to_content', {}, expected.language), exact: true });
    if ((await skip.getAttribute('href').catch(() => null)) !== '#main-content' || (await page.locator('#main-content').count()) !== 1) {
      found.push({ rule: 'bypass', impact: 'serious', detail: 'no skip link to #main-content' });
    }
  }
  found.push(...(await unnamedControls(page)), ...(await domChecks(page)));
  const Axe = await loadAxe();
  if (Axe) {
    const result = await new Axe({ page }).withTags(AXE_TAGS).analyze();
    for (const violation of result.violations) {
      // axe shortens long attribute values in `node.html`: the allow-list matches the element as the page has it.
      const elements = violation.id in ALLOW_LIST ? await describeElements(page, violation.nodes) : [];
      for (const [index, node] of violation.nodes.entries()) {
        found.push({
          rule: violation.id,
          impact: violation.impact ?? 'unknown',
          detail: `${violation.help}: ${JSON.stringify(node.target)}`,
          html: elements[index] ?? node.html,
        });
      }
    }
  }
  return found;
}

/**
 * The elements axe flagged, each as `<tag aria-label="…" data-testid="…" data-step="…">` (the attributes it
 * has, in full), found by axe's selector; `null` for one in a frame or shadow root, or no longer there.
 */
async function describeElements(page: Page, nodes: readonly { target: unknown[] }[]): Promise<(string | null)[]> {
  const selectors = nodes.map((node) => (node.target.length === 1 && typeof node.target[0] === 'string' ? node.target[0] : null));
  return page.evaluate(
    (list) =>
      list.map((selector) => {
        const element = selector === null ? null : document.querySelector(selector);
        if (!element) return null;
        const attributes = ['aria-label', 'data-testid', 'data-step']
          .filter((name) => element.hasAttribute(name))
          .map((name) => ` ${name}="${element.getAttribute(name) ?? ''}"`);
        return `<${element.tagName.toLowerCase()}${attributes.join('')}>`;
      }),
    selectors,
  );
}

/** The colour scheme the page shows (`data-mantine-color-scheme`). */
async function colorScheme(page: Page): Promise<string> {
  return (await page.locator('html').getAttribute('data-mantine-color-scheme')) ?? 'light';
}

/**
 * Audits the page as it is, records what does not fail as annotations, and soft-fails with the
 * violations of {@link FAIL_IMPACTS} that the allow-list does not accept.
 */
async function auditPage(page: Page, what: string, expected: PageExpectation): Promise<void> {
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
  await expect(page.locator('.mantine-Skeleton-root[data-visible]')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
  const label = `${what} (${expected.language}, ${await colorScheme(page)})`;
  const all = await violations(page, expected);
  const failing = all.filter((violation) => FAIL_IMPACTS.includes(violation.impact) && allowance(violation) === undefined);
  for (const violation of all.filter((candidate) => !failing.includes(candidate))) {
    const allowed = allowance(violation);
    test.info().annotations.push({
      type: 'a11y',
      description: `${label}: ${violation.rule} (${violation.impact}${allowed ? `, allowed: ${allowed.reason}` : ''}) ${violation.detail}`,
    });
  }
  expect.soft(failing.map((violation) => `${violation.rule} (${violation.impact}): ${violation.detail}`), `accessibility of ${label}`).toEqual([]);
}

/** The header's colour scheme switch (desktop width), named after the scheme it switches to. */
async function toggleColorScheme(page: Page, language: Language): Promise<void> {
  const dark = (await colorScheme(page)) === 'dark';
  await page.getByRole('button', { name: tr(dark ? 'nav.light_mode' : 'nav.dark_mode', {}, language), exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('data-mantine-color-scheme', dark ? 'light' : 'dark');
}

/**
 * Audits the signed-in page in the colour scheme it has, switches the scheme with the header's switch
 * and audits it again (the next page keeps the switched scheme, so every page is seen in both).
 */
async function auditBothSchemes(page: Page, what: string, expected: Omit<PageExpectation, 'signedIn'>): Promise<void> {
  await auditPage(page, what, { ...expected, signedIn: true });
  await toggleColorScheme(page, expected.language);
  await auditPage(page, what, { ...expected, signedIn: true });
}

/**
 * Audits a dialog or menu in both colour schemes: `open` shows it (and returns it), `close` hides it
 * again; the scheme is switched in between, while it is closed (a modal covers the header's switch).
 */
async function auditOverlayBothSchemes(
  page: Page,
  what: string,
  expected: Omit<PageExpectation, 'signedIn'>,
  open: () => Promise<Locator>,
): Promise<void> {
  for (let round = 0; round < 2; round += 1) {
    const overlay = await open();
    await auditPage(page, what, { ...expected, signedIn: true });
    await page.keyboard.press('Escape');
    await expect(overlay).toHaveCount(0);
    if (round === 0) await toggleColorScheme(page, expected.language);
  }
}

/** Shows `path` (inside the app), waits for the page title `heading` (also the tab title unless `title` says otherwise) and audits it in both schemes. */
async function auditPath(
  page: Page,
  path: string,
  heading: string | RegExp,
  expected: { language: Language; title: string | null; what?: string },
): Promise<void> {
  await openInApp(page, path);
  await expect(pageHeading(page, heading)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await auditBothSchemes(page, expected.what ?? path, { language: expected.language, title: expected.title });
}

/**
 * The skip link is the first thing Tab reaches after a page load, it shows itself when focused, and
 * Enter on it moves the keyboard past the header and the navigation: the next Tab lands in the main content.
 * WebKit, like Safari with its default settings, leaves links out of the Tab order (Safari users turn
 * "Press Tab to highlight each item" on): there the link is focused directly, and the next Tab, which
 * skips links too, is not checked (a page whose main content has only links would leave it).
 */
async function expectSkipLinkWorks(page: Page, language: Language, heading: string): Promise<void> {
  const webkit = page.context().browser()?.browserType().name() === 'webkit';
  // A fresh load: the keyboard starts at the top of the document.
  await page.reload();
  await expect(pageHeading(page, heading)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const skip = page.getByRole('link', { name: tr('nav.skip_to_content', {}, language), exact: true });
  if (webkit) await skip.focus();
  else await page.keyboard.press('Tab');
  await expect(skip).toBeFocused();
  await expect(skip).toBeInViewport();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/#main-content$/);
  if (webkit) return;
  await page.keyboard.press('Tab');
  await expect
    .poll(() => page.evaluate(() => document.activeElement?.closest('#main-content') !== null), {
      message: 'after the skip link, Tab should reach the main content',
    })
    .toBe(true);
}

/** Audits the sign-in page (signed out) in light and dark: the scheme is set on the device and the page reloaded. */
async function auditSignInPage(page: Page, language: Language): Promise<void> {
  const expected = { language, title: tr('auth:login.title', {}, language), signedIn: false };
  await expect(page.getByRole('heading', { level: 2, name: tr('auth:login.title', {}, language) })).toBeVisible({
    timeout: CONTENT_TIMEOUT,
  });
  for (const scheme of ['light', 'dark'] as const) {
    await page.evaluate((value) => window.localStorage.setItem('mantine-color-scheme-value', value), scheme);
    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('data-mantine-color-scheme', scheme);
    await expect(page.getByRole('heading', { level: 2, name: tr('auth:login.title', {}, language) })).toBeVisible({
      timeout: CONTENT_TIMEOUT,
    });
    await auditPage(page, 'the sign-in page', expected);
  }
  await page.evaluate(() => window.localStorage.setItem('mantine-color-scheme-value', 'light'));
}

// ---------------------------------------------------------------------------------------------
// 47 The main pages in English
// ---------------------------------------------------------------------------------------------

const ADMIN_EMAIL = DEMO_ADMIN_EMAIL.hu;

/** The audit journeys visit many pages: twice a journey's time (the project's timeout). */
function setAuditTimeout(): void {
  test.setTimeout(test.info().project.timeout * 2);
}

test('47 accessibility of the main pages in English, light and dark', async ({ page }) => {
  setAuditTimeout();
  await noteAxe();
  await page.goto('/login');
  await auditSignInPage(page, 'en');
  await signInAs(page, ADMIN_EMAIL);
  try {
    const en = { language: 'en' as const };
    await page.goto('/');
    await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expectSkipLinkWorks(page, 'en', tr('dashboard.title'));
    await auditBothSchemes(page, 'the dashboard', { ...en, title: tr('dashboard.title') });

    await auditPath(page, '/cases', tr('cases:title'), { ...en, title: tr('cases:title') });
    await auditOverlayBothSchemes(page, 'the new-case dialog', { ...en, title: null }, async () => {
      await page.getByRole('button', { name: tr('cases:new_case'), exact: true }).first().click();
      const dialog = page.getByRole('dialog', { name: tr('cases:create.title') });
      await expect(dialog).toBeVisible();
      return dialog;
    });

    const caseId = await sampleCaseId(page);
    const sample = await findCase(page, SAMPLE_CASE_REFERENCE);
    const detailTitle = tr('cases:detail_title');
    for (const tab of ['overview', 'documents', 'analysis', 'qa', 'drafts', 'members'] as const) {
      await auditPath(page, tab === 'overview' ? `/cases/${caseId}` : `/cases/${caseId}/${tab}`, sample.title, {
        ...en,
        title: detailTitle,
        what: `the case tab ${tab}`,
      });
    }
    const documents = await caseDocuments(page, caseId);
    const contract = documents.find((document) => document.status === 'ready' && !document.ocr_used);
    if (!contract) throw new Error('The sample case has no processed text document');
    await auditPath(page, `/cases/${caseId}/documents/${contract.id}`, contract.filename, {
      ...en,
      title: tr('documents:document_title'),
      what: 'the document viewer',
    });
    const draftId = await revisedDraftId(page, caseId);
    await openInApp(page, `/cases/${caseId}/drafts/${draftId}`);
    await expect(page.getByTestId('draft-section').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await auditBothSchemes(page, 'the draft editor', { ...en, title: tr('drafts:editor_title') });

    await auditPath(page, '/templates', tr('templates:title'), { ...en, title: tr('templates:title') });
    const templates = await apiJson<{ id: string; name: string }[]>(page, '/api/templates');
    const template = templates[0];
    if (!template) throw new Error('Firm A has no template');
    await auditPath(page, `/templates/${template.id}`, template.name, { ...en, title: template.name, what: 'a template' });

    await auditPath(page, '/account/security', tr('account:security.title'), { ...en, title: tr('account:security.title') });
    await auditOverlayBothSchemes(page, 'the open user menu', { ...en, title: tr('account:security.title') }, async () => {
      await openUserMenu(page);
      return page.getByRole('menu');
    });

    for (const [path, key] of [
      ['/admin/users', 'admin:users.title'],
      ['/admin/usage', 'admin:usage.title'],
      ['/admin/audit', 'admin:audit.title'],
      ['/admin/jobs', 'admin:jobs.title'],
      ['/admin/settings', 'admin:settings.title'],
    ] as const) {
      await auditPath(page, path, tr(key), { ...en, title: tr(key) });
    }
  } finally {
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 48 A few pages in Hungarian, Hindi and Marathi
// ---------------------------------------------------------------------------------------------

/** The documents tab of a case, opened and audited in `language`. */
async function auditCaseTab(
  page: Page,
  caseId: string,
  caseTitle: string,
  tab: 'documents' | 'qa' | 'drafts',
  language: Language,
): Promise<void> {
  await auditPath(page, `/cases/${caseId}/${tab}`, caseTitle, {
    language,
    title: tr('cases:detail_title', {}, language),
    what: `the case tab ${tab}`,
  });
}

/** The language menu, opened and audited in both colour schemes. */
async function auditLanguageMenu(page: Page, language: Language, title: string): Promise<void> {
  await auditOverlayBothSchemes(page, 'the open language menu', { language, title }, async () => {
    const { listbox } = await openLanguageMenu(page);
    return listbox;
  });
}

test('48 accessibility in Hungarian, Hindi and Marathi, light and dark', async ({ browser }) => {
  setAuditTimeout();
  await noteAxe();

  // Each language in a browser of its own (a fresh sign-in page each time).
  await test.step('Hungarian (firm A admin, switched for the test)', async () => {
    const page = await newPage(browser);
    const key = `restore the UI language of ${ADMIN_EMAIL}`;
    try {
      await page.goto('/login');
      await ensureLanguage(page, 'hu');
      await auditSignInPage(page, 'hu');
      deferCleanup(key, ADMIN_EMAIL, `the UI language of ${ADMIN_EMAIL} back to English`, (cleanup) =>
        restoreUiLanguage(cleanup, 'en'),
      );
      // The sign-in page's Hungarian is saved to the account after sign-in.
      await signInAs(page, ADMIN_EMAIL, { language: null });
      await expect(page.locator('html')).toHaveAttribute('lang', 'hu', { timeout: CONTENT_TIMEOUT });
      await expect.poll(async () => (await me(page)).locale, { timeout: CONTENT_TIMEOUT }).toBe('hu');
      await expect(pageHeading(page, tr('dashboard.title', {}, 'hu'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectSkipLinkWorks(page, 'hu', tr('dashboard.title', {}, 'hu'));
      await auditBothSchemes(page, 'the dashboard', { language: 'hu', title: tr('dashboard.title', {}, 'hu') });
      const sample = await findCase(page, SAMPLE_CASE_REFERENCE);
      await auditCaseTab(page, sample.id, sample.title, 'documents', 'hu');
      await auditPath(page, '/admin/settings', tr('admin:settings.title', {}, 'hu'), {
        language: 'hu',
        title: tr('admin:settings.title', {}, 'hu'),
      });
      await restoreUiLanguage(page, 'en');
      settleCleanup(key);
    } finally {
      await closePage(page);
    }
  });

  await test.step("Hindi (firm C's clerk, her own language)", async () => {
    const page = await newSignedInPage(browser, IN_CLERK, { language: null });
    try {
      await expect(page.locator('html')).toHaveAttribute('lang', 'hi', { timeout: CONTENT_TIMEOUT });
      const title = tr('dashboard.title', {}, 'hi');
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectSkipLinkWorks(page, 'hi', title);
      await auditBothSchemes(page, 'the dashboard', { language: 'hi', title });
      await auditLanguageMenu(page, 'hi', title);
      await auditPath(page, '/cases', tr('cases:title', {}, 'hi'), { language: 'hi', title: tr('cases:title', {}, 'hi') });
      const sample = await findCase(page, DEMO_IN.caseReference);
      await auditCaseTab(page, sample.id, sample.title, 'documents', 'hi');
      await auditCaseTab(page, sample.id, sample.title, 'qa', 'hi');
    } finally {
      await closePage(page);
    }
  });

  await test.step("Marathi (firm C's advocate, his own language)", async () => {
    const page = await newSignedInPage(browser, IN_ADVOCATE, { language: null });
    try {
      await expect(page.locator('html')).toHaveAttribute('lang', 'mr', { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('dashboard.title', {}, 'mr'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await auditBothSchemes(page, 'the dashboard', { language: 'mr', title: tr('dashboard.title', {}, 'mr') });
      const sample = await findCase(page, DEMO_IN.caseReference);
      const draftId = await revisedDraftId(page, sample.id, DEMO_IN.marathiDraft);
      await openInApp(page, `/cases/${sample.id}/drafts/${draftId}`);
      await expect(page.getByTestId('draft-section').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await auditBothSchemes(page, 'the Marathi draft', { language: 'mr', title: tr('drafts:editor_title', {}, 'mr') });
      await auditPath(page, '/templates', tr('templates:title', {}, 'mr'), {
        language: 'mr',
        title: tr('templates:title', {}, 'mr'),
      });
    } finally {
      await closePage(page);
    }
  });
});

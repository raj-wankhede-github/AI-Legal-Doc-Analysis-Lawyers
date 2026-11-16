/**
 * WCAG 2.5.3 "Label in Name" in the bundles: a button whose accessible name (an `aria-label`) replaces the text it
 * shows must contain that text, as whole words in the order shown, in every interface language. axe-core's
 * `label-content-name-mismatch` checks the same in the browser, word by word, so another form of the word does not
 * count: Hungarian named the documents table's "Törlés" button "<file> törlése", and three more buttons the same
 * way (OB-19, fixed on 2026-11-12).
 *
 * Add a pair to {@link BUTTONS} when a button gets an `aria-label` next to its visible text. Test names start with
 * the language, as in `parity.test.ts`.
 */
import { describe, expect, it } from 'vitest';

type Json = string | number | boolean | null | Json[] | { [key: string]: Json };

// Cast, not `import.meta.glob<T>(…)`: Vitest's module cache skips only sources containing
// `import.meta.glob(`, so the bundle list is never a stale cached one.
const modules = import.meta.glob('../locales/*/*.json', { eager: true }) as Record<string, { default: Json }>;

const LANGUAGES = ['en', 'hu', 'hi', 'mr'] as const;

/** A button that shows the text of `visible` and is named by `name`, filled with `values`. */
interface LabelledButton {
  component: string;
  visible: string;
  name: string;
  values: Record<string, string>;
}

const BUTTONS: LabelledButton[] = [
  {
    component: 'DocumentsTable delete',
    visible: 'documents:list.delete',
    name: 'documents:list.delete_label',
    values: { name: '01_vallalkozasi_szerzodes.pdf' },
  },
  {
    component: 'MembersTab remove',
    visible: 'cases:members.remove',
    name: 'cases:members.remove_label',
    values: { name: 'Dr. Szabó Péter' },
  },
  {
    component: 'InvitationsPanel revoke',
    visible: 'admin:invitations.revoke',
    name: 'admin:invitations.revoke_label',
    values: { email: 'gyakornok@kovacs-tarsai.example' },
  },
  {
    component: 'JobsTable retry',
    visible: 'admin:jobs.retry',
    name: 'admin:jobs.retry_label',
    values: { kind: 'Document processing' },
  },
  {
    component: 'SessionsCard sign out',
    visible: 'account:sessions.revoke',
    name: 'account:sessions.revoke_label',
    values: { device: 'Firefox on Windows' },
  },
  {
    component: 'HearingsTab remove from my calendar',
    visible: 'cases:hearings.my_calendar.remove',
    name: 'cases:hearings.my_calendar.remove_label',
    values: {},
  },
];

/** The text of `namespace:dotted.key` in `language`'s bundle. */
function text(language: string, key: string): string {
  const [namespace, path] = key.split(':') as [string, string];
  const entry = Object.entries(modules).find(([file]) => file.endsWith(`/locales/${language}/${namespace}.json`));
  let node: Json | undefined = entry?.[1].default;
  for (const part of path.split('.')) {
    node = node !== null && typeof node === 'object' && !Array.isArray(node) ? node[part] : undefined;
  }
  if (typeof node !== 'string') throw new Error(`Missing text ${language}:${key}`);
  return node;
}

function interpolate(template: string, values: Record<string, string>): string {
  return template.replace(/\{\{\s*(\w+)\s*\}\}/g, (match: string, name: string) => values[name] ?? match);
}

/** The words of `value`, in lower case and without punctuation (axe compares a name and a visible text by words). */
function words(value: string): string[] {
  return value
    .normalize('NFC')
    .toLowerCase()
    .split(/[^\p{L}\p{M}\p{N}]+/u)
    .filter(Boolean);
}

/** Whether `needle` occurs in `haystack` as one run of consecutive words. */
function containsRun(haystack: string[], needle: string[]): boolean {
  for (let start = 0; start + needle.length <= haystack.length; start += 1) {
    if (needle.every((word, index) => haystack[start + index] === word)) return true;
  }
  return false;
}

describe('the names of buttons with an aria-label contain the text they show (WCAG 2.5.3)', () => {
  for (const language of LANGUAGES) {
    it.each(BUTTONS)(`[${language}] $component`, ({ visible, name, values }) => {
      const shown = text(language, visible);
      const accessibleName = interpolate(text(language, name), values);
      expect(words(shown).length).toBeGreaterThan(0);
      expect(
        containsRun(words(accessibleName), words(shown)),
        `the name "${accessibleName}" does not contain "${shown}" as whole words`,
      ).toBe(true);
    });
  }
});

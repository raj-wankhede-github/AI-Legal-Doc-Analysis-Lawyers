import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { theme } from '../theme';

/**
 * Devanagari text must never be left to the operating system's fallback font: on a system without
 * one (headless Linux Chromium, the Docker screenshots) it would render as empty boxes, and
 * elsewhere in a different face than the rest of the app (docs/translations.md §7). So every font
 * stack names the self-hosted Noto Sans Devanagari before its generic family.
 */
const DEVANAGARI_FONT = "'Noto Sans Devanagari'";
const GENERIC_FAMILIES = new Set(['serif', 'sans-serif', 'monospace', 'cursive', 'fantasy', 'system-ui', 'ui-monospace']);

function families(stack: string): string[] {
  return stack.split(',').map((family) => family.trim().replace(/"/g, "'"));
}

function expectDevanagariFallback(stack: string, where: string): void {
  const list = families(stack);
  const noto = list.indexOf(DEVANAGARI_FONT);
  expect(noto, `${where}: ${stack}`).toBeGreaterThanOrEqual(0);
  const lastGeneric = list.findLastIndex((family) => GENERIC_FAMILIES.has(family));
  expect(noto, `${where}: Noto Sans Devanagari comes before the final generic family`).toBeLessThan(lastGeneric);
}

/** `font-family` declarations of the app's style sheets, outside `@font-face` and `var(...)`. */
function cssFontStacks(): { file: string; stack: string }[] {
  const root = resolve(process.cwd(), 'src');
  const files = readdirSync(root, { recursive: true, encoding: 'utf8' }).filter((file) => file.endsWith('.css'));
  const stacks: { file: string; stack: string }[] = [];
  for (const file of files) {
    const css = readFileSync(join(root, file), 'utf8')
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/@font-face\s*{[^}]*}/g, '');
    for (const match of css.matchAll(/font-family:\s*([^;}]+)/g)) {
      const stack = match[1]!.replace(/\s+/g, ' ').trim();
      if (!stack.startsWith('var(') && stack !== 'inherit') stacks.push({ file, stack });
    }
  }
  return stacks;
}

describe('font stacks', () => {
  it('the theme falls back to Noto Sans Devanagari in body, heading and monospace text', () => {
    expectDevanagariFallback(theme.fontFamily!, 'theme.fontFamily');
    expectDevanagariFallback(theme.headings!.fontFamily!, 'theme.headings.fontFamily');
    expectDevanagariFallback(theme.fontFamilyMonospace!, 'theme.fontFamilyMonospace');
  });

  it('every font stack in a style sheet falls back to Noto Sans Devanagari (document viewer included)', () => {
    const stacks = cssFontStacks();
    // The document viewer's serif reading column is one of them.
    expect(stacks.some(({ file }) => file.replace(/\\/g, '/').endsWith('DocumentViewer.module.css'))).toBe(true);
    for (const { file, stack } of stacks) expectDevanagariFallback(stack, file);
  });
});

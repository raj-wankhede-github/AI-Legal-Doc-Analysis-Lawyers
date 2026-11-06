import { Button, DEFAULT_THEME, Drawer, Menu, Modal, Pagination, PasswordInput } from '@mantine/core';
import { act, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Locale } from '../../api/types';
import i18n, { ensureLanguageLoaded } from '../../i18n';
import { installFetchMock } from '../../test/fetchMock';
import { renderWithProviders } from '../../test/utils';
import {
  DARK_ANCHOR,
  DIALOG_HEADER_ELEMENT,
  DIMMED_TEXT,
  FILLED_SHADES,
  gold,
  LIGHT_TEXT_SHADES,
  LIGHT_VARIANT_TEXT,
  navy,
  PRIMARY_SHADE_DARK,
  QUESTION_META_TEXT,
  SELECTED_META_COLOR,
  SELECTED_META_TEXT,
  theme,
} from '../../theme';

async function switchTo(locale: Locale): Promise<void> {
  await ensureLanguageLoaded(locale);
  await act(async () => {
    await i18n.changeLanguage(locale);
  });
}

const NAMES: Record<Locale, { close: string; password: string; previous: string; next: string; first: string; last: string }> = {
  hu: { close: 'Bezárás', password: 'A jelszó megjelenítése', previous: 'Előző oldal', next: 'Következő oldal', first: 'Első oldal', last: 'Utolsó oldal' },
  en: { close: 'Close', password: 'Show password', previous: 'Previous page', next: 'Next page', first: 'First page', last: 'Last page' },
  hi: { close: 'बंद करें', password: 'पासवर्ड दिखाएँ', previous: 'पिछला पृष्ठ', next: 'अगला पृष्ठ', first: 'पहला पृष्ठ', last: 'अंतिम पृष्ठ' },
  mr: { close: 'बंद करा', password: 'पासवर्ड दाखवा', previous: 'मागील पृष्ठ', next: 'पुढील पृष्ठ', first: 'पहिले पृष्ठ', last: 'शेवटचे पृष्ठ' },
};

describe('AppMantineProvider', () => {
  it.each<Locale>(['hu', 'en', 'hi', 'mr'])(
    '[%s] names the Modal and Drawer close buttons, the password toggle and the pagination arrows',
    async (locale) => {
      installFetchMock();
      await switchTo(locale);
      renderWithProviders(
        <>
          <Modal opened onClose={() => {}} title="Modal">
            body
          </Modal>
          <Drawer opened onClose={() => {}} title="Drawer">
            body
          </Drawer>
          <PasswordInput label="Password" />
          <Pagination total={5} withEdges aria-label="pages" />
        </>,
      );
      const names = NAMES[locale];
      const closeButtons = await screen.findAllByRole('button', { name: names.close, hidden: true });
      expect(closeButtons.filter((button) => button.matches('.mantine-Modal-close'))).toHaveLength(1);
      expect(closeButtons.filter((button) => button.matches('.mantine-Drawer-close'))).toHaveLength(1);

      const toggle = document.querySelector('.mantine-PasswordInput-visibilityToggle')!;
      expect(toggle).toHaveAttribute('aria-label', names.password);
      expect(toggle).not.toHaveAttribute('aria-label', 'Toggle password visibility');

      const controls = Array.from(document.querySelectorAll('.mantine-Pagination-control'));
      const labelled = controls.filter((control) => control.textContent === '');
      expect(labelled.map((control) => control.getAttribute('aria-label'))).toEqual([
        names.first,
        names.previous,
        names.next,
        names.last,
      ]);
    },
  );

  it('follows a language switch without a reload', async () => {
    installFetchMock();
    renderWithProviders(<PasswordInput label="Jelszó" />);
    const toggle = document.querySelector('.mantine-PasswordInput-visibilityToggle')!;
    expect(toggle).toHaveAttribute('aria-label', 'A jelszó megjelenítése');
    await switchTo('mr');
    await waitFor(() => expect(toggle).toHaveAttribute('aria-label', 'पासवर्ड दाखवा'));
  });

  it('opens a menu without a role="presentation" child of role="menu", focusing the first item', async () => {
    installFetchMock();
    const { user } = renderWithProviders(
      <Menu>
        <Menu.Target>
          <button type="button">open</button>
        </Menu.Target>
        <Menu.Dropdown>
          <Menu.Label>Label</Menu.Label>
          <Menu.Divider />
          <Menu.Item>First</Menu.Item>
          <Menu.Item>Second</Menu.Item>
        </Menu.Dropdown>
      </Menu>,
    );
    await user.click(screen.getByRole('button', { name: 'open' }));
    const menu = await screen.findByRole('menu');
    expect(menu.querySelector('[role="presentation"]')).toBeNull();
    await waitFor(() => expect(within(menu).getByRole('menuitem', { name: 'First' })).toHaveFocus());
  });

  it('defines a dimmed text colour with at least 4.5:1 contrast (WCAG AA) on the app backgrounds', () => {
    installFetchMock();
    renderWithProviders(<span>dimmed</span>);
    const css = Array.from(document.querySelectorAll('style'), (style) => style.textContent).join('\n');
    expect(css).toContain(`--mantine-color-dimmed: ${DIMMED_TEXT.light}`);
    expect(css).toContain(`--mantine-color-dimmed: ${DIMMED_TEXT.dark}`);
    expect(css).not.toContain('--mantine-color-dimmed: var(--mantine-color-gray-6)');
    // White cards, the page (#f6f7fa) and gray-0 to gray-2; dark-5 to dark-8 in the dark scheme.
    for (const background of ['#ffffff', '#f6f7fa', '#f8f9fa', '#f1f3f5', '#e9ecef']) {
      expect(contrast(DIMMED_TEXT.light, background), background).toBeGreaterThanOrEqual(4.5);
    }
    for (const background of ['#3b3b3b', '#2e2e2e', '#242424', '#1f1f1f']) {
      expect(contrast(DIMMED_TEXT.dark, background), background).toBeGreaterThanOrEqual(4.5);
    }
    // The old values failed (the audit measured 3.32:1 and 3.1:1).
    expect(contrast('#868e96', '#ffffff')).toBeLessThan(4.5);
  });

  it('gives the white DEMO MODE label at least 4.5:1 on its gold badge', () => {
    expect(contrast('#ffffff', gold[8])).toBeGreaterThanOrEqual(4.5);
    expect(contrast('#ffffff', gold[7])).toBeLessThan(4.5);
  });

  it('writes gold and red text (outlined stage badges, sign-out, errors) in shades with at least 4.5:1', () => {
    installFetchMock();
    renderWithProviders(<span>text</span>);
    const css = Array.from(document.querySelectorAll('style'), (style) => style.textContent).join('\n');
    for (const variable of ['--mantine-color-gold-text', '--mantine-color-gold-outline']) {
      expect(css).toContain(`${variable}: var(--mantine-color-gold-${LIGHT_TEXT_SHADES.gold})`);
    }
    for (const variable of ['--mantine-color-red-text', '--mantine-color-error']) {
      expect(css).toContain(`${variable}: var(--mantine-color-red-${LIGHT_TEXT_SHADES.red})`);
    }
    for (const background of ['#ffffff', '#f6f7fa']) {
      expect(contrast(gold[LIGHT_TEXT_SHADES.gold], background), background).toBeGreaterThanOrEqual(4.5);
      expect(contrast(DEFAULT_THEME.colors.red[LIGHT_TEXT_SHADES.red], background), background).toBeGreaterThanOrEqual(4.5);
    }
    // Mantine's defaults (shade 7) failed: the stage badge measured 3.72:1.
    expect(contrast(gold[7], '#ffffff')).toBeLessThan(4.5);
    expect(contrast(DEFAULT_THEME.colors.red[7], '#ffffff')).toBeLessThan(4.5);
  });

  it('writes light-variant text (Ready, Active, OK, position badges) with at least 4.5:1 on its background', () => {
    installFetchMock();
    renderWithProviders(<span>badge</span>);
    const css = Array.from(document.querySelectorAll('style'), (style) => style.textContent).join('\n');
    for (const [color, value] of Object.entries(LIGHT_VARIANT_TEXT)) {
      expect(css).toContain(`--mantine-color-${color}-light-color: ${value}`);
      expect(css).not.toContain(`--mantine-color-${color}-light-color: var(--mantine-color-${color}-9)`);
    }
    // Every colour of the theme: the light variant writes the text colour on shade 1.
    const colors = theme.colors as Record<string, readonly string[]>;
    for (const [color, shades] of Object.entries(colors)) {
      const text = (LIGHT_VARIANT_TEXT as Record<string, string>)[color] ?? shades[9]!;
      expect(contrast(text, shades[1]!), `${color} on ${color}-1`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(text, '#ffffff'), `${color} on white`).toBeGreaterThanOrEqual(4.5);
    }
    // Mantine's shade 9 failed in the retest's axe run: OK/Active/Ready 4.32:1, Supported by source
    // 3.8:1, Not set up 3.61:1, Moderate position 2.68:1.
    const defaults = DEFAULT_THEME.colors;
    expect(contrast(defaults.teal[9], defaults.teal[1])).toBeLessThan(4.5);
    expect(contrast(defaults.green[9], defaults.green[1])).toBeLessThan(4.5);
    expect(contrast(defaults.orange[9], defaults.orange[1])).toBeLessThan(4.5);
    expect(contrast(defaults.yellow[9], defaults.yellow[1])).toBeLessThan(4.5);
  });

  it('gives dark-scheme buttons and links at least 4.5:1', () => {
    installFetchMock();
    renderWithProviders(<Button>New case</Button>);
    const css = Array.from(document.querySelectorAll('style'), (style) => style.textContent).join('\n');
    expect(css).toContain(`--mantine-color-anchor: ${DARK_ANCHOR}`);
    expect(css).toContain(`--mantine-color-navy-text: ${DARK_ANCHOR}`);
    expect(theme.primaryShade).toEqual({ light: 7, dark: PRIMARY_SHADE_DARK });
    // White text on the dark-scheme primary fill (New case, Run again, Create invitation).
    expect(contrast('#ffffff', navy[PRIMARY_SHADE_DARK])).toBeGreaterThanOrEqual(4.5);
    // Links on a hovered table row (dark-5), the cards (dark-6), the page (dark-7) and the header (dark-8).
    for (const background of ['#3b3b3b', '#2e2e2e', '#242424', '#1f1f1f']) {
      expect(contrast(DARK_ANCHOR, background), background).toBeGreaterThanOrEqual(4.5);
    }
    // The old navy-4 failed: 3.67:1 under white button text, 3.69:1 as a link on a card.
    expect(contrast('#ffffff', navy[4])).toBeLessThan(4.5);
    expect(contrast(navy[4], '#2e2e2e')).toBeLessThan(4.5);
  });

  it('fills red and teal (High priority, danger confirmations) dark enough for white text in both schemes', () => {
    installFetchMock();
    renderWithProviders(<Button color="red">Delete draft</Button>);
    const css = Array.from(document.querySelectorAll('style'), (style) => style.textContent).join('\n');
    for (const [color, shade] of Object.entries(FILLED_SHADES)) {
      // Once for the light and once for the dark scheme.
      expect(css.split(`--mantine-color-${color}-filled: var(--mantine-color-${color}-${shade})`)).toHaveLength(3);
      const shades = DEFAULT_THEME.colors[color]!;
      expect(contrast('#ffffff', shades[shade]!), color).toBeGreaterThanOrEqual(4.5);
    }
    // Mantine's fills failed: white on red-7 3.84:1 (light), on red-5 2.77:1 (dark), on teal-7 3.1:1.
    expect(contrast('#ffffff', DEFAULT_THEME.colors.red[7])).toBeLessThan(4.5);
    expect(contrast('#ffffff', DEFAULT_THEME.colors.red[5])).toBeLessThan(4.5);
    expect(contrast('#ffffff', DEFAULT_THEME.colors.teal[7])).toBeLessThan(4.5);
  });

  it('gives the meta line of a selected item (the version being viewed) at least 4.5:1 on its background', () => {
    installFetchMock();
    renderWithProviders(<span>meta</span>);
    const css = Array.from(document.querySelectorAll('style'), (style) => style.textContent).join('\n');
    expect(css).toContain(`--vd-selected-meta: ${SELECTED_META_TEXT.light}`);
    expect(css).toContain(`--vd-selected-meta: ${SELECTED_META_TEXT.dark}`);
    expect(SELECTED_META_COLOR).toBe('var(--vd-selected-meta)');
    // The selected version's background is the light primary colour: navy-1 in the light scheme.
    expect(contrast(SELECTED_META_TEXT.light, navy[1])).toBeGreaterThanOrEqual(4.5);
    expect(contrast(DIMMED_TEXT.light, navy[1])).toBeLessThan(4.5);
  });

  it.each(['Modal', 'Drawer'] as const)(
    'writes the title row of an open %s as a div: the page keeps a single banner landmark',
    async (kind) => {
      installFetchMock();
      const Overlay = kind === 'Modal' ? Modal : Drawer;
      renderWithProviders(
        <>
          <header>Page header</header>
          <Overlay opened onClose={() => undefined} title="Dialog title">
            Body
          </Overlay>
        </>,
      );
      const dialog = await screen.findByRole('dialog');
      expect(DIALOG_HEADER_ELEMENT).toBe('div');
      expect(dialog.querySelector('header')).toBeNull();
      const titleRow = dialog.querySelector(`.mantine-${kind}-header`);
      expect(titleRow?.tagName).toBe('DIV');
      // The row keeps the title heading and the close button.
      expect(within(titleRow as HTMLElement).getByRole('heading', { name: 'Dialog title' })).toBeInTheDocument();
      expect(within(titleRow as HTMLElement).getByRole('button')).toBeInTheDocument();
      expect(document.querySelectorAll('header')).toHaveLength(1);
    },
  );

  it('gives the meta line of a question bubble at least 4.5:1 on the bubble', () => {
    installFetchMock();
    renderWithProviders(<span>meta</span>);
    const css = Array.from(document.querySelectorAll('style'), (style) => style.textContent).join('\n');
    expect(css).toContain(`--vd-question-meta: ${QUESTION_META_TEXT.light}`);
    expect(css).toContain(`--vd-question-meta: ${QUESTION_META_TEXT.dark}`);
    // The bubble is the light primary colour: navy-1 in the light scheme.
    expect(contrast(QUESTION_META_TEXT.light, navy[1])).toBeGreaterThanOrEqual(4.5);
    expect(contrast(DIMMED_TEXT.light, navy[1])).toBeLessThan(4.5);
  });
});

/** WCAG 2.x contrast ratio of two `#rrggbb` colours. */
function contrast(a: string, b: string): number {
  const luminance = (hex: string): number => {
    const [r, g, bl] = [1, 3, 5].map((start) => {
      const channel = parseInt(hex.slice(start, start + 2), 16) / 255;
      return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
    }) as [number, number, number];
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (light + 0.05) / (dark + 0.05);
}

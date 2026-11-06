/**
 * Verdictum visual identity: deep navy primary (#1B2A4A) with a muted gold accent (#B8964E),
 * Inter typeface (Noto Sans Devanagari for Hindi and Marathi text), calm surfaces and generous
 * spacing. Light scheme is the default; dark is supported.
 */
import {
  createTheme,
  darken,
  DEFAULT_THEME,
  mergeThemeOverrides,
  type CSSVariablesResolver,
  type MantineColorsTuple,
  type MantineThemeOverride,
} from '@mantine/core';
import type { TFunction } from 'i18next';

/** Navy ramp; shade 7 is the brand navy #1B2A4A. */
export const navy: MantineColorsTuple = [
  '#eef2f8',
  '#dbe2ee',
  '#b5c3dc',
  '#8ca2c8',
  '#6a86b7',
  '#5373ad',
  '#3e5a8f',
  '#1b2a4a',
  '#15223c',
  '#0d172b',
];

/** Muted gold ramp; shade 6 is the brand gold #B8964E. */
export const gold: MantineColorsTuple = [
  '#fbf7ee',
  '#f3ead6',
  '#e7d5ad',
  '#dbbf82',
  '#d0ad62',
  '#c6a255',
  '#b8964e',
  '#9f8041',
  '#856a35',
  '#6b5528',
];

/** Dark-scheme primary shade (see `primaryShade` in the theme). */
export const PRIMARY_SHADE_DARK = 5;

export const BRAND_NAVY = '#1B2A4A';
export const BRAND_GOLD = '#B8964E';

/**
 * Inter has no Devanagari glyphs, so Hindi and Marathi characters fall through to the self-hosted
 * Noto Sans Devanagari (styles/global.css) before any system font. Every font stack of the app
 * names it before its generic family (also the monospace one and the document viewer's serif one;
 * checked by `src/__tests__/fontStacks.test.ts`).
 */
const FONT_STACK =
  "Inter, 'Noto Sans Devanagari', system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif";

/**
 * The element of a Modal's and a Drawer's title row (Mantine: `<header>`). Inside a dialog (`<section
 * role="dialog">`) Chromium still maps a `<header>` to the banner landmark, so an open dialog gave the page two
 * banners (journey 47's landmark check); a `div` keeps the row's look (Mantine styles it by class) and its
 * contents (the title heading and the close button).
 */
export const DIALOG_HEADER_ELEMENT = 'div';

export const theme = createTheme({
  primaryColor: 'navy',
  // Dark scheme: navy-5, not navy-4: white button text on navy-4 reached only 3.7:1 (axe), on
  // navy-5 it reaches 4.75:1. Light scheme: the brand navy.
  primaryShade: { light: 7, dark: PRIMARY_SHADE_DARK },
  colors: { navy, gold },
  fontFamily: FONT_STACK,
  fontFamilyMonospace: "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'Noto Sans Devanagari', monospace",
  headings: {
    fontFamily: FONT_STACK,
    fontWeight: '650',
    sizes: {
      h1: { fontSize: '1.875rem', lineHeight: '1.25' },
      h2: { fontSize: '1.5rem', lineHeight: '1.3' },
      h3: { fontSize: '1.25rem', lineHeight: '1.35' },
      h4: { fontSize: '1.075rem', lineHeight: '1.4' },
    },
  },
  defaultRadius: 'md',
  cursorType: 'pointer',
  focusRing: 'auto',
  respectReducedMotion: true,
  autoContrast: true,
  other: {
    accentColor: 'gold',
    brandNavy: BRAND_NAVY,
    brandGold: BRAND_GOLD,
  },
  components: {
    Button: { defaultProps: { radius: 'md' } },
    Card: { defaultProps: { withBorder: true, radius: 'md', padding: 'lg', shadow: 'xs' } },
    Paper: { defaultProps: { radius: 'md' } },
    // A badge never shrinks into an ellipsis ("NYI…"): flex rows and table cells give it its full width.
    Badge: { defaultProps: { radius: 'sm', variant: 'light' }, styles: { root: { flexShrink: 0, minWidth: 'max-content' } } },
    // Long case titles in the trail wrap instead of widening the page on a phone.
    Breadcrumbs: {
      styles: {
        root: { flexWrap: 'wrap', rowGap: 2 },
        breadcrumb: { whiteSpace: 'normal', overflowWrap: 'anywhere', minWidth: 0, lineHeight: 1.35 },
      },
    },
    // Case details on a phone: a long unbroken value (reference number, compound word) wraps
    // inside the card instead of running past its edge.
    DataList: { styles: { itemValue: { minWidth: 0, overflowWrap: 'anywhere' } } },
    // Mantine's initial-focus placeholder is a role="presentation" child of role="menu", which only
    // menuitem, group and separator may be (axe aria-required-children). Without it, opening a
    // menu focuses its first item, as the WAI-ARIA menu button pattern describes.
    Menu: { defaultProps: { withInitialFocusPlaceholder: false } },
    Tooltip: { defaultProps: { withArrow: true, openDelay: 150, multiline: true, maw: 360 } },
    Modal: { defaultProps: { centered: true, radius: 'md', overlayProps: { backgroundOpacity: 0.45, blur: 2 } } },
    Drawer: { defaultProps: { overlayProps: { backgroundOpacity: 0.35 } } },
    // Mantine writes the title row of a Modal and a Drawer as <header>, which browsers expose as a second banner
    // landmark while it is open: only the page header is one (see {@link DIALOG_HEADER_ELEMENT}).
    ModalHeader: { defaultProps: { component: DIALOG_HEADER_ELEMENT } },
    DrawerHeader: { defaultProps: { component: DIALOG_HEADER_ELEMENT } },
    TextInput: { defaultProps: { radius: 'md' } },
    PasswordInput: { defaultProps: { radius: 'md' } },
    Textarea: { defaultProps: { radius: 'md', autosize: true, minRows: 3 } },
    Select: { defaultProps: { radius: 'md', allowDeselect: false } },
    Table: { defaultProps: { highlightOnHover: true, verticalSpacing: 'sm' } },
    Notification: { defaultProps: { radius: 'md' } },
    Loader: { defaultProps: { type: 'dots' } },
  },
});

/**
 * Mantine's `dimmed` text colours (#868e96 light, #828282 dark) reach only 3.1-3.3:1 on the page
 * and card backgrounds, below the WCAG AA 4.5:1 for small text. These reach at least 4.9:1 on
 * every light background the app uses (white, #f6f7fa, gray-0 to gray-2) and about 5:1 or more on
 * the dark ones (dark-5 to dark-8), and stay lighter than body text.
 */
export const DIMMED_TEXT = { light: '#5f6670', dark: '#adadad' } as const;

/**
 * Light-scheme text in a theme colour uses the primary shade 7 by default: gold #9f8041 (3.7:1 on
 * white, the outlined stage badges) and red #f03e3e (3.9:1, sign-out, range errors); input errors
 * use red-6 (3.3:1). Text and outlines take the darker shades instead: gold-8 (5.1:1) and red-9
 * (5.5:1). Fills: see {@link FILLED_SHADES}.
 */
export const LIGHT_TEXT_SHADES = { gold: 8, red: 9 } as const;

/**
 * Light-scheme text of the `light` variant (badges such as Ready, Active, OK, Supported by source,
 * Moderate position, Not set up; light alerts, avatars and theme icons; the draft diff colours).
 * Mantine writes shade 9 on shade 1, which stays below 4.5:1 for these colours: teal 4.3:1,
 * orange 3.6:1, green 3.8:1, lime 3.3:1, yellow 2.7:1. These are shade 9 darkened just enough
 * (Mantine `darken`: teal 0.05, orange and green 0.15, lime 0.2, yellow 0.3) to reach at least
 * 4.6:1 on shade 1 and 5.4:1 on white; the badge backgrounds stay as they are. All other colours
 * of the theme already pass with shade 9.
 */
export const LIGHT_VARIANT_TEXT = {
  teal: '#087956',
  green: '#257535',
  lime: '#4a760a',
  yellow: '#a15300',
  orange: '#b83d0d',
} as const;

/**
 * Dark-scheme link colour (`Anchor`): Mantine uses the primary shade 4 (#6a86b7), 3.7:1 on the
 * cards (dark-6) and 4.5:1 on the header (dark-8). This lighter navy reaches 5.2:1 on a hovered
 * table row (dark-5) and more on every darker background.
 */
export const DARK_ANCHOR = '#9db1d4';

/**
 * Filled red and teal carry white text (the High priority badge, danger confirmations such as
 * "Delete draft", the current-version badge). Mantine fills them with shade 7 in the light scheme
 * (white on red-7 3.8:1, on teal-7 3.1:1) and with the dark primary shade 5 in the dark one (white
 * on red-5 2.8:1). Shade 9 reaches 5.5:1 (red) and 5.0:1 (teal) in both schemes; hover goes a
 * little darker still.
 */
export const FILLED_SHADES = { red: 9, teal: 9 } as const;

/** Light-scheme meta line in a question bubble (navy-1): the dimmed grey reaches only 4.45:1 there. */
export const QUESTION_META_TEXT = { light: DEFAULT_THEME.colors.gray[7], dark: DIMMED_TEXT.dark } as const;

/**
 * A meta line on a selected item's navy-light background (navy-1 in the light scheme: the version being viewed
 * in a draft's history), where the dimmed grey reaches only 4.45:1 (axe color-contrast): the colours of
 * {@link QUESTION_META_TEXT}, as the CSS variable `--vd-selected-meta` ({@link SELECTED_META_COLOR}).
 */
export const SELECTED_META_TEXT = QUESTION_META_TEXT;

/** The colour of {@link SELECTED_META_TEXT} in the current colour scheme, for a `c` prop. */
export const SELECTED_META_COLOR = 'var(--vd-selected-meta)';

function filledVariables(): Record<string, string> {
  return Object.fromEntries(
    Object.entries(FILLED_SHADES).flatMap(([color, shade]) => [
      [`--mantine-color-${color}-filled`, `var(--mantine-color-${color}-${shade})`],
      [`--mantine-color-${color}-filled-hover`, darken(DEFAULT_THEME.colors[color]![shade]!, 0.1)],
    ]),
  );
}

export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {},
  light: {
    '--mantine-color-dimmed': DIMMED_TEXT.light,
    '--mantine-color-gold-text': `var(--mantine-color-gold-${LIGHT_TEXT_SHADES.gold})`,
    '--mantine-color-gold-outline': `var(--mantine-color-gold-${LIGHT_TEXT_SHADES.gold})`,
    '--mantine-color-red-text': `var(--mantine-color-red-${LIGHT_TEXT_SHADES.red})`,
    '--mantine-color-error': `var(--mantine-color-red-${LIGHT_TEXT_SHADES.red})`,
    ...Object.fromEntries(
      Object.entries(LIGHT_VARIANT_TEXT).map(([color, value]) => [`--mantine-color-${color}-light-color`, value]),
    ),
    ...filledVariables(),
    '--vd-question-meta': QUESTION_META_TEXT.light,
    '--vd-selected-meta': SELECTED_META_TEXT.light,
  },
  dark: {
    '--mantine-color-dimmed': DIMMED_TEXT.dark,
    '--mantine-color-anchor': DARK_ANCHOR,
    '--mantine-color-navy-text': DARK_ANCHOR,
    ...filledVariables(),
    '--vd-question-meta': QUESTION_META_TEXT.dark,
    '--vd-selected-meta': SELECTED_META_TEXT.dark,
  },
});

/**
 * The theme in the current UI language: names that Mantine leaves empty or writes in English
 * (the close button of every Modal and Drawer, the password visibility toggle, the
 * previous/next/first/last pagination controls) come from the locale bundles. A component that
 * sets the same prop itself replaces the default. Used by `AppMantineProvider`.
 */
export function localizedTheme(t: TFunction): MantineThemeOverride {
  const close = { 'aria-label': t('common:actions.close') };
  return mergeThemeOverrides(
    theme,
    createTheme({
      components: {
        Modal: { defaultProps: { closeButtonProps: close } },
        Drawer: { defaultProps: { closeButtonProps: close } },
        PasswordInput: { defaultProps: { visibilityToggleButtonProps: { 'aria-label': t('common:password_visibility') } } },
        Pagination: {
          defaultProps: {
            getControlProps: (control: 'first' | 'previous' | 'last' | 'next') => ({
              'aria-label': t(`common:pagination.${control}`),
            }),
          },
        },
      },
    }),
  );
}

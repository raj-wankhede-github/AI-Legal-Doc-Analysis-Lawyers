/**
 * Verdictum visual identity: deep navy primary (#1B2A4A) with a muted gold accent (#B8964E),
 * Inter typeface (Noto Sans Devanagari for Hindi and Marathi text), calm surfaces and generous
 * spacing. Light scheme is the default; dark is supported.
 */
import { createTheme, type MantineColorsTuple } from '@mantine/core';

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

export const BRAND_NAVY = '#1B2A4A';
export const BRAND_GOLD = '#B8964E';

/**
 * Inter has no Devanagari glyphs, so Hindi and Marathi characters fall through to the self-hosted
 * Noto Sans Devanagari (styles/global.css) before any system font.
 */
const FONT_STACK =
  "Inter, 'Noto Sans Devanagari', system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif";

export const theme = createTheme({
  primaryColor: 'navy',
  primaryShade: { light: 7, dark: 4 },
  colors: { navy, gold },
  fontFamily: FONT_STACK,
  fontFamilyMonospace: "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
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
    Tooltip: { defaultProps: { withArrow: true, openDelay: 150, multiline: true, maw: 360 } },
    Modal: { defaultProps: { centered: true, radius: 'md', overlayProps: { backgroundOpacity: 0.45, blur: 2 } } },
    Drawer: { defaultProps: { overlayProps: { backgroundOpacity: 0.35 } } },
    TextInput: { defaultProps: { radius: 'md' } },
    PasswordInput: { defaultProps: { radius: 'md' } },
    Textarea: { defaultProps: { radius: 'md', autosize: true, minRows: 3 } },
    Select: { defaultProps: { radius: 'md', allowDeselect: false } },
    Table: { defaultProps: { highlightOnHover: true, verticalSpacing: 'sm' } },
    Notification: { defaultProps: { radius: 'md' } },
    Loader: { defaultProps: { type: 'dots' } },
  },
});

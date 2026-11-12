import { act, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { DraftVersionInfo } from '../../../api/drafts';
import type { Locale } from '../../../api/types';
import i18n, { ensureLanguageLoaded } from '../../../i18n';
import { installFetchMock } from '../../../test/fetchMock';
import { makeMe, makeMeta } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { SELECTED_META_COLOR } from '../../../theme';
import { VersionHistory } from '../VersionHistory';
import { LAWYER_REF } from './draftFixtures';

const VERSIONS: DraftVersionInfo[] = [
  { version_no: 2, source: 'manual_edit', feedback: null, created_at: '2026-10-17T11:00:00Z', created_by: LAWYER_REF },
  { version_no: 1, source: 'ai_generate', feedback: null, created_at: '2026-10-17T10:00:00Z', created_by: LAWYER_REF },
];

/** Per interface language: the text each version button shows and its accessible name, newest first. */
const VERSION_BUTTONS: Record<Locale, { text: string; name: string }[]> = {
  hu: [
    { text: 'v2 Kézi szerkesztés', name: 'v2, Kézi szerkesztés: a verzió megtekintése' },
    { text: 'v1 MI-generálás', name: 'v1, MI-generálás: a verzió megtekintése' },
  ],
  en: [
    { text: 'v2 Manual edit', name: 'v2, Manual edit: view this version' },
    { text: 'v1 AI generation', name: 'v1, AI generation: view this version' },
  ],
  hi: [
    { text: 'v2 मैन्युअल संपादन', name: 'v2, मैन्युअल संपादन: यह संस्करण देखें' },
    { text: 'v1 AI निर्माण', name: 'v1, AI निर्माण: यह संस्करण देखें' },
  ],
  mr: [
    { text: 'v2 हाताने संपादन', name: 'v2, हाताने संपादन: ही आवृत्ती पाहा' },
    { text: 'v1 AI निर्मिती', name: 'v1, AI निर्मिती: ही आवृत्ती पाहा' },
  ],
};

/** The words of `text`, without punctuation (axe compares a control's visible text and name word by word). */
function words(text: string): string[] {
  return text.split(/[^\p{L}\p{M}\p{N}]+/u).filter(Boolean);
}

describe('VersionHistory', () => {
  it.each<Locale>(['hu', 'en', 'hi', 'mr'])(
    '[%s] names each version button with the text it shows first, the version and its source (OB-18)',
    async (locale) => {
      installFetchMock().on('GET', '/api/meta', makeMeta());
      await ensureLanguageLoaded(locale);
      await act(async () => {
        await i18n.changeLanguage(locale);
      });
      renderWithProviders(
        <VersionHistory versions={VERSIONS} currentNo={2} selectedNo={2} onSelect={() => undefined} onCompare={() => undefined} />,
        { me: makeMe({ locale }) },
      );
      const items = await screen.findAllByTestId('version-item');
      expect(items).toHaveLength(VERSION_BUTTONS[locale].length);
      for (const [index, expected] of VERSION_BUTTONS[locale].entries()) {
        const button = within(items[index]!).getByRole('button', { name: expected.name });
        // A space separates the version from the source badge: axe joins the two texts as they are, and "v2Manual"
        // would be no word of the name.
        expect(button.textContent).toBe(expected.text);
        // WCAG 2.5.3 "label in name": the name starts with the words the button shows, in the order it shows them.
        expect(words(expected.name).slice(0, words(expected.text).length)).toEqual(words(expected.text));
      }
    },
  );

  it("writes the viewed version's author line in a colour that reads on its navy-light background", async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta());
    renderWithProviders(
      <VersionHistory versions={VERSIONS} currentNo={2} selectedNo={1} onSelect={() => undefined} onCompare={() => undefined} />,
      { me: makeMe() },
    );
    const items = await screen.findAllByTestId('version-item');
    expect(items).toHaveLength(2);
    const [current, viewed] = items as [HTMLElement, HTMLElement];
    expect(within(viewed).getByText('Megjelenítve')).toBeInTheDocument();
    const author = (item: HTMLElement): HTMLElement => within(item).getByText(new RegExp(`^${LAWYER_REF.full_name} · `));
    // The dimmed grey reached only 4.45:1 on the selected item's navy-light background (axe color-contrast).
    expect(author(viewed).getAttribute('style')).toContain(`color: ${SELECTED_META_COLOR}`);
    expect(author(viewed).getAttribute('style')).not.toContain('--mantine-color-dimmed');
    // The other versions, on the card's own background, stay dimmed.
    expect(author(current).getAttribute('style')).toContain('--mantine-color-dimmed');
  });
});

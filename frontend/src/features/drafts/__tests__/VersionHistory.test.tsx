import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { DraftVersionInfo } from '../../../api/drafts';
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

describe('VersionHistory', () => {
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

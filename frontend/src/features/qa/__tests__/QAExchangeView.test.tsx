import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { QAExchange } from '../../../api/qa';
import { makeMe } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { splitTrailingWhitespace } from '../citations';
import { QAExchangeView } from '../QAExchangeView';
import { CASE_ID, handoverCitation, LAWYER, priceCitation } from './fixtures';

/** The demo provider's answer shape: every quote block ends with a paragraph break. */
const exchange: QAExchange = {
  id: 'e0000009-0000-4000-8000-000000000009',
  question: 'Mikor történt a műszaki átadás-átvétel?',
  answer: {
    blocks: [
      { text: 'A kérdéshez a következő szöveghelyek kapcsolódnak:\n\n', citations: [] },
      { text: 'Jegyzőkönyv: „A műszaki átadás-átvétel 2026. július 14-én kezdődött.”\n\n', citations: [handoverCitation] },
      { text: 'Szerződés: „A vállalkozói díj nettó 48 500 000 Ft.”\n\n', citations: [priceCitation] },
      { text: 'A válasz demó módban, kulcsszavas egyezéssel készült.', citations: [] },
    ],
    context_info: { included_passages: 12, total_passages: 12, truncated: false, estimated_tokens: 4000 },
  },
  has_uncited_content: false,
  created_at: '2026-10-17T10:00:00Z',
  created_by: LAWYER,
  model: 'demo-offline',
};

describe('QAExchangeView – citation chips', () => {
  it('puts each chip right after its quote, before the paragraph break', () => {
    renderWithProviders(<QAExchangeView exchange={exchange} caseId={CASE_ID} />, { me: makeMe() });
    const text = screen.getByTestId('qa-answer-text');
    const chips = within(text).getAllByTestId('citation-chip');
    expect(chips).toHaveLength(2);
    for (const [index, quote] of ['július 14-én kezdődött.”', '48 500 000 Ft.”'].entries()) {
      const chip = chips[index]!;
      // the text right before the chip is the quote it supports, without the trailing break ...
      expect(chip.previousSibling?.textContent?.endsWith(quote)).toBe(true);
      // ... and the paragraph break follows the chip
      expect(chip.nextSibling?.textContent).toBe('\n\n');
    }
    expect(chips[0]).toHaveTextContent('1');
    expect(chips[1]).toHaveTextContent('2');
    // the closing disclaimer carries no chip
    expect(text.lastChild?.textContent).toBe('A válasz demó módban, kulcsszavas egyezéssel készült.');
  });

  it('splits only the trailing whitespace off a block', () => {
    expect(splitTrailingWhitespace('Idézet.\n\n')).toEqual({ body: 'Idézet.', trailing: '\n\n' });
    expect(splitTrailingWhitespace('A  b\n c')).toEqual({ body: 'A  b\n c', trailing: '' });
    expect(splitTrailingWhitespace(' \n')).toEqual({ body: '', trailing: ' \n' });
  });
});

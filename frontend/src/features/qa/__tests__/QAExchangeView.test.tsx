import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { QAExchange } from '../../../api/qa';
import { installFetchMock } from '../../../test/fetchMock';
import { makeChunk, makeMe } from '../../../test/fixtures';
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
    context_info: { included_passages: 12, total_passages: 12, truncated: false, estimated_tokens: 4000, excluded_duplicates: 0 },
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

describe('QAExchangeView – the context of the answer', () => {
  it('says how many possible duplicates the answer left out, and nothing when there were none', () => {
    const { unmount } = renderWithProviders(<QAExchangeView exchange={exchange} caseId={CASE_ID} />, { me: makeMe() });
    expect(screen.queryByTestId('qa-duplicates-left-out')).not.toBeInTheDocument();
    unmount();
    const withCopies: QAExchange = {
      ...exchange,
      answer: { ...exchange.answer, context_info: { ...exchange.answer.context_info!, excluded_duplicates: 2 } },
    };
    renderWithProviders(<QAExchangeView exchange={withCopies} caseId={CASE_ID} />, { me: makeMe() });
    expect(screen.getByTestId('qa-duplicates-left-out')).toHaveTextContent(
      'Lehetséges másolatként kihagyott dokumentumok: 2',
    );
    expect(screen.queryByTestId('qa-truncated')).not.toBeInTheDocument();
  });
});

describe('QAExchangeView – the quote in the source drawer', () => {
  // A block-level citation, as the demo provider and the Claude API return it: cited_text is the whole passage.
  const passage =
    '4. A Vállalkozó a munkát 2026. július 14-én átadta. A Megrendelő a Munkát a mai napon hiánypótlással átveszi.\n' +
    '5. A felek egyéb észrevételt nem tettek.';
  const wholeCitation = { ...handoverCitation, cited_text: passage };
  const quoting: QAExchange = {
    ...exchange,
    answer: {
      ...exchange.answer,
      blocks: [
        {
          text: 'Jegyzőkönyv, ¶ 1–6: „A Megrendelő a Munkát a mai napon hiánypótlással átveszi.”\n\n',
          citations: [wholeCitation],
        },
      ],
    },
  };

  it('shows and highlights only the sentence the answer quotes, not the whole passage', async () => {
    installFetchMock().on(
      'GET',
      `/api/chunks/${handoverCitation.chunk_id}`,
      makeChunk({ id: handoverCitation.chunk_id, document_id: handoverCitation.document_id, text: passage }),
    );
    const { user } = renderWithProviders(<QAExchangeView exchange={quoting} caseId={CASE_ID} />, { me: makeMe() });
    await user.click(screen.getByRole('button', { name: /^1\. forrás megnyitása: / }));
    const text = await screen.findByTestId('passage-text');
    const marks = text.querySelectorAll('mark');
    expect(marks).toHaveLength(1);
    expect(marks[0]).toHaveTextContent('A Megrendelő a Munkát a mai napon hiánypótlással átveszi.');
    expect(screen.getByText('A Megrendelő a Munkát a mai napon hiánypótlással átveszi.', { selector: 'blockquote *, blockquote' })).toBeInTheDocument();
    expect(screen.queryByTestId('whole-passage')).not.toBeInTheDocument();
  });

  it('says that the whole passage is cited when the answer quotes nothing from it', async () => {
    installFetchMock().on(
      'GET',
      `/api/chunks/${handoverCitation.chunk_id}`,
      makeChunk({ id: handoverCitation.chunk_id, document_id: handoverCitation.document_id, text: passage }),
    );
    const paraphrase: QAExchange = {
      ...quoting,
      answer: { ...quoting.answer, blocks: [{ text: 'A munkát július 14-én átvették.', citations: [wholeCitation] }] },
    };
    const { user } = renderWithProviders(<QAExchangeView exchange={paraphrase} caseId={CASE_ID} />, { me: makeMe() });
    await user.click(screen.getByRole('button', { name: /^1\. forrás megnyitása: / }));
    const text = await screen.findByTestId('passage-text');
    expect(text.querySelectorAll('mark')).toHaveLength(0);
    expect(text.textContent).toBe(passage);
    expect(screen.getByTestId('whole-passage')).toHaveTextContent('A hivatkozás a teljes szakaszra vonatkozik.');
    expect(screen.queryByText('Hivatkozott idézet')).not.toBeInTheDocument(); // the passage is not repeated
  });
});

import { describe, expect, it } from 'vitest';
import { isUncitedBlock, numberCitations } from '../citations';
import { normalizeExchange, normalizeExchangeList } from '../normalize';
import { feeExchange, handoverCitation, handoverExchange, priceCitation, remarksCitation } from './fixtures';

describe('numberCitations', () => {
  it('numbers sources in order of first appearance and reuses numbers for repeated sources', () => {
    const numbered = numberCitations([
      { text: 'A', citations: [handoverCitation, priceCitation] },
      { text: 'B', citations: [priceCitation, priceCitation, remarksCitation] },
      { text: 'C', citations: [] },
    ]);
    expect(numbered.blocks.map((block) => block.citations.map((c) => c.number))).toEqual([[1, 2], [2, 3], []]);
    expect(numbered.sources.map((source) => source.citation.chunk_id)).toEqual([
      handoverCitation.chunk_id,
      priceCitation.chunk_id,
      remarksCitation.chunk_id,
    ]);
  });

  it('treats a different quote from the same passage as a separate source', () => {
    const other = { ...priceCitation, cited_text: 'Az átalánydíj tartalmazza a szükséges anyagokat.' };
    expect(numberCitations([{ text: 'A', citations: [priceCitation, other] }]).sources).toHaveLength(2);
  });

  it('flags only non-blank blocks without citations', () => {
    const { blocks } = numberCitations(feeExchange.answer.blocks);
    expect(blocks.map(isUncitedBlock)).toEqual([false, false, true]);
    expect(isUncitedBlock({ text: '   ', citations: [] })).toBe(false);
  });
});

describe('Q&A normalisation', () => {
  it('keeps well-formed exchanges', () => {
    expect(normalizeExchange(handoverExchange)).toEqual(handoverExchange);
  });

  it('degrades malformed answers and citations', () => {
    const exchange = normalizeExchange({
      id: 'x',
      question: 7,
      answer: { blocks: [{ text: 'szöveg', citations: [{ chunk_id: 5, page_no: -1 }, 'bad'] }, 'bad'] },
      has_uncited_content: 'true',
      created_by: { full_name: 'no id' },
    });
    expect(exchange).toMatchObject({
      question: '7',
      has_uncited_content: false,
      created_by: null,
      model: null,
    });
    expect(exchange?.answer.blocks).toHaveLength(1);
    // An unusable chunk id becomes '' → rendered as the shared, non-clickable "unknown source" chip.
    expect(exchange?.answer.blocks[0]?.citations[0]).toMatchObject({ chunk_id: '', page_no: 0, filename: '' });
  });

  it('accepts a plain-string answer and paginated lists, dropping entries without id', () => {
    expect(normalizeExchange({ id: 'y', answer: 'Csak szöveg.' })?.answer.blocks).toEqual([
      { text: 'Csak szöveg.', citations: [] },
    ]);
    expect(normalizeExchangeList({ items: [handoverExchange, { question: 'no id' }], total: 2 })).toHaveLength(1);
    expect(normalizeExchangeList('nope')).toEqual([]);
  });
});

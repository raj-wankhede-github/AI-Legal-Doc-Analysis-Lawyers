import { describe, expect, it } from 'vitest';
import { answerPlainText, answerQuote, isUncitedBlock, numberCitations } from '../citations';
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

describe('answerPlainText', () => {
  it('puts the citation numbers where the chips stand, before the trailing whitespace', () => {
    const numbered = numberCitations([
      { text: 'A díj 48 500 000 Ft.\n\n', citations: [priceCitation] },
      { text: 'Az átadás július 14-én volt', citations: [handoverCitation, remarksCitation] },
      { text: ', észrevétel nélkül. ', citations: [remarksCitation] },
      { text: 'Forrás nélküli mondat.  ', citations: [] },
    ]);
    expect(answerPlainText(numbered)).toBe(
      'A díj 48 500 000 Ft.[1]\n\nAz átadás július 14-én volt[2][3], észrevétel nélkül.[3] Forrás nélküli mondat.',
    );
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

describe('answerQuote', () => {
  const passage =
    '4. A Vállalkozó a munkát 2026. július 14-én átadta. A Megrendelő a Munkát a mai napon hiánypótlással átveszi.\n' +
    '5. A felek egyéb észrevételt nem tettek.';

  it('returns the sentence of the passage that the answer block quotes', () => {
    expect(answerQuote('Jegyzőkönyv, 1. oldal: „A Megrendelő a Munkát a mai napon hiánypótlással átveszi.”', passage)).toBe(
      'A Megrendelő a Munkát a mai napon hiánypótlással átveszi.',
    );
    expect(answerQuote('Minutes, Page 1: “A felek egyéb észrevételt nem tettek.”', passage)).toBe(
      'A felek egyéb észrevételt nem tettek.',
    );
  });

  it('takes the longest quotation found in the passage and accepts an abridged one', () => {
    const block = '"A Vállalkozó" said: „A Vállalkozó a munkát 2026. július 14-én átadta.” and „nem szerepel”';
    expect(answerQuote(block, passage)).toBe('A Vállalkozó a munkát 2026. július 14-én átadta.');
    expect(answerQuote('„A Megrendelő a Munkát a mai napon …”', passage)).toBe('A Megrendelő a Munkát a mai napon …');
  });

  it('returns null without a quotation from the passage', () => {
    expect(answerQuote('A műszaki átadás-átvétel július 14-én történt.', passage)).toBeNull();
    expect(answerQuote('„Ez a mondat nincs a szakaszban.”', passage)).toBeNull();
    expect(answerQuote('„rövid”', passage)).toBeNull(); // too short to point at one place
  });
});

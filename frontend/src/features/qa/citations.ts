/** Numbering of Q&A citations ([1], [2], …) across one answer, and the quote each one supports. */
import type { QAAnswerBlock } from '../../api/qa';
import type { Citation } from '../../api/types';
import { findQuoteRanges, MIN_FRAGMENT_LENGTH, normalizeForMatch } from '../../components/highlight';

export interface NumberedCitation {
  number: number;
  citation: Citation;
}

export interface NumberedBlock {
  text: string;
  citations: NumberedCitation[];
}

export interface NumberedAnswer {
  blocks: NumberedBlock[];
  /** Distinct sources in order of first appearance. */
  sources: NumberedCitation[];
}

function citationKey(citation: Citation): string {
  return `${citation.chunk_id}\u0000${citation.cited_text}`;
}

/**
 * Assigns footnote numbers in order of first appearance. The same passage + quote cited twice
 * keeps its number; a block never shows the same number twice.
 */
export function numberCitations(blocks: readonly QAAnswerBlock[]): NumberedAnswer {
  const numbers = new Map<string, number>();
  const sources: NumberedCitation[] = [];
  const numbered = blocks.map((block) => {
    const seenInBlock = new Set<number>();
    const citations: NumberedCitation[] = [];
    for (const citation of block.citations) {
      const key = citationKey(citation);
      let number = numbers.get(key);
      if (number === undefined) {
        number = sources.length + 1;
        numbers.set(key, number);
        sources.push({ number, citation });
      }
      if (!seenInBlock.has(number)) {
        seenInBlock.add(number);
        citations.push({ number, citation });
      }
    }
    return { text: block.text, citations };
  });
  return { blocks: numbered, sources };
}

/** A block whose text should be flagged as not backed by a citation. */
export function isUncitedBlock(block: NumberedBlock): boolean {
  return block.citations.length === 0 && block.text.trim() !== '';
}

/**
 * A block's text without its trailing whitespace, and that whitespace: the citation chips go
 * between the two, so a chip stays on the line of the sentence it supports even when the block
 * ends with a paragraph break (rendered with `pre-wrap`).
 */
export function splitTrailingWhitespace(text: string): { body: string; trailing: string } {
  const body = text.trimEnd();
  return { body, trailing: text.slice(body.length) };
}

/**
 * The answer as plain text for the clipboard: each block's text with its citation numbers ("[1][2]") where the
 * screen shows its chips, between the text and its trailing whitespace.
 */
export function answerPlainText(answer: NumberedAnswer): string {
  return answer.blocks
    .map((block) => {
      const { body, trailing } = splitTrailingWhitespace(block.text);
      return `${body}${block.citations.map(({ number }) => `[${number}]`).join('')}${trailing}`;
    })
    .join('')
    .trim();
}

/** A quotation in answer text: „…” (Hungarian), “…”, "…" or «…». */
const QUOTATION = /[„“"«]([^„“”"«»]+)[”“"»]/gu;

/**
 * The words of the passage that the answer block quotes, for the source drawer. Q&A citations are
 * block-level (`cited_text` is the whole passage, as with the Claude API's `content_block_location`
 * citations), so the drawer would highlight all of it; the answer usually quotes one sentence of it.
 * Returns the longest quotation of `blockText` that is found in `citedText` (the same matching as the
 * drawer's highlight), or `null` when the block quotes nothing from the passage.
 */
export function answerQuote(blockText: string, citedText: string): string | null {
  let best: string | null = null;
  for (const match of blockText.matchAll(QUOTATION)) {
    const quotation = match[1]?.trim() ?? '';
    if (normalizeForMatch(quotation).length < MIN_FRAGMENT_LENGTH) continue;
    if (findQuoteRanges(citedText, quotation).length === 0) continue;
    if (best === null || quotation.length > best.length) best = quotation;
  }
  return best;
}

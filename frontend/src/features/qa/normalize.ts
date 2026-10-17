/**
 * Defensive parsing of Q&A responses. Answers are AI output with server-resolved citations:
 * strings stay strings (rendered as text nodes only), malformed parts degrade to empty values.
 */
import type { QAAnswer, QAAnswerBlock, QAExchange } from '../../api/qa';
import type { Citation } from '../../api/types';
import {
  asId,
  asListPayload,
  asNullableString,
  asPositiveInt,
  asRecord,
  asRecords,
  asString,
  asUserRef,
  parseContextInfo,
  type JsonRecord,
} from '../analysis/normalize';

export function parseCitation(record: JsonRecord): Citation {
  return {
    // An empty chunk id renders as the shared "unknown source" chip (not clickable).
    chunk_id: asId(record['chunk_id']) ?? '',
    document_id: asId(record['document_id']) ?? '',
    filename: asString(record['filename']),
    page_no: asPositiveInt(record['page_no']) ?? 0,
    label: asString(record['label']),
    cited_text: asString(record['cited_text']),
  };
}

function parseAnswer(answer: unknown): QAAnswer {
  if (typeof answer === 'string') {
    return { blocks: answer ? [{ text: answer, citations: [] }] : [], context_info: null };
  }
  const record = asRecord(answer);
  const blocks: QAAnswerBlock[] = asRecords(record?.['blocks']).map((block) => ({
    text: asString(block['text']),
    citations: asRecords(block['citations']).map(parseCitation),
  }));
  return { blocks, context_info: parseContextInfo(record?.['context_info']) };
}

export function normalizeExchange(value: unknown): QAExchange | null {
  const record = asRecord(value);
  if (!record) return null;
  const id = asId(record['id']);
  if (!id) return null;
  return {
    id,
    question: asString(record['question']),
    answer: parseAnswer(record['answer']),
    has_uncited_content: record['has_uncited_content'] === true,
    created_at: asString(record['created_at']),
    created_by: asUserRef(record['created_by']),
    model: asNullableString(record['model']),
  };
}

/** History list as returned by the API (newest first). */
export function normalizeExchangeList(value: unknown): QAExchange[] {
  return asListPayload(value)
    .map(normalizeExchange)
    .filter((exchange): exchange is QAExchange => exchange !== null);
}

export function normalizeExchangeOrThrow(value: unknown): QAExchange {
  const exchange = normalizeExchange(value);
  if (!exchange) throw new Error('Malformed Q&A response');
  return exchange;
}

/** Test data for the documents feature (based on the synthetic samples in `samples/`). */
import type { CaseDocument, DocumentDetail, DocumentPageText } from '../../../api/documents';
import { makeMe } from '../../../test/fixtures';

export const DOC_CASE_ID = 'c0ffee00-0000-4000-8000-000000000001';
export const DOCUMENT_ID = 'd0c00000-0000-4000-8000-000000000001';

export function makeDocument(overrides: Partial<CaseDocument> = {}): CaseDocument {
  const me = makeMe();
  return {
    id: DOCUMENT_ID,
    case_id: DOC_CASE_ID,
    filename: '01_vallalkozasi_szerzodes.pdf',
    mime_type: 'application/pdf',
    size_bytes: 182_344,
    status: 'ready',
    error_code: null,
    warnings: [],
    page_count: 4,
    ocr_used: false,
    created_at: '2026-09-02T09:15:00Z',
    processed_at: '2026-09-02T09:15:20Z',
    uploaded_by: { id: me.id, full_name: me.full_name, email: me.email },
    content_language: 'hu',
    detected_language: 'hu',
    ...overrides,
  };
}

export function makeDocumentDetail(overrides: Partial<DocumentDetail> = {}): DocumentDetail {
  return {
    ...makeDocument(),
    page_count: 2,
    pages: [
      { page_no: 1, label: '1. oldal', method: 'text', ocr_confidence: null, char_count: 120 },
      { page_no: 2, label: '2. oldal', method: 'ocr', ocr_confidence: 54.4, char_count: 98 },
    ],
    ...overrides,
  };
}

export const PAGE_ONE_TEXT = '1. A Felek megállapodnak.\n\n2. A Vállalkozó elvégzi a munkát.';
export const PAGE_TWO_TEXT = '4.2. A vállalkozói díj nettó 48 500 000 Ft.\n\n4.3. Késedelmes fizetés esetén kamat jár.';
const ONE_SPLIT = PAGE_ONE_TEXT.indexOf('\n\n');
const TWO_SPLIT = PAGE_TWO_TEXT.indexOf('\n\n');

export function makePage(pageNo: 1 | 2, overrides: Partial<DocumentPageText> = {}): DocumentPageText {
  if (pageNo === 1) {
    return {
      page_no: 1,
      label: '1. oldal',
      method: 'text',
      ocr_confidence: null,
      text: PAGE_ONE_TEXT,
      chunks: [
        { id: 'ch-1a', chunk_index: 0, char_start: 0, char_end: ONE_SPLIT },
        { id: 'ch-1b', chunk_index: 1, char_start: ONE_SPLIT + 2, char_end: PAGE_ONE_TEXT.length },
      ],
      ...overrides,
    };
  }
  return {
    page_no: 2,
    label: '2. oldal',
    method: 'ocr',
    ocr_confidence: 54.4,
    text: PAGE_TWO_TEXT,
    chunks: [
      { id: 'ch-2a', chunk_index: 2, char_start: 0, char_end: TWO_SPLIT },
      { id: 'ch-2b', chunk_index: 3, char_start: TWO_SPLIT + 2, char_end: PAGE_TWO_TEXT.length },
    ],
    ...overrides,
  };
}

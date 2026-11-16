/** Q&A fixtures for the sample case (spec §5 `QAExchange`, citations resolved to chunks). */
import type { QAExchange } from '../../../api/qa';
import type { Citation, UserRef } from '../../../api/types';

export const CASE_ID = '0b9f6a52-5c1e-4d0e-9a51-7c3f2b8e1a01';

export const LAWYER: UserRef = {
  id: '11111111-1111-4111-8111-111111111111',
  full_name: 'Dr. Szabó Péter',
  email: 'lawyer@kovacs-tarsai.hu',
};

export const handoverCitation: Citation = {
  chunk_id: 'c1000000-0000-4000-8000-000000000001',
  document_id: 'd0000002-0000-4000-8000-000000000002',
  filename: '02_atadas_atveteli_jegyzokonyv.docx',
  page_no: 1,
  label: '¶ 1–6',
  cited_text: 'A műszaki átadás-átvételi eljárás 2026. július 14-én 10:00 órakor kezdődött.',
};

export const remarksCitation: Citation = {
  chunk_id: 'c1000000-0000-4000-8000-000000000002',
  document_id: 'd0000002-0000-4000-8000-000000000002',
  filename: '02_atadas_atveteli_jegyzokonyv.docx',
  page_no: 2,
  label: '¶ 7–12',
  cited_text: 'A Felek egyéb észrevételt nem tettek.',
};

export const priceCitation: Citation = {
  chunk_id: 'c1000000-0000-4000-8000-000000000003',
  document_id: 'd0000001-0000-4000-8000-000000000001',
  filename: '01_vallalkozasi_szerzodes.pdf',
  page_no: 2,
  label: '2. oldal',
  cited_text: 'A vállalkozói díj nettó 48 500 000 Ft, azaz negyvennyolcmillió-ötszázezer forint.',
};

/** Fully cited answer with two distinct sources. */
export const handoverExchange: QAExchange = {
  id: 'e0000001-0000-4000-8000-000000000001',
  question: 'Mikor történt a műszaki átadás-átvétel?',
  answer: {
    blocks: [
      { text: 'A műszaki átadás-átvétel 2026. július 14-én történt', citations: [handoverCitation] },
      { text: '; a jegyzőkönyv szerint a felek egyéb észrevételt nem tettek.', citations: [remarksCitation] },
    ],
    context_info: {
      included_passages: 38,
      total_passages: 38,
      truncated: false,
      estimated_tokens: 21450,
      excluded_duplicates: 0,
    },
  },
  has_uncited_content: false,
  created_at: '2026-10-17T10:00:00Z',
  created_by: LAWYER,
  model: 'claude-opus-5-5',
};

/** Answer citing the same source twice and containing an uncited factual sentence. */
export const feeExchange: QAExchange = {
  id: 'e0000002-0000-4000-8000-000000000002',
  question: 'Mekkora a vállalkozói díj, és mikor volt esedékes a végszámla?',
  answer: {
    blocks: [
      { text: 'A vállalkozói díj nettó 48 500 000 Ft', citations: [priceCitation] },
      { text: ', amely átalánydíjnak minősül.', citations: [priceCitation] },
      { text: ' A végszámla fizetési határideje 2026. augusztus 14. volt.', citations: [] },
    ],
    context_info: {
      included_passages: 140,
      total_passages: 400,
      truncated: true,
      estimated_tokens: 149800,
      excluded_duplicates: 0,
    },
  },
  has_uncited_content: true,
  created_at: '2026-10-17T11:00:00Z',
  created_by: LAWYER,
  model: 'claude-opus-5-5',
};

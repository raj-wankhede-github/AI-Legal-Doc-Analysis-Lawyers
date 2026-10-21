/** Test data factories mirroring the backend seed (spec §10). */
import type { ChunkDetail, Me, MeFirm, Meta, Taxonomy } from '../api/types';

/** The demo firm: Hungarian legal profile (drafts in Hungarian only, documents in Hungarian or English). */
export function makeFirm(overrides: Partial<MeFirm> = {}): MeFirm {
  return {
    id: '22222222-2222-4222-8222-222222222222',
    name: 'Kovács & Társai Ügyvédi Iroda',
    mfa_required: false,
    legal_profile: 'hu',
    default_content_language: 'hu',
    document_languages: ['hu', 'en'],
    output_languages: ['hu'],
    ...overrides,
  };
}

/** A firm with the India legal profile (English, Hindi and Marathi content; English by default). */
export function makeIndiaFirm(overrides: Partial<MeFirm> = {}): MeFirm {
  return makeFirm({
    id: '22222222-2222-4222-8222-2222222222a1',
    name: 'Example Legal LLP',
    legal_profile: 'in',
    default_content_language: 'en',
    document_languages: ['en', 'hi', 'mr'],
    output_languages: ['en', 'hi', 'mr'],
    ...overrides,
  });
}

export function makeMe(overrides: Partial<Me> = {}): Me {
  return {
    id: '11111111-1111-4111-8111-111111111111',
    email: 'lawyer@kovacs-tarsai.hu',
    full_name: 'Dr. Szabó Péter',
    role: 'lawyer',
    locale: 'hu',
    mfa_enabled: false,
    mfa_verified: false,
    mfa_enrollment_required: false,
    firm: makeFirm(),
    ...overrides,
  };
}

export function makeAdmin(overrides: Partial<Me> = {}): Me {
  return makeMe({
    id: '33333333-3333-4333-8333-333333333333',
    email: 'admin@kovacs-tarsai.hu',
    full_name: 'Dr. Kovács Anna',
    role: 'admin',
    ...overrides,
  });
}

/** A user who passed the password step but still has to enter the TOTP code. */
export function makeMfaPendingMe(overrides: Partial<Me> = {}): Me {
  return makeMe({ mfa_enabled: true, mfa_verified: false, ...overrides });
}

export function makeMeta(overrides: Partial<Meta> = {}): Meta {
  return {
    version: '0.1.0',
    llm_provider: 'demo',
    model: 'claude-opus-5-5',
    demo_mode: true,
    ocr_engine: 'tesseract',
    ...overrides,
  };
}

export function makeTaxonomy(): Taxonomy {
  return {
    case_types: [
      { key: 'polgari', label_hu: 'Polgári jog', label_en: 'Civil law' },
      { key: 'munkajog', label_hu: 'Munkajog', label_en: 'Employment law' },
    ],
    procedural_stages: [
      { key: 'peren_kivuli', label_hu: 'Peren kívüli szakasz', label_en: 'Pre-litigation' },
      { key: 'elsofoku', label_hu: 'Elsőfokú eljárás', label_en: 'First instance' },
    ],
    objectives: [{ key: 'keresetlevel', label_hu: 'Keresetlevél', label_en: 'Statement of claim' }],
  };
}

export function makeChunk(overrides: Partial<ChunkDetail> = {}): ChunkDetail {
  return {
    id: '44444444-4444-4444-8444-444444444444',
    document_id: '55555555-5555-4555-8555-555555555555',
    filename: 'vallalkozasi_szerzodes.pdf',
    page_no: 3,
    label: '3. oldal',
    text:
      '4.2. A Megrendelő köteles a vállalkozói díjat a teljesítésigazolás kézhezvételétől számított 30 napon belül megfizetni.\n' +
      '4.3. Késedelmes fizetés esetén a Megrendelő a Ptk. 6:155. §-a szerinti késedelmi kamatot fizet.',
    char_start: 0,
    char_end: 240,
    ...overrides,
  };
}

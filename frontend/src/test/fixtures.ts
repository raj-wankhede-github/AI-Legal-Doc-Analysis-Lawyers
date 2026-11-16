/** Test data factories mirroring the backend seed (spec §10). */
import type { BrowserAccount, BrowserAccounts, ChunkDetail, Me, MeFirm, Meta, Taxonomy } from '../api/types';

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
    ocr_vision_fallback: true,
    ai_available: true,
    hearing_reminder_times: null,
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
    ocr_vision_fallback: false,
    hearing_reminder_times: { timezone: 'Asia/Kolkata', evening_hour: 18, morning_enabled: true, morning_hour: 8 },
    ...overrides,
  });
}

/**
 * Sentences of the fictional Indian sample case (`samples/source/in/case_facts_in.py`): the English
 * legal notice (01), the Hindi goods receipt (02, sentences end with the danda) and the Marathi reply
 * (04, sentences end with a full stop; Devanagari digits as written).
 */
export const IN_SAMPLE_TEXT = {
  en: 'The said cheque was returned unpaid on 14.08.2026 with the remark "Funds Insufficient".',
  hi: 'सारा माल अच्छी हालत में प्राप्त हुआ है और किसी भी सामान में कोई कमी या खराबी नहीं पाई गई।',
  mr: 'धनादेश क्रमांक ००४५१२ हा माझ्या अशिलांनी जुलै २०२६ मध्ये केवळ सुरक्षा म्हणून कोरा व सही करून दिला होता.',
} as const;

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
    // `null`: the Hungarian firm keeps no hearing diary, so there are no hearing reminders to choose.
    hearing_reminders: null,
    hearing_reminders_morning: null,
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

/**
 * A user of the India-profile firm, the second account of a browser in the switch-account tests (Hungarian
 * interface language, like the other fixtures, so a switch does not change the language of the assertions).
 */
export function makeIndiaMe(overrides: Partial<Me> = {}): Me {
  return makeMe({
    id: '44444444-4444-4444-8444-444444444444',
    email: 'advocate@example-legal.in',
    full_name: 'Adv. Example Advocate',
    hearing_reminders: true,
    hearing_reminders_morning: true,
    firm: makeIndiaFirm(),
    ...overrides,
  });
}

/** `me` as one entry of `GET /api/auth/accounts` (a background account unless `active` is given). */
export function makeBrowserAccount(me: Me, overrides: Partial<BrowserAccount> = {}): BrowserAccount {
  return {
    session_id: `5e55${me.id.slice(4)}`,
    user_id: me.id,
    full_name: me.full_name,
    email: me.email,
    role: me.role,
    firm: { id: me.firm.id, name: me.firm.name, legal_profile: me.firm.legal_profile },
    active: false,
    mfa_pending: false,
    ...overrides,
  };
}

/** `GET /api/auth/accounts`: the active account first, then the background ones. */
export function makeBrowserAccounts(accounts: BrowserAccount[], maxAccounts = 3): BrowserAccounts {
  return { accounts, max_accounts: maxAccounts };
}

export function makeMeta(overrides: Partial<Meta> = {}): Meta {
  return {
    version: '0.1.0',
    llm_provider: 'demo',
    model: 'claude-opus-5-5',
    demo_mode: true,
    ocr_engine: 'tesseract',
    max_upload_mb: 25,
    ocr_content_languages: ['hu', 'en', 'hi', 'mr'],
    // The deployment default (VERDICTUM_OCR_VISION_FALLBACK=false); the demo provider simulates vision since FU-30.
    ocr_vision_fallback: false,
    // VERDICTUM_USD_INR_RATE default of the server.
    usd_inr_rate: 95.95,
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

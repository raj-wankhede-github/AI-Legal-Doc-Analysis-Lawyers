/** Test data for the administration console (shapes of `backend/verdictum/schemas/admin.py`). */
import type {
  AdminInvitation,
  AdminJob,
  AdminTaxonomyItem,
  AdminUser,
  AiFeatureSettings,
  AiModelSettings,
  AuditEntry,
  FirmSettings,
  UsageReport,
} from '../../../api/admin';

export const ADMIN_ID = '33333333-3333-4333-8333-333333333333';
export const LAWYER_ID = '11111111-1111-4111-8111-111111111111';
export const ASSISTANT_ID = '44444444-4444-4444-8444-444444444441';

export function makeAdminUser(overrides: Partial<AdminUser> = {}): AdminUser {
  return {
    id: ADMIN_ID,
    email: 'admin@kovacs-tarsai.hu',
    full_name: 'Dr. Kovács Anna',
    role: 'admin',
    locale: 'hu',
    is_active: true,
    mfa_enabled: true,
    locked_until: null,
    failed_login_count: 0,
    active_sessions: 1,
    last_login_at: '2026-10-16T08:15:00Z',
    created_at: '2026-01-10T09:00:00Z',
    ...overrides,
  };
}

export function makeUsers(): AdminUser[] {
  return [
    makeAdminUser(),
    makeAdminUser({
      id: LAWYER_ID,
      email: 'lawyer@kovacs-tarsai.hu',
      full_name: 'Dr. Szabó Péter',
      role: 'lawyer',
      mfa_enabled: false,
      active_sessions: 2,
    }),
    makeAdminUser({
      id: ASSISTANT_ID,
      email: 'assistant@kovacs-tarsai.hu',
      full_name: 'Nagy Eszter',
      role: 'assistant',
      mfa_enabled: false,
      is_active: false,
      active_sessions: 0,
      last_login_at: null,
    }),
  ];
}

export function makeInvitation(overrides: Partial<AdminInvitation> = {}): AdminInvitation {
  return {
    id: '55555555-5555-4555-8555-555555555501',
    email: 'uj.kollega@kovacs-tarsai.hu',
    role: 'lawyer',
    expires_at: '2026-10-20T10:00:00Z',
    created_at: '2026-10-17T10:00:00Z',
    invited_by: { id: ADMIN_ID, full_name: 'Dr. Kovács Anna', email: 'admin@kovacs-tarsai.hu' },
    ...overrides,
  };
}

export function makeSettings(overrides: Partial<FirmSettings> = {}): FirmSettings {
  return {
    name: 'Kovács & Társai Ügyvédi Iroda',
    mfa_required: false,
    monthly_ai_budget_usd: 100,
    legal_profile: 'hu',
    default_content_language: 'hu',
    ocr_vision_fallback: true,
    ...overrides,
  };
}

export const CASE_ID = '66666666-6666-4666-8666-666666666601';

const ALL_EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max'];
const DEFAULT_EFFORTS = { analysis: 'high', draft: 'high', revise: 'high', qa: 'medium', ocr: 'low' } as const;
const DEFAULT_CAPS = { analysis: 32_000, draft: 16_000, revise: 16_000, qa: 16_000, ocr: 16_000 } as const;

/** `GET /api/admin/ai-settings` of a demo deployment without firm overrides; `features` replaces single rows. */
export function makeAiSettings(
  overrides: Partial<Omit<AiModelSettings, 'features'>> & { features?: Partial<AiFeatureSettings>[] } = {},
): AiModelSettings {
  const { features = [], ...rest } = overrides;
  return {
    llm_provider: 'demo',
    features: (Object.keys(DEFAULT_EFFORTS) as (keyof typeof DEFAULT_EFFORTS)[]).map((feature) => {
      const fallback = { model: 'claude-opus-5-5', effort: DEFAULT_EFFORTS[feature] };
      const row = features.find((item) => item.feature === feature) ?? {};
      return {
        feature,
        override: null,
        default: fallback,
        effective: fallback,
        server_fallback: false,
        max_output_tokens: DEFAULT_CAPS[feature],
        ...row,
      };
    }),
    // The demo provider has no server-side fallback, so no model has one in this deployment.
    models: [
      { model: 'claude-opus-5-5', efforts: ALL_EFFORTS, server_fallback: false },
      { model: 'claude-sonnet-5-5', efforts: ALL_EFFORTS, server_fallback: false },
      { model: 'claude-haiku-5-5', efforts: ALL_EFFORTS, server_fallback: false },
    ],
    // Batch drafting: off, available (the demo provider simulates batches), e-mail not configured.
    batch_drafting: {
      enabled: false,
      available: true,
      unavailable_reason: null,
      poll_seconds: 60,
      email_enabled: false,
    },
    ...rest,
  };
}

export function makeUsageReport(overrides: Partial<UsageReport> = {}): UsageReport {
  return {
    period: { from: '2026-10-01', to: '2026-10-17', days: 17 },
    totals: {
      cost_usd: 12.3456,
      input_tokens: 1_234_567,
      output_tokens: 89_012,
      cache_read_input_tokens: 456_789,
      cache_creation_input_tokens: 12_000,
      runs: 42,
      errors: 3,
    },
    budget: { monthly_usd: 100, spent_this_month_usd: 50, remaining_usd: 50, exceeded: false },
    by_day: [
      { date: '2026-10-15', cost_usd: 4.5, runs: 15 },
      { date: '2026-10-16', cost_usd: 0, runs: 0 },
      { date: '2026-10-17', cost_usd: 7.8456, runs: 27 },
    ],
    by_user: [
      {
        user: { id: LAWYER_ID, full_name: 'Dr. Szabó Péter', email: 'lawyer@kovacs-tarsai.hu' },
        cost_usd: 10.1,
        runs: 30,
      },
      { user: null, cost_usd: 2.2456, runs: 12 },
    ],
    by_case: [
      { case: { id: CASE_ID, title: 'Építő-Mester Kft. kontra Lakóház Beruházó Zrt.' }, cost_usd: 11.0, runs: 38 },
      { case: null, cost_usd: 1.3456, runs: 4 },
    ],
    by_purpose: [
      { purpose: 'analysis.facts', cost_usd: 6.0, runs: 10 },
      { purpose: 'qa', cost_usd: 4.0, runs: 25 },
      { purpose: 'draft.generate', cost_usd: 2.3456, runs: 7 },
    ],
    by_feature: [
      { feature: 'analysis', runs: 10, truncated: 2 },
      { feature: 'draft', runs: 7, truncated: 0 },
      { feature: 'qa', runs: 25, truncated: 1 },
    ],
    recent: [
      {
        id: '77777777-7777-4777-8777-777777777701',
        purpose: 'analysis.facts',
        model: 'claude-opus-5-5',
        status: 'ok',
        cost_usd: 0.123456,
        input_tokens: 15_000,
        output_tokens: 2_000,
        cache_read_input_tokens: 12_000,
        latency_ms: 12_400,
        created_at: '2026-10-17T09:00:00Z',
        user: { id: LAWYER_ID, full_name: 'Dr. Szabó Péter', email: 'lawyer@kovacs-tarsai.hu' },
        case: { id: CASE_ID, title: 'Építő-Mester Kft. kontra Lakóház Beruházó Zrt.' },
        error_code: null,
      },
      {
        id: '77777777-7777-4777-8777-777777777702',
        purpose: 'qa',
        model: 'claude-opus-5-5',
        status: 'refusal',
        cost_usd: 0.000042,
        input_tokens: 800,
        output_tokens: 20,
        cache_read_input_tokens: 0,
        latency_ms: 850,
        created_at: '2026-10-17T08:00:00Z',
        user: null,
        case: null,
        error_code: 'ai_refused',
      },
    ],
    ...overrides,
  };
}

export function makeAuditEntry(overrides: Partial<AuditEntry> = {}): AuditEntry {
  return {
    id: '88888888-8888-4888-8888-888888888801',
    created_at: '2026-10-17T09:30:00Z',
    action: 'auth.login.success',
    actor: { id: ADMIN_ID, full_name: 'Dr. Kovács Anna', email: 'admin@kovacs-tarsai.hu' },
    target_type: 'user',
    target_id: ADMIN_ID,
    case_id: null,
    ip: '192.0.2.10',
    details: { method: 'password', note: '<script>alert(1)</script>' },
    ...overrides,
  };
}

export function makeJob(overrides: Partial<AdminJob> = {}): AdminJob {
  return {
    id: '99999999-9999-4999-8999-999999999901',
    kind: 'document.ingest',
    status: 'failed',
    attempts: 3,
    max_attempts: 3,
    last_error: 'pdf_encrypted: The PDF is encrypted',
    case_id: CASE_ID,
    run_after: '2026-10-17T09:00:00Z',
    created_at: '2026-10-17T08:59:00Z',
    finished_at: '2026-10-17T09:01:00Z',
    ...overrides,
  };
}

export function makeTaxonomyItems(): AdminTaxonomyItem[] {
  return [
    {
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa01',
      kind: 'case_type',
      key: 'polgari',
      label_hu: 'Polgári jog',
      label_en: 'Civil law',
      sort_order: 10,
      is_active: true,
    },
    {
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa02',
      kind: 'case_type',
      key: 'munkajog',
      label_hu: 'Munkajog',
      label_en: 'Employment law',
      sort_order: 20,
      is_active: false,
    },
    {
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa03',
      kind: 'procedural_stage',
      key: 'elsofoku',
      label_hu: 'Elsőfokú eljárás',
      label_en: 'First instance',
      sort_order: 10,
      is_active: true,
    },
    {
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa04',
      kind: 'objective',
      key: 'keresetlevel',
      label_hu: 'Keresetlevél',
      label_en: 'Statement of claim',
      sort_order: 10,
      is_active: true,
    },
  ];
}

/**
 * Categories of an India-profile firm (`legal_content/in_taxonomy.py`): the server mirrors the
 * English label into `label_hu`; Hindi and Marathi labels are optional.
 */
export function makeIndiaTaxonomyItems(): AdminTaxonomyItem[] {
  return [
    {
      id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbb11',
      kind: 'case_type',
      key: 'cheque_dishonour',
      label_hu: 'Cheque dishonour (NI Act s.138)',
      label_en: 'Cheque dishonour (NI Act s.138)',
      label_hi: 'चेक अनादरण (एनआई अधिनियम धारा 138)',
      label_mr: 'धनादेश अनादर (एनआय कायदा कलम 138)',
      sort_order: 10,
      is_active: true,
    },
    {
      id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbb12',
      kind: 'case_type',
      key: 'criminal',
      label_hu: 'Criminal',
      label_en: 'Criminal',
      label_hi: 'आपराधिक',
      label_mr: null,
      sort_order: 20,
      is_active: true,
    },
  ];
}

/** Collapses NBSP/narrow NBSP (Intl number formatting) into plain spaces for assertions. */
export function plain(text: string | null | undefined): string {
  return (text ?? '').replace(/[\u00a0\u202f]/g, ' ');
}

import { describe, expect, it } from 'vitest';
import { emptyResponse, installFetchMock } from '../../test/fetchMock';
import {
  cleanTemplateFilters,
  copyTemplateName,
  MAX_TEMPLATE_NAME,
  normalizeTemplate,
  templateKeys,
  templatesApi,
} from '../templates';

const TEMPLATE = {
  id: '77777777-7777-4777-8777-777777777701',
  name: 'Legal notice u/s 138 NI Act (Marathi)',
  description: null,
  case_type: 'cheque_dishonour',
  procedural_stage: 'pre_litigation',
  objective: null,
  language: 'mr',
  is_starter: true,
  is_active: true,
  version: 1,
  sections: [],
  updated_at: '2026-10-20T08:00:00Z',
};

describe('normalizeTemplate', () => {
  it("keeps the server's language and the starter flag", () => {
    expect(normalizeTemplate(TEMPLATE)).toMatchObject({ language: 'mr', is_starter: true });
    expect(normalizeTemplate({ ...TEMPLATE, language: 'hi', is_starter: false })).toMatchObject({
      language: 'hi',
      is_starter: false,
    });
    // Hungarian templates are unchanged.
    expect(normalizeTemplate({ ...TEMPLATE, language: 'hu', is_starter: false })?.language).toBe('hu');
  });

  it('never invents a language or a starter flag', () => {
    const { language: _language, is_starter: _starter, ...bare } = TEMPLATE;
    expect(normalizeTemplate(bare)).toMatchObject({ language: '', is_starter: false });
    expect(normalizeTemplate({ ...TEMPLATE, language: 42, is_starter: 'yes' })).toMatchObject({
      language: '',
      is_starter: false,
    });
  });

  it('keeps the draft count a firm admin gets, and null for anything else', () => {
    expect(normalizeTemplate({ ...TEMPLATE, draft_count: 0 })?.draft_count).toBe(0);
    expect(normalizeTemplate({ ...TEMPLATE, draft_count: 3 })?.draft_count).toBe(3);
    expect(normalizeTemplate({ ...TEMPLATE, draft_count: null })?.draft_count).toBeNull();
    expect(normalizeTemplate(TEMPLATE)?.draft_count).toBeNull();
    for (const draft_count of [-1, 1.5, '0', true]) {
      expect(normalizeTemplate({ ...TEMPLATE, draft_count })?.draft_count).toBeNull();
    }
  });
});

describe('template removal', () => {
  it('deactivates with a plain DELETE and deletes for good with ?permanent=true', async () => {
    const path = `/api/templates/${TEMPLATE.id}`;
    const api = installFetchMock().on('DELETE', path, () => emptyResponse(204));
    await templatesApi.deactivate(TEMPLATE.id);
    await templatesApi.deletePermanently(TEMPLATE.id);
    const calls = api.callsTo('DELETE', path);
    expect(calls.map((call) => call.url.search)).toEqual(['', '?permanent=true']);
  });
});

describe('template list language filter', () => {
  it('keeps only content language codes in the filter (stable query key)', () => {
    expect(cleanTemplateFilters({ language: 'mr' })).toEqual({ language: 'mr' });
    expect(cleanTemplateFilters({ language: 'xx' })).toEqual({});
    expect(cleanTemplateFilters({ language: null, case_type: 'cheque_dishonour' })).toEqual({
      case_type: 'cheque_dishonour',
    });
    expect(templateKeys.list({ language: 'hi', objective: '' })).toEqual(['templates', 'list', { language: 'hi' }]);
  });

  it('sends ?language= to the server', async () => {
    const api = installFetchMock().on('GET', '/api/templates', [TEMPLATE]);
    const templates = await templatesApi.list({ language: 'mr', case_type: 'cheque_dishonour' });
    expect(templates).toHaveLength(1);
    const search = new URLSearchParams(api.callsTo('GET', '/api/templates')[0]?.url.search);
    expect(search.get('language')).toBe('mr');
    expect(search.get('case_type')).toBe('cheque_dishonour');

    await templatesApi.list({});
    expect(api.callsTo('GET', '/api/templates')[1]?.url.search).toBe('');
  });
});

describe('copyTemplateName (FU-38)', () => {
  it('adds the suffix and shortens the original so that the name stays within the limit', () => {
    expect(copyTemplateName('Kereset', '(másolat)')).toBe('Kereset (másolat)');
    expect(copyTemplateName('कायदेशीर नोटीस', '(प्रत)')).toBe('कायदेशीर नोटीस (प्रत)');
    const cut = copyTemplateName(`${'x'.repeat(190)} end of name`, '(copy)');
    expect(cut).toBe(`${'x'.repeat(190)} en (copy)`);
    expect(Array.from(cut)).toHaveLength(MAX_TEMPLATE_NAME);
    // Counted in code points, as the server counts them, and never splitting one.
    const astral = copyTemplateName('𝒜'.repeat(250), '(copy)');
    expect(Array.from(astral)).toHaveLength(MAX_TEMPLATE_NAME);
    expect(astral.endsWith('𝒜 (copy)')).toBe(true);
  });
});

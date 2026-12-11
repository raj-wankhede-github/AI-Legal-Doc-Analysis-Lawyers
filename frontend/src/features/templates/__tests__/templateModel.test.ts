import { describe, expect, it } from 'vitest';
import { ApiError } from '../../../api/client';
import { makeFirm, makeIndiaFirm } from '../../../test/fixtures';
import { makeTemplate } from '../../drafts/__tests__/draftFixtures';
import {
  defaultTemplateLanguage,
  emptySection,
  emptyTemplateForm,
  filtersFromSearch,
  formFromTemplate,
  isFormDirty,
  serverFieldErrors,
  showsTemplateLanguages,
  templateLanguageOptions,
  toTemplateInput,
  unknownPlaceholders,
  validateTemplateForm,
  type TemplateFormValues,
} from '../templateModel';

function form(overrides: Partial<TemplateFormValues> = {}): TemplateFormValues {
  return { ...formFromTemplate(makeTemplate()), ...overrides };
}

describe('template language (content language of the drafts)', () => {
  it('defaults a new template to the firm default, as the backend does', () => {
    expect(defaultTemplateLanguage(makeFirm())).toBe('hu');
    expect(defaultTemplateLanguage(makeIndiaFirm())).toBe('en');
    expect(defaultTemplateLanguage(makeIndiaFirm({ default_content_language: 'mr' }))).toBe('mr');
    // A default the profile does not allow for drafts falls back to the profile's first output language.
    expect(defaultTemplateLanguage(makeIndiaFirm({ default_content_language: 'hu' }))).toBe('en');
    expect(defaultTemplateLanguage(undefined)).toBe('');
  });

  it("offers the profile's output languages plus the stored language", () => {
    expect(templateLanguageOptions(makeFirm(), 'hu')).toEqual(['hu']);
    expect(templateLanguageOptions(makeIndiaFirm(), 'en')).toEqual(['en', 'hi', 'mr']);
    expect(templateLanguageOptions(makeIndiaFirm(), 'hu')).toEqual(['en', 'hi', 'mr', 'hu']);
    expect(templateLanguageOptions(undefined, '')).toEqual([]);
  });

  it('sends the form language, or null (backend default) when none is known', () => {
    expect(toTemplateInput(form({ language: 'hi' })).language).toBe('hi');
    expect(toTemplateInput(form({ language: '' })).language).toBeNull();
    expect(toTemplateInput(form({ language: 'xx' })).language).toBeNull();
    expect(emptyTemplateForm('en').language).toBe('en');
    expect(formFromTemplate(makeTemplate({ language: 'mr' })).language).toBe('mr');
  });

  it('keeps the stored starter flag in the form but never sends it (the server keeps it on replace)', () => {
    expect(emptyTemplateForm('en').is_starter).toBe(false);
    const starter = formFromTemplate(makeTemplate({ language: 'mr', is_starter: true }));
    expect(starter.is_starter).toBe(true);
    expect(toTemplateInput(starter)).not.toHaveProperty('is_starter');
    expect(toTemplateInput(starter).language).toBe('mr');
  });

  it('shows the drafts language only where templates of several languages can exist', () => {
    expect(showsTemplateLanguages(makeFirm(), [makeTemplate()])).toBe(false);
    expect(showsTemplateLanguages(makeFirm(), [])).toBe(false);
    expect(showsTemplateLanguages(undefined)).toBe(false);
    expect(showsTemplateLanguages(makeIndiaFirm(), [])).toBe(true);
    // An English template kept after a switch back to the Hungarian profile.
    expect(showsTemplateLanguages(makeFirm(), [makeTemplate(), makeTemplate({ language: 'en' })])).toBe(true);
  });

  it('maps an invalid_language error onto the language field', () => {
    const error = new ApiError({
      status: 422,
      code: 'validation_error',
      details: { fields: { language: ['invalid_language'] } },
    });
    expect(serverFieldErrors(error)).toEqual({ language: { code: 'invalid' } });
  });
});

describe('validateTemplateForm (mirrors backend rules)', () => {
  it('accepts a valid template', () => {
    expect(validateTemplateForm(form())).toEqual({});
  });

  it('rejects duplicate section keys on the later section', () => {
    const values = form();
    values.sections[1] = { ...values.sections[1]!, key: 'fejlec' };
    expect(validateTemplateForm(values)).toEqual({ 'sections.1.key': { code: 'duplicate_key' } });
  });

  it.each(['A', 'a', 'kulcs-szo', 'ékezetes', 'x'.repeat(41), 'két szó', 'Fejlec'])('rejects the key %j', (key) => {
    const values = form();
    values.sections[0] = { ...values.sections[0]!, key };
    expect(validateTemplateForm(values)['sections.0.key']).toEqual({ code: 'invalid_key' });
  });

  it.each(['ab', 'tenyallas_2', 'x'.repeat(40), '01'])('accepts the key %j', (key) => {
    const values = form();
    values.sections[0] = { ...values.sections[0]!, key };
    expect(validateTemplateForm(values)['sections.0.key']).toBeUndefined();
  });

  it('requires name, section titles and kind-specific text, and enforces length limits', () => {
    const values = form({ name: '   ', description: 'x'.repeat(2001) });
    values.sections = [
      { ...emptySection('a'), key: 'ai_resz', kind: 'ai', fixed_text: 'csak rögzített szöveg' },
      { ...emptySection('b'), key: 'rogzitett', title: 'Rögzített', kind: 'fixed', instructions: 'utasítás' },
      { ...emptySection('c'), key: 'hosszu', title: 'x'.repeat(201), kind: 'ai', instructions: 'y'.repeat(4001) },
    ];
    expect(validateTemplateForm(values)).toEqual({
      name: { code: 'required' },
      description: { code: 'too_long', max: 2000 },
      'sections.0.title': { code: 'required' },
      'sections.0.instructions': { code: 'required_for_ai' },
      'sections.1.fixed_text': { code: 'required_for_fixed' },
      'sections.2.title': { code: 'too_long', max: 200 },
      'sections.2.instructions': { code: 'too_long', max: 4000 },
    });
  });

  it('requires 1–20 sections', () => {
    expect(validateTemplateForm(form({ sections: [] }))['sections']).toEqual({ code: 'no_sections' });
    const many = Array.from({ length: 21 }, (_, index) => ({
      ...emptySection(`s${index}`),
      key: `szakasz_${index}`,
      title: `Szakasz ${index}`,
      instructions: 'Írja meg.',
    }));
    expect(validateTemplateForm(form({ sections: many }))['sections']).toEqual({ code: 'too_many_sections', max: 20 });
  });
});

describe('placeholders', () => {
  it('reports only placeholders outside the allow-list (whitespace inside braces tolerated)', () => {
    expect(
      unknownPlaceholders('{{ case.title }} {{today}} {{7*7}} {{case.__class__}} {{firm.name}} {{7*7}} {% if %}'),
    ).toEqual(['{{7*7}}', '{{case.__class__}}']);
  });

  it('allows the court details of the case and the advocate profile, not look-alikes', () => {
    const court = '{{case.court_name}} {{case.court_case_number}} {{case.cnr_number}} {{case.judge_name}}';
    const more = '{{case.filing_date}} {{case.opposing_advocate}} {{advocate.name}} {{advocate.designation}}';
    const advocate = '{{advocate.enrolment_no}} {{advocate.phone}} {{advocate.email}} {{advocate.office_address}}';
    expect(unknownPlaceholders(`${court} ${more} ${advocate}`)).toEqual([]);
    expect(unknownPlaceholders('{{case.judge}} {{advocate.password}} {{advocate}}')).toEqual([
      '{{case.judge}}',
      '{{advocate.password}}',
      '{{advocate}}',
    ]);
  });
});

describe('payload', () => {
  it('cleans text, maps empty taxonomy to null and sends only the text matching the kind', () => {
    const values = form({ name: '  Felszólítás\n ', description: '  ', objective: '' });
    values.sections = [
      { ...emptySection('a'), key: ' fejlec ', title: ' Fejléc ', kind: 'fixed', fixed_text: '{{firm.name}}\r\n', instructions: 'elhagyandó' },
      { ...emptySection('b'), key: 'tenyek', title: 'Tények', kind: 'ai', instructions: ' Írja le. ', fixed_text: 'elhagyandó', required: false },
    ];
    expect(toTemplateInput(values)).toEqual({
      name: 'Felszólítás',
      description: null,
      case_type: 'polgari',
      procedural_stage: 'peren_kivuli',
      objective: null,
      language: 'hu',
      is_active: true,
      sections: [
        { key: 'fejlec', title: 'Fejléc', kind: 'fixed', instructions: '', fixed_text: '{{firm.name}}', required: true },
        { key: 'tenyek', title: 'Tények', kind: 'ai', instructions: 'Írja le.', fixed_text: '', required: false },
      ],
    });
  });

  it('detects changes but ignores client-side section ids', () => {
    const template = makeTemplate();
    const a = formFromTemplate(template);
    const b = formFromTemplate(template);
    expect(a.sections[0]?.uid).not.toBe(b.sections[0]?.uid);
    expect(isFormDirty(a, b)).toBe(false);
    expect(isFormDirty({ ...a, name: 'Más' }, b)).toBe(true);
  });
});

describe('serverFieldErrors', () => {
  it('maps backend 422 field errors onto form paths', () => {
    const duplicate = new ApiError({
      status: 422,
      code: 'duplicate_section_key',
      details: { fields: { 'sections.2.key': ['duplicate_section_key'] }, key: 'fejlec' },
    });
    expect(serverFieldErrors(duplicate)).toEqual({ 'sections.2.key': { code: 'duplicate_key' } });

    const validation = new ApiError({
      status: 422,
      code: 'validation_error',
      details: {
        fields: {
          'sections.0.fixed_text': ['required_for_fixed_section'],
          'sections.1.key': ['String should match pattern'],
          case_type: ['unknown_taxonomy_key'],
          '__proto__.polluted': ['x'],
        },
      },
    });
    expect(serverFieldErrors(validation)).toEqual({
      'sections.0.fixed_text': { code: 'required_for_fixed' },
      'sections.1.key': { code: 'invalid' },
      case_type: { code: 'unknown_taxonomy' },
    });
    expect(serverFieldErrors(new ApiError({ status: 409, code: 'conflict' }))).toEqual({});
    expect(serverFieldErrors(new Error('x'))).toEqual({});
  });
});

describe('filtersFromSearch', () => {
  it('reads valid filter keys from the URL and ignores malformed ones', () => {
    expect(filtersFromSearch(new URLSearchParams('case_type=polgari&objective=%3Cscript%3E&inactive=1'))).toEqual({
      case_type: 'polgari',
      procedural_stage: null,
      objective: null,
      language: null,
      include_inactive: true,
    });
  });

  it('reads the drafts language filter (content language codes only)', () => {
    expect(filtersFromSearch(new URLSearchParams('language=mr')).language).toBe('mr');
    expect(filtersFromSearch(new URLSearchParams('language=hi&case_type=cheque_dishonour'))).toMatchObject({
      language: 'hi',
      case_type: 'cheque_dishonour',
    });
    for (const value of ['', 'xx', 'MR', 'mr,hi', '<b>']) {
      expect(filtersFromSearch(new URLSearchParams({ language: value })).language).toBeNull();
    }
  });
});

import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Template } from '../../api/templates';
import type { Me } from '../../api/types';
import { makeTemplate, TEMPLATE_ID } from '../../features/drafts/__tests__/draftFixtures';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin, makeIndiaFirm, makeMe, makeMeta, makeTaxonomy } from '../../test/fixtures';
import { enterText, LocationDisplay, renderWithProviders } from '../../test/utils';
import TemplateEditorPage from '../TemplateEditorPage';
import TemplatesPage from '../TemplatesPage';

const DETAIL_PATH = `/api/templates/${TEMPLATE_ID}`;
const INACTIVE = makeTemplate({
  id: '70000000-0000-4000-8000-000000000009',
  name: 'Régi ellenkérelem',
  is_active: false,
  case_type: null,
});

function setup(): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/taxonomy', makeTaxonomy());
}

function renderList(me: Me, search = '') {
  return renderWithProviders(<TemplatesPage />, { me, route: `/templates${search}`, path: '/templates' });
}

function renderEditor(me: Me, templateId: string = TEMPLATE_ID) {
  return renderWithProviders(<TemplateEditorPage />, {
    me,
    route: `/templates/${templateId}`,
    path: '/templates/:templateId',
    routes: [{ path: '/templates', element: <LocationDisplay /> }],
  });
}

function sectionCard(index: number): HTMLElement {
  return screen.getAllByTestId('template-section')[index]!;
}

describe('TemplatesPage', () => {
  it('lists templates with taxonomy labels; admins can create and include inactive ones', async () => {
    const api = setup().on('GET', '/api/templates', (request) =>
      jsonResponse(request.url.searchParams.get('include_inactive') === 'true' ? [makeTemplate(), INACTIVE] : [makeTemplate()]),
    );
    const { user } = renderList(makeAdmin());
    const rows = await screen.findAllByTestId('template-row');
    expect(rows).toHaveLength(1);
    expect(within(rows[0]!).getByRole('link', { name: 'Fizetési felszólítás (ügyvédi) megnyitása' })).toHaveAttribute(
      'href',
      `/templates/${TEMPLATE_ID}`,
    );
    await waitFor(() => expect(within(rows[0]!).getByText('Polgári jog')).toBeInTheDocument());
    expect(within(rows[0]!).getByText('Peren kívüli szakasz')).toBeInTheDocument();
    expect(within(rows[0]!).getByText('Bármely')).toBeInTheDocument();
    expect(within(rows[0]!).getByText('v3')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Új sablon' })).toHaveAttribute('href', '/templates/new');

    await user.click(screen.getByRole('switch', { name: 'Inaktív sablonok is' }));
    await waitFor(() => expect(screen.getAllByTestId('template-row')).toHaveLength(2));
    expect(within(screen.getAllByTestId('template-row')[1]!).getByText('Inaktív')).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/templates').at(-1)?.url.searchParams.get('include_inactive')).toBe('true');

    await user.selectOptions(screen.getByLabelText('Ügytípus'), 'munkajog');
    await waitFor(() =>
      expect(api.callsTo('GET', '/api/templates').at(-1)?.url.searchParams.get('case_type')).toBe('munkajog'),
    );
  });

  it('is a read-only list for non-admins (no create, no inactive filter, never asks for inactive ones)', async () => {
    const api = setup().on('GET', '/api/templates', [makeTemplate()]);
    renderList(makeMe(), '?inactive=1');
    expect(await screen.findByTestId('templates-read-only')).toHaveTextContent(
      'A sablonokat az iroda adminisztrátora kezeli',
    );
    expect(await screen.findAllByTestId('template-row')).toHaveLength(1);
    expect(screen.queryByRole('link', { name: 'Új sablon' })).not.toBeInTheDocument();
    expect(screen.queryByRole('switch', { name: 'Inaktív sablonok is' })).not.toBeInTheDocument();
    expect(api.callsTo('GET', '/api/templates')[0]?.url.searchParams.has('include_inactive')).toBe(false);
  });
});

describe('TemplatesPage – languages and starter templates', () => {
  const STARTER_MR = makeTemplate({
    id: '70000000-0000-4000-8000-0000000000a1',
    name: 'Legal notice u/s 138 NI Act (Marathi)',
    language: 'mr',
    is_starter: true,
  });
  const ENGLISH = makeTemplate({ id: '70000000-0000-4000-8000-0000000000a2', name: 'Bail application', language: 'en' });

  it('shows the drafts language, a starter badge and a language filter in an India-profile firm', async () => {
    const api = setup().on('GET', '/api/templates', (request) =>
      jsonResponse(request.url.searchParams.get('language') === 'mr' ? [STARTER_MR] : [STARTER_MR, ENGLISH]),
    );
    const { user } = renderList(makeAdmin({ locale: 'en', firm: makeIndiaFirm() }));
    const rows = await screen.findAllByTestId('template-row');
    expect(rows).toHaveLength(2);
    expect(screen.getByRole('columnheader', { name: 'Language' })).toBeInTheDocument();
    expect(within(rows[0]!).getByTestId('template-language')).toHaveTextContent('Marathi');
    expect(within(rows[0]!).getByTestId('starter-badge')).toHaveTextContent('Starter template');
    expect(within(rows[1]!).getByTestId('template-language')).toHaveTextContent('English');
    expect(within(rows[1]!).queryByTestId('starter-badge')).not.toBeInTheDocument();

    const filter = screen.getByTestId('template-language-filter') as HTMLSelectElement;
    expect([...filter.options].map((option) => option.textContent)).toEqual([
      'Any language',
      'English',
      'Hindi',
      'Marathi',
    ]);
    await user.selectOptions(filter, 'mr');
    await waitFor(() => expect(api.callsTo('GET', '/api/templates').at(-1)?.url.searchParams.get('language')).toBe('mr'));
    await waitFor(() => expect(screen.getAllByTestId('template-row')).toHaveLength(1));
  });

  it('shows neither a language column nor a language filter in a Hungarian firm', async () => {
    const api = setup().on('GET', '/api/templates', [makeTemplate()]);
    renderList(makeAdmin());
    expect(await screen.findAllByTestId('template-row')).toHaveLength(1);
    expect(screen.queryByTestId('template-language')).not.toBeInTheDocument();
    expect(screen.queryByTestId('template-language-filter')).not.toBeInTheDocument();
    expect(screen.queryByTestId('starter-badge')).not.toBeInTheDocument();
    expect(api.callsTo('GET', '/api/templates')[0]?.url.searchParams.has('language')).toBe(false);
  });
});

describe('TemplateEditorPage – starter templates', () => {
  it('lets an admin mark a starter template as reviewed (the stored template with is_starter false)', async () => {
    let current: Template = makeTemplate({ language: 'mr', is_starter: true, name: 'नोटीस – कलम १३८' });
    const api = setup().on('GET', DETAIL_PATH, () => jsonResponse(current));
    api.on('PUT', DETAIL_PATH, (request) => {
      current = { ...current, ...(request.body as Partial<Template>), version: current.version + 1 };
      return jsonResponse(current);
    });
    const { user } = renderEditor(makeAdmin({ locale: 'en', firm: makeIndiaFirm() }));
    const notice = await screen.findByTestId('starter-notice');
    expect(notice).toHaveTextContent('Starter template – must be reviewed by an advocate');
    expect(notice).toHaveTextContent('Check every section against current law');

    // Unsaved edits would not be part of the replacement: marking is disabled until they are saved.
    const name = screen.getByDisplayValue('नोटीस – कलम १३८');
    await enterText(user, name, ' (draft)');
    expect(within(notice).getByRole('button', { name: 'Mark as reviewed' })).toBeDisabled();
    await user.clear(name);
    await enterText(user, name, 'नोटीस – कलम १३८');
    await user.click(within(notice).getByRole('button', { name: 'Mark as reviewed' }));

    await waitFor(() => expect(api.callsTo('PUT', DETAIL_PATH)).toHaveLength(1));
    expect(api.callsTo('PUT', DETAIL_PATH)[0]!.body).toMatchObject({
      name: 'नोटीस – कलम १३८',
      language: 'mr',
      is_starter: false,
    });
    expect(await screen.findByText('Marked as reviewed.')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByTestId('starter-notice')).not.toBeInTheDocument());
  });

  it('never sends the starter flag when the template is saved normally', async () => {
    let current: Template = makeTemplate({ language: 'en', is_starter: true });
    const api = setup().on('GET', DETAIL_PATH, () => jsonResponse(current));
    api.on('PUT', DETAIL_PATH, (request) => {
      current = { ...current, ...(request.body as Partial<Template>), version: current.version + 1 };
      return jsonResponse(current);
    });
    const { user } = renderEditor(makeAdmin({ locale: 'en', firm: makeIndiaFirm() }));
    await screen.findByTestId('starter-notice');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.callsTo('PUT', DETAIL_PATH)).toHaveLength(1));
    expect(api.callsTo('PUT', DETAIL_PATH)[0]!.body).not.toHaveProperty('is_starter');
    // Still a starter template (the server kept the flag).
    expect(await screen.findByTestId('starter-notice')).toBeInTheDocument();
  });

  it('shows the starter notice without the review action, and the language, to non-admins', async () => {
    setup().on('GET', DETAIL_PATH, makeTemplate({ language: 'hi', is_starter: true }));
    renderEditor(makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    const notice = await screen.findByTestId('starter-notice');
    expect(within(notice).queryByRole('button')).not.toBeInTheDocument();
    expect(screen.getByTestId('template-language')).toHaveTextContent('Language: Hindi');
  });
});

describe('TemplateEditorPage – read-only for non-admins', () => {
  it('shows the template without any form controls', async () => {
    setup().on('GET', DETAIL_PATH, makeTemplate());
    renderEditor(makeMe());
    expect(await screen.findByTestId('template-read-only')).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: 'Fizetési felszólítás (ügyvédi)' })).toBeInTheDocument();
    const sections = screen.getAllByTestId('template-section-view');
    expect(sections).toHaveLength(2);
    expect(sections[0]).toHaveTextContent('{{firm.name}} Kelt: {{today}}');
    expect(sections[1]).toHaveTextContent('Foglalja össze a tényeket.');
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Mentés' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sablon inaktiválása' })).not.toBeInTheDocument();
    expect(screen.getByTestId('placeholder-help')).toBeInTheDocument();
  });

  it('does not offer creation to non-admins', async () => {
    setup();
    renderEditor(makeMe(), 'new');
    expect(await screen.findByTestId('template-read-only')).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });
});

describe('TemplateEditorPage – admin editor', () => {
  it('validates like the backend (duplicate keys, invalid key pattern) without calling the API', async () => {
    const api = setup().on('GET', DETAIL_PATH, makeTemplate());
    const { user } = renderEditor(makeAdmin());
    await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');

    const second = sectionCard(1);
    const key = within(second).getByLabelText(/Azonosító/);
    await user.clear(key);
    await enterText(user, key, 'fejlec');
    await user.click(screen.getByRole('button', { name: 'Mentés' }));
    expect(await within(second).findByText('Ez az azonosító már szerepel egy korábbi szakasznál.')).toBeInTheDocument();
    expect(screen.getByTestId('template-form-invalid')).toHaveTextContent('Javítsa a megjelölt mezőket.');

    await user.clear(key);
    await enterText(user, key, 'Tény-állás');
    expect(
      await within(second).findByText('Csak kisbetű, számjegy és aláhúzás; 2–40 karakter.'),
    ).toBeInTheDocument();
    const instructions = within(second).getByLabelText(/Utasítás az MI-nek/);
    await user.clear(instructions);
    expect(await within(second).findByText('MI-szakaszhoz utasítás megadása kötelező.')).toBeInTheDocument();
    expect(api.callsTo('PUT', DETAIL_PATH)).toHaveLength(0);
  });

  it('edits, reorders and adds sections, then PUTs the whole template (version bump)', async () => {
    document.cookie = 'vd_csrf=csrf-tpl; path=/';
    let current: Template = makeTemplate();
    const api = setup().on('GET', DETAIL_PATH, () => jsonResponse(current));
    api.on('PUT', DETAIL_PATH, (request) => {
      current = { ...current, ...(request.body as Partial<Template>), version: current.version + 1 };
      return jsonResponse(current);
    });
    const { user } = renderEditor(makeAdmin());
    await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');
    expect(screen.getByTestId('template-version-info')).toHaveTextContent('Jelenlegi verzió: v3.');

    // Move "Tényállás" above "Fejléc".
    await user.click(screen.getByRole('button', { name: '2. szakasz feljebb' }));
    expect(within(sectionCard(0)).getByLabelText(/Azonosító/)).toHaveValue('tenyallas');
    expect(screen.getByRole('button', { name: '1. szakasz feljebb' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '2. szakasz lejjebb' })).toBeDisabled();

    // Add a fixed closing section with an unknown placeholder (warned, still allowed).
    await user.click(screen.getByRole('button', { name: 'Szakasz hozzáadása' }));
    const added = sectionCard(2);
    await enterText(user, within(added).getByLabelText(/Azonosító/), 'zaras');
    await enterText(user, within(added).getByLabelText(/Szakaszcím/), 'Zárás');
    await user.click(within(added).getByRole('radio', { name: 'Rögzített szöveg' }));
    const fixed = within(added).getByRole('textbox', { name: /Rögzített szöveg/ });
    await enterText(user, fixed, 'Tisztelettel: {{firm.name}} {{case.secret}}');
    expect(within(added).getByTestId('unknown-placeholders')).toHaveTextContent('{{case.secret}}');
    await user.click(within(added).getByRole('switch', { name: 'Kötelező szakasz' }));

    await user.click(screen.getByRole('button', { name: 'Mentés' }));
    await waitFor(() => expect(api.callsTo('PUT', DETAIL_PATH)).toHaveLength(1));
    const request = api.callsTo('PUT', DETAIL_PATH)[0]!;
    expect(request.headers.get('X-CSRF-Token')).toBe('csrf-tpl');
    expect(request.body).toEqual({
      name: 'Fizetési felszólítás (ügyvédi)',
      description: 'Ügyvédi fizetési felszólítás vállalkozási díj megfizetésére.',
      case_type: 'polgari',
      procedural_stage: 'peren_kivuli',
      objective: null,
      language: 'hu',
      is_active: true,
      sections: [
        { key: 'tenyallas', title: 'Tényállás', kind: 'ai', instructions: 'Foglalja össze a tényeket.', fixed_text: '', required: true },
        { key: 'fejlec', title: 'Fejléc', kind: 'fixed', instructions: '', fixed_text: '{{firm.name}}\nKelt: {{today}}', required: true },
        { key: 'zaras', title: 'Zárás', kind: 'fixed', instructions: '', fixed_text: 'Tisztelettel: {{firm.name}} {{case.secret}}', required: false },
      ],
    });
    expect(await screen.findByText('A sablon mentve (v4).')).toBeInTheDocument();
    expect(await screen.findByTestId('template-version-info')).toHaveTextContent('Jelenlegi verzió: v4.');
  });

  it('shows server-side field errors (e.g. duplicate key detected by the API) on the right field', async () => {
    const api = setup().on('GET', DETAIL_PATH, makeTemplate());
    api.on('PUT', DETAIL_PATH, () =>
      errorResponse(422, 'invalid_template', { details: { fields: { case_type: ['unknown_taxonomy_key'] } } }),
    );
    const { user } = renderEditor(makeAdmin());
    await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');
    await user.click(screen.getByRole('button', { name: 'Mentés' }));
    expect(await screen.findByText('Ismeretlen vagy inaktív kategória.')).toBeInTheDocument();
    expect(screen.getByLabelText('Ügytípus')).toHaveAttribute('aria-invalid', 'true');
    expect(document.querySelector('[data-error-code="invalid_template"]')).toHaveTextContent(
      'A sablon hibás vagy hiányos.',
    );
  });

  it('creates a new template and navigates to it', async () => {
    const created = makeTemplate({ id: '70000000-0000-4000-8000-0000000000ff', name: 'Új sablon', version: 1 });
    const api = setup()
      .on('POST', '/api/templates', () => jsonResponse(created, { status: 201 }))
      .on('GET', `/api/templates/${created.id}`, created);
    const { user, router } = renderEditor(makeAdmin(), 'new');
    await enterText(user, await screen.findByLabelText(/Sablon neve/), 'Új sablon');
    const section = sectionCard(0);
    await enterText(user, within(section).getByLabelText(/Azonosító/), 'tenyek');
    await enterText(user, within(section).getByLabelText(/Szakaszcím/), 'Tények');
    await enterText(user, within(section).getByLabelText(/Utasítás az MI-nek/), 'Foglalja össze.');
    expect(screen.queryByRole('button', { name: 'Sablon inaktiválása' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Sablon létrehozása' }));
    await waitFor(() => expect(api.callsTo('POST', '/api/templates')).toHaveLength(1));
    expect(api.callsTo('POST', '/api/templates')[0]!.body).toMatchObject({
      name: 'Új sablon',
      case_type: null,
      language: 'hu',
      sections: [{ key: 'tenyek', title: 'Tények', kind: 'ai', instructions: 'Foglalja össze.', fixed_text: '', required: true }],
    });
    await waitFor(() => expect(router.state.location.pathname).toBe(`/templates/${created.id}`));
  });

  it('keeps the template of a Hungarian firm in Hungarian while the English interface stays English', async () => {
    const created = makeTemplate({ id: '70000000-0000-4000-8000-0000000000fe', name: 'Felszólítás', version: 1 });
    const api = setup()
      .on('POST', '/api/templates', () => jsonResponse(created, { status: 201 }))
      .on('GET', `/api/templates/${created.id}`, created);
    const { user } = renderEditor(makeAdmin({ locale: 'en' }), 'new');
    const language = await screen.findByLabelText('Language');
    // The drafts' language is content (the firm's only output language); its label is interface text.
    expect(language).toBeDisabled();
    expect(language).toHaveDisplayValue('Hungarian');
    expect(within(language).getAllByRole('option').map((option) => option.textContent)).toEqual(['Hungarian']);
    const help = screen.getByTestId('placeholder-help');
    expect(within(help).getByText("Date of generation, in the template's language (e.g. 17 October 2026)")).toBeInTheDocument();
    expect(help).toHaveTextContent('missing-data marker ([[MISSING: …]]; [[HIÁNYZÓ: …]] in Hungarian drafts)');
    expect(help).not.toHaveTextContent(/október/);

    await enterText(user, screen.getByLabelText(/^Template name/), 'Felszólítás');
    const section = sectionCard(0);
    await enterText(user, within(section).getByLabelText(/^Key/), 'tenyek');
    await enterText(user, within(section).getByLabelText(/^Section title/), 'Tények');
    await enterText(user, within(section).getByLabelText(/^Instructions for the AI/), 'Foglalja össze.');
    await user.click(screen.getByRole('button', { name: 'Create template' }));
    await waitFor(() => expect(api.callsTo('POST', '/api/templates')).toHaveLength(1));
    expect(api.callsTo('POST', '/api/templates')[0]!.body).toMatchObject({ name: 'Felszólítás', language: 'hu' });
  });

  it('offers the draft languages of the India profile, English by default, and sends the chosen one', async () => {
    const created = makeTemplate({ id: '70000000-0000-4000-8000-0000000000fd', name: 'Legal notice', language: 'hi' });
    const api = setup()
      .on('POST', '/api/templates', () => jsonResponse(created, { status: 201 }))
      .on('GET', `/api/templates/${created.id}`, created);
    const { user } = renderEditor(makeAdmin({ locale: 'en', firm: makeIndiaFirm() }), 'new');
    const language = await screen.findByLabelText('Language');
    expect(language).toBeEnabled();
    expect(language).toHaveDisplayValue('English');
    expect(within(language).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'English',
      'Hindi',
      'Marathi',
    ]);
    await user.selectOptions(language, 'hi');
    await enterText(user, screen.getByLabelText(/^Template name/), 'Legal notice');
    const section = sectionCard(0);
    await enterText(user, within(section).getByLabelText(/^Key/), 'facts');
    await enterText(user, within(section).getByLabelText(/^Section title/), 'Facts');
    await enterText(user, within(section).getByLabelText(/^Instructions for the AI/), 'Summarise the facts.');
    await user.click(screen.getByRole('button', { name: 'Create template' }));
    await waitFor(() => expect(api.callsTo('POST', '/api/templates')).toHaveLength(1));
    expect(api.callsTo('POST', '/api/templates')[0]!.body).toMatchObject({ name: 'Legal notice', language: 'hi' });
  });

  it('shows the stored language of an existing template and keeps it on save', async () => {
    let current: Template = makeTemplate({ language: 'mr' });
    const api = setup().on('GET', DETAIL_PATH, () => jsonResponse(current));
    api.on('PUT', DETAIL_PATH, (request) => {
      current = { ...current, ...(request.body as Partial<Template>), version: current.version + 1 };
      return jsonResponse(current);
    });
    const { user } = renderEditor(makeAdmin({ locale: 'en', firm: makeIndiaFirm() }));
    await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');
    expect(screen.getByLabelText('Language')).toHaveDisplayValue('Marathi');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.callsTo('PUT', DETAIL_PATH)).toHaveLength(1));
    expect(api.callsTo('PUT', DETAIL_PATH)[0]!.body).toMatchObject({ language: 'mr' });
  });

  it('keeps the label of a deactivated case type in the list and in the editor', async () => {
    // Until 2026-10-27 a deactivated category showed as its key ("munkajog_regi (inaktív)").
    const taxonomy = {
      ...makeTaxonomy(),
      inactive: {
        case_types: [{ key: 'munkajog_regi', label_hu: 'Munkajog (régi)', label_en: 'Employment law (old)' }],
        procedural_stages: [],
        objectives: [],
      },
    };
    const template = makeTemplate({ case_type: 'munkajog_regi' });
    setup()
      .on('GET', '/api/taxonomy', taxonomy)
      .on('GET', '/api/templates', [template])
      .on('GET', DETAIL_PATH, template);
    const list = renderList(makeAdmin());
    const [row] = await screen.findAllByTestId('template-row');
    await waitFor(() => expect(within(row!).getByText('Munkajog (régi)')).toBeInTheDocument());
    list.unmount();

    renderEditor(makeAdmin());
    await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');
    const caseType = screen.getByLabelText('Ügytípus');
    await waitFor(() => expect(caseType).toHaveDisplayValue('Munkajog (régi) (inaktív)'));
    expect(within(caseType).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Bármely',
      'Polgári jog',
      'Munkajog',
      'Munkajog (régi) (inaktív)',
    ]);
  });

  it('deactivates an active template after confirmation', async () => {
    let current = makeTemplate();
    const api = setup().on('GET', DETAIL_PATH, () => jsonResponse(current));
    api.on('DELETE', DETAIL_PATH, () => {
      current = { ...current, is_active: false };
      return emptyResponse(204);
    });
    const { user } = renderEditor(makeAdmin());
    await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');
    await user.click(screen.getByRole('button', { name: 'Sablon inaktiválása' }));
    const dialog = await screen.findByRole('dialog', { name: 'Inaktiválja a sablont?' });
    // A soft delete: the dialog says the template can be reactivated, and nothing about "cannot be undone".
    expect(dialog).toHaveTextContent('a sablon később újra aktiválható');
    expect(dialog).not.toHaveTextContent('Ez a művelet nem vonható vissza.');
    await user.click(within(dialog).getByRole('button', { name: 'Sablon inaktiválása' }));
    await waitFor(() => expect(api.callsTo('DELETE', DETAIL_PATH)).toHaveLength(1));
    expect(await screen.findByTestId('template-inactive')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sablon inaktiválása' })).not.toBeInTheDocument();
  });

  it('deletes a template no draft was made from permanently, after a confirmation, and leaves for the list', async () => {
    const api = setup().on('GET', DETAIL_PATH, () => jsonResponse(makeTemplate({ draft_count: 0, is_active: false })));
    api.on('DELETE', DETAIL_PATH, () => emptyResponse(204));
    const { user } = renderEditor(makeAdmin({ locale: 'en' }));
    const name = await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');
    const remove = screen.getByRole('button', { name: 'Delete permanently' });
    expect(screen.queryByTestId('template-in-use')).not.toBeInTheDocument();
    // Not while the form has unsaved changes.
    await enterText(user, name, ' (draft)');
    expect(remove).toBeDisabled();
    await user.clear(name);
    await enterText(user, name, 'Fizetési felszólítás (ügyvédi)');
    expect(remove).toBeEnabled();

    await user.click(remove);
    const dialog = await screen.findByRole('dialog', { name: 'Delete the template permanently?' });
    expect(dialog).toHaveTextContent('No draft was made from this template');
    expect(dialog).toHaveTextContent('“Install missing defaults”');
    expect(dialog).toHaveTextContent('This action cannot be undone.');
    await user.click(within(dialog).getByRole('button', { name: 'Delete permanently' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/templates');
    const calls = api.callsTo('DELETE', DETAIL_PATH);
    expect(calls.map((call) => call.url.search)).toEqual(['?permanent=true']);
    expect(await screen.findByText('The template was deleted permanently.')).toBeInTheDocument();
    // The deleted template is not asked for again (no "not found" page on the way out).
    expect(api.callsTo('GET', DETAIL_PATH)).toHaveLength(1);
  });

  it('offers no permanent delete for a template drafts were made from, and says why', async () => {
    setup().on('GET', DETAIL_PATH, () => jsonResponse(makeTemplate({ draft_count: 3 })));
    renderEditor(makeAdmin());
    await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');
    expect(screen.getByTestId('template-in-use')).toHaveTextContent(
      'Ebből készült tervezetek: 3. Az a sablon, amelyből tervezet készült, csak inaktiválható, véglegesen nem törölhető.',
    );
    expect(screen.queryByRole('button', { name: 'Végleges törlés' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sablon inaktiválása' })).toBeEnabled();
  });

  it('refreshes the template and explains a 409 template_in_use from a draft made in the meantime', async () => {
    let current = makeTemplate({ draft_count: 0 });
    const api = setup().on('GET', DETAIL_PATH, () => jsonResponse(current));
    api.on('DELETE', DETAIL_PATH, () => {
      current = { ...current, draft_count: 1 };
      return errorResponse(409, 'template_in_use', { details: { draft_count: 1 } });
    });
    const { user } = renderEditor(makeAdmin({ locale: 'en' }));
    await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');
    await user.click(screen.getByRole('button', { name: 'Delete permanently' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete the template permanently?' });
    await user.click(within(dialog).getByRole('button', { name: 'Delete permanently' }));
    expect(
      await screen.findByText('Drafts were made from this template, so it cannot be deleted permanently. Deactivate it instead.'),
    ).toBeInTheDocument();
    expect(await screen.findByTestId('template-in-use')).toHaveTextContent('Drafts made from it: 1.');
    expect(screen.queryByRole('button', { name: 'Delete permanently' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('location')).not.toBeInTheDocument(); // still in the editor
    expect(api.callsTo('DELETE', DETAIL_PATH)).toHaveLength(1);
  });

  it('copies a template with the suffix of the UI language and opens the inactive copy (FU-38)', async () => {
    const COPY_ID = '70000000-0000-4000-8000-000000000042';
    const copied = makeTemplate({
      id: COPY_ID,
      name: 'Fizetési felszólítás (ügyvédi) (másolat)',
      is_active: false,
      version: 1,
      draft_count: 0,
    });
    const api = setup()
      .on('GET', DETAIL_PATH, () => jsonResponse(makeTemplate({ draft_count: 2 })))
      .on('POST', `${DETAIL_PATH}/copy`, () => jsonResponse(copied, { status: 201 }))
      .on('GET', `/api/templates/${COPY_ID}`, () => jsonResponse(copied));
    const { user } = renderEditor(makeAdmin());
    const name = await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)');
    const copy = screen.getByRole('button', { name: 'Sablon másolása' });
    // Not while the form has unsaved changes, which the copy would not contain.
    await enterText(user, name, ' (új)');
    expect(copy).toBeDisabled();
    await user.clear(name);
    await enterText(user, name, 'Fizetési felszólítás (ügyvédi)');
    expect(copy).toBeEnabled();

    await user.click(copy);
    await waitFor(() => expect(api.callsTo('POST', `${DETAIL_PATH}/copy`)).toHaveLength(1));
    expect(api.callsTo('POST', `${DETAIL_PATH}/copy`)[0]?.body).toEqual({
      name: 'Fizetési felszólítás (ügyvédi) (másolat)',
    });
    expect(await screen.findByText(/A másolat elkészült és megnyílt\. Inaktív/)).toBeInTheDocument();
    // The editor now shows the copy: its name, the inactive notice and version 1.
    expect(await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi) (másolat)')).toBeInTheDocument();
    expect(screen.getByTestId('template-inactive')).toBeInTheDocument();
    expect(screen.getByTestId('template-version-info')).toHaveTextContent('v1');
  });

  it('[en] names a copy "(copy)" and keeps a long name within the limit', async () => {
    const long = 'A'.repeat(198);
    const api = setup()
      .on('GET', DETAIL_PATH, () => jsonResponse(makeTemplate({ name: long })))
      .on('POST', `${DETAIL_PATH}/copy`, () => errorResponse(403, 'forbidden'));
    const { user } = renderEditor(makeAdmin({ locale: 'en' }));
    await screen.findByDisplayValue(long);
    await user.click(screen.getByRole('button', { name: 'Copy template' }));
    await waitFor(() => expect(api.callsTo('POST', `${DETAIL_PATH}/copy`)).toHaveLength(1));
    const sent = (api.callsTo('POST', `${DETAIL_PATH}/copy`)[0]?.body as { name: string }).name;
    expect(sent).toBe(`${'A'.repeat(193)} (copy)`);
    expect(sent).toHaveLength(200);
    // A refused copy stays in the editor of the original.
    expect(await screen.findByText(/permission/i)).toBeInTheDocument();
    expect(screen.queryByTestId('location')).not.toBeInTheDocument();
  });

  it('offers no copy to non-admins', async () => {
    setup().on('GET', DETAIL_PATH, makeTemplate());
    renderEditor(makeMe());
    expect(await screen.findByTestId('template-read-only')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sablon másolása' })).not.toBeInTheDocument();
  });

  it('treats a malformed id as not found without calling the API', async () => {
    const api = setup();
    renderEditor(makeAdmin(), 't1');
    expect(await screen.findByRole('heading', { level: 2, name: 'A sablon nem található' })).toBeInTheDocument();
    expect(screen.getByText('A sablon nem létezik, vagy nincs hozzáférése a megtekintéséhez.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Vissza a sablonokhoz' })).toHaveAttribute('href', '/templates');
    expect(screen.queryByRole('heading', { name: 'Sablon szerkesztése' })).not.toBeInTheDocument();
    expect(api.callsTo('GET', /\/api\/templates/)).toHaveLength(0);
  });

  it('shows a template of another firm or a deleted one as not found, with only a way back', async () => {
    const missing = '00000000-0000-4000-8000-000000000000';
    const api = setup().on('GET', `/api/templates/${missing}`, () =>
      errorResponse(404, 'not_found', { requestId: 'req-404' }),
    );
    renderEditor(makeAdmin({ locale: 'en' }), missing);
    expect(await screen.findByRole('heading', { level: 2, name: 'Template not found' })).toBeInTheDocument();
    expect(screen.getByText('The template does not exist or you do not have access to it.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to templates' })).toHaveAttribute('href', '/templates');
    // A retry could never succeed, and a not-found page is not an error to report with a reference id.
    expect(screen.queryByRole('heading', { name: 'Edit template' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText(/Reference ID/)).not.toBeInTheDocument();
    expect(api.callsTo('GET', `/api/templates/${missing}`)).toHaveLength(1);
  });

  it('keeps the retry for other errors when the template cannot be loaded', async () => {
    let calls = 0;
    setup().on('GET', DETAIL_PATH, () => (++calls === 1 ? errorResponse(500, 'internal_error') : jsonResponse(makeTemplate())));
    const { user } = renderEditor(makeAdmin());
    expect(await screen.findByRole('alert')).toHaveTextContent('Váratlan szerverhiba történt.');
    await user.click(screen.getByRole('button', { name: 'Újrapróbálás' }));
    expect(await screen.findByDisplayValue('Fizetési felszólítás (ügyvédi)')).toBeInTheDocument();
  });
});

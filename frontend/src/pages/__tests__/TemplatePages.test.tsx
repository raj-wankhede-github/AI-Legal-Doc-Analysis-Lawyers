import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Template } from '../../api/templates';
import type { Me } from '../../api/types';
import { makeTemplate, TEMPLATE_ID } from '../../features/drafts/__tests__/draftFixtures';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin, makeMe, makeMeta, makeTaxonomy } from '../../test/fixtures';
import { LocationDisplay, renderWithProviders } from '../../test/utils';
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
    await user.type(key, 'fejlec');
    await user.click(screen.getByRole('button', { name: 'Mentés' }));
    expect(await within(second).findByText('Ez az azonosító már szerepel egy korábbi szakasznál.')).toBeInTheDocument();
    expect(screen.getByTestId('template-form-invalid')).toHaveTextContent('Javítsa a megjelölt mezőket.');

    await user.clear(key);
    await user.type(key, 'Tény-állás');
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
    await user.type(within(added).getByLabelText(/Azonosító/), 'zaras');
    await user.type(within(added).getByLabelText(/Szakaszcím/), 'Zárás');
    await user.click(within(added).getByRole('radio', { name: 'Rögzített szöveg' }));
    const fixed = within(added).getByRole('textbox', { name: /Rögzített szöveg/ });
    await user.click(fixed);
    await user.paste('Tisztelettel: {{firm.name}} {{case.secret}}');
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
    await user.type(await screen.findByLabelText(/Sablon neve/), 'Új sablon');
    const section = sectionCard(0);
    await user.type(within(section).getByLabelText(/Azonosító/), 'tenyek');
    await user.type(within(section).getByLabelText(/Szakaszcím/), 'Tények');
    await user.type(within(section).getByLabelText(/Utasítás az MI-nek/), 'Foglalja össze.');
    expect(screen.queryByRole('button', { name: 'Sablon inaktiválása' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Sablon létrehozása' }));
    await waitFor(() => expect(api.callsTo('POST', '/api/templates')).toHaveLength(1));
    expect(api.callsTo('POST', '/api/templates')[0]!.body).toMatchObject({
      name: 'Új sablon',
      case_type: null,
      sections: [{ key: 'tenyek', title: 'Tények', kind: 'ai', instructions: 'Foglalja össze.', fixed_text: '', required: true }],
    });
    await waitFor(() => expect(router.state.location.pathname).toBe(`/templates/${created.id}`));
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
    await user.click(within(dialog).getByRole('button', { name: 'Sablon inaktiválása' }));
    await waitFor(() => expect(api.callsTo('DELETE', DETAIL_PATH)).toHaveLength(1));
    expect(await screen.findByTestId('template-inactive')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sablon inaktiválása' })).not.toBeInTheDocument();
  });

  it('treats a malformed id as not found without calling the API', async () => {
    const api = setup();
    renderEditor(makeAdmin(), 't1');
    expect(await screen.findByRole('alert')).toHaveTextContent('A keresett elem nem található');
    expect(screen.getByRole('heading', { level: 2, name: 'Sablon szerkesztése' })).toBeInTheDocument();
    expect(api.callsTo('GET', /\/api\/templates/)).toHaveLength(0);
  });
});

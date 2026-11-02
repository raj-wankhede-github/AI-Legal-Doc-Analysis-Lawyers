import { act, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { DraftSummary } from '../../../api/drafts';
import type { Template } from '../../../api/templates';
import type { CaseRole } from '../../../api/types';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { makeFirm, makeMe, makeMeta, makeTaxonomy } from '../../../test/fixtures';
import { enterText, renderWithProviders } from '../../../test/utils';
import { DraftsTab } from '../DraftsTab';
import { CASE_ID, DRAFT_ID, makeCase, makeSummary, makeTemplate } from './draftFixtures';

const LIST_PATH = `/api/cases/${CASE_ID}/drafts`;

const CASE = makeCase('editor');

const DEMAND = makeTemplate();
const CLAIM = makeTemplate({
  id: '70000000-0000-4000-8000-000000000002',
  name: 'Keresetlevél (vállalkozási díj iránt)',
  procedural_stage: 'elsofoku',
  objective: 'keresetlevel',
});
const GENERAL = makeTemplate({
  id: '70000000-0000-4000-8000-000000000003',
  name: 'Általános jogi vélemény',
  case_type: null,
  procedural_stage: null,
  objective: null,
});

/** Server-side filter semantics: a filter matches the key or an unrestricted (null) template. */
function filterTemplates(all: Template[], params: URLSearchParams): Template[] {
  return all.filter((template) =>
    (['case_type', 'procedural_stage', 'objective'] as const).every((field) => {
      const wanted = params.get(field);
      return !wanted || template[field] === null || template[field] === wanted;
    }),
  );
}

function setup(drafts: DraftSummary[] | (() => Response)): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/taxonomy', makeTaxonomy())
    .on('GET', `/api/cases/${CASE_ID}`, CASE)
    .on('GET', '/api/templates', (request) =>
      jsonResponse(filterTemplates([DEMAND, CLAIM, GENERAL], request.url.searchParams)),
    )
    .on('GET', LIST_PATH, typeof drafts === 'function' ? drafts : () => jsonResponse(drafts));
}

function render(role: CaseRole | null = 'editor') {
  return renderWithProviders(<DraftsTab caseId={CASE_ID} myRole={role} />, {
    me: makeMe(),
    route: `/cases/${CASE_ID}/drafts`,
    path: '/cases/:caseId/:tab?',
  });
}

afterEach(() => {
  vi.useRealTimers();
});

describe('DraftsTab – list', () => {
  it('shows title, template, status, version and generation state of each draft', async () => {
    setup([
      makeSummary({ status: 'in_review', current_version_no: 3 }),
      makeSummary({
        id: 'd2',
        title: 'Keresetlevél tervezet',
        status: 'draft',
        current_version_no: 0,
        generation_state: 'failed',
        generation_error_code: 'ai_refused',
      }),
    ]);
    render();
    const rows = await screen.findAllByTestId('draft-row');
    expect(rows).toHaveLength(2);
    const first = rows[0]!;
    expect(within(first).getByRole('link', { name: 'Fizetési felszólítás – Lakóház Beruházó Zrt. megnyitása' })).toHaveAttribute(
      'href',
      `/cases/${CASE_ID}/drafts/${DRAFT_ID}`,
    );
    expect(within(first).getByText('Fizetési felszólítás (ügyvédi)')).toBeInTheDocument();
    expect(within(first).getByText('Felülvizsgálat alatt')).toBeInTheDocument();
    expect(within(first).getByText('v3')).toBeInTheDocument();
    expect(within(first).getByText('Kész')).toBeInTheDocument();
    const failed = rows[1]!;
    expect(within(failed).getByText('Még nincs')).toBeInTheDocument();
    expect(within(failed).getByTestId('draft-generation-failed')).toHaveTextContent('Sikertelen');
    expect(screen.queryByTestId('drafts-polling')).not.toBeInTheDocument();
  });

  it('shows a progress bar while a draft is generated, polls, and stops polling when it is done', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let call = 0;
    const api = setup(() => {
      call += 1;
      return jsonResponse([
        call === 1
          ? makeSummary({ current_version_no: 0, generation_state: 'running', generation_progress: { done: 3, total: 10 } })
          : makeSummary({ current_version_no: 1, generation_state: 'idle', generation_progress: { done: 10, total: 10 } }),
      ]);
    });
    render();
    const running = await screen.findByTestId('draft-generation-running');
    expect(running).toHaveTextContent('3 / 10 szakasz');
    expect(within(running).getByRole('progressbar', { name: 'Generálás előrehaladása' })).toHaveAttribute(
      'aria-valuenow',
      '30',
    );
    expect(screen.getByTestId('drafts-polling')).toHaveTextContent('Generálás folyamatban');

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_100);
    });
    expect(await screen.findByText('v1')).toBeInTheDocument();
    expect(screen.queryByTestId('draft-generation-running')).not.toBeInTheDocument();
    expect(screen.queryByTestId('drafts-polling')).not.toBeInTheDocument();
    expect(api.callsTo('GET', LIST_PATH)).toHaveLength(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(api.callsTo('GET', LIST_PATH)).toHaveLength(2);
  });

  it.each<CaseRole | null>(['viewer', null])('is read-only for role %s', async (role) => {
    setup([]);
    render(role);
    expect(await screen.findByTestId('drafts-read-only')).toBeInTheDocument();
    expect(await screen.findByText('Ehhez az ügyhöz még nem készült tervezet.')).toBeInTheDocument();
    expect(screen.getByText('Tervezetet szerkesztő vagy tulajdonos jogosultsággal lehet készíteni.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Új tervezet' })).not.toBeInTheDocument();
  });

  it('shows a translated error with retry when the list cannot be loaded', async () => {
    setup(() => errorResponse(404, 'not_found'));
    render();
    expect(await screen.findByRole('alert')).toHaveTextContent('A keresett elem nem található');
  });
});

describe('DraftsTab – new draft dialog', () => {
  it('pre-fills the template filters from the case and refetches when a filter changes', async () => {
    const api = setup([]);
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Új tervezet' }));
    const dialog = await screen.findByRole('dialog', { name: 'Új tervezet készítése' });

    // Case: polgári / peren kívüli → the demand letter and the general template match.
    await waitFor(() => expect(within(dialog).getAllByTestId('template-option')).toHaveLength(2));
    expect(within(dialog).getByLabelText('Ügytípus')).toHaveValue('polgari');
    expect(within(dialog).getByLabelText('Eljárási szakasz')).toHaveValue('peren_kivuli');
    expect(within(dialog).getByLabelText('Cél')).toHaveValue('');
    const first = api.callsTo('GET', '/api/templates')[0]!;
    expect(first.url.searchParams.get('case_type')).toBe('polgari');
    expect(first.url.searchParams.get('procedural_stage')).toBe('peren_kivuli');
    expect(first.url.searchParams.has('objective')).toBe(false);
    expect(within(dialog).getByRole('radio', { name: 'Fizetési felszólítás (ügyvédi)' })).toBeInTheDocument();
    expect(within(dialog).getByRole('radio', { name: 'Általános jogi vélemény' })).toBeInTheDocument();
    expect(within(dialog).getByText('Általános')).toBeInTheDocument();

    // Switching the stage to first instance + objective "keresetlevél" shows the claim template.
    await user.selectOptions(within(dialog).getByLabelText('Eljárási szakasz'), 'elsofoku');
    await user.selectOptions(within(dialog).getByLabelText('Cél'), 'keresetlevel');
    await waitFor(() =>
      expect(within(dialog).getByRole('radio', { name: 'Keresetlevél (vállalkozási díj iránt)' })).toBeInTheDocument(),
    );
    expect(within(dialog).queryByRole('radio', { name: 'Fizetési felszólítás (ügyvédi)' })).not.toBeInTheDocument();
    const last = api.callsTo('GET', '/api/templates').at(-1)!;
    expect(last.url.searchParams.get('procedural_stage')).toBe('elsofoku');
    expect(last.url.searchParams.get('objective')).toBe('keresetlevel');

    // Clearing the filters lists every template.
    await user.click(within(dialog).getByRole('button', { name: 'Szűrők törlése' }));
    await waitFor(() => expect(within(dialog).getAllByTestId('template-option')).toHaveLength(3));
  });

  it('requires a template, then starts generation with the trimmed title and guidance', async () => {
    document.cookie = 'vd_csrf=csrf-token-1; path=/';
    const created = makeSummary({
      id: 'new-draft',
      current_version_no: 0,
      generation_state: 'running',
      generation_progress: { done: 0, total: 2 },
    });
    let listed: DraftSummary[] = [];
    const api = setup(() => jsonResponse(listed));
    api.on('POST', LIST_PATH, () => {
      listed = [created];
      return jsonResponse(created, { status: 202 });
    });
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Új tervezet' }));
    const dialog = await screen.findByRole('dialog', { name: 'Új tervezet készítése' });
    await within(dialog).findAllByTestId('template-option');

    await user.click(within(dialog).getByRole('button', { name: 'Tervezet generálása' }));
    expect(await within(dialog).findByText('Válasszon sablont.')).toBeInTheDocument();
    expect(api.callsTo('POST', LIST_PATH)).toHaveLength(0);

    await user.click(within(dialog).getByRole('radio', { name: 'Fizetési felszólítás (ügyvédi)' }));
    expect(within(dialog).getByLabelText('A tervezet címe')).toHaveAttribute(
      'placeholder',
      'Alapértelmezés: Fizetési felszólítás (ügyvédi)',
    );
    await enterText(user, within(dialog).getByLabelText('A tervezet címe'), '  Felszólítás – Lakóház  ');
    await enterText(user, within(dialog).getByLabelText('Ügyvédi iránymutatás'), 'Érvényesítsük a késedelmi kamatot.\r\n');
    await user.click(within(dialog).getByRole('button', { name: 'Tervezet generálása' }));

    await waitFor(() => expect(api.callsTo('POST', LIST_PATH)).toHaveLength(1));
    const request = api.callsTo('POST', LIST_PATH)[0]!;
    expect(request.body).toEqual({
      template_id: DEMAND.id,
      title: 'Felszólítás – Lakóház',
      instructions: 'Érvényesítsük a késedelmi kamatot.',
    });
    expect(request.headers.get('X-CSRF-Token')).toBe('csrf-token-1');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(await screen.findByTestId('draft-generation-running')).toHaveTextContent('0 / 2 szakasz');
  });

  it('keeps the dialog open and translates API errors (e.g. no processed documents)', async () => {
    const api = setup([]);
    api.on('POST', LIST_PATH, () => errorResponse(409, 'no_documents_ready'));
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Új tervezet' }));
    const dialog = await screen.findByRole('dialog', { name: 'Új tervezet készítése' });
    await user.click(await within(dialog).findByRole('radio', { name: 'Általános jogi vélemény' }));
    await user.click(within(dialog).getByRole('button', { name: 'Tervezet generálása' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Az ügyben még nincs feldolgozott dokumentum');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('says before the click that the AI budget is used up: the dialog opens, Generate draft is disabled', async () => {
    const paused = 'Az MI-funkciók szünetelnek, amíg egy adminisztrátor meg nem emeli az iroda MI-költségkeretét.';
    const api = setup([]);
    const { user } = renderWithProviders(<DraftsTab caseId={CASE_ID} myRole="editor" />, {
      me: makeMe({ firm: makeFirm({ ai_available: false }) }),
      route: `/cases/${CASE_ID}/drafts`,
      path: '/cases/:caseId/:tab?',
    });
    expect(await screen.findByTestId('ai-paused-notice')).toHaveTextContent(paused);
    await user.click(await screen.findByRole('button', { name: 'Új tervezet' }));
    const dialog = await screen.findByRole('dialog', { name: 'Új tervezet készítése' });
    expect(within(dialog).getByTestId('ai-paused-notice')).toHaveTextContent(paused);
    await user.click(await within(dialog).findByRole('radio', { name: 'Általános jogi vélemény' }));
    const generate = within(dialog).getByRole('button', { name: 'Tervezet generálása' });
    expect(generate).toHaveAttribute('aria-disabled', 'true');
    await user.click(generate);
    await enterText(user, within(dialog).getByLabelText('A tervezet címe'), 'Vélemény');
    await user.keyboard('{Enter}'); // implicit submit
    expect(api.callsTo('POST', LIST_PATH)).toHaveLength(0);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await user.hover(generate);
    expect(await within(dialog).findByRole('tooltip')).toHaveTextContent(paused);
  });

  it('disables Generate draft after a 402 ai_budget_exceeded without a reload', async () => {
    const api = setup([]);
    api.on('POST', LIST_PATH, () => errorResponse(402, 'ai_budget_exceeded'));
    api.on('GET', '/api/auth/me', makeMe({ firm: makeFirm({ ai_available: false }) }));
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Új tervezet' }));
    const dialog = await screen.findByRole('dialog', { name: 'Új tervezet készítése' });
    await user.click(await within(dialog).findByRole('radio', { name: 'Általános jogi vélemény' }));
    await user.click(within(dialog).getByRole('button', { name: 'Tervezet generálása' }));
    expect(await within(dialog).findByTestId('ai-paused-notice')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Tervezet generálása' })).toHaveAttribute(
      'aria-disabled',
      'true',
    );
    expect(api.callsTo('POST', LIST_PATH)).toHaveLength(1);
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);
  });

  it('drops a template deactivated in the meantime from the choice (409 template_inactive)', async () => {
    let active = [DEMAND, CLAIM, GENERAL];
    const api = setup([]);
    api.on('GET', '/api/templates', (request) => jsonResponse(filterTemplates(active, request.url.searchParams)));
    api.on('POST', LIST_PATH, () => errorResponse(409, 'template_inactive', { requestId: 'req-inactive' }));
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Új tervezet' }));
    const dialog = await screen.findByRole('dialog', { name: 'Új tervezet készítése' });
    await user.click(await within(dialog).findByRole('radio', { name: 'Fizetési felszólítás (ügyvédi)' }));
    const listCalls = api.callsTo('GET', '/api/templates').length;
    active = [CLAIM, GENERAL]; // an admin deactivates the demand letter in another tab

    await user.click(within(dialog).getByRole('button', { name: 'Tervezet generálása' }));
    const notice = await within(dialog).findByTestId('template-inactive-notice');
    expect(notice).toHaveTextContent('A kiválasztott sablont időközben inaktiválták');
    // A business condition, not a failure: no "error occurred" title and no reference id to report.
    expect(notice).not.toHaveTextContent('Hiba történt');
    expect(notice).not.toHaveTextContent('req-inactive');
    // The templates are reloaded: the deactivated one is no longer offered, and nothing stays selected.
    await waitFor(() => expect(api.callsTo('GET', '/api/templates').length).toBeGreaterThan(listCalls));
    await waitFor(() =>
      expect(within(dialog).queryByRole('radio', { name: 'Fizetési felszólítás (ügyvédi)' })).not.toBeInTheDocument(),
    );
    expect(within(dialog).getAllByRole('radio').every((radio) => !(radio as HTMLInputElement).checked)).toBe(true);
    expect(within(dialog).queryByText('Válasszon sablont.')).not.toBeInTheDocument();

    // Choosing another template answers the notice.
    await user.click(within(dialog).getByRole('radio', { name: 'Általános jogi vélemény' }));
    expect(within(dialog).queryByTestId('template-inactive-notice')).not.toBeInTheDocument();
    expect(api.callsTo('POST', LIST_PATH)).toHaveLength(1);
  });
});

import { act, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ANALYSIS_POLL_INTERVAL_MS, type AnalysisRun } from '../../../api/analysis';
import type { CaseRole, Me } from '../../../api/types';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { makeChunk, makeFirm, makeIndiaFirm, makeMe } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { makeDocument } from '../../documents/__tests__/documentFixtures';
import { AnalysisTab } from '../AnalysisTab';
import { CASE_ID, DOCS, factsResult, makeRun, summaryOf } from './fixtures';

const LIST_PATH = `/api/cases/${CASE_ID}/analyses`;
const DOCUMENTS_PATH = `/api/cases/${CASE_ID}/documents`;
const detailPath = (id: string) => `/api/analyses/${id}`;

const factsRun = makeRun({ id: 'a0000001-0000-4000-8000-000000000001', step: 'facts' });
const issuesRun = makeRun({
  id: 'a0000002-0000-4000-8000-000000000002',
  step: 'issues',
  created_at: '2026-10-17T09:05:00Z',
  completed_at: '2026-10-17T09:08:00Z',
});
const evidenceRun = makeRun({
  id: 'a0000003-0000-4000-8000-000000000003',
  step: 'evidence',
  created_at: '2026-10-17T09:10:00Z',
  completed_at: '2026-10-17T09:13:00Z',
});

type DocKey = keyof typeof DOCS;

const ALL_DOCS = Object.keys(DOCS) as DocKey[];

function documentsOf(keys: DocKey[]) {
  return keys.map((key) => makeDocument({ id: DOCS[key].id, case_id: CASE_ID, filename: DOCS[key].filename }));
}

/** The case's documents: by default every sample document the fixtures cite. */
function mockDocuments(api: FetchMock, keys: DocKey[] = ALL_DOCS): FetchMock {
  api.on('GET', DOCUMENTS_PATH, documentsOf(keys));
  return api;
}

function mockRuns(api: FetchMock, runs: AnalysisRun[]): FetchMock {
  mockDocuments(api);
  api.on('GET', LIST_PATH, runs.map(summaryOf));
  for (const run of runs) api.on('GET', detailPath(run.id), run);
  return api;
}

function renderTab(options: { role?: CaseRole | null; search?: string; me?: Me } = {}) {
  const role = options.role === undefined ? 'editor' : options.role;
  return renderWithProviders(<AnalysisTab caseId={CASE_ID} myRole={role} />, {
    me: options.me ?? makeMe(),
    route: `/cases/${CASE_ID}/analysis${options.search ?? ''}`,
    path: '/cases/:caseId/:tab?',
    routes: [{ path: '/cases/:caseId/documents', element: <div data-testid="documents-page" /> }],
  });
}

/** Stepper button of a step (found by its `data-step` attribute). */
function stepButton(step: 'facts' | 'issues' | 'evidence'): HTMLElement {
  const button = screen.getAllByRole('button').find((element) => element.getAttribute('data-step') === step);
  if (!button) throw new Error(`Step button ${step} not found`);
  return button;
}

/**
 * The name of a step button: the text it shows, its label then its state ("2. Jogi kérdések Elkészült" in a
 * browser, which puts a space between the two lines). jsdom loads no CSS, so it joins them without the space.
 */
function stepName(label: string, state: string): RegExp {
  const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp(`^${escape(label)} ?${escape(state)}$`);
}

function sourcesLines(container: HTMLElement, support: string): HTMLElement[] {
  return within(container)
    .getAllByTestId('sources-line')
    .filter((element) => element.getAttribute('data-support') === support);
}

afterEach(() => {
  vi.useRealTimers();
});

const CONFLICT_MESSAGE = 'Ehhez a lépéshez már fut egy elemzés. Várja meg a befejezését.';

describe('AnalysisTab – layout', () => {
  it('shows the three guided steps, the disclaimer and the step explanation', async () => {
    mockRuns(installFetchMock(), []);
    renderTab();
    expect(
      await screen.findByRole('button', { name: stepName('1. Tények és felek', 'Még nem futott') }),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: stepName('2. Jogi kérdések', 'Még nem futott') })).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: stepName('3. Bizonyítékok és hiányok', 'Még nem futott') }),
    ).toBeInTheDocument();
    expect(screen.getByTestId('ai-disclaimer')).toHaveTextContent(
      'Az MI által generált tartalom ügyvédi felülvizsgálatot igényel.',
    );
    expect(screen.getByTestId('step-panel-facts')).toHaveTextContent(/összegyűjti a feleket/);
    expect(screen.getByText('Ehhez a lépéshez még nem készült elemzés')).toBeInTheDocument();
    expect(screen.getAllByText('Még nem futott')).toHaveLength(3);
    expect(stepButton('facts')).toHaveAttribute('aria-current', 'step');
    expect(stepButton('issues')).not.toHaveAttribute('aria-current');
  });

  it('names each step by the text it shows, without the number of its hidden icon (OB-17)', async () => {
    mockRuns(installFetchMock(), [factsRun]);
    renderTab({ search: '?step=issues' });
    // The label and the state, as shown: the name holds the visible text (WCAG 2.5.3) and one step number.
    expect(await screen.findByRole('button', { name: stepName('1. Tények és felek', 'Elkészült') })).toBe(
      stepButton('facts'),
    );
    expect(stepButton('issues')).toHaveAccessibleName(stepName('2. Jogi kérdések', 'Még nem futott'));
    expect(stepButton('evidence')).toHaveAccessibleName(stepName('3. Bizonyítékok és hiányok', 'Még nem futott'));
    for (const step of ['facts', 'issues', 'evidence'] as const) {
      const button = stepButton(step);
      expect(button).not.toHaveAttribute('aria-label');
      // The icon shows the number (or the state's mark) that the label already starts with.
      expect(button.querySelector('.mantine-Stepper-stepIcon')).toHaveAttribute('aria-hidden', 'true');
    }
    expect(stepButton('issues').querySelector('.mantine-Stepper-stepIcon')).toHaveTextContent('2');
  });
});

describe('AnalysisTab – results', () => {
  it('renders the facts result with support badges, review counts and provenance footer', async () => {
    mockRuns(installFetchMock(), [factsRun]);
    renderTab();

    const result = await screen.findByTestId('facts-result');
    expect(screen.getByTestId('review-summary')).toHaveTextContent(
      '12 állításból 9 forrással alátámasztva, 2 ellenőrizendő, 1 forrás nélkül',
    );
    expect(within(result).getByTestId('facts-summary')).toHaveTextContent(/nettó 48 500 000 Ft átalánydíjért/);

    // Parties table
    const parties = within(result).getByTestId('facts-parties');
    expect(within(parties).getByText('Építő-Mester Kft.')).toBeInTheDocument();
    expect(within(parties).getByText('megrendelő, ellenérdekű fél')).toBeInTheDocument();
    expect(within(parties).getAllByRole('row')).toHaveLength(4); // header + 3 parties

    // Timeline with precision-aware dates
    const dates = within(result)
      .getAllByTestId('timeline-date')
      .map((element) => element.textContent);
    expect(dates).toEqual(['2026. február 10.', '2026. március', '2026. július 14.', '2026. július 15.', 'Ismeretlen időpont']);

    // Amounts, claims, document overviews, open questions
    expect(within(result).getByText('48 500 000 Ft')).toBeInTheDocument();
    expect(within(result).getByTestId('facts-claims')).toHaveTextContent('A felek előadása – nem megállapított tény.');
    expect(within(result).getByTestId('facts-documents')).toHaveTextContent('átadás-átvételi jegyzőkönyv');
    expect(within(result).getByText('Mikor kapta kézhez a megrendelő a végszámlát?')).toBeInTheDocument();

    // Every sourced item shows a SupportBadge: 9 supported, 2 unverified, 1 without source
    expect(sourcesLines(result, 'supported')).toHaveLength(9);
    expect(sourcesLines(result, 'unverified')).toHaveLength(2);
    expect(sourcesLines(result, 'no_source')).toHaveLength(1);
    expect(within(result).getAllByText('Forrással alátámasztva')).toHaveLength(9);
    expect(within(result).getAllByText('Ellenőrizendő idézet')).toHaveLength(2);
    expect(within(result).getAllByText('Nincs forrás')).toHaveLength(1);

    // Source chips (shared SourceChip): unverified quotes are marked
    const chips = within(result).getAllByRole('button', { name: /^Forrás megnyitása:/ });
    expect(chips).toHaveLength(11);
    expect(chips.filter((chip) => chip.getAttribute('data-verified') === 'false')).toHaveLength(2);

    // Full context, provenance footer, stepper state
    expect(screen.getByText('Az elemzés az ügy összes (38) iratszakaszát figyelembe vette.')).toBeInTheDocument();
    expect(screen.queryByTestId('truncation-warning')).not.toBeInTheDocument();
    const footer = screen.getByTestId('run-footer');
    expect(footer).toHaveTextContent('Modell: claude-opus-5-5');
    expect(footer).toHaveTextContent('Prompt: analysis_facts@1');
    expect(footer).toHaveTextContent(/Költség: 0,1596\sUSD/);
    expect(footer).toHaveTextContent('Futtatta: Dr. Szabó Péter');
    expect(stepButton('facts')).toHaveAttribute('data-state', 'succeeded');
    expect(screen.getByRole('button', { name: /Tovább: 2\. Jogi kérdések/ })).toBeInTheDocument();
  });

  it('opens the source passage drawer from a chip', async () => {
    const api = mockRuns(installFetchMock(), [factsRun]);
    const party = factsResult.parties[0]!;
    const source = party.sources[0]!;
    api.on(
      'GET',
      `/api/chunks/${source.chunk_id}`,
      makeChunk({
        id: source.chunk_id!,
        document_id: source.document_id!,
        filename: source.filename!,
        page_no: 1,
        label: '1. oldal',
        text: `Megrendelő: Lakóház Beruházó Zrt.\nVállalkozó: ${source.quote}, cégjegyzékszám: 01-09-987654)`,
      }),
    );
    const { user } = renderTab();
    const parties = await screen.findByTestId('facts-parties');
    const chip = within(parties).getAllByRole('button', { name: /^Forrás megnyitása:/ })[0]!;
    await user.click(chip);
    const passage = await screen.findByTestId('passage-text');
    expect(passage.querySelector('mark')).toHaveTextContent(source.quote);
  });

  it('renders the legal issues as an accordion with strength, legal basis and sourced arguments', async () => {
    mockRuns(installFetchMock(), [issuesRun, factsRun]);
    const { user } = renderTab({ search: '?step=issues' });

    const result = await screen.findByTestId('issues-result');
    expect(screen.getByTestId('review-summary')).toHaveTextContent(
      '7 állításból 5 forrással alátámasztva, 1 ellenőrizendő, 1 forrás nélkül',
    );
    expect(within(result).getByTestId('issues-overall')).toHaveTextContent(/Előzetes értékelés/);

    const items = within(result).getAllByTestId('issue-item');
    expect(items).toHaveLength(3);
    const strengths = within(result)
      .getAllByText(/pozíció$/)
      .map((element) => element.textContent);
    expect(strengths).toEqual(['Erős pozíció', 'Közepes pozíció', 'Gyenge pozíció']);

    const first = items[0]!;
    expect(within(first).getByText('Ptk. 6:238. §')).toBeInTheDocument();
    expect(within(first).getByText('Ptk. 6:247. §')).toBeInTheDocument();
    expect(within(within(first).getByTestId('supporting-points')).getAllByTestId('sources-line')).toHaveLength(2);
    expect(within(first).getByTestId('counter-arguments')).toHaveTextContent('Ellenőrizendő idézet');
    expect(first).toHaveTextContent('A végszámla kézhezvételének igazolása');
    expect(within(items[2]!).getByTestId('supporting-points')).toHaveTextContent('Nincs forrás');

    // Everything starts expanded; collapse / expand all
    const controls = items.map((item) => within(item).getAllByRole('button')[0]!);
    expect(controls.map((control) => control.getAttribute('aria-expanded'))).toEqual(['true', 'true', 'true']);
    await user.click(within(result).getByRole('button', { name: 'Összes becsukása' }));
    expect(controls.map((control) => control.getAttribute('aria-expanded'))).toEqual(['false', 'false', 'false']);
    await user.click(within(result).getByRole('button', { name: 'Összes kinyitása' }));
    expect(controls.map((control) => control.getAttribute('aria-expanded'))).toEqual(['true', 'true', 'true']);
  });

  it('renders the evidence review with status badges and priority-sorted missing evidence', async () => {
    mockRuns(installFetchMock(), [evidenceRun, issuesRun, factsRun]);
    renderTab({ search: '?step=evidence' });

    const result = await screen.findByTestId('evidence-result');
    const missing = within(result).getByTestId('missing-evidence');
    expect(within(missing).getByRole('heading', { name: 'Hiányzó bizonyítékok' })).toBeInTheDocument();
    expect(within(missing).getAllByTestId('missing-item').map((item) => item.getAttribute('data-priority'))).toEqual([
      'high',
      'medium',
      'low',
    ]);
    expect(within(missing).getByText('Magas prioritás')).toBeInTheDocument();
    expect(missing).toHaveTextContent('Miért szükséges: A határidő-meghosszabbodás és a kötbér vitatásához');

    const contradictions = within(result).getByTestId('contradictions');
    expect(within(contradictions).getByRole('heading', { name: 'Ellentmondások' })).toBeInTheDocument();
    expect(contradictions).toHaveTextContent(/március 18\., a megrendelő szerint február 26\./);
    expect(within(contradictions).getAllByRole('button', { name: /^Forrás megnyitása:/ })).toHaveLength(2);

    const statuses = within(result)
      .getAllByTestId('evidence-status')
      .map((badge) => badge.textContent);
    expect(statuses).toEqual(['Alátámasztott', 'Részben alátámasztott', 'Nem alátámasztott', 'Ellentmondásos']);
    const rows = within(result).getAllByTestId('evidence-row');
    expect(rows[2]).toHaveTextContent('Nincs írásos átvételi elismervény és e-napló bejegyzés.');
    expect(rows[2]).toHaveTextContent('E-napló bejegyzés, a tervek átvételi elismervénye');
    expect(within(rows[2]!).getByText('Nincs forrás')).toBeInTheDocument();
    expect(rows[0]).toHaveTextContent('—');
  });

  it('warns when the analysis only covered part of the documents', async () => {
    const truncated = makeRun({
      id: factsRun.id,
      step: 'facts',
      context_info: {
        included_passages: 140,
        total_passages: 400,
        truncated: true,
        estimated_tokens: 149_800,
        excluded_duplicates: 0,
      },
    });
    mockRuns(installFetchMock(), [truncated]);
    renderTab();
    const warning = await screen.findByTestId('truncation-warning');
    expect(warning).toHaveTextContent('Az elemzés 140/400 szakaszt vett figyelembe.');
    expect(warning).toHaveTextContent('Részleges elemzés');
    expect(screen.queryByTestId('duplicates-left-out')).not.toBeInTheDocument();
  });

  it('says how many possible duplicates the run left out, next to its context line', async () => {
    const withCopy = makeRun({
      id: factsRun.id,
      step: 'facts',
      context_info: {
        included_passages: 12,
        total_passages: 12,
        truncated: false,
        estimated_tokens: 4_000,
        excluded_duplicates: 1,
      },
    });
    mockRuns(installFetchMock(), [withCopy]);
    renderTab();
    expect(await screen.findByTestId('duplicates-left-out')).toHaveTextContent(
      'Lehetséges másolatként kihagyott dokumentumok: 1 (az ügyben még meglévő dokumentum másolatai).',
    );
    expect(screen.getByText('Az elemzés az ügy összes (12) iratszakaszát figyelembe vette.')).toBeInTheDocument();
  });

  it('shows the lawyer guidance used for the displayed run', async () => {
    const withGuidance = makeRun({ id: factsRun.id, step: 'facts', instructions: 'Fókuszáljon a kötbérre.' });
    mockRuns(installFetchMock(), [withGuidance]);
    renderTab();
    expect(await screen.findByTestId('instructions-used')).toHaveTextContent('Fókuszáljon a kötbérre.');
  });

  it('renders markup in AI output as inert text (no HTML injection)', async () => {
    const hostile = makeRun({
      id: factsRun.id,
      step: 'facts',
      result: {
        ...factsResult,
        case_summary: '<script>window.__pwned = true</script> Összefoglaló <b>vastag</b>',
        parties: [{ ...factsResult.parties[0]!, name: '<img src=x onerror="alert(1)">' }],
        open_questions: ['<a href="javascript:alert(1)">kattints</a>'],
      },
    });
    mockRuns(installFetchMock(), [hostile]);
    const { container } = renderTab();
    const summary = await screen.findByTestId('facts-summary');
    expect(summary).toHaveTextContent('<script>window.__pwned = true</script> Összefoglaló <b>vastag</b>');
    expect(screen.getByText('<img src=x onerror="alert(1)">')).toBeInTheDocument();
    expect(screen.getByText('<a href="javascript:alert(1)">kattints</a>')).toBeInTheDocument();
    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('b')).toBeNull();
    expect(container.querySelector('a[href^="javascript"]')).toBeNull();
    expect((window as unknown as { __pwned?: boolean }).__pwned).toBeUndefined();
  });

  it('shows an explicit notice when a succeeded run has no usable result', async () => {
    mockRuns(installFetchMock(), [makeRun({ id: factsRun.id, step: 'facts', result: 'not-an-object' })]);
    renderTab();
    expect(await screen.findByTestId('result-unavailable')).toHaveTextContent(
      'Az elemzés eredménye nem jeleníthető meg',
    );
  });
});

describe('AnalysisTab – history', () => {
  it('shows the latest succeeded run by default and lets the user pick another run', async () => {
    const failed = makeRun({
      id: 'a0000009-0000-4000-8000-000000000009',
      step: 'facts',
      status: 'failed',
      created_at: '2026-10-17T10:00:00Z',
      completed_at: '2026-10-17T10:00:30Z',
      error_code: 'ai_output_truncated',
    });
    mockRuns(installFetchMock(), [failed, factsRun]);
    const { user } = renderTab();

    expect(await screen.findByTestId('facts-result')).toBeInTheDocument();
    const select = screen.getByTestId('run-history') as HTMLInputElement;
    expect(select.value).toMatch(/· Sikeres · Dr\. Szabó Péter$/);

    await user.click(select);
    await user.click(await screen.findByRole('option', { name: /Sikertelen/ }));
    expect(await screen.findByTestId('run-failed')).toHaveTextContent(
      'Az MI-válasz túl hosszú lett és csonkolódott. Szűkítse a kérést, majd próbálja újra.',
    );
    expect(screen.getByText('Az elemzés nem sikerült')).toBeInTheDocument();
    expect(screen.queryByTestId('facts-result')).not.toBeInTheDocument();
  });

  it('translates the error code of a failed run (ai_refused)', async () => {
    const refused = makeRun({ id: factsRun.id, step: 'facts', status: 'failed', error_code: 'ai_refused' });
    mockRuns(installFetchMock(), [refused]);
    renderTab();
    const failure = await screen.findByTestId('run-failed');
    expect(failure).toHaveTextContent('Az MI-modell elutasította a kérés teljesítését.');
    expect(failure).not.toHaveTextContent('refused');
    expect(stepButton('facts')).toHaveAttribute('data-state', 'failed');
  });
});

describe('AnalysisTab – running analyses', () => {
  it('lets an editor start a run with guidance (CSRF header, trimmed body) and shows the queued status', async () => {
    document.cookie = 'vd_csrf=csrf-token-1; path=/';
    const api = installFetchMock();
    const queued = makeRun({
      id: 'a0000010-0000-4000-8000-000000000010',
      step: 'facts',
      status: 'queued',
      completed_at: null,
      instructions: 'Fókuszáljon a kötbérre.',
    });
    let started = false;
    api.on('GET', LIST_PATH, () => jsonResponse(started ? [summaryOf(queued)] : []));
    api.on('GET', detailPath(queued.id), queued);
    api.on('POST', LIST_PATH, () => {
      started = true;
      return jsonResponse(queued, { status: 202 });
    });

    const { user } = renderTab();
    const input = await screen.findByLabelText(/Ügyvédi iránymutatás/);
    await user.click(input);
    await user.paste('  Fókuszáljon a kötbérre.  ');
    expect(screen.getByTestId('guidance-counter')).toHaveTextContent('27 / 4000 karakter');
    await user.click(screen.getByRole('button', { name: 'Elemzés indítása' }));

    const status = await screen.findByTestId('run-status');
    expect(status).toHaveTextContent('Az elemzés sorban áll');
    const [post] = api.callsTo('POST', LIST_PATH);
    expect(post?.body).toEqual({ step: 'facts', instructions: 'Fókuszáljon a kötbérre.' });
    expect(post?.headers.get('X-CSRF-Token')).toBe('csrf-token-1');
    expect(screen.getByRole('button', { name: 'Újrafuttatás' })).toBeDisabled();
    expect(screen.getByText(/Ehhez a lépéshez már fut egy elemzés/)).toBeInTheDocument();
  });

  it('omits empty guidance from the request', async () => {
    const api = installFetchMock();
    const queued = makeRun({ id: 'a0000011-0000-4000-8000-000000000011', step: 'facts', status: 'queued' });
    api.on('GET', LIST_PATH, []);
    api.on('POST', LIST_PATH, () => jsonResponse(queued, { status: 202 }));
    api.on('GET', detailPath(queued.id), queued);
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: 'Elemzés indítása' }));
    await vi.waitFor(() => expect(api.callsTo('POST', LIST_PATH)).toHaveLength(1));
    expect(api.callsTo('POST', LIST_PATH)[0]?.body).toEqual({ step: 'facts' });
  });

  it('polls while a run is running and shows the result when it succeeds, then stops polling', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = installFetchMock();
    const running = makeRun({ id: factsRun.id, step: 'facts', status: 'running', completed_at: null });
    let listCalls = 0;
    api.on('GET', LIST_PATH, () => {
      listCalls += 1;
      return jsonResponse([summaryOf(listCalls === 1 ? running : factsRun)]);
    });
    api.on('GET', detailPath(factsRun.id), factsRun);

    renderTab();
    const status = await screen.findByTestId('run-status');
    expect(status).toHaveAttribute('data-status', 'running');
    expect(status).toHaveTextContent('Az elemzés folyamatban van');
    expect(stepButton('facts')).toHaveAttribute('data-state', 'active');
    expect(api.callsTo('GET', detailPath(factsRun.id))).toHaveLength(0);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(ANALYSIS_POLL_INTERVAL_MS + 50);
    });
    expect(await screen.findByTestId('facts-result')).toBeInTheDocument();
    expect(screen.queryByTestId('run-status')).not.toBeInTheDocument();
    expect(listCalls).toBe(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(ANALYSIS_POLL_INTERVAL_MS * 3);
    });
    expect(listCalls).toBe(2);
  });

  it('translates start errors: ai_budget_exceeded', async () => {
    const api = mockRuns(installFetchMock(), []);
    api.on('POST', LIST_PATH, () => errorResponse(402, 'ai_budget_exceeded'));
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: 'Elemzés indítása' }));
    expect(
      await screen.findByText('Az iroda havi MI-költségkerete elfogyott. Forduljon az adminisztrátorhoz.'),
    ).toBeInTheDocument();
  });

  it('says before the click that the AI budget is used up: Run analysis and Run again are disabled', async () => {
    const paused = 'Az MI-funkciók szünetelnek, amíg egy adminisztrátor meg nem emeli az iroda MI-költségkeretét.';
    const api = mockRuns(installFetchMock(), [factsRun]);
    const { user } = renderTab({ me: makeMe({ firm: makeFirm({ ai_available: false }) }) });
    const rerun = await screen.findByRole('button', { name: 'Újrafuttatás' });
    expect(screen.getByTestId('ai-paused-notice')).toHaveTextContent(paused);
    expect(rerun).toHaveAttribute('aria-disabled', 'true');
    await user.click(rerun);
    await user.hover(rerun);
    expect(await screen.findByRole('tooltip')).toHaveTextContent(paused);

    await user.click(stepButton('issues'));
    const run = await screen.findByRole('button', { name: 'Elemzés indítása' });
    expect(run).toHaveAttribute('aria-disabled', 'true');
    await user.click(run);
    expect(api.callsTo('POST', LIST_PATH)).toHaveLength(0);
  });

  it('follows a 402 ai_budget_exceeded without a reload', async () => {
    const api = mockRuns(installFetchMock(), []);
    api.on('POST', LIST_PATH, () => errorResponse(402, 'ai_budget_exceeded'));
    api.on('GET', '/api/auth/me', makeMe({ firm: makeFirm({ ai_available: false }) }));
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: 'Elemzés indítása' }));
    expect(await screen.findByTestId('ai-paused-notice')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Elemzés indítása' })).toHaveAttribute('aria-disabled', 'true');
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);
  });

  it('translates start errors: no_documents_ready, with a link to the documents tab', async () => {
    const api = mockRuns(installFetchMock(), []);
    api.on('POST', LIST_PATH, () => errorResponse(409, 'no_documents_ready'));
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: 'Elemzés indítása' }));
    expect(await screen.findByText(/Az ügyben még nincs feldolgozott dokumentum/)).toBeInTheDocument();
    await user.click(screen.getByRole('link', { name: 'Ugrás a dokumentumokhoz' }));
    expect(await screen.findByTestId('documents-page')).toBeInTheDocument();
  });

  it('on analysis_in_progress it explains the conflict and loads the running run of a colleague', async () => {
    const api = installFetchMock();
    const running = makeRun({ id: factsRun.id, step: 'facts', status: 'running', completed_at: null });
    let conflict = false;
    api.on('GET', LIST_PATH, () => jsonResponse(conflict ? [summaryOf(running)] : []));
    api.on('POST', LIST_PATH, () => {
      conflict = true;
      return errorResponse(409, 'analysis_in_progress');
    });
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: 'Elemzés indítása' }));
    expect(
      await screen.findByText('Ehhez a lépéshez már fut egy elemzés. Várja meg a befejezését.'),
    ).toBeInTheDocument();
    expect(await screen.findByTestId('run-status')).toHaveAttribute('data-status', 'running');
  });

  it("removes the 'already running' error once the colleague's run has finished", async () => {
    // Two tabs: this one has not seen the colleague's run yet, so its Run button is still enabled.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = mockDocuments(installFetchMock());
    const running = makeRun({ id: factsRun.id, step: 'facts', status: 'running', completed_at: null });
    let phase: 'idle' | 'running' | 'done' = 'idle';
    api.on('GET', LIST_PATH, () =>
      jsonResponse(phase === 'idle' ? [] : [summaryOf(phase === 'running' ? running : factsRun)]),
    );
    api.on('GET', detailPath(factsRun.id), factsRun);
    api.on('POST', LIST_PATH, () => {
      phase = 'running';
      return errorResponse(409, 'analysis_in_progress');
    });
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: 'Elemzés indítása' }));
    expect(await screen.findByText(CONFLICT_MESSAGE)).toBeInTheDocument();
    expect(await screen.findByTestId('run-status')).toHaveAttribute('data-status', 'running');
    expect(screen.getByText(CONFLICT_MESSAGE)).toBeInTheDocument(); // kept while the step is busy

    phase = 'done';
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ANALYSIS_POLL_INTERVAL_MS + 50);
    });
    expect(await screen.findByTestId('facts-result')).toBeInTheDocument();
    expect(screen.queryByTestId('run-status')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Újrafuttatás' })).toBeEnabled();
    expect(screen.queryByText(CONFLICT_MESSAGE)).not.toBeInTheDocument();
  });

  it("removes the 'already running' error when the colleague's run had already finished", async () => {
    // The colleague's run finished before this tab reloaded its run list: the step is never seen busy.
    const api = mockDocuments(installFetchMock());
    let finished = false;
    api.on('GET', LIST_PATH, () => jsonResponse(finished ? [summaryOf(factsRun)] : []));
    api.on('GET', detailPath(factsRun.id), factsRun);
    api.on('POST', LIST_PATH, () => {
      finished = true;
      return errorResponse(409, 'analysis_in_progress');
    });
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: 'Elemzés indítása' }));
    expect(await screen.findByTestId('facts-result')).toBeInTheDocument();
    await vi.waitFor(() => expect(screen.queryByText(CONFLICT_MESSAGE)).not.toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'Újrafuttatás' })).toBeEnabled();
  });

  it('keeps a start error with its step: another step shows no error', async () => {
    // The Stepper renders the active step's panel in one slot; the run form of one step used to be reused for the
    // next one, with its error.
    const api = mockRuns(installFetchMock(), []);
    api.on('POST', LIST_PATH, () => errorResponse(402, 'ai_budget_exceeded'));
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: 'Elemzés indítása' }));
    const budget = 'Az iroda havi MI-költségkerete elfogyott. Forduljon az adminisztrátorhoz.';
    expect(await screen.findByText(budget)).toBeInTheDocument();

    await user.click(stepButton('issues'));
    expect(await screen.findByTestId('step-panel-issues')).toBeInTheDocument();
    expect(screen.queryByText(budget)).not.toBeInTheDocument();
  });

  it("does not show one step's 'already running' error on another step", async () => {
    const api = mockDocuments(installFetchMock());
    const running = makeRun({ id: issuesRun.id, step: 'issues', status: 'running', completed_at: null });
    let conflict = false;
    api.on('GET', LIST_PATH, () => jsonResponse(conflict ? [summaryOf(running)] : []));
    api.on('GET', detailPath(running.id), running);
    api.on('POST', LIST_PATH, () => {
      conflict = true;
      return errorResponse(409, 'analysis_in_progress');
    });
    const { user } = renderTab({ search: '?step=issues' });
    await user.click(await screen.findByRole('button', { name: 'Elemzés indítása' }));
    expect(await screen.findByText(CONFLICT_MESSAGE)).toBeInTheDocument();
    expect(await screen.findByTestId('run-status')).toBeInTheDocument();

    await user.click(stepButton('facts'));
    expect(await screen.findByTestId('step-panel-facts')).toBeInTheDocument();
    expect(screen.queryByText(CONFLICT_MESSAGE)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Elemzés indítása' })).toBeEnabled();
  });

  it('shows the translated error when the run list cannot be loaded', async () => {
    installFetchMock().on('GET', LIST_PATH, () => errorResponse(404, 'not_found'));
    renderTab();
    expect(
      await screen.findByText('A keresett elem nem található, vagy nincs jogosultsága a megtekintéséhez.'),
    ).toBeInTheDocument();
  });
});

describe('AnalysisTab – permissions and guidance', () => {
  it.each<CaseRole | null>(['viewer', null])('role %s can read results but cannot run analyses', async (role) => {
    const api = mockRuns(installFetchMock(), [factsRun]);
    renderTab({ role });
    expect(await screen.findByTestId('facts-result')).toBeInTheDocument();
    expect(screen.getByTestId('read-only-notice')).toHaveTextContent(
      'Megtekintő jogosultsággal az elemzések eredményét megtekintheti, de új elemzést nem indíthat.',
    );
    expect(screen.queryByRole('button', { name: /Elemzés indítása|Újrafuttatás/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Ügyvédi iránymutatás/)).not.toBeInTheDocument();
    expect(api.callsTo('POST', LIST_PATH)).toHaveLength(0);
  });

  it('recommends completing earlier steps without blocking (soft gate)', async () => {
    mockRuns(installFetchMock(), []);
    const { user } = renderTab({ search: '?step=evidence' });
    const gate = await screen.findByTestId('soft-gate');
    expect(gate).toHaveTextContent('Javasolt sorrend');
    expect(gate).toHaveTextContent('Még nem készült el: 1. Tények és felek, 2. Jogi kérdések.');
    expect(screen.getByRole('button', { name: 'Elemzés indítása' })).toBeEnabled();

    await user.click(within(gate).getByRole('button', { name: 'Ugrás: 1. Tények és felek' }));
    expect(await screen.findByTestId('step-panel-facts')).toBeInTheDocument();
    expect(screen.queryByTestId('soft-gate')).not.toBeInTheDocument();
  });

  it('flags a result computed before a newer result of an earlier step', async () => {
    const newerFacts = makeRun({
      id: 'a0000012-0000-4000-8000-000000000012',
      step: 'facts',
      created_at: '2026-10-17T11:00:00Z',
      completed_at: '2026-10-17T11:02:00Z',
    });
    mockRuns(installFetchMock(), [newerFacts, issuesRun, factsRun]);
    renderTab({ search: '?step=issues' });
    expect(await screen.findByTestId('outdated-warning')).toHaveTextContent(
      'Az alábbi eredmény elkészülte óta frissült: 1. Tények és felek.',
    );
  });

  it('keeps per-step guidance when switching steps', async () => {
    mockRuns(installFetchMock(), []);
    const { user } = renderTab();
    await user.click(await screen.findByLabelText(/Ügyvédi iránymutatás/));
    await user.paste('Tényállás fókusz');
    await user.click(stepButton('issues'));
    expect(await screen.findByTestId('step-panel-issues')).toBeInTheDocument();
    expect(screen.getByLabelText(/Ügyvédi iránymutatás/)).toHaveValue('');
    await user.click(stepButton('facts'));
    expect(await screen.findByLabelText(/Ügyvédi iránymutatás/)).toHaveValue('Tényállás fókusz');
  });

  it('shows the Indian guidance example to an India-profile firm and the general one otherwise', async () => {
    mockRuns(installFetchMock(), []);
    const india = renderTab({ me: makeMe({ locale: 'en', firm: makeIndiaFirm() }) });
    expect(await screen.findByTestId('guidance-input')).toHaveAttribute(
      'placeholder',
      'E.g. Focus on the security-cheque defence and the alleged cash payment.',
    );
    india.unmount();

    mockRuns(installFetchMock(), []);
    renderTab({ me: makeMe({ locale: 'en' }) });
    expect(await screen.findByTestId('guidance-input')).toHaveAttribute(
      'placeholder',
      'E.g. Focus on the legal basis of the penalty claim and the possibility of set-off.',
    );
  });
});

describe('AnalysisTab – sources of a deleted document', () => {
  // The handover minutes (02_atadas_atveteli_jegyzokonyv.docx) were deleted after the run; two statements of the
  // facts result cite them (a party and a timeline event).
  const handoverChip = /^Forrás megnyitása \(a dokumentumot törölték\): 02_atadas/;

  it('greys their chips, notes them in the review banner and shows the stored quote in the drawer', async () => {
    const api = mockRuns(installFetchMock(), [factsRun]);
    mockDocuments(api, ['contract', 'invoice', 'emails', 'demand']);
    const { user } = renderTab();
    const result = await screen.findByTestId('facts-result');

    const deletedChips = await within(result).findAllByRole('button', { name: handoverChip });
    expect(deletedChips).toHaveLength(2);
    for (const chip of deletedChips) expect(chip).toHaveAttribute('data-deleted', 'true');
    // The other chips are unchanged.
    expect(within(result).getAllByRole('button', { name: /^Forrás megnyitása:/ })).toHaveLength(9);
    expect(screen.getByTestId('deleted-sources')).toHaveTextContent(
      'A futtatás óta az ügyből törölt dokumentumra hivatkozó állítások: 2. Ezek forrásainál csak a tárolt idézet ' +
        'látható, a hivatkozott szakaszok már nem léteznek.',
    );
    // The run's own verification counts stay as they were.
    expect(screen.getByTestId('review-summary')).toHaveTextContent(
      '12 állításból 9 forrással alátámasztva, 2 ellenőrizendő, 1 forrás nélkül',
    );

    const party = factsResult.parties[2]!; // Bodnár Zoltán, cited from the handover minutes
    await user.click(within(screen.getByTestId('facts-parties')).getByRole('button', { name: handoverChip }));
    const deleted = await screen.findByTestId('document-deleted');
    expect(deleted).toHaveTextContent('A hivatkozott dokumentumot törölték az ügyből. A tárolt idézet látható.');
    expect(within(deleted).getByTestId('stored-quote')).toHaveTextContent(party.sources[0]!.quote);
    expect(screen.queryByText(/nincs jogosultsága/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Újrapróbálás' })).not.toBeInTheDocument();
    expect(api.callsTo('GET', /^\/api\/chunks\//)).toHaveLength(0);
  });

  it('loads a document list older than the result again before it calls a document deleted', async () => {
    // The list was loaded before a colleague uploaded the handover minutes, which the run then cited.
    const api = mockRuns(installFetchMock(), [factsRun]);
    let listCalls = 0;
    api.on('GET', DOCUMENTS_PATH, () => {
      listCalls += 1;
      return jsonResponse(documentsOf(listCalls === 1 ? ['contract', 'invoice', 'emails', 'demand'] : ALL_DOCS));
    });
    api.on('GET', detailPath(factsRun.id), async () => {
      await new Promise((resolve) => setTimeout(resolve, 50));
      return jsonResponse(factsRun);
    });
    renderTab();
    const result = await screen.findByTestId('facts-result');
    await vi.waitFor(() => expect(listCalls).toBe(2));
    await vi.waitFor(() =>
      expect(within(result).getAllByRole('button', { name: /^Forrás megnyitása:/ })).toHaveLength(11),
    );
    expect(within(result).queryByRole('button', { name: handoverChip })).not.toBeInTheDocument();
    expect(screen.queryByTestId('deleted-sources')).not.toBeInTheDocument();
  });

  it('keeps every chip as it was while the document list is unavailable', async () => {
    const api = mockRuns(installFetchMock(), [factsRun]);
    api.on('GET', DOCUMENTS_PATH, () => errorResponse(500, 'internal_error'));
    renderTab();
    const result = await screen.findByTestId('facts-result');
    await vi.waitFor(() => expect(api.callsTo('GET', DOCUMENTS_PATH)).toHaveLength(1));
    expect(within(result).getAllByRole('button', { name: /^Forrás megnyitása:/ })).toHaveLength(11);
    expect(within(result).queryByRole('button', { name: handoverChip })).not.toBeInTheDocument();
    expect(screen.queryByTestId('deleted-sources')).not.toBeInTheDocument();
  });
});

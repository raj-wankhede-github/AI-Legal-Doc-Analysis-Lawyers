import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { AdminJob } from '../../api/admin';
import { CASE_ID, makeJob } from '../../features/admin/__tests__/adminFixtures';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin } from '../../test/fixtures';
import { LocationDisplay, renderWithProviders } from '../../test/utils';
import AdminJobsPage from '../AdminJobsPage';

const FAILED = makeJob();
const SUCCEEDED = makeJob({
  id: '99999999-9999-4999-8999-999999999902',
  kind: 'analysis.run',
  status: 'succeeded',
  attempts: 1,
  last_error: null,
  case_id: null,
});

function setup(items: AdminJob[] = [FAILED, SUCCEEDED]): FetchMock {
  return installFetchMock().on('GET', '/api/admin/jobs', () => jsonResponse({ items, total: items.length }));
}

function render(route = '/admin/jobs') {
  return renderWithProviders(
    <>
      <AdminJobsPage />
      <LocationDisplay />
    </>,
    { me: makeAdmin(), route },
  );
}

function lastJobsQuery(api: FetchMock): string {
  const calls = api.callsTo('GET', '/api/admin/jobs');
  return calls[calls.length - 1]?.url.search ?? '';
}

describe('AdminJobsPage', () => {
  it('lists jobs with status, attempts, translated error and case link; retry only for failed jobs', async () => {
    const api = setup();
    render();
    expect(screen.getByRole('heading', { level: 2, name: 'Feladatok' })).toBeInTheDocument();
    const rows = await screen.findAllByTestId('job-row');
    expect(lastJobsQuery(api)).toBe('?limit=50&offset=0');

    const failed = rows[0]!;
    expect(within(failed).getByText('Dokumentumfeldolgozás')).toBeInTheDocument();
    expect(within(failed).getByText('Sikertelen')).toBeInTheDocument();
    expect(within(failed).getByText('3 / 3')).toBeInTheDocument();
    expect(within(failed).getByText(/A PDF jelszóval védett vagy titkosított/)).toBeInTheDocument();
    expect(within(failed).getByText('pdf_encrypted: The PDF is encrypted')).toBeInTheDocument();
    expect(within(failed).getByRole('link', { name: 'Ügy megnyitása' })).toHaveAttribute('href', `/cases/${CASE_ID}`);
    // The name starts with the word the button shows (WCAG 2.5.3 "label in name", OB-19).
    expect(within(failed).getByRole('button', { name: 'Újraindítás: Dokumentumfeldolgozás feladat' })).toHaveTextContent(
      /^Újraindítás$/,
    );

    const succeeded = rows[1]!;
    expect(within(succeeded).getByText('MI-elemzés')).toBeInTheDocument();
    expect(within(succeeded).getByText('Sikeres')).toBeInTheDocument();
    expect(within(succeeded).queryByRole('button', { name: /újraindítása/ })).not.toBeInTheDocument();
  });

  it('filters by status with tabs (kept in the URL)', async () => {
    const api = setup();
    const { user } = render();
    await screen.findAllByTestId('job-row');
    await user.click(screen.getByRole('tab', { name: 'Sikertelen' }));
    await waitFor(() => expect(lastJobsQuery(api)).toBe('?status=failed&limit=50&offset=0'));
    expect(screen.getByTestId('location')).toHaveTextContent('/admin/jobs?status=failed');
    await user.click(screen.getByRole('tab', { name: 'Összes' }));
    await waitFor(() => expect(lastJobsQuery(api)).toBe('?limit=50&offset=0'));
  });

  it('ignores an unknown status in the URL', async () => {
    const api = setup();
    render('/admin/jobs?status=hacked');
    await screen.findAllByTestId('job-row');
    expect(lastJobsQuery(api)).toBe('?limit=50&offset=0');
    expect(screen.getByRole('tab', { name: 'Összes' })).toHaveAttribute('aria-selected', 'true');
  });

  it('retries a failed job after confirmation and refreshes the list', async () => {
    const api = setup();
    api.on('POST', `/api/admin/jobs/${FAILED.id}/retry`, () => {
      api.on('GET', '/api/admin/jobs', { items: [{ ...FAILED, status: 'queued', attempts: 0, last_error: null }], total: 1 });
      return jsonResponse({ ...FAILED, status: 'queued', attempts: 0, last_error: null }, { status: 202 });
    });
    const { user } = render();
    await screen.findAllByTestId('job-row');

    await user.click(screen.getByRole('button', { name: 'Újraindítás: Dokumentumfeldolgozás feladat' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/újra a várakozási sorba kerül/)).toBeInTheDocument();
    expect(api.callsTo('POST', `/api/admin/jobs/${FAILED.id}/retry`)).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Újraindítás' }));

    await waitFor(() => expect(api.callsTo('POST', `/api/admin/jobs/${FAILED.id}/retry`)).toHaveLength(1));
    expect(await screen.findByText('A feladat újra a várakozási sorba került.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId('job-row')).toHaveAttribute('data-status', 'queued'));
    expect(screen.getByText('Amíg van várakozó vagy futó feladat, a lista 5 másodpercenként frissül.')).toBeInTheDocument();
  });

  it('explains why a job cannot be retried', async () => {
    const api = setup([FAILED]);
    api.on('POST', `/api/admin/jobs/${FAILED.id}/retry`, () =>
      errorResponse(409, 'job_not_retryable', { details: { reason: 'target_missing' } }),
    );
    const { user } = render();
    await screen.findAllByTestId('job-row');
    await user.click(screen.getByRole('button', { name: 'Újraindítás: Dokumentumfeldolgozás feladat' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Újraindítás' }));
    expect(await screen.findByText('A feladathoz tartozó dokumentum, elemzés vagy tervezet már nem létezik.')).toBeInTheDocument();
    expect(screen.getByText('A feladat nem indítható újra')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('says so when the job no longer exists (404): the list refresh removes its row and the dialog with it', async () => {
    const api = setup([FAILED, SUCCEEDED]);
    api.on('POST', `/api/admin/jobs/${FAILED.id}/retry`, () => {
      // Deleted with its document meanwhile: the fresh list no longer has it.
      api.on('GET', '/api/admin/jobs', { items: [SUCCEEDED], total: 1 });
      return errorResponse(404, 'not_found');
    });
    const { user } = render();
    await screen.findAllByTestId('job-row');
    const listLoads = api.callsTo('GET', '/api/admin/jobs').length;
    await user.click(screen.getByRole('button', { name: 'Újraindítás: Dokumentumfeldolgozás feladat' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Újraindítás' }));

    expect(
      await screen.findByText('A feladat már nem létezik, például mert a dokumentumát törölték. A lista frissült.'),
    ).toBeInTheDocument();
    expect(screen.getByText('A feladat nem indítható újra')).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByTestId('job-row')).toHaveLength(1));
    expect(api.callsTo('GET', '/api/admin/jobs').length).toBeGreaterThan(listLoads);
    expect(screen.getByTestId('job-row')).toHaveAttribute('data-status', 'succeeded');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(screen.queryByText('A feladat újra a várakozási sorba került.')).not.toBeInTheDocument();
    expect(api.callsTo('POST', `/api/admin/jobs/${FAILED.id}/retry`)).toHaveLength(1);
  });

  it('keeps the dialog open with the translated error for other failures', async () => {
    const api = setup([FAILED]);
    api.on('POST', `/api/admin/jobs/${FAILED.id}/retry`, () => errorResponse(403, 'forbidden'));
    const { user } = render();
    await screen.findAllByTestId('job-row');
    await user.click(screen.getByRole('button', { name: 'Újraindítás: Dokumentumfeldolgozás feladat' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Újraindítás' }));
    expect(await within(dialog).findByText('Nincs jogosultsága ehhez a művelethez.')).toBeInTheDocument();
  });

  it('shows an empty state', async () => {
    setup([]);
    render();
    expect(await screen.findByText('Nincs a szűrőnek megfelelő feladat.')).toBeInTheDocument();
  });
});

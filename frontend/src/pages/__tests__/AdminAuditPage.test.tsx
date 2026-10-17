import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { AuditEntry } from '../../api/admin';
import {
  ADMIN_ID,
  ASSISTANT_ID,
  CASE_ID,
  makeAuditEntry,
  makeUsers,
} from '../../features/admin/__tests__/adminFixtures';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin } from '../../test/fixtures';
import { LocationDisplay, renderWithProviders } from '../../test/utils';
import AdminAuditPage from '../AdminAuditPage';

function setup(items: AuditEntry[] = [makeAuditEntry()], total = items.length): FetchMock {
  return installFetchMock()
    .on('GET', '/api/admin/users', makeUsers())
    .on('GET', '/api/admin/audit', () => jsonResponse({ items, total }));
}

function render(route = '/admin/audit') {
  return renderWithProviders(
    <>
      <AdminAuditPage />
      <LocationDisplay />
    </>,
    { me: makeAdmin(), route },
  );
}

function lastAuditQuery(api: FetchMock): string {
  const calls = api.callsTo('GET', '/api/admin/audit');
  return calls[calls.length - 1]?.url.search ?? '';
}

beforeEach(() => {
  // jsdom has no object URLs; saveBlob uses them for downloads.
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, writable: true, value: vi.fn(() => 'blob:mock') });
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, writable: true, value: vi.fn() });
});

describe('AdminAuditPage', () => {
  it('lists entries with translated actions and expandable JSON details as plain text', async () => {
    setup([
      makeAuditEntry(),
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888802',
        action: 'case.member.added',
        actor: null,
        case_id: CASE_ID,
        details: null,
      }),
    ]);
    const { user, container } = render();
    expect(screen.getByRole('heading', { level: 2, name: 'Naplózás' })).toBeInTheDocument();
    const rows = await screen.findAllByTestId('audit-row');
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByText('Sikeres bejelentkezés')).toBeInTheDocument();
    expect(within(rows[0]!).getByText('auth.login.success')).toBeInTheDocument();
    expect(within(rows[0]!).getByText('Dr. Kovács Anna')).toBeInTheDocument();
    expect(within(rows[1]!).getByText('Ügytag hozzáadva')).toBeInTheDocument();
    expect(within(rows[1]!).getByText('Rendszer / ismeretlen')).toBeInTheDocument();
    expect(screen.getByTestId('audit-total')).toHaveTextContent('Összesen: 2');

    await user.click(within(rows[0]!).getByRole('button', { name: 'Részletek' }));
    const json = await screen.findByTestId('audit-details-json');
    expect(json.textContent).toBe('{\n  "method": "password",\n  "note": "<script>alert(1)</script>"\n}');
    expect(container.querySelector('script')).toBeNull();
    expect(within(rows[0]!).getByRole('button', { name: 'Részletek elrejtése' })).toHaveAttribute('aria-expanded', 'true');

    await user.click(within(rows[1]!).getByRole('button', { name: 'Részletek' }));
    const detailRows = screen.getAllByTestId('audit-details-row');
    expect(within(detailRows[1]!).getByText('Nincsenek további adatok.')).toBeInTheDocument();
    expect(within(detailRows[1]!).getByRole('link', { name: 'Ügy megnyitása' })).toHaveAttribute('href', `/cases/${CASE_ID}`);
  });

  it('builds the API query string from the action, actor and date filters', async () => {
    const api = setup();
    const { user } = render();
    await screen.findAllByTestId('audit-row');
    expect(lastAuditQuery(api)).toBe('?limit=50&offset=0');

    await user.click(screen.getByRole('combobox', { name: 'Művelettípus' }));
    await user.click(await screen.findByRole('option', { name: 'Felhasználók (user.)' }));
    await waitFor(() => expect(lastAuditQuery(api)).toBe('?action=user.&limit=50&offset=0'));

    await user.click(screen.getByRole('combobox', { name: 'Végrehajtó' }));
    // Deactivated users stay selectable: their history matters in investigations.
    await user.click(await screen.findByRole('option', { name: /Nagy Eszter .*\(inaktív\)/ }));
    await waitFor(() =>
      expect(lastAuditQuery(api)).toBe(`?action=user.&actor_id=${ASSISTANT_ID}&limit=50&offset=0`),
    );

    fireEvent.change(screen.getByLabelText('Ettől a naptól'), { target: { value: '2026-10-01' } });
    fireEvent.change(screen.getByLabelText('Eddig a napig'), { target: { value: '2026-10-17' } });
    await waitFor(() =>
      expect(lastAuditQuery(api)).toBe(
        `?action=user.&actor_id=${ASSISTANT_ID}&from=2026-10-01&to=2026-10-17&limit=50&offset=0`,
      ),
    );
    expect(screen.getByTestId('location')).toHaveTextContent(
      `/admin/audit?action=user.&actor=${ASSISTANT_ID}&from=2026-10-01&to=2026-10-17`,
    );

    // An inverted range is reported and never sent.
    const calls = api.callsTo('GET', '/api/admin/audit').length;
    fireEvent.change(screen.getByLabelText('Ettől a naptól'), { target: { value: '2026-10-20' } });
    expect(await screen.findByText('A kezdőnap nem lehet későbbi a záró napnál.')).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/admin/audit')).toHaveLength(calls);
    expect(screen.getByTestId('audit-export-link')).not.toHaveAttribute('href');

    await user.click(screen.getByRole('button', { name: 'Szűrők törlése' }));
    await waitFor(() => expect(lastAuditQuery(api)).toBe('?limit=50&offset=0'));
    expect(screen.getByTestId('location')).toHaveTextContent(/^\/admin\/audit$/);
  });

  it('reads filters from a deep link and ignores malformed parameters', async () => {
    const api = setup();
    render(`/admin/audit?action=auth.&actor=${ADMIN_ID}&from=2026-10-01&to=bogus&page=0`);
    await screen.findAllByTestId('audit-row');
    expect(lastAuditQuery(api)).toBe(`?action=auth.&actor_id=${ADMIN_ID}&from=2026-10-01&limit=50&offset=0`);
    expect(screen.getByRole('combobox', { name: 'Művelettípus' })).toHaveValue(
      'Bejelentkezés és fiókbiztonság (auth.)',
    );
  });

  it('paginates with limit/offset', async () => {
    const items = Array.from({ length: 50 }, (_, index) =>
      makeAuditEntry({ id: `88888888-8888-4888-8888-${String(index).padStart(12, '0')}` }),
    );
    const api = setup(items, 120);
    const { user } = render();
    await screen.findAllByTestId('audit-row');
    const pagination = screen.getByRole('navigation', { name: 'Lapozás a naplóban' });
    await user.click(within(pagination).getByRole('button', { name: '2' }));
    await waitFor(() => expect(lastAuditQuery(api)).toBe('?limit=50&offset=50'));
    expect(screen.getByTestId('location')).toHaveTextContent('/admin/audit?page=2');
  });

  it('offers a CSV export link with the current filters and downloads it', async () => {
    const api = setup();
    api.on(
      'GET',
      '/api/admin/audit/export.csv',
      () =>
        new Response('﻿created_at,action\r\n', {
          status: 200,
          headers: {
            'Content-Type': 'text/csv; charset=utf-8',
            'Content-Disposition': 'attachment; filename="verdictum-audit-20261017-100000.csv"',
            'X-Total-Count': '1',
            'X-Export-Truncated': 'false',
          },
        }),
    );
    const { user } = render(`/admin/audit?action=auth.&from=2026-10-01`);
    await screen.findAllByTestId('audit-row');
    const link = screen.getByRole('link', { name: 'CSV exportálás' });
    expect(link).toHaveAttribute('href', '/api/admin/audit/export.csv?action=auth.&from=2026-10-01');

    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    await user.click(link);
    await waitFor(() => expect(api.callsTo('GET', '/api/admin/audit/export.csv')).toHaveLength(1));
    expect(api.callsTo('GET', '/api/admin/audit/export.csv')[0]?.url.search).toBe('?action=auth.&from=2026-10-01');
    expect(await screen.findByText('A napló CSV-fájlja letöltve.')).toBeInTheDocument();
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
    expect(clickSpy).toHaveBeenCalled();
  });

  it('warns about truncated exports and reports export errors', async () => {
    const api = setup();
    api.once(
      'GET',
      '/api/admin/audit/export.csv',
      () =>
        new Response('x\r\n', {
          status: 200,
          headers: { 'Content-Type': 'text/csv', 'X-Export-Truncated': 'true', 'X-Total-Count': '150000' },
        }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    const { user } = render();
    await screen.findAllByTestId('audit-row');
    await user.click(screen.getByRole('link', { name: 'CSV exportálás' }));
    expect(await screen.findByText(/elérte a 100 000 soros korlátot/)).toBeInTheDocument();

    api.on('GET', '/api/admin/audit/export.csv', () => errorResponse(429, 'rate_limited'));
    await user.click(screen.getByRole('link', { name: 'CSV exportálás' }));
    expect(await screen.findByText('A CSV-exportálás nem sikerült')).toBeInTheDocument();
    expect(screen.getByText(/Túl sok kérés rövid időn belül/)).toBeInTheDocument();
  });

  it('shows an empty state', async () => {
    setup([]);
    render();
    expect(await screen.findByText('Nincs a szűrőknek megfelelő naplóbejegyzés.')).toBeInTheDocument();
  });

  it('translates load errors', async () => {
    const api = setup();
    api.on('GET', '/api/admin/audit', () =>
      errorResponse(422, 'validation_error', { details: { fields: { action: ['invalid_action'] } } }),
    );
    render();
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('A naplót nem sikerült betölteni.');
    expect(alert).toHaveTextContent('A megadott adatok hibásak vagy hiányosak.');
  });
});

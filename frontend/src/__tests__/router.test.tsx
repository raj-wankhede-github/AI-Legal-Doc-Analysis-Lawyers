import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Me } from '../api/types';
import { routes } from '../router';
import { installFetchMock } from '../test/fetchMock';
import { makeAdmin, makeMe, makeMeta } from '../test/fixtures';
import { renderWithRouter } from '../test/utils';

/**
 * Route pages are lazy chunks: the first import of a page is transformed on demand, which can take
 * longer than the default 5 s `findBy` timeout while the full suite keeps every core busy.
 */
const LAZY_PAGE = { timeout: 12_000 };

function renderApp(route: string, me: Me | null) {
  installFetchMock().on('GET', '/api/meta', makeMeta());
  return renderWithRouter(routes, { route, me });
}

describe('application routes', () => {
  it.each([
    ['/', 'Irányítópult'],
    ['/cases', 'Ügyek'],
    ['/cases/abc', 'Ügy részletei'],
    ['/cases/abc/documents', 'Ügy részletei'],
    ['/cases/abc/documents/doc1', 'Dokumentum'],
    ['/cases/abc/drafts/draft1', 'Tervezet szerkesztése'],
    ['/templates', 'Sablonok'],
    // `t1` is not a template id: the editor route shows its calm not-found page (no API call).
    ['/templates/t1', 'A sablon nem található'],
    ['/admin/users', 'Felhasználók'],
    ['/admin/usage', 'Használat és költségek'],
    ['/admin/audit', 'Naplózás'],
    ['/admin/jobs', 'Feladatok'],
    ['/admin/settings', 'Beállítások'],
    ['/account/security', 'Fiók biztonsága'],
  ])('renders %s for an admin', async (route, title) => {
    renderApp(route, makeAdmin());
    expect(await screen.findByRole('heading', { level: 2, name: title }, LAZY_PAGE)).toBeInTheDocument();
  });

  it('renders /templates read-only for lawyers', async () => {
    renderApp('/templates', makeMe({ role: 'lawyer' }));
    expect(await screen.findByRole('heading', { level: 2, name: 'Sablonok' }, LAZY_PAGE)).toBeInTheDocument();
  });

  it.each(['/admin/users', '/admin/settings'])('forbids %s for lawyers', async (route) => {
    renderApp(route, makeMe({ role: 'lawyer' }));
    expect(await screen.findByRole('heading', { name: 'Nincs jogosultsága' }, LAZY_PAGE)).toBeInTheDocument();
  });

  it('sends anonymous visitors of a deep link to the login page', async () => {
    const { router } = renderApp('/cases/abc/drafts/d1', null);
    expect(await screen.findByRole('heading', { name: 'Bejelentkezés' }, LAZY_PAGE)).toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/login');
    expect(router.state.location.search).toBe('?next=%2Fcases%2Fabc%2Fdrafts%2Fd1');
  });

  it('shows the 404 page inside the shell for unknown paths', async () => {
    renderApp('/does/not/exist', makeMe());
    expect(await screen.findByRole('heading', { name: 'Az oldal nem található' }, LAZY_PAGE)).toBeInTheDocument();
  });

  it('normalises unknown case tabs to the overview', async () => {
    const { router } = renderApp('/cases/abc/bogus', makeMe());
    expect(await screen.findByText('Áttekintés', {}, LAZY_PAGE)).toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/cases/abc');
  });

  it('renders the public invitation page without a session', async () => {
    installFetchMock();
    renderWithRouter(routes, { route: '/invite/x', me: null });
    expect(await screen.findByText('A meghívó érvénytelen', {}, LAZY_PAGE)).toBeInTheDocument();
  });
});

import { act, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { setMe } from '../api/auth';
import type { Me } from '../api/types';
import { routes } from '../router';
import { installFetchMock } from '../test/fetchMock';
import { makeAdmin, makeIndiaMe, makeMe, makeMeta } from '../test/fixtures';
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

  it('renders /login/add as "Add another account" while signed in, and as the sign-in page when not', async () => {
    const { unmount } = renderApp('/login/add', makeMe());
    expect(
      await screen.findByRole('heading', { name: 'Másik fiók hozzáadása' }, LAZY_PAGE),
    ).toBeInTheDocument();
    unmount();
    renderApp('/login/add', null);
    expect(await screen.findByRole('heading', { name: 'Bejelentkezés' }, LAZY_PAGE)).toBeInTheDocument();
  });

  describe('when another tab changes the account while this one passes through the sign-in pages', () => {
    const SHOWN = makeMe();
    const ADDED = makeIndiaMe({ mfa_enabled: true, mfa_verified: false });
    const NOTICE = 'Most ezzel a fiókkal van bejelentkezve: Adv. Example Advocate (Example Legal LLP).';

    it("follows an added account through its second factor to the dashboard, not to the previous account's page", async () => {
      const { router, queryClient } = renderApp('/cases', SHOWN);
      expect(await screen.findByRole('heading', { level: 2, name: 'Ügyek' }, LAZY_PAGE)).toBeInTheDocument();

      // Another tab adds an account that still needs its second factor: this tab follows it to the MFA step …
      act(() => setMe(queryClient, ADDED));
      expect(await screen.findByRole('heading', { name: 'Kétlépcsős azonosítás' }, LAZY_PAGE)).toBeInTheDocument();
      expect(`${router.state.location.pathname}${router.state.location.search}`).toBe('/login/mfa?next=%2Fcases');

      // … and once the other tab has verified it, to the new account's dashboard, saying who is signed in.
      act(() => setMe(queryClient, { ...ADDED, mfa_verified: true }));
      expect(await screen.findByText(NOTICE, {}, LAZY_PAGE)).toBeInTheDocument();
      expect(router.state.location.pathname).toBe('/');
      expect(screen.getAllByText(/Most ezzel a fiókkal van bejelentkezve/)).toHaveLength(1);
    });

    it('sends another account signed in after a sign-out of every account to the dashboard too', async () => {
      const { router, queryClient } = renderApp('/cases', SHOWN);
      expect(await screen.findByRole('heading', { level: 2, name: 'Ügyek' }, LAZY_PAGE)).toBeInTheDocument();
      act(() => setMe(queryClient, null));
      expect(await screen.findByRole('heading', { name: 'Bejelentkezés' }, LAZY_PAGE)).toBeInTheDocument();
      expect(router.state.location.search).toBe('?next=%2Fcases');

      act(() => setMe(queryClient, makeIndiaMe()));
      expect(await screen.findByText(NOTICE, {}, LAZY_PAGE)).toBeInTheDocument();
      expect(router.state.location.pathname).toBe('/');
    });

    it('returns the same account to its page, without a notice', async () => {
      const { router, queryClient } = renderApp('/cases', SHOWN);
      expect(await screen.findByRole('heading', { level: 2, name: 'Ügyek' }, LAZY_PAGE)).toBeInTheDocument();
      act(() => setMe(queryClient, null));
      expect(await screen.findByRole('heading', { name: 'Bejelentkezés' }, LAZY_PAGE)).toBeInTheDocument();

      act(() => setMe(queryClient, SHOWN));
      expect(await screen.findByRole('heading', { level: 2, name: 'Ügyek' }, LAZY_PAGE)).toBeInTheDocument();
      expect(router.state.location.pathname).toBe('/cases');
      expect(screen.queryByText(/Most ezzel a fiókkal van bejelentkezve/)).not.toBeInTheDocument();
    });
  });

  it('renders the public invitation page without a session', async () => {
    installFetchMock();
    renderWithRouter(routes, { route: '/invite/x', me: null });
    expect(await screen.findByText('A meghívó érvénytelen', {}, LAZY_PAGE)).toBeInTheDocument();
  });
});

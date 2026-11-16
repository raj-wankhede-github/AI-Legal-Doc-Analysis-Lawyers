import { act, screen, waitFor, within } from '@testing-library/react';
import type { RouteObject } from 'react-router';
import { describe, expect, it } from 'vitest';
import { AUTH_INVALID_EVENT, getExpectedUserId } from '../../api/client';
import type { Me } from '../../api/types';
import { RequireAuth } from '../../auth/RequireAuth';
import i18n from '../../i18n';
import LoginPage from '../../pages/LoginPage';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import {
  makeAdmin,
  makeBrowserAccount,
  makeBrowserAccounts,
  makeIndiaMe,
  makeMe,
  makeMeta,
} from '../../test/fixtures';
import { enterText, LocationDisplay, renderWithRouter } from '../../test/utils';
import { AppLayout } from '../AppLayout';

const routes: RouteObject[] = [
  { path: '/login', element: <LocationDisplay /> },
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <div>HOME CONTENT</div> },
      { path: 'cases', element: <div>CASES CONTENT</div> },
      { path: 'account/security', element: <div>SECURITY CONTENT</div> },
    ],
  },
];

function renderLayout(me: Me, route = '/') {
  return renderWithRouter(routes, { route, me });
}

function navigation(name = 'Főmenü'): HTMLElement {
  return screen.getAllByRole('navigation', { name })[0]!;
}

describe('AppLayout', () => {
  it('shows the full navigation, firm administration and DEMO badge to admins', async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta({ demo_mode: true }));
    renderLayout(makeAdmin());
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    const nav = within(navigation());
    for (const label of [
      'Irányítópult',
      'Ügyek',
      'Sablonok',
      'Felhasználók',
      'Használat és költségek',
      'Naplózás',
      'Feladatok',
      'Beállítások',
    ]) {
      expect(nav.getByText(label)).toBeInTheDocument();
    }
    expect(await screen.findByTestId('demo-badge')).toHaveTextContent('DEMÓ MÓD');
    expect(screen.getByText('Minden MI által generált tartalom ügyvédi felülvizsgálatot igényel.')).toBeInTheDocument();
  });

  it('shows templates but hides administration from lawyers, and no badge outside demo mode', async () => {
    const api = installFetchMock().on('GET', '/api/meta', makeMeta({ demo_mode: false }));
    renderLayout(makeMe({ role: 'lawyer' }));
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    const nav = within(navigation());
    expect(nav.getByText('Ügyek')).toBeInTheDocument();
    expect(nav.getByText('Sablonok')).toBeInTheDocument();
    expect(nav.queryByText('Felhasználók')).not.toBeInTheDocument();
    await waitFor(() => expect(api.callsTo('GET', '/api/meta')).toHaveLength(1));
    expect(screen.queryByTestId('demo-badge')).not.toBeInTheDocument();
  });

  it('offers the hearing calendar in India-profile firms only', async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta());
    renderLayout(makeIndiaMe({ locale: 'en' }));
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    expect(within(navigation('Main menu')).getByRole('link', { name: 'Calendar' })).toHaveAttribute('href', '/calendar');
  });

  it('has no calendar in a Hungarian firm', async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta());
    renderLayout(makeMe());
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    expect(within(navigation()).queryByText('Naptár')).not.toBeInTheDocument();
  });

  it('keeps a phone header to language and user menu, and offers the rest in the drawer', async () => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta({ demo_mode: true }))
      .on('POST', '/api/auth/logout', () => emptyResponse());
    const { user } = renderLayout(makeMe());
    await screen.findByText('HOME CONTENT');
    // Header: the demo badge and the colour scheme switch only from `sm` up (where the navigation is
    // a sidebar); below that the row would push the user menu off a 360-414 px screen.
    const badge = await screen.findByTestId('demo-badge');
    expect(badge).toHaveClass('mantine-visible-from-sm');
    expect(badge.getAttribute('style')).toContain('--mantine-color-gold-8'); // 5.1:1 for the white label
    expect(screen.getByTestId('header-color-scheme')).toHaveClass('mantine-visible-from-sm');
    expect(screen.getByTestId('user-menu')).not.toHaveClass('mantine-visible-from-sm');
    expect(screen.getByRole('combobox', { name: 'Nyelv' })).toBeInTheDocument();

    // Drawer (phones only): account security, colour scheme, sign-out and the demo notice.
    expect(screen.getByTestId('drawer-account')).toHaveClass('mantine-hidden-from-sm');
    const drawer = within(screen.getByRole('group', { name: 'Fiók' }));
    expect(drawer.getByRole('link', { name: 'Fiók biztonsága' })).toHaveAttribute('href', '/account/security');
    expect(within(screen.getByTestId('drawer-demo-mode')).getByText('DEMÓ MÓD')).toBeInTheDocument();
    await user.click(drawer.getByRole('button', { name: 'Sötét mód' }));
    expect(await drawer.findByRole('button', { name: 'Világos mód' })).toBeInTheDocument();
    await user.click(drawer.getByRole('button', { name: 'Kijelentkezés' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(1);
  });

  it('names the user menu with the name and firm it shows, and writes the sign-out in the red text colour', async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta());
    const me = makeMe();
    const { user } = renderLayout(me);
    await screen.findByText('HOME CONTENT');
    const button = screen.getByTestId('user-menu');
    // Label in name (WCAG 2.5.3): the name and the firm shown on the button start its accessible name.
    expect(button).toHaveAccessibleName(`${me.full_name}, ${me.firm.name}: felhasználói menü`);
    expect(within(button).getByText(me.full_name)).toBeInTheDocument();
    expect(within(button).getByText(me.firm.name)).toBeInTheDocument();
    // The avatar shows a person icon, not the initials (OB-16): the visible text is the name and the firm alone,
    // with a space between them (axe joins the lines' text as it is), so the accessible name contains all of it.
    // The avatar is hidden from assistive technology.
    expect(button.textContent).toBe(`${me.full_name} ${me.firm.name}`);
    const avatar = button.querySelector('.mantine-Avatar-root');
    expect(avatar).toHaveAttribute('aria-hidden', 'true');
    expect(avatar?.querySelector('svg.tabler-icon-user')).not.toBeNull();
    expect(avatar?.textContent).toBe('');
    await user.click(button);
    // Mantine's color="red" writes red-6 (3.3:1 on the white menu); the theme's red text colour reaches 5.5:1.
    const signOut = await screen.findByRole('menuitem', { name: 'Kijelentkezés' });
    expect(signOut.getAttribute('style')).toContain('color: var(--mantine-color-red-text)');
  });

  it('marks the active section', async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta());
    renderLayout(makeMe(), '/cases');
    expect(await screen.findByText('CASES CONTENT')).toBeInTheDocument();
    const nav = within(navigation());
    expect(nav.getByText('Ügyek').closest('a')).toHaveAttribute('aria-current', 'page');
    expect(nav.getByText('Irányítópult').closest('a')).not.toHaveAttribute('aria-current');
  });

  it('only offers account security while MFA enrollment is required (no meta call)', async () => {
    const api = installFetchMock();
    renderLayout(makeMe({ mfa_enrollment_required: true }), '/account/security');
    expect(await screen.findByText('SECURITY CONTENT')).toBeInTheDocument();
    const nav = within(navigation());
    expect(nav.getByText('Fiók biztonsága')).toBeInTheDocument();
    expect(nav.queryByText('Ügyek')).not.toBeInTheDocument();
    // The phone part of the drawer does not repeat it; sign-out is there.
    expect(screen.getAllByRole('link', { name: 'Fiók biztonsága' })).toHaveLength(1);
    expect(within(screen.getByRole('group', { name: 'Fiók' })).getByRole('button', { name: 'Kijelentkezés' })).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/meta')).toHaveLength(0);
  });

  it('switches the language and persists it to the account', async () => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('PATCH', '/api/auth/me', (request) => jsonResponse(makeMe({ locale: (request.body as { locale: 'en' }).locale })));
    const { user } = renderLayout(makeMe());
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    await user.click(screen.getByRole('combobox', { name: 'Nyelv' }));
    await user.click(await screen.findByRole('option', { name: 'English' }));
    expect(await screen.findAllByRole('navigation', { name: 'Main menu' })).not.toHaveLength(0);
    expect(within(navigation('Main menu')).getByText('Cases')).toBeInTheDocument();
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ locale: 'en' });
    expect(i18n.language).toBe('en');
    expect(document.documentElement.lang).toBe('en');
    expect(screen.getByRole('combobox', { name: 'Language' })).toHaveValue('English');
  });

  it('keeps the new language but warns when saving the preference fails', async () => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('PATCH', '/api/auth/me', () => errorResponse(500, 'internal_error'));
    const { user } = renderLayout(makeMe());
    await screen.findByText('HOME CONTENT');
    await user.click(screen.getByRole('combobox', { name: 'Nyelv' }));
    await user.click(await screen.findByRole('option', { name: 'English' }));
    expect(await screen.findByText('Your language preference could not be saved to your account.')).toBeInTheDocument();
    expect(i18n.language).toBe('en');
  });

  it('signs out from the user menu and clears the session state', async () => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('POST', '/api/auth/logout', () => emptyResponse());
    const { user, queryClient } = renderLayout(makeMe());
    await screen.findByText('HOME CONTENT');
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    await user.click(screen.getByTestId('user-menu'));
    expect(await screen.findByText('lawyer@kovacs-tarsai.hu')).toBeInTheDocument();
    await user.click(screen.getByRole('menuitem', { name: 'Kijelentkezés' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(1);
    expect(queryClient.getQueryData(['auth', 'me'])).toBeNull();
    expect(queryClient.getQueryData(['cases', 'x'])).toBeUndefined();
    expect(await screen.findByText('Sikeresen kijelentkezett.')).toBeInTheDocument();
  });

  it.each([
    ['the API is down (503)', () => errorResponse(503, 'service_unavailable'), 'A szolgáltatás átmenetileg nem érhető el'],
    [
      'the network is gone',
      () => {
        throw new TypeError('Failed to fetch');
      },
      'Nem sikerült kapcsolódni a szerverhez',
    ],
    ['the CSRF token stays invalid', () => errorResponse(403, 'csrf_failed'), 'A biztonsági token érvénytelen'],
  ])('does not claim a sign-out when %s: the user stays signed in and is told so', async (_case, reply, reason) => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/me', makeMe())
      .on('POST', '/api/auth/logout', reply);
    const { user, queryClient } = renderLayout(makeMe());
    await screen.findByText('HOME CONTENT');
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    await user.click(screen.getByTestId('user-menu'));
    await user.click(await screen.findByRole('menuitem', { name: 'Kijelentkezés' }));

    expect(
      await screen.findByText('A kijelentkezés nem sikerült. Még be van jelentkezve; kérjük, próbálja újra.'),
    ).toBeInTheDocument();
    expect(screen.getByText(new RegExp(reason))).toBeInTheDocument();
    expect(screen.queryByText('Sikeresen kijelentkezett.')).not.toBeInTheDocument();
    expect(screen.queryByTestId('location')).not.toBeInTheDocument();
    expect(screen.getByText('HOME CONTENT')).toBeInTheDocument();
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(makeMe());
    expect(queryClient.getQueryData(['cases', 'x'])).toEqual({ title: 'Bizalmas' });
    expect(api.callsTo('POST', '/api/auth/logout').length).toBeGreaterThanOrEqual(1);

    // Trying again once the server answers signs out for real.
    api.on('POST', '/api/auth/logout', () => emptyResponse());
    await user.click(screen.getByTestId('user-menu'));
    await user.click(await screen.findByRole('menuitem', { name: 'Kijelentkezés' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
    expect(queryClient.getQueryData(['auth', 'me'])).toBeNull();
  });

  it('repairs a damaged CSRF cookie through /api/auth/me and signs out on the second try', async () => {
    document.cookie = 'vd_csrf=tampered-token; path=/';
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .once('POST', '/api/auth/logout', () => errorResponse(403, 'csrf_failed')) // answers first
      .on('GET', '/api/auth/me', () => {
        document.cookie = 'vd_csrf=session-token; path=/'; // what the server's Set-Cookie does
        return jsonResponse(makeMe());
      });
    const { user, queryClient } = renderLayout(makeMe());
    await screen.findByText('HOME CONTENT');
    await user.click(screen.getByTestId('user-menu'));
    await user.click(await screen.findByRole('menuitem', { name: 'Kijelentkezés' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
    const attempts = api.callsTo('POST', '/api/auth/logout');
    expect(attempts.map((call) => call.headers.get('X-CSRF-Token'))).toEqual(['tampered-token', 'session-token']);
    expect(queryClient.getQueryData(['auth', 'me'])).toBeNull();
    expect(await screen.findByText('Sikeresen kijelentkezett.')).toBeInTheDocument();
  });

  it('treats 401 as signed out: the session had already ended on the server', async () => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('POST', '/api/auth/logout', () => errorResponse(401, 'session_expired'));
    const { user, queryClient } = renderLayout(makeMe());
    await screen.findByText('HOME CONTENT');
    await user.click(screen.getByTestId('user-menu'));
    await user.click(await screen.findByRole('menuitem', { name: 'Kijelentkezés' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
    expect(queryClient.getQueryData(['auth', 'me'])).toBeNull();
    expect(screen.queryByText('A kijelentkezés nem sikerült. Még be van jelentkezve; kérjük, próbálja újra.')).toBeNull();
  });
});

describe('AppLayout: several accounts in one browser', () => {
  const ME = makeMe();
  const OTHER = makeIndiaMe();
  const THIRD = makeAdmin();
  const OTHER_NOTICE = 'Most ezzel a fiókkal van bejelentkezve: Adv. Example Advocate (Example Legal LLP).';

  /** `GET /api/auth/accounts` of a browser whose active account is `active`. */
  function browser(active: Me, ...background: Me[]) {
    return makeBrowserAccounts([
      makeBrowserAccount(active, { active: true }),
      ...background.map((account) => makeBrowserAccount(account)),
    ]);
  }

  async function openUserMenu(user: ReturnType<typeof renderLayout>['user']) {
    await user.click(screen.getByTestId('user-menu'));
    return within(await screen.findByRole('menu'));
  }

  function drawer() {
    return within(screen.getByRole('group', { name: 'Fiók' }));
  }

  it('lists the other accounts, "Add another account" and "Sign out of all accounts" in the user menu', async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta()).on('GET', '/api/auth/accounts', browser(ME, OTHER));
    const { user } = renderLayout(ME);
    await screen.findByText('HOME CONTENT');
    const menu = await openUserMenu(user);
    const items = await menu.findAllByTestId('switch-account-item');
    expect(items).toHaveLength(1);
    expect(items[0]).toHaveTextContent('Adv. Example Advocate');
    // The firm on a line of its own, apart from the e-mail (FU-22).
    expect(within(items[0]!).getByTestId('account-firm')).toHaveTextContent('Example Legal LLP');
    expect(within(items[0]!).getByTestId('account-email')).toHaveTextContent('advocate@example-legal.in');
    // The label may shrink, so a long e-mail or firm name is truncated instead of widening the menu and the page.
    expect(items[0]?.querySelector('[data-menu-item-label]')).toHaveStyle({ minWidth: '0px' });
    expect(menu.getByText('Fiókváltás')).toBeInTheDocument();
    expect(menu.getByRole('menuitem', { name: 'Másik fiók hozzáadása' })).toHaveAttribute('href', '/login/add');
    expect(menu.getByRole('menuitem', { name: 'Kijelentkezés' })).toBeInTheDocument();
    expect(menu.getByRole('menuitem', { name: 'Kijelentkezés minden fiókból' })).toBeInTheDocument();
    // The account shown is not offered as a switch target.
    expect(menu.queryAllByText('Dr. Szabó Péter')).toHaveLength(0);
  });

  it('offers no switch and no "Sign out of all accounts" while only one account is signed in', async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta()).on('GET', '/api/auth/accounts', browser(ME));
    const { user, queryClient } = renderLayout(ME);
    await screen.findByText('HOME CONTENT');
    await waitFor(() => expect(queryClient.getQueryData(['auth', 'accounts'])).toBeDefined());
    const menu = await openUserMenu(user);
    expect(menu.getByRole('menuitem', { name: 'Másik fiók hozzáadása' })).toHaveAttribute('href', '/login/add');
    expect(menu.queryByText('Fiókváltás')).not.toBeInTheDocument();
    expect(menu.queryAllByTestId('switch-account-item')).toHaveLength(0);
    expect(menu.queryByRole('menuitem', { name: 'Kijelentkezés minden fiókból' })).not.toBeInTheDocument();
    expect(screen.queryAllByTestId('drawer-switch-account-item')).toHaveLength(0);
    expect(drawer().queryByRole('button', { name: 'Kijelentkezés minden fiókból' })).not.toBeInTheDocument();
  });

  it('disables adding a fourth account, with the hint, once the browser holds three', async () => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', browser(ME, OTHER, THIRD));
    const { user } = renderLayout(ME);
    await screen.findByText('HOME CONTENT');
    const menu = await openUserMenu(user);
    expect(await menu.findAllByTestId('switch-account-item')).toHaveLength(2);
    const add = menu.getByTestId('add-account-disabled');
    expect(add).toBeDisabled();
    expect(add).toHaveTextContent('Másik fiók hozzáadása');
    expect(add).toHaveTextContent('Legfeljebb 3 fiók');
    expect(document.querySelector('a[href="/login/add"]')).toBeNull();
    // The phone drawer says the same.
    const drawerAdd = drawer().getByRole('button', { name: /Másik fiók hozzáadása/ });
    expect(drawerAdd).toHaveAttribute('aria-disabled', 'true');
    expect(drawerAdd).toHaveAttribute('data-disabled', 'true');
    expect(drawerAdd).toHaveTextContent('Legfeljebb 3 fiók');
    expect(drawer().queryByRole('link', { name: 'Másik fiók hozzáadása' })).not.toBeInTheDocument();
  });

  it('switches to another account: the tab moves to the dashboard and says who is signed in, once', async () => {
    let active = ME;
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', () => jsonResponse(active === ME ? browser(ME, OTHER) : browser(OTHER, ME)))
      .on('POST', '/api/auth/accounts/switch', () => {
        active = OTHER;
        return jsonResponse({ user: OTHER });
      });
    const { user, queryClient } = renderLayout(ME, '/cases');
    await screen.findByText('CASES CONTENT');
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    const menu = await openUserMenu(user);
    const [item] = await menu.findAllByTestId('switch-account-item');
    await user.click(item!);

    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    expect(await screen.findByText(OTHER_NOTICE)).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/auth/accounts/switch')).toHaveLength(1);
    expect(api.callsTo('POST', '/api/auth/accounts/switch')[0]?.body).toEqual({
      session_id: makeBrowserAccount(OTHER).session_id,
    });
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(OTHER);
    expect(getExpectedUserId()).toBe(OTHER.id);
    expect(queryClient.getQueryData(['cases', 'x'])).toBeUndefined();
    expect(screen.getAllByText(/Most ezzel a fiókkal van bejelentkezve/)).toHaveLength(1);

    // The menu now offers the account switched away from.
    const after = await openUserMenu(user);
    await waitFor(() => expect(after.getByTestId('switch-account-item')).toHaveTextContent('Dr. Szabó Péter'));
  });

  it("says who is signed in in the new account's interface language after a switch (OB-25)", async () => {
    const english = makeIndiaMe({ locale: 'en' });
    let active = ME;
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', () =>
        jsonResponse(active === ME ? browser(ME, english) : browser(english, ME)),
      )
      .on('POST', '/api/auth/accounts/switch', () => {
        active = english;
        return jsonResponse({ user: english });
      });
    const { user } = renderLayout(ME, '/cases');
    await screen.findByText('CASES CONTENT');
    const menu = await openUserMenu(user);
    await user.click((await menu.findAllByTestId('switch-account-item'))[0]!);

    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    expect(
      await screen.findByText('You are now signed in as Adv. Example Advocate (Example Legal LLP).'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Most ezzel a fiókkal van bejelentkezve/)).not.toBeInTheDocument();
    expect(i18n.language).toBe('en');
  });

  it('says so when the account cannot be switched to (gone meanwhile) and reloads the list', async () => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', browser(ME, OTHER))
      .on('POST', '/api/auth/accounts/switch', () => errorResponse(404, 'not_found'));
    const { user, queryClient } = renderLayout(ME, '/cases');
    await screen.findByText('CASES CONTENT');
    const menu = await openUserMenu(user);
    await user.click((await menu.findAllByTestId('switch-account-item'))[0]!);
    expect(await screen.findByText('A fiókváltás nem sikerült.')).toBeInTheDocument();
    await waitFor(() => expect(api.callsTo('GET', '/api/auth/accounts').length).toBeGreaterThanOrEqual(2));
    expect(screen.getByText('CASES CONTENT')).toBeInTheDocument();
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(ME);
  });

  it('signs out of the current account and continues as the next one, named in one notice', async () => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', browser(ME, OTHER))
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('GET', '/api/auth/me', OTHER);
    const { user, queryClient } = renderLayout(ME, '/cases');
    await screen.findByText('CASES CONTENT');
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    const menu = await openUserMenu(user);
    await user.click(menu.getByRole('menuitem', { name: 'Kijelentkezés' }));

    expect(
      await screen.findByText(
        'Kijelentkezett ebből a fiókból: Dr. Szabó Péter. Most ezzel a fiókkal van bejelentkezve: Adv. Example Advocate.',
      ),
    ).toBeInTheDocument();
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(1);
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(OTHER);
    expect(queryClient.getQueryData(['cases', 'x'])).toBeUndefined();
    expect(screen.queryByTestId('location')).not.toBeInTheDocument();
    expect(screen.queryByText('Sikeresen kijelentkezett.')).not.toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByText(OTHER_NOTICE)).not.toBeInTheDocument();
  });

  it("names both accounts in the next account's interface language after a sign-out that hands over (OB-25)", async () => {
    const english = makeIndiaMe({ locale: 'en' });
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', browser(ME, english))
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('GET', '/api/auth/me', english);
    const { user } = renderLayout(ME, '/cases');
    await screen.findByText('CASES CONTENT');
    const menu = await openUserMenu(user);
    await user.click(menu.getByRole('menuitem', { name: 'Kijelentkezés' }));

    expect(
      await screen.findByText(
        'Signed out of Dr. Szabó Péter. You are now signed in as Adv. Example Advocate.',
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Kijelentkezett ebből a fiókból/)).not.toBeInTheDocument();
  });

  it('signs out of all accounts', async () => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', browser(ME, OTHER))
      .on('POST', '/api/auth/logout-all', () => emptyResponse());
    const { user, queryClient } = renderLayout(ME);
    await screen.findByText('HOME CONTENT');
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    const menu = await openUserMenu(user);
    await user.click(await menu.findByRole('menuitem', { name: 'Kijelentkezés minden fiókból' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
    expect(await screen.findByText('Minden fiókból kijelentkezett.')).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/auth/logout-all')).toHaveLength(1);
    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(0);
    expect(queryClient.getQueryData(['auth', 'me'])).toBeNull();
    expect(queryClient.getQueryData(['cases', 'x'])).toBeUndefined();
  });

  it('does not claim a sign-out of all accounts that failed', async () => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', browser(ME, OTHER))
      .on('POST', '/api/auth/logout-all', () => errorResponse(503, 'service_unavailable'));
    const { user, queryClient } = renderLayout(ME);
    await screen.findByText('HOME CONTENT');
    const menu = await openUserMenu(user);
    await user.click(await menu.findByRole('menuitem', { name: 'Kijelentkezés minden fiókból' }));
    expect(
      await screen.findByText('A kijelentkezés nem sikerült. Még be van jelentkezve; kérjük, próbálja újra.'),
    ).toBeInTheDocument();
    expect(screen.queryByText('Minden fiókból kijelentkezett.')).not.toBeInTheDocument();
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(ME);
    expect(screen.queryByTestId('location')).not.toBeInTheDocument();
  });

  it('a stale tab signs nothing out (409 account_changed) and then shows the account the browser switched to', async () => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', browser(OTHER, ME))
      .on('POST', '/api/auth/logout', () => errorResponse(409, 'account_changed'))
      .on('GET', '/api/auth/me', OTHER);
    const { user, queryClient } = renderLayout(ME, '/cases');
    await screen.findByText('CASES CONTENT');
    const menu = await openUserMenu(user);
    await user.click(menu.getByRole('menuitem', { name: 'Kijelentkezés' }));

    expect(
      await screen.findByText('Nem történt kijelentkezés: ez a böngésző időközben másik fiókra váltott.'),
    ).toBeInTheDocument();
    expect(await screen.findByText(OTHER_NOTICE)).toBeInTheDocument();
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    const logouts = api.callsTo('POST', '/api/auth/logout');
    expect(logouts).toHaveLength(1);
    expect(logouts[0]?.headers.get('X-Verdictum-User')).toBe(ME.id);
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(OTHER);
    expect(screen.queryByTestId('location')).not.toBeInTheDocument();
    expect(screen.queryByText('Sikeresen kijelentkezett.')).not.toBeInTheDocument();
    expect(
      screen.queryByText('A kijelentkezés nem sikerült. Még be van jelentkezve; kérjük, próbálja újra.'),
    ).not.toBeInTheDocument();
  });

  it('follows an account change made elsewhere; an update of the same account does not move the page', async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta());
    const { queryClient } = renderLayout(ME, '/cases');
    await screen.findByText('CASES CONTENT');
    act(() => {
      queryClient.setQueryData(['auth', 'me'], { ...ME, full_name: 'Dr. Szabó Péter Pál' });
    });
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(screen.getByText('CASES CONTENT')).toBeInTheDocument();
    expect(screen.queryByText(/Most ezzel a fiókkal van bejelentkezve/)).not.toBeInTheDocument();

    act(() => {
      queryClient.setQueryData(['auth', 'me'], OTHER);
    });
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    expect(await screen.findByText(OTHER_NOTICE)).toBeInTheDocument();
  });

  it('offers the same entries in the phone drawer', async () => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', browser(ME, OTHER))
      .on('POST', '/api/auth/accounts/switch', { user: OTHER });
    const { user } = renderLayout(ME, '/cases');
    await screen.findByText('CASES CONTENT');
    const [item] = await screen.findAllByTestId('drawer-switch-account-item');
    expect(item).toHaveTextContent('Adv. Example Advocate');
    expect(within(item!).getByTestId('account-firm')).toHaveTextContent('Example Legal LLP');
    expect(within(item!).getByTestId('account-email')).toHaveTextContent('advocate@example-legal.in');
    expect(drawer().getByText('Fiókváltás')).toBeInTheDocument();
    expect(drawer().getByRole('link', { name: 'Másik fiók hozzáadása' })).toHaveAttribute('href', '/login/add');
    expect(drawer().getByRole('button', { name: 'Kijelentkezés' })).toBeInTheDocument();
    expect(drawer().getByRole('button', { name: 'Kijelentkezés minden fiókból' })).toBeInTheDocument();

    await user.click(item!);
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/auth/accounts/switch')).toHaveLength(1);
  });
});

describe('AppLayout behind the route guard: what a sign-out leaves in the address bar', () => {
  const ME = makeMe();
  const OTHER = makeIndiaMe();
  const CASE_PAGE = '/cases/7/documents';

  /** The real guard and sign-in page around the layout, as in `router.tsx`. */
  const guardedRoutes: RouteObject[] = [
    { path: '/login', element: <LoginPage /> },
    {
      path: '/',
      element: (
        <RequireAuth>
          <AppLayout />
        </RequireAuth>
      ),
      children: [
        { index: true, element: <div>HOME CONTENT</div> },
        { path: 'cases', element: <div>CASES CONTENT</div> },
        { path: 'cases/:caseId/documents', element: <div>CASE DOCUMENTS</div> },
      ],
    },
  ];

  function where(router: ReturnType<typeof renderWithRouter>['router']): string {
    const { pathname, search } = router.state.location;
    return `${pathname}${search}`;
  }

  /** Opens the dashboard, then the cases list, then a case's documents (three history entries). */
  async function openCasePage(me: Me) {
    const rendered = renderWithRouter(guardedRoutes, { route: '/', me });
    await screen.findByText('HOME CONTENT');
    await act(() => rendered.router.navigate('/cases'));
    await act(() => rendered.router.navigate(CASE_PAGE));
    await screen.findByText('CASE DOCUMENTS');
    return rendered;
  }

  async function signInAs(user: ReturnType<typeof renderWithRouter>['user'], email: string) {
    await enterText(user, await screen.findByLabelText(/^E-mail-cím/), email);
    await enterText(user, screen.getByLabelText(/^Jelszó/), 'Verdictum-Demo-2026!');
    await user.click(screen.getByRole('button', { name: 'Bejelentkezés' }));
  }

  it.each([
    ['Sign out', 'Kijelentkezés', 'Sikeresen kijelentkezett.'],
    ['Sign out of all accounts', 'Kijelentkezés minden fiókból', 'Minden fiókból kijelentkezett.'],
  ])('%s with no account left: /login without the page it was on, also after Back', async (_case, item, notice) => {
    let accounts = makeBrowserAccounts([makeBrowserAccount(ME, { active: true }), makeBrowserAccount(OTHER)]);
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', () => jsonResponse(accounts))
      .on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'))
      .on('POST', /^\/api\/auth\/logout(-all)?$/, () => {
        accounts = makeBrowserAccounts([]);
        return emptyResponse();
      });
    const { user, router } = await openCasePage(ME);
    await user.click(screen.getByTestId('user-menu'));
    await user.click(await screen.findByRole('menuitem', { name: item }));

    expect(await screen.findByText(notice)).toBeInTheDocument();
    await waitFor(() => expect(where(router)).toBe('/login'));
    // Both the guard and the sign-out itself move to the sign-in page: it stays without a return path.
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(where(router)).toBe('/login');
    expect(await screen.findByRole('heading', { name: 'Bejelentkezés' })).toBeInTheDocument();
    // Back to a page of the account that signed out: the sign-in page again, still without that page.
    await act(() => router.navigate(-1));
    await waitFor(() => expect(where(router)).toBe('/login'));
    expect(screen.queryByText('CASES CONTENT')).not.toBeInTheDocument();
  });

  it.each([
    ['another account goes to the dashboard', OTHER, '/'],
    ['the account that signed out returns to its page', ME, CASE_PAGE],
  ])('a return path left after a sign-out: %s', async (_case, account, landing) => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', makeBrowserAccounts([]))
      .on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'))
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('POST', '/api/auth/login', { mfa_required: false, user: account });
    const { user, router } = await openCasePage(ME);
    await user.click(screen.getByTestId('user-menu'));
    await user.click(await screen.findByRole('menuitem', { name: 'Kijelentkezés' }));
    await screen.findByRole('heading', { name: 'Bejelentkezés' });

    // However a `next` comes back to this tab's sign-in page, only the account it belongs to follows it.
    await act(() => router.navigate(`/login?next=${encodeURIComponent(CASE_PAGE)}`));
    await signInAs(user, account.email);
    await waitFor(() => expect(where(router)).toBe(landing));
    expect(api.callsTo('POST', '/api/auth/login')).toHaveLength(1);
    // A sign-in after a sign-out is not an account change: no "now signed in as" notice.
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(screen.queryByText(/Most ezzel a fiókkal van bejelentkezve/)).not.toBeInTheDocument();
  });

  it.each([
    ['another account goes to the dashboard', OTHER, '/'],
    ['the account that signed out returns to its page', ME, CASE_PAGE],
  ])('a return path after the tab was reloaded (Back to a page loaded earlier): %s', async (_case, account, landing) => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', makeBrowserAccounts([]))
      .on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'))
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('POST', '/api/auth/login', { mfa_required: false, user: account });
    const before = await openCasePage(ME);
    await before.user.click(screen.getByTestId('user-menu'));
    await before.user.click(await screen.findByRole('menuitem', { name: 'Kijelentkezés' }));
    await screen.findByRole('heading', { name: 'Bejelentkezés' });
    before.unmount();

    // A new page load of the same tab: nothing of the previous page's memory is left.
    const { user, router } = renderWithRouter(guardedRoutes, {
      route: `/login?next=${encodeURIComponent(CASE_PAGE)}`,
      me: null,
    });
    await signInAs(user, account.email);
    await waitFor(() => expect(where(router)).toBe(landing));
  });

  it('a session that ends by itself still keeps the page for the same account', async () => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', makeBrowserAccounts([]))
      .on('POST', '/api/auth/login', { mfa_required: false, user: ME });
    const { user, router, queryClient } = await openCasePage(ME);
    act(() => {
      window.dispatchEvent(new CustomEvent(AUTH_INVALID_EVENT, { detail: { code: 'session_expired' } }));
    });
    await waitFor(() => expect(where(router)).toBe(`/login?next=${encodeURIComponent(CASE_PAGE)}`));
    expect(queryClient.getQueryData(['auth', 'me'])).toBeNull();
    await signInAs(user, ME.email);
    await waitFor(() => expect(where(router)).toBe(CASE_PAGE));
  });

  it('a sign-out that hands over to the next account still moves to the dashboard and names both', async () => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/auth/accounts', makeBrowserAccounts([makeBrowserAccount(ME, { active: true }), makeBrowserAccount(OTHER)]))
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('GET', '/api/auth/me', OTHER);
    const { user, router } = await openCasePage(ME);
    await user.click(screen.getByTestId('user-menu'));
    await user.click(await screen.findByRole('menuitem', { name: 'Kijelentkezés' }));
    expect(
      await screen.findByText(
        'Kijelentkezett ebből a fiókból: Dr. Szabó Péter. Most ezzel a fiókkal van bejelentkezve: Adv. Example Advocate.',
      ),
    ).toBeInTheDocument();
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    expect(where(router)).toBe('/');
  });
});

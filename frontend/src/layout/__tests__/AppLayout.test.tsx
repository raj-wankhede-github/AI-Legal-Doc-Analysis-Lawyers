import { screen, waitFor, within } from '@testing-library/react';
import type { RouteObject } from 'react-router';
import { describe, expect, it } from 'vitest';
import type { Me } from '../../api/types';
import i18n from '../../i18n';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import { makeAdmin, makeMe, makeMeta } from '../../test/fixtures';
import { LocationDisplay, renderWithRouter } from '../../test/utils';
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
  });
});

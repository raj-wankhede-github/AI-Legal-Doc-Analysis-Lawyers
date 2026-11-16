import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { AdminUser, InvitationCreated } from '../../api/admin';
import {
  ADMIN_ID,
  LAWYER_ID,
  makeAdminUser,
  makeInvitation,
  makeUsers,
} from '../../features/admin/__tests__/adminFixtures';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin } from '../../test/fixtures';
import { enterText, renderWithProviders } from '../../test/utils';
import AdminUsersPage from '../AdminUsersPage';

const INVITE_TOKEN = 'k3Jx9QpZ-T0ken_Only-Shown-Once_aBcDeFgHiJkLmNoPqRsT';
const INVITE_URL = `http://localhost:5173/invite/${INVITE_TOKEN}`;

function setup(users: AdminUser[] = makeUsers()): FetchMock {
  return installFetchMock()
    .on('GET', '/api/admin/users', users)
    .on('GET', '/api/admin/invitations', [makeInvitation()]);
}

function render() {
  return renderWithProviders(<AdminUsersPage />, { me: makeAdmin({ id: ADMIN_ID }) });
}

function row(name: string): HTMLElement {
  const match = screen.getAllByTestId('user-row').find((element) => within(element).queryByText(name));
  if (!match) throw new Error(`row ${name} not found`);
  return match;
}

describe('AdminUsersPage — users', () => {
  it('lists users with role, status, MFA and last sign-in', async () => {
    setup();
    render();
    expect(screen.getByRole('heading', { level: 2, name: 'Felhasználók' })).toBeInTheDocument();
    const rows = await screen.findAllByTestId('user-row');
    expect(rows).toHaveLength(3);

    const admin = row('Dr. Kovács Anna');
    expect(within(admin).getByText('Ön')).toBeInTheDocument();
    expect(within(admin).getByText('Bekapcsolva')).toBeInTheDocument();
    expect(within(admin).getByLabelText('Dr. Kovács Anna szerepköre')).toHaveValue('admin');

    const assistant = row('Nagy Eszter');
    expect(assistant).toHaveAttribute('data-active', 'false');
    expect(within(assistant).getByText('Inaktív')).toBeInTheDocument();
    expect(within(assistant).getByText('Nincs beállítva')).toBeInTheDocument();
    expect(within(assistant).getByText('Még nem jelentkezett be')).toBeInTheDocument();
  });

  it('shows the translated last_admin error and keeps the dialog open', async () => {
    const api = setup();
    api.on('PATCH', `/api/admin/users/${ADMIN_ID}`, () => errorResponse(409, 'last_admin'));
    const { user } = render();
    await screen.findAllByTestId('user-row');

    await user.selectOptions(screen.getByLabelText('Dr. Kovács Anna szerepköre'), 'lawyer');
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Dr. Kovács Anna szerepköre módosul: Adminisztrátor → Ügyvéd.')).toBeInTheDocument();
    expect(within(dialog).getByText(/elveszíti az adminisztrációs felület elérését/)).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: 'Szerepkör módosítása' }));
    expect(
      await within(dialog).findByText('Az irodának legalább egy aktív adminisztrátorral kell rendelkeznie.'),
    ).toBeInTheDocument();
    expect(api.callsTo('PATCH', `/api/admin/users/${ADMIN_ID}`)[0]?.body).toEqual({ role: 'lawyer' });
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    // The select still shows the server value.
    expect(screen.getByLabelText('Dr. Kovács Anna szerepköre')).toHaveValue('admin');
  });

  it('cancelling a role change sends nothing', async () => {
    const api = setup();
    const { user } = render();
    await screen.findAllByTestId('user-row');
    await user.selectOptions(screen.getByLabelText('Dr. Szabó Péter szerepköre'), 'admin');
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/hozzáfér az iroda összes beállításához/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Mégse' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.callsTo('PATCH', /\/api\/admin\/users\//)).toHaveLength(0);
  });

  it('deactivates a user after confirmation and updates the row', async () => {
    const api = setup();
    api.on('PATCH', `/api/admin/users/${LAWYER_ID}`, (request) =>
      jsonResponse(
        makeAdminUser({
          id: LAWYER_ID,
          email: 'lawyer@kovacs-tarsai.hu',
          full_name: 'Dr. Szabó Péter',
          role: 'lawyer',
          is_active: (request.body as { is_active: boolean }).is_active,
          active_sessions: 0,
        }),
      ),
    );
    const { user } = render();
    await screen.findAllByTestId('user-row');

    await user.click(screen.getByRole('button', { name: 'Dr. Szabó Péter – műveletek' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Deaktiválás' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/minden aktív munkamenete azonnal megszűnik/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Deaktiválás' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.callsTo('PATCH', `/api/admin/users/${LAWYER_ID}`)[0]?.body).toEqual({ is_active: false });
    expect(await screen.findByText('Dr. Szabó Péter fiókja deaktiválva.')).toBeInTheDocument();
  });

  it('offers self-protecting actions only where the server allows them', async () => {
    setup([
      makeAdminUser(),
      makeAdminUser({
        id: LAWYER_ID,
        full_name: 'Dr. Szabó Péter',
        email: 'lawyer@kovacs-tarsai.hu',
        role: 'lawyer',
        locked_until: '2099-01-01T00:00:00Z',
        failed_login_count: 5,
      }),
    ]);
    const { user } = render();
    await screen.findAllByTestId('user-row');
    expect(within(row('Dr. Szabó Péter')).getByText('Zárolva')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Dr. Kovács Anna – műveletek' }));
    expect(screen.queryByRole('menuitem', { name: 'Deaktiválás' })).not.toBeInTheDocument();
    expect(screen.queryByRole('menuitem', { name: 'Kétlépcsős azonosítás visszaállítása' })).not.toBeInTheDocument();
    await user.keyboard('{Escape}');

    await user.click(screen.getByRole('button', { name: 'Dr. Szabó Péter – műveletek' }));
    expect(await screen.findByRole('menuitem', { name: 'Zárolás feloldása' })).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'Kétlépcsős azonosítás visszaállítása' })).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'Deaktiválás' })).toBeInTheDocument();
  });

  it('resets MFA of another user', async () => {
    const api = setup([
      makeAdminUser(),
      makeAdminUser({ id: LAWYER_ID, full_name: 'Dr. Szabó Péter', email: 'lawyer@kovacs-tarsai.hu', role: 'lawyer' }),
    ]);
    api.on('POST', `/api/admin/users/${LAWYER_ID}/reset-mfa`, () => {
      const updated = makeAdminUser({
        id: LAWYER_ID,
        full_name: 'Dr. Szabó Péter',
        email: 'lawyer@kovacs-tarsai.hu',
        role: 'lawyer',
        mfa_enabled: false,
        active_sessions: 0,
      });
      // The server state changes too, so the refetch after the mutation agrees.
      api.on('GET', '/api/admin/users', [makeAdminUser(), updated]);
      return jsonResponse(updated);
    });
    const { user } = render();
    await screen.findAllByTestId('user-row');
    await user.click(screen.getByRole('button', { name: 'Dr. Szabó Péter – műveletek' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Kétlépcsős azonosítás visszaállítása' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Visszaállítás' }));
    await waitFor(() => expect(api.callsTo('POST', `/api/admin/users/${LAWYER_ID}/reset-mfa`)).toHaveLength(1));
    await waitFor(() => expect(within(row('Dr. Szabó Péter')).getByText('Nincs beállítva')).toBeInTheDocument());
  });

  it("changes a user's e-mail address after checking it locally (FU-41)", async () => {
    const api = setup();
    api.on('PATCH', `/api/admin/users/${LAWYER_ID}`, (request) => {
      const updated = makeAdminUser({
        id: LAWYER_ID,
        full_name: 'Dr. Szabó Péter',
        email: (request.body as { email: string }).email,
        role: 'lawyer',
        active_sessions: 0,
      });
      api.on('GET', '/api/admin/users', [makeUsers()[0]!, updated, makeUsers()[2]!]);
      return jsonResponse(updated);
    });
    const { user } = render();
    await screen.findAllByTestId('user-row');
    await user.click(screen.getByRole('button', { name: 'Dr. Szabó Péter – műveletek' }));
    await user.click(await screen.findByRole('menuitem', { name: 'E-mail-cím módosítása' }));
    const dialog = await screen.findByRole('dialog', { name: 'E-mail-cím módosítása' });
    expect(within(dialog).getByText('Jelenlegi cím: lawyer@kovacs-tarsai.hu')).toBeInTheDocument();
    expect(within(dialog).getByText(/minden eszközön kijelentkeztetjük/)).toBeInTheDocument();
    const field = within(dialog).getByLabelText('Új e-mail-cím');
    const submit = within(dialog).getByRole('button', { name: 'Cím módosítása' });

    await user.click(submit);
    expect(await within(dialog).findByText('Adja meg az új e-mail-címet.')).toBeInTheDocument();
    await enterText(user, field, 'nem-cim');
    expect(await within(dialog).findByText('Érvénytelen e-mail-cím.')).toBeInTheDocument();
    await user.clear(field);
    await enterText(user, field, 'LAWYER@kovacs-tarsai.hu');
    expect(await within(dialog).findByText('Ez már a felhasználó címe.')).toBeInTheDocument();
    expect(api.callsTo('PATCH', `/api/admin/users/${LAWYER_ID}`)).toHaveLength(0);

    await user.clear(field);
    await enterText(user, field, ' szabo.peter@uj-iroda.hu ');
    await user.click(submit);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.callsTo('PATCH', `/api/admin/users/${LAWYER_ID}`)[0]?.body).toEqual({ email: 'szabo.peter@uj-iroda.hu' });
    expect(await screen.findByText('Dr. Szabó Péter e-mail-címe módosult: szabo.peter@uj-iroda.hu.')).toBeInTheDocument();
    await waitFor(() => expect(within(row('Dr. Szabó Péter')).getByText('szabo.peter@uj-iroda.hu')).toBeInTheDocument());
  });

  it('keeps the e-mail dialog open with the translated email_in_use error', async () => {
    const api = setup();
    api.on('PATCH', `/api/admin/users/${LAWYER_ID}`, () => errorResponse(409, 'email_in_use'));
    const { user } = render();
    await screen.findAllByTestId('user-row');
    await user.click(screen.getByRole('button', { name: 'Dr. Szabó Péter – műveletek' }));
    await user.click(await screen.findByRole('menuitem', { name: 'E-mail-cím módosítása' }));
    const dialog = await screen.findByRole('dialog');
    await enterText(user, within(dialog).getByLabelText('Új e-mail-cím'), 'foglalt@example.hu');
    await user.click(within(dialog).getByRole('button', { name: 'Cím módosítása' }));
    expect(await within(dialog).findByText('Ezzel az e-mail-címmel már létezik felhasználói fiók.')).toBeInTheDocument();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('[en] lets an admin change their own address and says that this session stays', async () => {
    setup();
    const { user } = renderWithProviders(<AdminUsersPage />, { me: makeAdmin({ id: ADMIN_ID, locale: 'en' }) });
    await screen.findAllByTestId('user-row');
    await user.click(screen.getByRole('button', { name: 'Dr. Kovács Anna – actions' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Change email address' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change email address' });
    expect(within(dialog).getByText(/This session stays signed in; your other sessions end\./)).toBeInTheDocument();
  });
});

describe('AdminUsersPage — invitations', () => {
  it('shows the one-time invite link with a copy button and forgets it afterwards', async () => {
    const api = setup();
    const created: InvitationCreated = {
      id: '55555555-5555-4555-8555-555555555599',
      email: 'gipsz.jakab@kovacs-tarsai.hu',
      role: 'assistant',
      expires_at: '2026-10-20T12:00:00Z',
      invite_url: INVITE_URL,
    };
    api.on('POST', '/api/admin/invitations', () => jsonResponse(created, { status: 201 }));
    const { user, queryClient } = render();
    await screen.findByTestId('invitation-row');

    const form = screen.getByRole('form', { name: 'Új meghívó' });
    await enterText(user, within(form).getByLabelText('E-mail-cím'), 'gipsz.jakab@kovacs-tarsai.hu');
    await user.selectOptions(within(form).getByLabelText('Szerepkör'), 'assistant');
    await user.click(within(form).getByRole('button', { name: 'Meghívó létrehozása' }));

    const result = await screen.findByTestId('invite-link-result');
    expect(api.callsTo('POST', '/api/admin/invitations')[0]?.body).toEqual({
      email: 'gipsz.jakab@kovacs-tarsai.hu',
      role: 'assistant',
    });
    expect(within(result).getByText(/Ez a link csak most jelenik meg, később nem kérhető le újra/)).toBeInTheDocument();
    expect(within(result).getByLabelText('Egyszer használható meghívó link')).toHaveValue(INVITE_URL);

    await user.click(within(result).getByRole('button', { name: 'Meghívó link másolása' }));
    await expect(navigator.clipboard.readText()).resolves.toBe(INVITE_URL);

    // The list is refreshed, and the token never lands in any cache.
    await waitFor(() => expect(api.callsTo('GET', '/api/admin/invitations').length).toBeGreaterThanOrEqual(2));
    await user.click(within(result).getByRole('button', { name: 'Kész, a linket elmentettem' }));
    expect(screen.queryByTestId('invite-link-result')).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue(INVITE_URL)).not.toBeInTheDocument();
    const queryData = JSON.stringify(queryClient.getQueryCache().getAll().map((query) => query.state.data));
    expect(queryData).not.toContain(INVITE_TOKEN);
    await waitFor(() => {
      const mutationData = JSON.stringify(
        queryClient
          .getMutationCache()
          .getAll()
          .map((mutation) => mutation.state.data),
      );
      expect(mutationData ?? '').not.toContain(INVITE_TOKEN);
    });
  });

  it('validates the e-mail locally and translates server errors', async () => {
    const api = setup();
    api.on('POST', '/api/admin/invitations', () => errorResponse(409, 'email_in_use'));
    const { user } = render();
    const form = screen.getByRole('form', { name: 'Új meghívó' });

    await user.click(within(form).getByRole('button', { name: 'Meghívó létrehozása' }));
    expect(await within(form).findByText('Adja meg a meghívott e-mail-címét.')).toBeInTheDocument();
    await user.type(within(form).getByLabelText('E-mail-cím'), 'nem-email');
    expect(within(form).getByText('Érvénytelen e-mail-cím.')).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/admin/invitations')).toHaveLength(0);

    await user.clear(within(form).getByLabelText('E-mail-cím'));
    await user.type(within(form).getByLabelText('E-mail-cím'), 'letezo@kovacs-tarsai.hu');
    await user.click(within(form).getByRole('button', { name: 'Meghívó létrehozása' }));
    expect(await within(form).findByText('Ezzel az e-mail-címmel már létezik felhasználói fiók.')).toBeInTheDocument();
    expect(screen.queryByTestId('invite-link-result')).not.toBeInTheDocument();
  });

  it('revokes a pending invitation after confirmation', async () => {
    const api = setup();
    const invitation = makeInvitation();
    api.on('DELETE', `/api/admin/invitations/${invitation.id}`, () => emptyResponse(204));
    const { user } = render();
    await screen.findByTestId('invitation-row');
    // After the revoke the list is empty.
    api.on('GET', '/api/admin/invitations', []);

    const revoke = screen.getByRole('button', { name: `Visszavonás: ${invitation.email} meghívója` });
    // The name starts with the word the button shows (WCAG 2.5.3 "label in name", OB-19).
    expect(revoke).toHaveTextContent(/^Visszavonás$/);
    await user.click(revoke);
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Visszavonás' }));
    await waitFor(() => expect(api.callsTo('DELETE', `/api/admin/invitations/${invitation.id}`)).toHaveLength(1));
    expect(await screen.findByTestId('invitations-empty')).toBeInTheDocument();
  });
});

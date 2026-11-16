import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { CaseDetail } from '../../../api/cases';
import type { Me } from '../../../api/types';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { makeAdmin, makeMe, makeMeta } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { MembersTab } from '../MembersTab';
import { ADMIN, ASSISTANT, CASE_ID, LAWYER, makeCaseDetail } from './caseFixtures';

const MEMBERS_PATH = `/api/cases/${CASE_ID}/members`;

function setup(): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', `/api/cases/${CASE_ID}`, () => jsonResponse(makeCaseDetail()))
    .on('GET', '/api/users/directory', [
      { ...LAWYER, role: 'lawyer' },
      { ...ASSISTANT, role: 'assistant' },
      { ...ADMIN, role: 'admin' },
    ]);
}

function render(caseData: CaseDetail = makeCaseDetail(), me: Me = makeMe()) {
  return renderWithProviders(<MembersTab caseData={caseData} />, {
    me,
    routes: [{ path: '/cases', element: <div>CASES LIST</div> }],
  });
}

describe('MembersTab', () => {
  it('offers the only owner no lower role and no removal, with a hint (FU-42)', async () => {
    const api = setup();
    render();
    const rows = screen.getAllByTestId('member-row');
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByText('Ön')).toBeInTheDocument();

    const ownRole = screen.getByRole('combobox', { name: 'Dr. Szabó Péter szerepköre' });
    expect(ownRole).toHaveValue('owner');
    expect(within(ownRole).getByRole('option', { name: 'Tulajdonos' })).toBeEnabled();
    expect(within(ownRole).getByRole('option', { name: 'Szerkesztő' })).toBeDisabled();
    expect(within(ownRole).getByRole('option', { name: 'Megtekintő' })).toBeDisabled();
    expect(ownRole).toHaveAccessibleDescription('Előbb tegyen tulajdonossá egy másik tagot.');
    expect(screen.getByRole('button', { name: 'Eltávolítás az ügyből: Dr. Szabó Péter' })).toBeDisabled();

    // The editor's row is unchanged: every role and the removal are offered.
    const otherRole = screen.getByRole('combobox', { name: 'Nagy Eszter szerepköre' });
    expect(within(otherRole).getAllByRole('option').every((option) => !(option as HTMLOptionElement).disabled)).toBe(
      true,
    );
    expect(otherRole).not.toHaveAccessibleDescription();
    expect(screen.getByRole('button', { name: 'Eltávolítás az ügyből: Nagy Eszter' })).toBeEnabled();
    expect(within(rows[1]!).queryByText('Előbb tegyen tulajdonossá egy másik tagot.')).not.toBeInTheDocument();
    expect(api.callsTo('PATCH', `${MEMBERS_PATH}/${LAWYER.id}`)).toHaveLength(0);
  });

  it('lets either of two owners be demoted or removed', async () => {
    setup();
    render(
      makeCaseDetail({
        members: [
          { user: LAWYER, role: 'owner' },
          { user: ASSISTANT, role: 'owner' },
        ],
      }),
    );
    for (const name of ['Dr. Szabó Péter', 'Nagy Eszter']) {
      const role = screen.getByRole('combobox', { name: `${name} szerepköre` });
      expect(within(role).getByRole('option', { name: 'Szerkesztő' })).toBeEnabled();
      expect(within(role).getByRole('option', { name: 'Megtekintő' })).toBeEnabled();
      expect(screen.getByRole('button', { name: `Eltávolítás az ügyből: ${name}` })).toBeEnabled();
    }
    expect(screen.queryByText('Előbb tegyen tulajdonossá egy másik tagot.')).not.toBeInTheDocument();
  });

  it('still translates the last_owner conflict of the server when the page is out of date', async () => {
    // The page still shows two owners, but the other owner was demoted meanwhile: the server refuses.
    const api = setup();
    api.on('PATCH', `${MEMBERS_PATH}/${LAWYER.id}`, () => errorResponse(409, 'last_owner'));
    api.on('DELETE', `${MEMBERS_PATH}/${LAWYER.id}`, () => errorResponse(409, 'last_owner'));
    const { user } = render(
      makeCaseDetail({
        members: [
          { user: LAWYER, role: 'owner' },
          { user: ASSISTANT, role: 'owner' },
        ],
      }),
    );
    await user.selectOptions(screen.getByRole('combobox', { name: 'Dr. Szabó Péter szerepköre' }), 'editor');
    expect(await screen.findByText('Az ügynek legalább egy tulajdonossal kell rendelkeznie.')).toBeInTheDocument();
    expect(api.callsTo('PATCH', `${MEMBERS_PATH}/${LAWYER.id}`)[0]?.body).toEqual({ role: 'editor' });
    // The select keeps showing the server state.
    expect(screen.getByRole('combobox', { name: 'Dr. Szabó Péter szerepköre' })).toHaveValue('owner');

    await user.click(screen.getByRole('button', { name: 'Eltávolítás az ügyből: Dr. Szabó Péter' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Eltávolítás' }));
    expect(await within(dialog).findByText('Az ügynek legalább egy tulajdonossal kell rendelkeznie.')).toBeInTheDocument();
  });

  it('changes a role and removes a member', async () => {
    const api = setup();
    api.on('PATCH', `${MEMBERS_PATH}/${ASSISTANT.id}`, () => jsonResponse({ user: ASSISTANT, role: 'viewer' }));
    api.on('DELETE', `${MEMBERS_PATH}/${ASSISTANT.id}`, () => new Response(null, { status: 204 }));
    const { user } = render();
    await user.selectOptions(screen.getByRole('combobox', { name: 'Nagy Eszter szerepköre' }), 'viewer');
    await waitFor(() => expect(api.callsTo('PATCH', `${MEMBERS_PATH}/${ASSISTANT.id}`)).toHaveLength(1));

    const remove = screen.getByRole('button', { name: 'Eltávolítás az ügyből: Nagy Eszter' });
    // The name starts with the word the button shows (WCAG 2.5.3 "label in name", OB-19).
    expect(remove).toHaveTextContent(/^Eltávolítás$/);
    await user.click(remove);
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Eltávolítás' }));
    await waitFor(() => expect(api.callsTo('DELETE', `${MEMBERS_PATH}/${ASSISTANT.id}`)).toHaveLength(1));
  });

  it('adds a member picked from the firm directory (existing members are excluded)', async () => {
    const api = setup();
    api.on('POST', MEMBERS_PATH, () => jsonResponse({ user: ADMIN, role: 'viewer' }, { status: 201 }));
    const { user } = render();
    await user.click(screen.getByRole('combobox', { name: 'Felhasználó' }));
    expect(await screen.findByRole('option', { name: /Dr\. Kovács Anna/ })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: /Nagy Eszter/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole('option', { name: /Dr\. Kovács Anna/ }));
    await user.selectOptions(screen.getByRole('combobox', { name: 'Szerepkör' }), 'viewer');
    await user.click(screen.getByRole('button', { name: 'Hozzáadás' }));
    await waitFor(() =>
      expect(api.callsTo('POST', MEMBERS_PATH)[0]?.body).toEqual({ user_id: ADMIN.id, role: 'viewer' }),
    );
  });

  it('translates add-member errors', async () => {
    const api = setup();
    api.on('POST', MEMBERS_PATH, () => errorResponse(409, 'already_member'));
    const { user } = render();
    await user.click(screen.getByRole('combobox', { name: 'Felhasználó' }));
    await user.click(await screen.findByRole('option', { name: /Dr\. Kovács Anna/ }));
    await user.click(screen.getByRole('button', { name: 'Hozzáadás' }));
    expect(await screen.findByText('A felhasználó már tagja az ügynek.')).toBeInTheDocument();
  });

  it('is read-only for non-owners, who can only leave the case themselves', async () => {
    const api = setup();
    api.on('DELETE', `${MEMBERS_PATH}/${ASSISTANT.id}`, () => new Response(null, { status: 204 }));
    const assistantMe = makeMe({ id: ASSISTANT.id, full_name: ASSISTANT.full_name, email: ASSISTANT.email, role: 'assistant' });
    const { user } = render(makeCaseDetail({ my_role: 'editor' }), assistantMe);
    expect(screen.getByText('A tagokat az ügy tulajdonosai és az iroda adminisztrátorai kezelhetik.')).toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: /szerepköre$/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /eltávolítása/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Hozzáadás' })).not.toBeInTheDocument();
    const leaveButtons = screen.getAllByRole('button', { name: 'Kilépés az ügyből' });
    expect(leaveButtons).toHaveLength(1);
    expect(within(screen.getAllByTestId('member-row')[1]!).getByRole('button', { name: 'Kilépés az ügyből' })).toBe(
      leaveButtons[0],
    );
    await user.click(leaveButtons[0]!);
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Kilépés az ügyből' }));
    expect(await screen.findByText('CASES LIST')).toBeInTheDocument();
    expect(api.callsTo('DELETE', `${MEMBERS_PATH}/${ASSISTANT.id}`)).toHaveLength(1);
  });

  it('lets a non-member admin add themselves', async () => {
    const api = setup();
    api.on('POST', MEMBERS_PATH, () => jsonResponse({ user: ADMIN, role: 'editor' }, { status: 201 }));
    const { user } = render(makeCaseDetail({ my_role: null }), makeAdmin());
    const card = screen.getByTestId('add-myself');
    await user.selectOptions(within(card).getByRole('combobox', { name: 'Szerepkör az ügyben' }), 'editor');
    await user.click(within(card).getByRole('button', { name: 'Hozzáadom magam az ügyhöz' }));
    await waitFor(() =>
      expect(api.callsTo('POST', MEMBERS_PATH)[0]?.body).toEqual({ user_id: ADMIN.id, role: 'editor' }),
    );
    // Admins can manage members even without membership.
    expect(screen.getByRole('combobox', { name: 'Dr. Szabó Péter szerepköre' })).toBeInTheDocument();
  });

  it('sends a member who removed themselves back to the case list', async () => {
    const api = setup();
    const caseData = makeCaseDetail({
      members: [
        { user: LAWYER, role: 'owner' },
        { user: ASSISTANT, role: 'owner' },
      ],
    });
    api.on('DELETE', `${MEMBERS_PATH}/${LAWYER.id}`, () => new Response(null, { status: 204 }));
    const { user } = render(caseData);
    await user.click(screen.getByRole('button', { name: 'Eltávolítás az ügyből: Dr. Szabó Péter' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Eltávolítás' }));
    expect(await screen.findByText('CASES LIST')).toBeInTheDocument();
  });
});

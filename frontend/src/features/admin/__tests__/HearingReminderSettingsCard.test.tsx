import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { HearingReminderSettings, UpdateHearingReminderSettingsRequest } from '../../../api/admin';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { makeAdmin, makeIndiaFirm, makeIndiaMe, makeMeta } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { HearingReminderSettingsCard } from '../HearingReminderSettingsCard';

const PATH = '/api/admin/hearing-reminders';

function makeReminderSettings(overrides: Partial<HearingReminderSettings> = {}): HearingReminderSettings {
  return {
    timezone: 'Asia/Kolkata',
    deployment_enabled: true,
    email_enabled: true,
    evening: { hour: 18, default_hour: 18, override: null, min_hour: 14, max_hour: 22 },
    morning_enabled: true,
    morning: { hour: 8, default_hour: 8, override: null, min_hour: 5, max_hour: 11 },
    ...overrides,
  };
}

/** The server's answer to a PATCH: the stored values with the change applied. */
function applied(current: HearingReminderSettings, body: UpdateHearingReminderSettingsRequest): HearingReminderSettings {
  const next = structuredClone(current);
  if (body.evening_hour !== undefined) {
    next.evening.override = body.evening_hour;
    next.evening.hour = body.evening_hour ?? next.evening.default_hour;
  }
  if (body.morning_hour !== undefined) {
    next.morning.override = body.morning_hour;
    next.morning.hour = body.morning_hour ?? next.morning.default_hour;
  }
  if (body.morning_enabled !== undefined) next.morning_enabled = body.morning_enabled;
  return next;
}

function setup(settings = makeReminderSettings()): FetchMock {
  let current = settings;
  const api = installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', PATH, () => jsonResponse(current));
  api.on('PATCH', PATH, (request) => {
    current = applied(current, request.body as UpdateHearingReminderSettingsRequest);
    return jsonResponse(current);
  });
  return api;
}

const indiaAdmin = () =>
  makeIndiaMe({ role: 'admin', locale: 'en', mfa_enabled: true, mfa_verified: true, firm: makeIndiaFirm() });

describe('HearingReminderSettingsCard', () => {
  it("shows the deployment defaults, the bounds and the morning switch to an India firm's administrator", async () => {
    setup();
    renderWithProviders(<HearingReminderSettingsCard />, { me: indiaAdmin() });
    const card = await screen.findByTestId('hearing-reminder-settings-form');
    expect(within(card).getByRole('heading', { name: 'Hearing reminders' })).toBeInTheDocument();
    const evening = within(card).getByRole('combobox', { name: 'Evening before a hearing' });
    expect(evening).toHaveValue('default');
    const eveningOptions = within(evening).getAllByRole('option').map((option) => option.textContent);
    expect(eveningOptions[0]).toBe('Default of this installation (18:00)');
    expect(eveningOptions.slice(1)).toEqual(
      ['14:00', '15:00', '16:00', '17:00', '18:00', '19:00', '20:00', '21:00', '22:00'],
    );
    const morningHours = within(card).getByRole('combobox', { name: 'Morning of a hearing' });
    expect(within(morningHours).getAllByRole('option')).toHaveLength(8); // the default and 05:00 to 11:00
    expect(card).toHaveTextContent('A whole hour from 14:00 to 22:00, India time.');
    expect(within(card).getByRole('switch', { name: /Also e-mail on the morning of a hearing/ })).toBeChecked();
    expect(screen.queryByTestId('hearing-reminder-settings-off')).not.toBeInTheDocument();
  });

  it('saves each change at once: an hour, the default again and the morning switch', async () => {
    const api = setup();
    const { user } = renderWithProviders(<HearingReminderSettingsCard />, { me: indiaAdmin() });
    const evening = await screen.findByRole('combobox', { name: 'Evening before a hearing' });
    await user.selectOptions(evening, '20');
    await waitFor(() => expect(api.callsTo('PATCH', PATH)[0]?.body).toEqual({ evening_hour: 20 }));
    expect(await screen.findByText('The hearing reminder times were saved.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Evening before a hearing' })).toHaveValue('20'));

    await user.selectOptions(screen.getByRole('combobox', { name: 'Evening before a hearing' }), 'default');
    await waitFor(() => expect(api.callsTo('PATCH', PATH)[1]?.body).toEqual({ evening_hour: null }));

    await user.click(screen.getByRole('switch', { name: /Also e-mail on the morning of a hearing/ }));
    await waitFor(() => expect(api.callsTo('PATCH', PATH)[2]?.body).toEqual({ morning_enabled: false }));
    // the morning hour waits until the morning reminder is on again
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Morning of a hearing' })).toBeDisabled());
  });

  it('says when no reminder is sent and shows a refused change', async () => {
    const api = setup(makeReminderSettings({ email_enabled: false }));
    api.on('PATCH', PATH, () => errorResponse(422, 'validation_error'));
    const { user } = renderWithProviders(<HearingReminderSettingsCard />, { me: indiaAdmin() });
    expect(await screen.findByTestId('hearing-reminder-settings-off')).toHaveTextContent(
      'This server sends no e-mail at the moment',
    );
    await user.selectOptions(screen.getByRole('combobox', { name: 'Morning of a hearing' }), '6');
    await waitFor(() => expect(within(screen.getByTestId('hearing-reminder-settings')).getByRole('alert')).toBeInTheDocument());
  });

  it('renders nothing and fetches nothing for a Hungarian firm or another role', async () => {
    const api = setup();
    const { unmount } = renderWithProviders(<HearingReminderSettingsCard />, {
      me: makeAdmin({ locale: 'en', mfa_enabled: true, mfa_verified: true }),
    });
    expect(screen.queryByTestId('hearing-reminder-settings')).not.toBeInTheDocument();
    unmount();
    renderWithProviders(<HearingReminderSettingsCard />, { me: makeIndiaMe({ locale: 'en' }) });
    expect(screen.queryByTestId('hearing-reminder-settings')).not.toBeInTheDocument();
    expect(api.callsTo('GET', PATH)).toHaveLength(0);
  });

  it.each(['hi', 'mr', 'hu'] as const)('is translated in the %s interface', async (locale) => {
    setup();
    renderWithProviders(<HearingReminderSettingsCard />, { me: { ...indiaAdmin(), locale } });
    expect(await screen.findByTestId('hearing-reminder-settings-form')).toBeInTheDocument();
    expect(screen.queryByText('Hearing reminders')).not.toBeInTheDocument();
  });
});

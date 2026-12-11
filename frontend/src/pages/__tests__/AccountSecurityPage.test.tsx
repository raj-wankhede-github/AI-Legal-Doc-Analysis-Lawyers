import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Me, SessionInfo } from '../../api/types';
import i18n, { setLanguage } from '../../i18n';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeFirm, makeIndiaFirm, makeIndiaMe, makeMe, makeMeta } from '../../test/fixtures';
import { enterText, renderWithProviders } from '../../test/utils';
import AccountSecurityPage from '../AccountSecurityPage';

const SECRET = 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP';
const OTPAUTH = `otpauth://totp/Verdictum:lawyer%40kovacs-tarsai.hu?secret=${SECRET}&issuer=Verdictum`;
const RECOVERY_CODES = [
  'a1b2-c3d4',
  'e5f6-g7h8',
  'i9j0-k1l2',
  'm3n4-o5p6',
  'q7r8-s9t0',
  'u1v2-w3x4',
  'y5z6-a7b8',
  'c9d0-e1f2',
  'g3h4-i5j6',
  'k7l8-m9n0',
];
const CHROME_UA =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Safari/537.36';
const SAFARI_UA =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1';

const SESSIONS: SessionInfo[] = [
  {
    id: 'cccccccc-cccc-4ccc-8ccc-cccccccccc02',
    created_at: '2026-10-10T08:00:00Z',
    last_seen_at: '2026-10-16T08:00:00Z',
    ip: '198.51.100.7',
    user_agent: SAFARI_UA,
    current: false,
  },
  {
    id: 'cccccccc-cccc-4ccc-8ccc-cccccccccc01',
    created_at: '2026-10-17T07:00:00Z',
    last_seen_at: '2026-10-17T09:00:00Z',
    ip: '192.0.2.10',
    user_agent: CHROME_UA,
    current: true,
  },
];

const EMPTY_ADVOCATE = {
  name: null,
  designation: null,
  enrolment_no: null,
  phone: null,
  email: null,
  office_address: null,
};

const enrollingMe = (): Me =>
  makeMe({
    mfa_enrollment_required: true,
    firm: makeFirm({ mfa_required: true }),
  });

function setup(): FetchMock {
  return installFetchMock()
    .on('GET', '/api/auth/sessions', SESSIONS)
    .on('GET', '/api/auth/me', makeMe())
    .on('GET', '/api/auth/me/advocate-profile', EMPTY_ADVOCATE);
}

function render(me: Me = makeMe()) {
  return renderWithProviders(<AccountSecurityPage />, { me, route: '/account/security' });
}

beforeEach(() => {
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, writable: true, value: vi.fn(() => 'blob:mock') });
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, writable: true, value: vi.fn() });
});

describe('AccountSecurityPage — enrolment required', () => {
  it('explains the firm policy and only offers MFA setup', async () => {
    const api = setup();
    render(enrollingMe());
    expect(screen.getByRole('heading', { level: 2, name: 'Fiók biztonsága' })).toBeInTheDocument();
    const alert = screen.getByTestId('mfa-enrollment-alert');
    expect(alert).toHaveTextContent('Kétlépcsős azonosítás szükséges');
    expect(alert).toHaveTextContent('Az irodája kötelezővé tette a kétlépcsős azonosítást.');
    expect(screen.getByTestId('mfa-card')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Beállítás indítása' })).toBeInTheDocument();
    // Endpoints the server refuses during enrolment are not called or offered.
    expect(screen.queryByTestId('profile-card')).not.toBeInTheDocument();
    expect(screen.queryByTestId('password-card')).not.toBeInTheDocument();
    expect(screen.queryByTestId('sessions-card')).not.toBeInTheDocument();
    expect(api.callsTo('GET', '/api/auth/sessions')).toHaveLength(0);
  });

  it('runs the MFA setup flow: QR code, manual key, confirmation, recovery codes shown once', async () => {
    const api = setup();
    api.on('POST', '/api/auth/mfa/setup', { secret: SECRET, otpauth_uri: OTPAUTH });
    api.on('POST', '/api/auth/mfa/enable', () => {
      // After enrolment the server reports a fully signed-in user.
      api.on(
        'GET',
        '/api/auth/me',
        makeMe({
          mfa_enabled: true,
          mfa_verified: true,
          mfa_enrollment_required: false,
          firm: makeFirm({ mfa_required: true }),
        }),
      );
      return jsonResponse({ recovery_codes: RECOVERY_CODES });
    });
    const { user, queryClient } = render(enrollingMe());

    await user.click(screen.getByRole('button', { name: 'Beállítás indítása' }));
    const qr = await screen.findByRole('img', { name: 'QR-kód a hitelesítő alkalmazás beállításához' });
    expect(qr.getAttribute('src')).toMatch(/^data:image\/png;base64,[A-Za-z0-9+/=]+$/);
    expect(screen.getByTestId('mfa-secret')).toHaveTextContent('JBSW Y3DP EHPK 3PXP JBSW Y3DP EHPK 3PXP');

    const code = screen.getByLabelText('Hitelesítő kód');
    await user.type(code, '12345');
    await user.click(screen.getByRole('button', { name: 'Megerősítés és bekapcsolás' }));
    expect(await screen.findByText('Adja meg mind a 6 számjegyet.')).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/auth/mfa/enable')).toHaveLength(0);

    await user.type(code, '6');
    await user.click(screen.getByRole('button', { name: 'Megerősítés és bekapcsolás' }));
    const panel = await screen.findByTestId('mfa-recovery-codes');
    expect(api.callsTo('POST', '/api/auth/mfa/enable')[0]?.body).toEqual({ code: '123456' });
    expect(within(panel).getByText(/Ezek a kódok csak most jelennek meg/)).toBeInTheDocument();
    const list = within(panel).getByRole('list', { name: 'Helyreállítási kódok listája' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(10);
    expect(within(list).getByText('a1b2-c3d4')).toBeInTheDocument();

    // Enrolment finished: the rest of the page appears, the codes stay visible.
    expect(await screen.findByTestId('profile-card')).toBeInTheDocument();
    expect(screen.queryByTestId('mfa-enrollment-alert')).not.toBeInTheDocument();
    expect(screen.getByTestId('mfa-recovery-codes')).toBeInTheDocument();
    expect(screen.queryByTestId('mfa-qr')).not.toBeInTheDocument();

    await user.click(within(panel).getByRole('button', { name: 'Kódok másolása' }));
    await expect(navigator.clipboard.readText()).resolves.toBe(RECOVERY_CODES.join('\n'));

    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    await user.click(within(panel).getByRole('button', { name: 'Letöltés (.txt)' }));
    expect(clickSpy).toHaveBeenCalled();
    expect((clickSpy.mock.contexts[0] as HTMLAnchorElement).download).toBe('verdictum-helyreallitasi-kodok.txt');
    const blob = vi.mocked(URL.createObjectURL).mock.calls[0]?.[0] as Blob;
    const text = await blob.text();
    expect(text).toContain('Verdictum – helyreállítási kódok (lawyer@kovacs-tarsai.hu)');
    for (const recoveryCode of RECOVERY_CODES) expect(text).toContain(recoveryCode);

    await user.click(within(panel).getByRole('button', { name: 'Elmentettem a kódokat' }));
    expect(screen.queryByTestId('mfa-recovery-codes')).not.toBeInTheDocument();
    expect(screen.queryByText('a1b2-c3d4')).not.toBeInTheDocument();
    expect(screen.getByTestId('mfa-status')).toHaveTextContent('Bekapcsolva');
    expect(screen.getByTestId('mfa-required-by-firm')).toBeInTheDocument();

    // Neither the secret nor the codes linger in the query / mutation caches.
    await waitFor(() => {
      const cached = JSON.stringify([
        queryClient.getQueryCache().getAll().map((query) => query.state.data),
        queryClient.getMutationCache().getAll().map((mutation) => mutation.state.data),
      ]);
      expect(cached).not.toContain(SECRET);
      expect(cached).not.toContain('a1b2-c3d4');
    });
  });

  it.each(['en', 'hi', 'mr'] as const)(
    'names the recovery-codes download without Hungarian in the %s interface',
    async (language) => {
      await setLanguage(language);
      const api = setup();
      api.on('GET', '/api/auth/me', makeMe({ locale: language, mfa_enabled: true, mfa_verified: true }));
      api.on('POST', '/api/auth/mfa/setup', { secret: SECRET, otpauth_uri: OTPAUTH });
      api.on('POST', '/api/auth/mfa/enable', () => jsonResponse({ recovery_codes: RECOVERY_CODES }));
      const { user } = render(
        makeMe({ locale: language, mfa_enrollment_required: true, firm: makeFirm({ mfa_required: true }) }),
      );
      const t = i18n.getFixedT(language, 'account');
      await user.click(screen.getByRole('button', { name: t('mfa.start') }));
      await user.type(await screen.findByLabelText(t('mfa.code_label')), '123456');
      await user.click(screen.getByRole('button', { name: t('mfa.confirm') }));
      const panel = await screen.findByTestId('mfa-recovery-codes');
      const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
      await user.click(within(panel).getByRole('button', { name: t('mfa.recovery_download') }));
      expect((clickSpy.mock.contexts[0] as HTMLAnchorElement).download).toBe('verdictum-recovery-codes.txt');
    },
  );

  it('translates a wrong verification code', async () => {
    const api = setup();
    api.on('POST', '/api/auth/mfa/setup', { secret: SECRET, otpauth_uri: OTPAUTH });
    api.on('POST', '/api/auth/mfa/enable', () => errorResponse(400, 'invalid_mfa_code'));
    const { user } = render(enrollingMe());
    await user.click(screen.getByRole('button', { name: 'Beállítás indítása' }));
    await user.type(await screen.findByLabelText('Hitelesítő kód'), '000000');
    await user.click(screen.getByRole('button', { name: 'Megerősítés és bekapcsolás' }));
    expect(await screen.findByText('Érvénytelen vagy lejárt hitelesítési kód. Próbálja újra.')).toBeInTheDocument();
    expect(screen.queryByTestId('mfa-recovery-codes')).not.toBeInTheDocument();
  });

  it('refuses malformed setup responses instead of rendering them', async () => {
    const api = setup();
    api.on('POST', '/api/auth/mfa/setup', { secret: SECRET, otpauth_uri: ['javascript', 'alert(1)'].join(':') });
    const { user } = render(enrollingMe());
    await user.click(screen.getByRole('button', { name: 'Beállítás indítása' }));
    expect(await screen.findByText('Ismeretlen hiba történt.')).toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });
});

describe('AccountSecurityPage — password', () => {
  it('validates the confirmation and the policy before sending', async () => {
    const api = setup();
    const { user } = render();
    const card = screen.getByTestId('password-card');
    await enterText(user, within(card).getByLabelText(/^Jelenlegi jelszó/), 'Regi-Jelszo-2025!');
    await enterText(user, within(card).getByLabelText(/^Új jelszó\s*\*?$/), 'Hosszu-Jelmondat-2026');
    await enterText(user, within(card).getByLabelText(/^Új jelszó megerősítése/), 'Hosszu-Jelmondat-2027');
    await user.click(within(card).getByRole('button', { name: 'Jelszó módosítása' }));
    expect(await within(card).findByText('A két jelszó nem egyezik.')).toBeInTheDocument();

    await user.clear(within(card).getByLabelText(/^Új jelszó\s*\*?$/));
    await enterText(user, within(card).getByLabelText(/^Új jelszó\s*\*?$/), 'rovid');
    await user.click(within(card).getByRole('button', { name: 'Jelszó módosítása' }));
    expect(await within(card).findByText('Az új jelszó nem felel meg a követelményeknek.')).toBeInTheDocument();
    expect(within(card).getByTestId('password-policy').querySelector('[data-ok="false"]')).not.toBeNull();
    expect(api.callsTo('POST', '/api/auth/password')).toHaveLength(0);
  });

  it('changes the password and translates server errors', async () => {
    const api = setup();
    api.once('POST', '/api/auth/password', () => errorResponse(400, 'invalid_current_password'));
    const { user } = render();
    const card = screen.getByTestId('password-card');
    await enterText(user, within(card).getByLabelText(/^Jelenlegi jelszó/), 'rossz-jelszo');
    await enterText(user, within(card).getByLabelText(/^Új jelszó\s*\*?$/), 'Hosszu-Jelmondat-2026');
    await enterText(user, within(card).getByLabelText(/^Új jelszó megerősítése/), 'Hosszu-Jelmondat-2026');
    await user.click(within(card).getByRole('button', { name: 'Jelszó módosítása' }));
    expect(await within(card).findByText('A jelenlegi jelszó nem megfelelő.')).toBeInTheDocument();

    api.once('POST', '/api/auth/password', () =>
      errorResponse(422, 'weak_password', { details: { field: 'new_password', reasons: ['password_too_common'] } }),
    );
    await user.click(within(card).getByRole('button', { name: 'Jelszó módosítása' }));
    expect(await within(card).findByText('Ez a jelszó túl gyakori, könnyen kitalálható.')).toBeInTheDocument();

    api.once('POST', '/api/auth/password', () => emptyResponse(204));
    await user.click(within(card).getByRole('button', { name: 'Jelszó módosítása' }));
    expect(await screen.findByText('A jelszava megváltozott. Minden más eszközön kijelentkeztettük.')).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/auth/password')[2]?.body).toEqual({
      current_password: 'rossz-jelszo',
      new_password: 'Hosszu-Jelmondat-2026',
    });
    expect(within(card).getByLabelText(/^Jelenlegi jelszó/)).toHaveValue('');
    expect(within(card).getByLabelText(/^Új jelszó\s*\*?$/)).toHaveValue('');
  });
});

describe('AccountSecurityPage — MFA disable, profile and sessions', () => {
  it('disables MFA with password + code and handles mfa_required_by_firm', async () => {
    const api = setup();
    const enabledMe = makeMe({ mfa_enabled: true, mfa_verified: true });
    api.on('POST', '/api/auth/mfa/disable', () => {
      api.on(
        'GET',
        '/api/auth/me',
        makeMe({
          mfa_enabled: true,
          mfa_verified: true,
          firm: makeFirm({ mfa_required: true }),
        }),
      );
      return errorResponse(400, 'mfa_required_by_firm');
    });
    const { user } = render(enabledMe);
    expect(screen.getByTestId('mfa-status')).toHaveTextContent('Bekapcsolva');
    await user.click(screen.getByRole('button', { name: 'Kétlépcsős azonosítás kikapcsolása' }));
    const form = screen.getByRole('form', { name: 'Kétlépcsős azonosítás kikapcsolása' });
    await user.click(within(form).getByRole('button', { name: 'Kikapcsolás' }));
    expect(within(form).getAllByText('Adja meg a jelszavát és a kódot.')).toHaveLength(2);
    expect(api.callsTo('POST', '/api/auth/mfa/disable')).toHaveLength(0);

    await enterText(user, within(form).getByLabelText('Jelszó'), 'Correct-Horse-Battery-42');
    await enterText(user, within(form).getByLabelText('Hitelesítő vagy helyreállítási kód'), 'AB12-CD34');
    await user.click(within(form).getByRole('button', { name: 'Kikapcsolás' }));
    await waitFor(() =>
      expect(api.callsTo('POST', '/api/auth/mfa/disable')[0]?.body).toEqual({
        password: 'Correct-Horse-Battery-42',
        code: 'ab12-cd34',
      }),
    );
    // The policy is re-read: the disable form is replaced by the explanation.
    const notice = await screen.findByTestId('mfa-required-by-firm');
    expect(notice).toHaveTextContent('Az irodája kötelezővé tette a kétlépcsős azonosítást, ezért nem kapcsolható ki.');
  });

  it('disables MFA successfully', async () => {
    const api = setup();
    api.on('POST', '/api/auth/mfa/disable', () => {
      api.on('GET', '/api/auth/me', makeMe({ mfa_enabled: false }));
      return emptyResponse(204);
    });
    const { user } = render(makeMe({ mfa_enabled: true, mfa_verified: true }));
    await user.click(screen.getByRole('button', { name: 'Kétlépcsős azonosítás kikapcsolása' }));
    const form = screen.getByRole('form', { name: 'Kétlépcsős azonosítás kikapcsolása' });
    await enterText(user, within(form).getByLabelText('Jelszó'), 'Correct-Horse-Battery-42');
    await enterText(user, within(form).getByLabelText('Hitelesítő vagy helyreállítási kód'), '123456');
    await user.click(within(form).getByRole('button', { name: 'Kikapcsolás' }));
    expect(await screen.findByText('A kétlépcsős azonosítás kikapcsolva.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId('mfa-status')).toHaveTextContent('Kikapcsolva'));
    expect(screen.getByRole('button', { name: 'Beállítás indítása' })).toBeInTheDocument();
  });

  it('makes new recovery codes with password + code and shows them once, saying the old ones no longer work', async () => {
    const api = setup();
    api.on('POST', '/api/auth/mfa/recovery-codes', () => jsonResponse({ recovery_codes: RECOVERY_CODES }));
    const { user, queryClient } = render(makeMe({ mfa_enabled: true, mfa_verified: true }));
    const card = screen.getByTestId('mfa-card');
    // Both actions are offered; one form is open at a time.
    expect(within(card).getByRole('button', { name: 'Kétlépcsős azonosítás kikapcsolása' })).toBeInTheDocument();
    await user.click(within(card).getByRole('button', { name: 'Új helyreállítási kódok készítése' }));
    const form = within(card).getByRole('form', { name: 'Új helyreállítási kódok készítése' });
    expect(form).toHaveTextContent('Az új kódok az összes eddigi helyreállítási kódját felváltják.');
    expect(within(card).queryByRole('button', { name: 'Kétlépcsős azonosítás kikapcsolása' })).not.toBeInTheDocument();
    await user.click(within(form).getByRole('button', { name: 'Új kódok készítése' }));
    expect(within(form).getAllByText('Adja meg a jelszavát és a kódot.')).toHaveLength(2);
    expect(api.callsTo('POST', '/api/auth/mfa/recovery-codes')).toHaveLength(0);

    await enterText(user, within(form).getByLabelText('Jelszó'), 'Correct-Horse-Battery-42');
    await enterText(user, within(form).getByLabelText('Hitelesítő vagy helyreállítási kód'), ' AB12-CD34 ');
    await user.click(within(form).getByRole('button', { name: 'Új kódok készítése' }));
    const panel = await screen.findByTestId('mfa-recovery-codes');
    expect(api.callsTo('POST', '/api/auth/mfa/recovery-codes')[0]?.body).toEqual({
      password: 'Correct-Horse-Battery-42',
      code: 'ab12-cd34',
    });
    expect(await screen.findByText('Elkészültek az új helyreállítási kódjai.')).toBeInTheDocument();
    expect(within(panel).getByTestId('mfa-old-codes-invalid')).toHaveTextContent(
      'A korábbi helyreállítási kódjai már nem érvényesek.',
    );
    expect(within(panel).getByText(/Ezek a kódok csak most jelennek meg/)).toBeInTheDocument();
    const list = within(panel).getByRole('list', { name: 'Helyreállítási kódok listája' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(10);
    expect(screen.queryByRole('form', { name: 'Új helyreállítási kódok készítése' })).not.toBeInTheDocument();
    expect(screen.getByTestId('mfa-status')).toHaveTextContent('Bekapcsolva');

    // The same copy and download as at enrolment.
    await user.click(within(panel).getByRole('button', { name: 'Kódok másolása' }));
    await expect(navigator.clipboard.readText()).resolves.toBe(RECOVERY_CODES.join('\n'));
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    await user.click(within(panel).getByRole('button', { name: 'Letöltés (.txt)' }));
    expect((clickSpy.mock.contexts[0] as HTMLAnchorElement).download).toBe('verdictum-helyreallitasi-kodok.txt');
    const text = await (vi.mocked(URL.createObjectURL).mock.calls[0]?.[0] as Blob).text();
    for (const recoveryCode of RECOVERY_CODES) expect(text).toContain(recoveryCode);

    await user.click(within(panel).getByRole('button', { name: 'Elmentettem a kódokat' }));
    expect(screen.queryByTestId('mfa-recovery-codes')).not.toBeInTheDocument();
    expect(screen.queryByText('a1b2-c3d4')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Új helyreállítási kódok készítése' })).toBeInTheDocument();
    // Nothing else changes, so nothing is re-read; the codes linger in no cache.
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(0);
    await waitFor(() => {
      const cached = JSON.stringify([
        queryClient.getQueryCache().getAll().map((query) => query.state.data),
        queryClient.getMutationCache().getAll().map((mutation) => mutation.state.data),
      ]);
      expect(cached).not.toContain('a1b2-c3d4');
      expect(cached).not.toContain('Correct-Horse-Battery-42');
    });
  });

  it('translates a wrong password or code for new recovery codes and keeps the old ones', async () => {
    const api = setup();
    api.once('POST', '/api/auth/mfa/recovery-codes', () => errorResponse(400, 'invalid_password'));
    const { user } = render(makeMe({ mfa_enabled: true, mfa_verified: true }));
    await user.click(screen.getByRole('button', { name: 'Új helyreállítási kódok készítése' }));
    const form = screen.getByRole('form', { name: 'Új helyreállítási kódok készítése' });
    await enterText(user, within(form).getByLabelText('Jelszó'), 'Wrong-Password-1');
    await enterText(user, within(form).getByLabelText('Hitelesítő vagy helyreállítási kód'), '123456');
    await user.click(within(form).getByRole('button', { name: 'Új kódok készítése' }));
    expect(await within(form).findByText('A megadott jelszó nem megfelelő.')).toBeInTheDocument();

    api.once('POST', '/api/auth/mfa/recovery-codes', () => errorResponse(400, 'invalid_mfa_code'));
    await user.click(within(form).getByRole('button', { name: 'Új kódok készítése' }));
    expect(
      await within(form).findByText('Érvénytelen vagy lejárt hitelesítési kód. Próbálja újra.'),
    ).toBeInTheDocument();
    expect(screen.queryByTestId('mfa-recovery-codes')).not.toBeInTheDocument();

    // Cancel closes the form and offers both actions again.
    await user.click(within(form).getByRole('button', { name: 'Mégse' }));
    expect(screen.queryByRole('form', { name: 'Új helyreállítási kódok készítése' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Kétlépcsős azonosítás kikapcsolása' })).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/auth/mfa/recovery-codes')).toHaveLength(2);
  });

  it('offers new recovery codes when the firm requires MFA, and follows a stale enabled state', async () => {
    const api = setup();
    api.on('POST', '/api/auth/mfa/recovery-codes', () => {
      // Two-step verification was turned off elsewhere (an administrator's reset).
      api.on('GET', '/api/auth/me', makeMe({ mfa_enabled: false }));
      return errorResponse(409, 'mfa_not_enabled');
    });
    const { user } = render(makeMe({ mfa_enabled: true, mfa_verified: true, firm: makeFirm({ mfa_required: true }) }));
    expect(screen.getByTestId('mfa-required-by-firm')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Kétlépcsős azonosítás kikapcsolása' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Új helyreállítási kódok készítése' }));
    const form = screen.getByRole('form', { name: 'Új helyreállítási kódok készítése' });
    await enterText(user, within(form).getByLabelText('Jelszó'), 'Correct-Horse-Battery-42');
    await enterText(user, within(form).getByLabelText('Hitelesítő vagy helyreállítási kód'), '123456');
    await user.click(within(form).getByRole('button', { name: 'Új kódok készítése' }));
    // `me` is re-read: the card shows two-step verification as off and offers the setup.
    expect(await screen.findByRole('button', { name: 'Beállítás indítása' })).toBeInTheDocument();
    expect(screen.getByTestId('mfa-status')).toHaveTextContent('Kikapcsolva');
  });

  it.each(['en', 'hi', 'mr'] as const)('names the new recovery codes action in the %s interface', async (language) => {
    await setLanguage(language);
    const api = setup();
    api.on('POST', '/api/auth/mfa/recovery-codes', () => jsonResponse({ recovery_codes: RECOVERY_CODES }));
    const { user } = render(makeMe({ locale: language, mfa_enabled: true, mfa_verified: true }));
    const t = i18n.getFixedT(language, 'account');
    await user.click(screen.getByRole('button', { name: t('mfa.new_codes') }));
    const form = screen.getByRole('form', { name: t('mfa.new_codes') });
    await enterText(user, within(form).getByLabelText(t('mfa.disable_password')), 'Correct-Horse-Battery-42');
    await enterText(user, within(form).getByLabelText(t('mfa.disable_code')), '123456');
    await user.click(within(form).getByRole('button', { name: t('mfa.new_codes_submit') }));
    const panel = await screen.findByTestId('mfa-recovery-codes');
    expect(within(panel).getByTestId('mfa-old-codes-invalid')).toHaveTextContent(t('mfa.new_codes_replaced'));
  });

  it('does not offer disabling when the firm requires MFA', () => {
    setup();
    render(
      makeMe({
        mfa_enabled: true,
        mfa_verified: true,
        firm: makeFirm({ mfa_required: true }),
      }),
    );
    expect(screen.getByTestId('mfa-required-by-firm')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Kétlépcsős azonosítás kikapcsolása' })).not.toBeInTheDocument();
  });

  it('saves the profile (name and language)', async () => {
    const api = setup();
    api.on('PATCH', '/api/auth/me', (request) => jsonResponse({ ...makeMe(), ...(request.body as object) }));
    const { user } = render();
    const card = screen.getByTestId('profile-card');
    const save = within(card).getByRole('button', { name: 'Profil mentése' });
    expect(save).toBeDisabled();
    const name = within(card).getByLabelText(/^Teljes név/);
    await user.clear(name);
    await user.click(save);
    expect(within(card).getByRole('button', { name: 'Profil mentése' })).toBeEnabled();
    expect(await within(card).findByText('Adja meg a nevét.')).toBeInTheDocument();
    await enterText(user, name, 'Dr. Szabó Péter Pál');
    const language = within(card).getByLabelText('A felület nyelve');
    // English first; all four languages can be chosen; the machine translations are marked MT, as
    // in the header and sign-in dropdowns.
    expect(within(language).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'English',
      'Magyar',
      'हिन्दी (Hindi) · MT',
      'मराठी (Marathi) · MT',
    ]);
    for (const option of within(language).getAllByRole('option')) expect(option).toBeEnabled();
    expect(within(card).queryByText('Gépi fordítás (MT) – anyanyelvi lektorálásra vár.')).not.toBeInTheDocument();
    await user.selectOptions(language, 'mr');
    expect(language).toHaveAccessibleDescription('Gépi fordítás (MT) – anyanyelvi lektorálásra vár.');
    await user.selectOptions(language, 'en');
    await user.click(within(card).getByRole('button', { name: 'Profil mentése' }));
    await waitFor(() =>
      expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ full_name: 'Dr. Szabó Péter Pál', locale: 'en' }),
    );
    // The saved locale switches the UI language (the notice may appear in either language).
    expect(await screen.findByRole('heading', { level: 2, name: 'Account security' })).toBeInTheDocument();
    expect(await screen.findByText(/^(A profil elmentve\.|Your profile was saved\.)$/)).toBeInTheDocument();
  });

  it('tells lawyers and assistants who changes their address, and administrators where (FU-41)', async () => {
    setup();
    const { unmount } = render();
    expect(screen.getByTestId('profile-card')).toHaveTextContent('Az e-mail-címét az iroda adminisztrátora módosíthatja.');
    unmount();

    setup();
    const second = render(makeMe({ role: 'assistant', locale: 'en' }));
    expect(await screen.findByTestId('profile-card')).toHaveTextContent(
      'Your firm administrator can change your email address.',
    );
    second.unmount();

    setup();
    render(makeMe({ role: 'admin', locale: 'en' }));
    const card = await screen.findByTestId('profile-card');
    expect(card).toHaveTextContent('You can change email addresses, your own included, under Administration › Users.');
    expect(card).not.toHaveTextContent('Your firm administrator can change your email address.');
  });

  it('shows the legal profile of the firm next to the firm and role', async () => {
    setup();
    const { unmount } = render();
    expect(within(screen.getByTestId('profile-card')).getByTestId('profile-legal-profile')).toHaveTextContent(
      'Magyarország (HU)',
    );
    unmount();

    setup();
    render(makeMe({ locale: 'en', firm: makeIndiaFirm({ name: 'Deshpande & Associates, Advocates' }) }));
    const card = await screen.findByTestId('profile-card');
    expect(card).toHaveTextContent('Deshpande & Associates, Advocates · Lawyer');
    expect(within(card).getByTestId('profile-legal-profile')).toHaveTextContent('Legal profile');
    expect(within(card).getByTestId('profile-legal-profile')).toHaveTextContent('India (IN)');
  });

  it('says who can change an e-mail address, to lawyers and to administrators (OB-26, FU-41)', async () => {
    setup();
    const { unmount } = render(makeMe({ locale: 'en' }));
    expect(await screen.findByTestId('profile-email-hint')).toHaveTextContent(
      'Your firm administrator can change your email address.',
    );
    unmount();

    setup();
    render(makeMe({ locale: 'en', role: 'admin' }));
    const hint = await screen.findByTestId('profile-email-hint');
    expect(hint).toHaveTextContent(
      'You can change email addresses, your own included, under Administration › Users.',
    );
    expect(hint).not.toHaveTextContent('Contact your firm administrator');
  });

  it('saves Hindi as the interface language and switches the UI to Hindi', async () => {
    const api = setup();
    api.on('PATCH', '/api/auth/me', (request) => jsonResponse({ ...makeMe(), ...(request.body as object) }));
    const { user } = render();
    const card = screen.getByTestId('profile-card');
    await user.selectOptions(within(card).getByLabelText('A felület nyelve'), 'hi');
    await user.click(within(card).getByRole('button', { name: 'Profil mentése' }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ locale: 'hi' }));
    // The saved locale loads the Hindi bundle and switches the UI language.
    expect(await screen.findByRole('heading', { level: 2, name: 'खाता सुरक्षा' })).toBeInTheDocument();
    expect(within(screen.getByTestId('profile-card')).getByLabelText('इंटरफ़ेस की भाषा')).toHaveValue('hi');
  });

  it('lists sessions with the current one marked and revokes another', async () => {
    const api = setup();
    api.on('DELETE', `/api/auth/sessions/${SESSIONS[0]!.id}`, () => {
      api.on('GET', '/api/auth/sessions', [SESSIONS[1]]);
      return emptyResponse(204);
    });
    const { user } = render();
    const rows = await screen.findAllByTestId('session-row');
    expect(rows[0]).toHaveAttribute('data-current', 'true');
    expect(within(rows[0]!).getByText('Chrome · Windows')).toBeInTheDocument();
    expect(within(rows[0]!).getByText('Ez az eszköz')).toBeInTheDocument();
    expect(within(rows[0]!).queryByRole('button')).not.toBeInTheDocument();
    expect(within(rows[1]!).getByText('Safari · iOS')).toBeInTheDocument();

    await user.click(within(rows[1]!).getByRole('button', { name: 'Kijelentkeztetés: Safari · iOS' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Kijelentkeztetés' }));
    await waitFor(() => expect(api.callsTo('DELETE', `/api/auth/sessions/${SESSIONS[0]!.id}`)).toHaveLength(1));
    await waitFor(() => expect(screen.getAllByTestId('session-row')).toHaveLength(1));
    expect(screen.getByText('Nincs más aktív munkamenet.')).toBeInTheDocument();
  });
});

describe('AccountSecurityPage — hearing reminders (India profile)', () => {
  const advocate = (overrides: Partial<Me> = {}): Me => makeIndiaMe({ locale: 'en', ...overrides });
  // The switch's accessible name is its label followed by its description.
  const LABEL = /^E-mail me the evening before a hearing/;
  const MORNING = /^E-mail me on the morning of a hearing/;

  it('shows the switch only to users of India-profile firms', async () => {
    setup().on('GET', '/api/meta', makeMeta({ email_enabled: true }));
    const { unmount } = render();
    expect(await screen.findByTestId('profile-card')).toBeInTheDocument();
    expect(screen.queryByTestId('hearing-reminders-card')).not.toBeInTheDocument();
    unmount();

    setup().on('GET', '/api/meta', makeMeta({ email_enabled: true }));
    render(advocate());
    const card = await screen.findByTestId('hearing-reminders-card');
    expect(within(card).getByRole('heading', { name: 'Hearing reminders' })).toBeInTheDocument();
    const toggle = within(card).getByRole('switch', { name: LABEL });
    expect(toggle).toBeChecked();
    expect(card).toHaveTextContent('without the case title or the parties');
    await waitFor(() => expect(screen.queryByTestId('hearing-reminders-email-off')).not.toBeInTheDocument());
  });

  it('switches the reminders off and on again through PATCH /api/auth/me', async () => {
    const api = setup().on('GET', '/api/meta', makeMeta({ email_enabled: true }));
    api.on('PATCH', '/api/auth/me', (request) => jsonResponse({ ...advocate(), ...(request.body as object) }));
    const { user } = render(advocate());
    const toggle = await screen.findByRole('switch', { name: LABEL });
    await user.click(toggle);
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ hearing_reminders: false }));
    expect(await screen.findByText('Evening reminders are switched off.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('switch', { name: LABEL })).not.toBeChecked());

    await user.click(screen.getByRole('switch', { name: LABEL }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')[1]?.body).toEqual({ hearing_reminders: true }));
    expect(await screen.findByText('Evening reminders are switched on.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('switch', { name: LABEL })).toBeChecked());
  });

  it("names the firm's times and switches the morning reminder on its own (FU-51)", async () => {
    const api = setup().on('GET', '/api/meta', makeMeta({ email_enabled: true }));
    api.on('PATCH', '/api/auth/me', (request) => jsonResponse({ ...advocate(), ...(request.body as object) }));
    const firm = makeIndiaFirm({
      hearing_reminder_times: { timezone: 'Asia/Kolkata', evening_hour: 20, morning_enabled: true, morning_hour: 7 },
    });
    const { user } = render(advocate({ firm }));
    const card = await screen.findByTestId('hearing-reminders-card');
    expect(within(card).getByRole('switch', { name: LABEL })).toHaveAccessibleDescription(/^At 20:00 India time/);
    const morning = within(card).getByRole('switch', { name: MORNING });
    expect(morning).toHaveAccessibleDescription(/^At 07:00 India time on the day of a hearing/);
    expect(morning).toBeChecked();
    expect(card).toHaveTextContent("Your firm's administrator sets these times.");
    await user.click(morning);
    await waitFor(() =>
      expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ hearing_reminders_morning: false }),
    );
    expect(await screen.findByText('Morning reminders are switched off.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('switch', { name: MORNING })).not.toBeChecked());
    expect(screen.getByRole('switch', { name: LABEL })).toBeChecked(); // the evening one is untouched
  });

  it("disables the morning switch while the firm's administrator has switched it off", async () => {
    setup().on('GET', '/api/meta', makeMeta({ email_enabled: true }));
    const firm = makeIndiaFirm({
      hearing_reminder_times: { timezone: 'Asia/Kolkata', evening_hour: 18, morning_enabled: false, morning_hour: 8 },
    });
    render(advocate({ firm }));
    const morning = await screen.findByRole('switch', { name: MORNING });
    expect(morning).toBeDisabled();
    expect(morning).not.toBeChecked();
    expect(morning).toHaveAccessibleDescription("Your firm's administrator has switched the morning reminder off.");
  });

  it('shows a switched-off choice and keeps it when saving fails', async () => {
    const api = setup().on('GET', '/api/meta', makeMeta({ email_enabled: true }));
    api.on('PATCH', '/api/auth/me', () => errorResponse(422, 'validation_error'));
    const { user } = render(advocate({ hearing_reminders: false }));
    const toggle = await screen.findByRole('switch', { name: LABEL });
    expect(toggle).not.toBeChecked();
    await user.click(toggle);
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(1));
    await waitFor(() => expect(within(screen.getByTestId('hearing-reminders-card')).getByRole('alert')).toBeInTheDocument());
    expect(screen.getByRole('switch', { name: LABEL })).not.toBeChecked();
  });

  it('says that no reminder arrives while the server sends no e-mail', async () => {
    setup().on('GET', '/api/meta', makeMeta({ email_enabled: false }));
    render(advocate());
    const note = await screen.findByTestId('hearing-reminders-email-off');
    expect(note).toHaveTextContent('This server sends no e-mail at the moment, so no reminder reaches you.');
  });

  it.each(['hi', 'mr'] as const)('is translated in the %s interface', async (language) => {
    setup().on('GET', '/api/meta', makeMeta({ email_enabled: true }));
    render(advocate({ locale: language }));
    const t = i18n.getFixedT(language, 'account');
    const card = await screen.findByTestId('hearing-reminders-card');
    expect(await within(card).findByRole('switch', { name: (name) => name.startsWith(t('hearing_reminders.label')) })).toBeChecked();
    expect(
      within(card).getByRole('switch', { name: (name) => name.startsWith(t('hearing_reminders.label_morning')) }),
    ).toBeChecked();
    expect(within(card).getByRole('heading', { name: t('hearing_reminders.title') })).toBeInTheDocument();
  });
});

describe('AccountSecurityPage — advocate details for court papers (India profile)', () => {
  const advocate = (overrides: Partial<Me> = {}): Me => makeIndiaMe({ locale: 'en', ...overrides });

  it('shows the card only to users of India-profile firms', async () => {
    const hu = setup().on('GET', '/api/meta', makeMeta());
    const { unmount } = render();
    expect(await screen.findByTestId('profile-card')).toBeInTheDocument();
    expect(screen.queryByTestId('advocate-profile-card')).not.toBeInTheDocument();
    expect(hu.callsTo('GET', '/api/auth/me/advocate-profile')).toHaveLength(0);
    unmount();

    setup().on('GET', '/api/meta', makeMeta());
    render(advocate());
    const card = await screen.findByTestId('advocate-profile-card');
    expect(within(card).getByRole('heading', { name: 'Your details for court papers' })).toBeInTheDocument();
    expect(await within(card).findByRole('textbox', { name: 'Name as printed' })).toHaveValue('');
    expect(within(card).getByRole('button', { name: 'Save details' })).toBeDisabled();
  });

  it('saves every field with PUT, blank fields as null', async () => {
    const api = setup().on('GET', '/api/meta', makeMeta());
    api.on('GET', '/api/auth/me/advocate-profile', { ...EMPTY_ADVOCATE, phone: '+91 90000 00000' });
    api.on('PUT', '/api/auth/me/advocate-profile', (request) => jsonResponse(request.body));
    const { user } = render(advocate());
    const card = await screen.findByTestId('advocate-profile-card');
    const name = await within(card).findByRole('textbox', { name: 'Name as printed' });
    expect(within(card).getByRole('textbox', { name: 'Mobile number(s)' })).toHaveValue('+91 90000 00000');
    await enterText(user, name, '  ADV. A. B. EXAMPLE ');
    await enterText(user, within(card).getByRole('textbox', { name: 'Bar Council enrolment number' }), 'MAH/1/2020');
    await enterText(user, within(card).getByRole('textbox', { name: 'Office address' }), 'Office 1,\nPune');
    await user.click(within(card).getByRole('button', { name: 'Save details' }));
    await waitFor(() =>
      expect(api.callsTo('PUT', '/api/auth/me/advocate-profile')[0]?.body).toEqual({
        name: 'ADV. A. B. EXAMPLE',
        designation: null,
        enrolment_no: 'MAH/1/2020',
        phone: '+91 90000 00000',
        email: null,
        office_address: 'Office 1,\nPune',
      }),
    );
    expect(await screen.findByText('Your details for court papers were saved.')).toBeInTheDocument();
    await waitFor(() => expect(within(card).getByRole('button', { name: 'Save details' })).toBeDisabled());
  });

  it('refuses a value that is too long and shows a server error in the card', async () => {
    const api = setup().on('GET', '/api/meta', makeMeta());
    api.on('PUT', '/api/auth/me/advocate-profile', () => errorResponse(422, 'validation_error'));
    const { user } = render(advocate());
    const card = await screen.findByTestId('advocate-profile-card');
    const enrolment = await within(card).findByRole('textbox', { name: 'Bar Council enrolment number' });
    await enterText(user, enrolment, 'x'.repeat(61));
    expect(await within(card).findByText('This is too long.')).toBeInTheDocument();
    expect(within(card).getByRole('button', { name: 'Save details' })).toBeDisabled();
    await user.clear(enrolment);
    await enterText(user, enrolment, 'MAH/1/2020');
    await user.click(within(card).getByRole('button', { name: 'Save details' }));
    await waitFor(() => expect(within(card).getByRole('alert')).toBeInTheDocument());
  });

  it.each(['hi', 'mr'] as const)('is translated in the %s interface', async (language) => {
    setup().on('GET', '/api/meta', makeMeta());
    render(advocate({ locale: language }));
    const t = i18n.getFixedT(language, 'account');
    const card = await screen.findByTestId('advocate-profile-card');
    expect(within(card).getByRole('heading', { name: t('advocate_profile.title') })).toBeInTheDocument();
    expect(await within(card).findByRole('button', { name: t('advocate_profile.save') })).toBeDisabled();
  });
});

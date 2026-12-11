import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { AuditEntry } from '../../api/admin';
import type { Locale } from '../../api/types';
import {
  ADMIN_ID,
  ASSISTANT_ID,
  CASE_ID,
  makeAuditEntry,
  makeUsers,
} from '../../features/admin/__tests__/adminFixtures';
import { AUDIT_ACTION_PREFIXES, AUDIT_TARGET_TYPES } from '../../features/admin/adminUtils';
import i18n, { ensureLanguageLoaded } from '../../i18n';
import { pickDay } from '../../test/dates';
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

    await pickDay(user, screen.getByLabelText('Ettől a naptól'), '2026-10-01');
    await pickDay(user, screen.getByLabelText('Eddig a napig'), '2026-10-17');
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
    await pickDay(user, screen.getByLabelText('Ettől a naptól'), '2026-10-20');
    expect(await screen.findByText('A kezdőnap nem lehet későbbi a záró napnál.')).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/admin/audit')).toHaveLength(calls);
    expect(screen.getByTestId('audit-export-link')).not.toHaveAttribute('href');

    await user.click(screen.getByRole('button', { name: 'Szűrők törlése' }));
    await waitFor(() => expect(lastAuditQuery(api)).toBe('?limit=50&offset=0'));
    expect(screen.getByTestId('location')).toHaveTextContent(/^\/admin\/audit$/);
  });

  it.each<[Locale, string, string]>([
    ['hu', '2026. okt. 1.', '2026. okt. 17.'],
    ['en', '1 Oct 2026', '17 Oct 2026'],
    ['hi', '1 अक्टू॰ 2026', '17 अक्टू॰ 2026'],
    ['mr', '1 ऑक्टो, 2026', '17 ऑक्टो, 2026'],
  ])('[%s] writes the date filters in the interface language, not the browser format', async (locale, from, to) => {
    setup();
    await ensureLanguageLoaded(locale);
    renderWithProviders(<AdminAuditPage />, { me: makeAdmin({ locale }), route: '/admin/audit?from=2026-10-01&to=2026-10-17' });
    await screen.findAllByTestId('audit-row');
    const fields = screen.getByTestId('audit-filters').querySelectorAll('button.mantine-DatePickerInput-input');
    expect(Array.from(fields, (field) => field.textContent)).toEqual([from, to]);
    expect(screen.getByTestId('audit-filters').querySelector('input[type="date"]')).toBeNull();
  });

  it.each<[Locale, string]>([
    ['hu', '2026. október'],
    ['en', 'October 2026'],
    ['hi', 'अक्टूबर 2026'],
    ['mr', 'ऑक्टोबर 2026'],
  ])('[%s] heads the calendar with the month in the order and case of the interface language (%s)', async (locale, month) => {
    // Mantine's default header is dayjs "MMMM YYYY" under CSS text-transform: capitalize, which wrote
    // "Október 2026" in Hungarian (retest of t7-i18n-ux-12).
    setup();
    await ensureLanguageLoaded(locale);
    const { user } = renderWithProviders(<AdminAuditPage />, { me: makeAdmin({ locale }), route: '/admin/audit?from=2026-10-01' });
    await screen.findAllByTestId('audit-row');
    await user.click(screen.getByLabelText(i18n.t('admin:audit.filters.from', { lng: locale })));
    const calendar = await screen.findByRole('dialog');
    const header = calendar.querySelector<HTMLElement>('.mantine-DatePickerInput-calendarHeaderLevel');
    expect(header?.textContent).toBe(month);
    expect(header).toHaveStyle({ textTransform: 'none' });
  });

  it('opens a calendar named after its field, with named controls, and clears a day', async () => {
    const api = setup();
    const { user } = render('/admin/audit?from=2026-10-01');
    await screen.findAllByTestId('audit-row');
    await user.click(screen.getByLabelText('Ettől a naptól'));
    const calendar = await screen.findByRole('dialog', { name: 'Ettől a naptól' });
    expect(within(calendar).getByRole('button', { name: 'Előző hónap' })).toBeInTheDocument();
    expect(within(calendar).getByRole('button', { name: 'Következő hónap' })).toBeInTheDocument();
    expect(within(calendar).getByRole('button', { name: '2026. okt. 1.' })).toHaveAttribute('data-selected', 'true');
    // Only October's days: other months' days (half-transparent in Mantine) are not listed.
    expect(within(calendar).queryByRole('button', { name: '2026. szept. 30.' })).not.toBeInTheDocument();
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: 'Dátum törlése' }));
    await waitFor(() => expect(lastAuditQuery(api)).toBe('?limit=50&offset=0'));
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
    // The pages come from `total` alone. Two entries per page, not a full page of 50: rendering 50 rows, and again
    // on every page change, took most of the time of this test (FU-18).
    const items = Array.from({ length: 2 }, (_, index) =>
      makeAuditEntry({ id: `88888888-8888-4888-8888-${String(index).padStart(12, '0')}` }),
    );
    const api = setup(items, 120);
    const { user } = render();
    await screen.findAllByTestId('audit-row');
    const pagination = screen.getByRole('navigation', { name: 'Lapozás a naplóban' });
    await user.click(within(pagination).getByRole('button', { name: '2' }));
    await waitFor(() => expect(lastAuditQuery(api)).toBe('?limit=50&offset=50'));
    expect(screen.getByTestId('location')).toHaveTextContent('/admin/audit?page=2');
    // The arrows have names (axe button-name), in the interface language.
    await user.click(within(pagination).getByRole('button', { name: 'Következő oldal' }));
    await waitFor(() => expect(lastAuditQuery(api)).toBe('?limit=50&offset=100'));
    expect(within(pagination).getByRole('button', { name: 'Előző oldal' })).toBeEnabled();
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

  it.each<[Locale, Record<string, string>]>([
    ['hu', { user: 'Felhasználó', audit_log: 'Napló', invitation: 'Meghívó', taxonomy_item: 'Kategória' }],
    ['en', { user: 'User', audit_log: 'Audit log', invitation: 'Invitation', taxonomy_item: 'Category' }],
    ['hi', { user: 'उपयोगकर्ता', audit_log: 'ऑडिट लॉग', invitation: 'आमंत्रण', taxonomy_item: 'श्रेणी' }],
    ['mr', { user: 'वापरकर्ता', audit_log: 'लेखापरीक्षण नोंदवही', invitation: 'आमंत्रण', taxonomy_item: 'श्रेणी' }],
  ])('[%s] translates the target types; an unknown type stays a code', async (locale, labels) => {
    const types = [...Object.keys(labels), 'something_new'];
    setup(
      types.map((type, index) =>
        makeAuditEntry({ id: `88888888-8888-4888-8888-8888888889${String(index).padStart(2, '0')}`, target_type: type }),
      ),
    );
    renderWithProviders(<AdminAuditPage />, { me: makeAdmin({ locale }) });
    await waitFor(() => expect(screen.getAllByTestId('audit-target-type')[0]).toHaveTextContent(labels.user!));
    const shown = screen.getAllByTestId('audit-target-type');
    expect(shown.map((cell) => cell.textContent)).toEqual([...Object.values(labels), 'something_new']);
    expect(shown.at(-1)!.tagName).toBe('CODE');
    expect(screen.queryByText('audit_log')).not.toBeInTheDocument();
  });

  it('every target type the server writes has a label in every interface language', async () => {
    for (const locale of ['en', 'hu', 'hi', 'mr'] as const) {
      await ensureLanguageLoaded(locale);
      for (const type of AUDIT_TARGET_TYPES) {
        expect(i18n.exists(`admin:audit.targets.${type}`, { lng: locale }), `${locale}: ${type}`).toBe(true);
      }
    }
  });

  it('every sign-in and account action the server writes has a label in every interface language', async () => {
    // `auth.*` actions of `backend/verdictum/api/auth.py` (docs/security.md, audit events), and the
    // `invitation.expired` and `user.lock_expired` of the CLI's testing aids (`expire-invitation` and
    // `expire-lock`, `backend/verdictum/cli.py`).
    const actions = [
      'auth.login.success',
      'auth.login.mfa_pending',
      'auth.login.failure',
      'auth.login.locked',
      'auth.logout',
      'auth.account.switched',
      'auth.mfa.verified',
      'auth.mfa.failure',
      'auth.mfa.enabled',
      'auth.mfa.disabled',
      'auth.mfa.recovery_codes_regenerated',
      'auth.password.changed',
      'auth.password.failure',
      'auth.session.revoked',
      'invitation.expired',
      'user.lock_expired',
    ];
    for (const locale of ['en', 'hu', 'hi', 'mr'] as const) {
      await ensureLanguageLoaded(locale);
      for (const action of actions) {
        const key = action.replace(/\./g, '_');
        expect(i18n.exists(`admin:audit.actions.${key}`, { lng: locale }), `${locale}: ${action}`).toBe(true);
      }
    }
  });

  it('every export action the server writes has a label in every interface language', async () => {
    // `draft.exported` of `api/drafts.py`, `analysis.exported` of `api/analysis.py` and `qa.exported` of
    // `api/qa.py` (the Word exports of FU-34).
    for (const locale of ['en', 'hu', 'hi', 'mr'] as const) {
      await ensureLanguageLoaded(locale);
      for (const action of ['draft.exported', 'analysis.exported', 'qa.exported']) {
        const key = action.replace(/\./g, '_');
        expect(i18n.exists(`admin:audit.actions.${key}`, { lng: locale }), `${locale}: ${action}`).toBe(true);
      }
    }
    expect(i18n.t('admin:audit.actions.analysis_exported', { lng: 'en' })).toBe('Analysis exported (DOCX)');
    expect(i18n.t('admin:audit.actions.qa_exported', { lng: 'en' })).toBe('Questions and answers exported (DOCX)');
  });

  it('every template action the server writes has a label in every interface language', async () => {
    // `template.*` of `backend/verdictum/api/templates.py`; `template.deleted` is the permanent delete (FU-25).
    for (const locale of ['en', 'hu', 'hi', 'mr'] as const) {
      await ensureLanguageLoaded(locale);
      for (const action of ['template.created', 'template.updated', 'template.deleted']) {
        const key = action.replace(/\./g, '_');
        expect(i18n.exists(`admin:audit.actions.${key}`, { lng: locale }), `${locale}: ${action}`).toBe(true);
      }
    }
    expect(i18n.t('admin:audit.actions.template_deleted', { lng: 'en' })).toBe('Template deleted permanently');
  });

  it('labels the e-mail change and its notice job in every interface language (FU-41)', async () => {
    for (const locale of ['en', 'hu', 'hi', 'mr'] as const) {
      await ensureLanguageLoaded(locale);
      expect(i18n.exists('admin:audit.actions.user_email_changed', { lng: locale }), locale).toBe(true);
      expect(i18n.exists('admin:jobs.kinds.email_change_notice', { lng: locale }), locale).toBe(true);
    }
    expect(i18n.t('admin:audit.actions.user_email_changed', { lng: 'en' })).toBe('Email address changed');
  });

  it('labels the AI usage export, its target and its action prefix in every interface language (FU-37)', async () => {
    for (const locale of ['en', 'hu', 'hi', 'mr'] as const) {
      await ensureLanguageLoaded(locale);
      expect(i18n.exists('admin:audit.actions.usage_exported', { lng: locale }), locale).toBe(true);
      expect(i18n.exists('admin:audit.targets.ai_usage', { lng: locale }), locale).toBe(true);
      expect(i18n.exists('admin:audit.prefixes.usage', { lng: locale }), locale).toBe(true);
    }
    expect(AUDIT_TARGET_TYPES).toContain('ai_usage');
    expect(AUDIT_ACTION_PREFIXES).toContain('usage.');
    expect(i18n.t('admin:audit.actions.usage_exported', { lng: 'en' })).toBe('AI usage exported');
  });

  it('names an account switch, also one made by signing out of the account before', async () => {
    setup([
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888821',
        action: 'auth.account.switched',
        target_type: 'session',
        details: { accounts: 2 },
      }),
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888822',
        action: 'auth.account.switched',
        target_type: 'session',
        details: { accounts: 1, reason: 'sign_out' },
      }),
    ]);
    render();
    const rows = await screen.findAllByTestId('audit-row');
    for (const row of rows) {
      expect(within(row).getByText('Fiókváltás')).toBeInTheDocument();
      expect(within(row).getByText('auth.account.switched')).toBeInTheDocument();
    }
  });

  it('tells a password step that waits for two-step verification apart from a completed sign-in', async () => {
    setup([
      makeAuditEntry({ id: '88888888-8888-4888-8888-888888888811', action: 'auth.login.mfa_pending', details: { mfa_pending: true } }),
      // Written before the fix: the password step of an MFA user was recorded as a successful sign-in.
      makeAuditEntry({ id: '88888888-8888-4888-8888-888888888812', action: 'auth.login.success', details: { mfa_pending: true } }),
      makeAuditEntry({ id: '88888888-8888-4888-8888-888888888813', action: 'auth.login.success', details: { mfa_pending: false } }),
    ]);
    renderWithProviders(<AdminAuditPage />, { me: makeAdmin({ locale: 'en' }) });
    const rows = await screen.findAllByTestId('audit-row');
    const pending = 'Password accepted – two-step verification pending';
    expect(within(rows[0]!).getByText(pending)).toBeInTheDocument();
    expect(within(rows[0]!).getByText('auth.login.mfa_pending')).toBeInTheDocument();
    expect(within(rows[1]!).getByText(pending)).toBeInTheDocument();
    expect(within(rows[1]!).queryByText('Successful sign-in')).not.toBeInTheDocument();
    expect(within(rows[2]!).getByText('Successful sign-in')).toBeInTheDocument();
  });

  it('names a draft export by its format and copy: Word or PDF, review or filing copy (OB-32)', async () => {
    // `draft.exported` of `backend/verdictum/api/drafts.py`; entries before 2026-12-11 carry neither `format`
    // nor `mode` and were all the Word file of the review copy.
    setup([
      makeAuditEntry({ id: '88888888-8888-4888-8888-888888888821', action: 'draft.exported', details: { version_no: 1 } }),
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888822',
        action: 'draft.exported',
        details: { version_no: 1, format: 'pdf', mode: 'review', bytes: 5000 },
      }),
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888823',
        action: 'draft.exported',
        details: { version_no: 2, format: 'docx', mode: 'filing', bytes: 9000 },
      }),
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888824',
        action: 'draft.exported',
        details: { version_no: 2, format: 'pdf', mode: 'filing', bytes: 9000 },
      }),
    ]);
    renderWithProviders(<AdminAuditPage />, { me: makeAdmin({ locale: 'en' }) });
    const rows = await screen.findAllByTestId('audit-row');
    const labels = ['Draft exported (DOCX)', 'Draft exported (PDF)', 'Filing copy exported (DOCX)', 'Filing copy exported (PDF)'];
    labels.forEach((label, index) => {
      expect(within(rows[index]!).getByText(label)).toBeInTheDocument();
      expect(within(rows[index]!).getByText('draft.exported')).toBeInTheDocument();
    });
    for (const locale of ['en', 'hu', 'hi', 'mr'] as const) {
      await ensureLanguageLoaded(locale);
      for (const key of ['draft_exported_pdf', 'draft_exported_filing_docx', 'draft_exported_filing_pdf']) {
        expect(i18n.exists(`admin:audit.actions.${key}`, { lng: locale }), `${locale}: ${key}`).toBe(true);
      }
    }
  });

  it.each([
    [
      'en',
      'AI model or effort changed',
      'Questions and answers: Claude Opus 5.5, effort Medium (deployment default) → Claude Haiku 5.5, effort Low',
    ],
    [
      'hu',
      'MI-modell vagy alaposság módosítva',
      'Kérdések és válaszok: Claude Opus 5.5, alaposság: Közepes (telepítési alapértelmezés) → Claude Haiku 5.5, alaposság: Alacsony',
    ],
    ['hi', 'AI मॉडल या प्रयास स्तर बदला गया', 'प्रश्न और उत्तर: Claude Opus 5.5, प्रयास स्तर मध्यम (डिप्लॉयमेंट डिफ़ॉल्ट) → Claude Haiku 5.5, प्रयास स्तर निम्न'],
    ['mr', 'AI मॉडेल किंवा प्रयत्न पातळी बदलली', 'प्रश्नोत्तरे: Claude Opus 5.5, प्रयत्न पातळी मध्यम (डिप्लॉयमेंट डीफॉल्ट) → Claude Haiku 5.5, प्रयत्न पातळी कमी'],
  ] as const)('[%s] renders an AI model change readably', async (locale, label, summary) => {
    setup([
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888821',
        action: 'firm.ai_model_settings_changed',
        target_type: 'firm',
        details: {
          feature: 'qa',
          previous_model: 'claude-opus-5-5',
          previous_effort: 'medium',
          previous_is_default: true,
          new_model: 'claude-haiku-5-5',
          new_effort: 'low',
          new_is_default: false,
        },
      }),
      // a malformed entry keeps only its label and the raw details
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888822',
        action: 'firm.ai_model_settings_changed',
        details: { feature: 'chat', new_model: 'x' },
      }),
    ]);
    await ensureLanguageLoaded(locale);
    renderWithProviders(<AdminAuditPage />, { me: makeAdmin({ locale }) });
    const rows = await screen.findAllByTestId('audit-row');
    expect(within(rows[0]!).getByText(label)).toBeInTheDocument();
    expect(within(rows[0]!).getByTestId('audit-ai-change')).toHaveTextContent(summary);
    expect(within(rows[1]!).getByText(label)).toBeInTheDocument();
    expect(within(rows[1]!).queryByTestId('audit-ai-change')).not.toBeInTheDocument();
  });

  it.each([
    ['en', 'Monthly AI budget 90% or 100% used', 'System / unknown'],
    ['hu', 'A havi MI-költségkeret 90%-a vagy 100%-a felhasználva', 'Rendszer / ismeretlen'],
    ['hi', 'मासिक AI बजट का 90% या 100% उपयोग हुआ', null],
    ['mr', 'मासिक AI अंदाजपत्रकाचा 90% किंवा 100% वापर झाला', null],
  ] as const)('[%s] labels the AI budget alert, a system entry with its threshold in the details', async (locale, label, system) => {
    setup([
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888831',
        action: 'firm.ai_budget_threshold_reached',
        actor: null,
        target_type: 'firm',
        details: { threshold: 90, month: '2026-11', budget_usd: '100.00', spent_usd: '90.500000' },
      }),
    ]);
    await ensureLanguageLoaded(locale);
    const { user } = renderWithProviders(<AdminAuditPage />, { me: makeAdmin({ locale }) });
    const [row] = await screen.findAllByTestId('audit-row');
    expect(within(row!).getByText(label)).toBeInTheDocument();
    expect(within(row!).getByText('firm.ai_budget_threshold_reached')).toBeInTheDocument();
    if (system) expect(within(row!).getByText(system)).toBeInTheDocument();
    const details = i18n.t('admin:audit.show_details', { lng: locale });
    await user.click(within(row!).getByRole('button', { name: details }));
    expect((await screen.findByTestId('audit-details-json')).textContent).toContain('"threshold": 90');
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

  it.each([
    ['en', 'Batch drafting switched on or off', 'Batch drafting: off → on'],
    ['hu', 'Kötegelt tervezetkészítés be- vagy kikapcsolva', 'Kötegelt tervezetkészítés: ki → be'],
    ['hi', 'बैच में मसौदा निर्माण चालू या बंद किया गया', 'बैच में मसौदा निर्माण: बंद → चालू'],
    ['mr', 'बॅचमधील मसुदा निर्मिती सुरू किंवा बंद केली', 'बॅचमधील मसुदा निर्मिती: बंद → सुरू'],
  ] as const)('[%s] renders a batch drafting change readably', async (locale, label, summary) => {
    setup([
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888831',
        action: 'firm.ai_batch_drafting_changed',
        target_type: 'firm',
        details: { previous: false, new: true },
      }),
      makeAuditEntry({
        id: '88888888-8888-4888-8888-888888888832',
        action: 'firm.ai_batch_drafting_changed',
        details: { previous: 'no' },
      }),
    ]);
    await ensureLanguageLoaded(locale);
    renderWithProviders(<AdminAuditPage />, { me: makeAdmin({ locale }) });
    const rows = await screen.findAllByTestId('audit-row');
    expect(within(rows[0]!).getByText(label)).toBeInTheDocument();
    expect(within(rows[0]!).getByTestId('audit-batch-change')).toHaveTextContent(summary);
    expect(within(rows[1]!).queryByTestId('audit-batch-change')).not.toBeInTheDocument();
  });
});

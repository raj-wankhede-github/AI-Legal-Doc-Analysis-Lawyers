import { act, screen, waitFor } from '@testing-library/react';
import { useTranslation } from 'react-i18next';
import { describe, expect, it } from 'vitest';
import { RequireRole } from '../../auth/RequireRole';
import { CaseHeader } from '../../features/cases/CaseHeader';
import { makeCaseDetail } from '../../features/cases/__tests__/caseFixtures';
import i18n, { setLanguage } from '../../i18n';
import InviteAcceptPage from '../../pages/InviteAcceptPage';
import LoginPage from '../../pages/LoginPage';
import MfaPage from '../../pages/MfaPage';
import { installFetchMock } from '../../test/fetchMock';
import { makeMe, makeMfaPendingMe } from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import { PageHeader } from '../PageHeader';
import { documentTitle } from '../useDocumentTitle';

function CasesHeader() {
  const { t } = useTranslation('cases');
  return <PageHeader title={t('title')} />;
}

describe('browser tab titles (WCAG 2.4.2)', () => {
  it('formats "<page> – Verdictum" and falls back to the app name', () => {
    expect(documentTitle('Ügyek', 'Verdictum')).toBe('Ügyek – Verdictum');
    expect(documentTitle('  ', 'Verdictum')).toBe('Verdictum');
    expect(documentTitle(null, 'Verdictum')).toBe('Verdictum');
  });

  it('titles the tab after the page header in the UI language and gives the title back on unmount', async () => {
    installFetchMock();
    const { unmount } = renderWithProviders(<CasesHeader />, { me: makeMe() });
    expect(screen.getByRole('heading', { name: 'Ügyek' })).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Ügyek – Verdictum'));
    await act(() => setLanguage('mr'));
    await waitFor(() => expect(document.title).toBe('प्रकरणे – Verdictum'));
    unmount();
    expect(document.title).toBe('Verdictum');
  });

  it('names a case page generically, never after the case title', async () => {
    installFetchMock();
    renderWithProviders(<CaseHeader caseData={makeCaseDetail({ title: 'Kovács kontra Nagy' })} />, {
      me: makeMe(),
    });
    expect(screen.getByRole('heading', { name: 'Kovács kontra Nagy' })).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Ügy részletei – Verdictum'));
  });

  it('names the 403 screen', async () => {
    installFetchMock();
    renderWithProviders(<RequireRole roles={['admin']}>ADMIN ONLY</RequireRole>, { me: makeMe({ role: 'assistant' }) });
    await waitFor(() => expect(document.title).toBe(`${i18n.t('common:error_pages.forbidden_title')} – Verdictum`));
    expect(screen.queryByText('ADMIN ONLY')).not.toBeInTheDocument();
  });

  it('names the sign-in, two-step verification and invalid-invitation pages', async () => {
    await setLanguage('en');
    installFetchMock();
    const login = renderWithProviders(<LoginPage />, { route: '/login', me: null });
    await waitFor(() => expect(document.title).toBe('Sign in – Verdictum'));
    login.unmount();

    const mfa = renderWithProviders(<MfaPage />, { route: '/login/mfa', me: makeMfaPendingMe({ locale: 'en' }) });
    await waitFor(() => expect(document.title).toBe('Two-step verification – Verdictum'));
    mfa.unmount();

    renderWithProviders(<InviteAcceptPage />, { route: '/invite/x', path: '/invite/:token', me: null });
    await waitFor(() => expect(document.title).toBe('Invalid invitation – Verdictum'));
  });
});

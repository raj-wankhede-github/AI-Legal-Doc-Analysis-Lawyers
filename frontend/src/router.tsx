/**
 * Application routes (spec §9). Every page is code-split with `React.lazy`; page modules must
 * keep a **default export**. Guards:
 * - `RequireAuth` wraps the whole authenticated shell (login / MFA / enrollment redirects),
 * - `RequireRole(['admin'])` wraps the administration pages. Templates are readable by every firm
 *   user (the pages switch to a read-only mode for non-admins; the API enforces admin-only writes).
 */
import { lazy, Suspense, type ComponentType, type LazyExoticComponent } from 'react';
import { createBrowserRouter, type RouteObject } from 'react-router';
import { ADD_ACCOUNT_PATH } from './auth/redirect';
import { RequireAuth } from './auth/RequireAuth';
import { RequireRole } from './auth/RequireRole';
import { LoadingState } from './components/LoadingState';
import { AppLayout } from './layout/AppLayout';
import RouteErrorPage from './pages/RouteErrorPage';

const LoginPage = lazy(() => import('./pages/LoginPage'));
const MfaPage = lazy(() => import('./pages/MfaPage'));
const InviteAcceptPage = lazy(() => import('./pages/InviteAcceptPage'));
const EcourtsReceivePage = lazy(() => import('./pages/EcourtsReceivePage'));
const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const CasesPage = lazy(() => import('./pages/CasesPage'));
const CaseDetailPage = lazy(() => import('./pages/CaseDetailPage'));
const CalendarPage = lazy(() => import('./pages/CalendarPage'));
const DocumentPage = lazy(() => import('./pages/DocumentPage'));
const DraftEditorPage = lazy(() => import('./pages/DraftEditorPage'));
const TemplatesPage = lazy(() => import('./pages/TemplatesPage'));
const TemplateEditorPage = lazy(() => import('./pages/TemplateEditorPage'));
const AdminUsersPage = lazy(() => import('./pages/AdminUsersPage'));
const AdminUsagePage = lazy(() => import('./pages/AdminUsagePage'));
const AdminAuditPage = lazy(() => import('./pages/AdminAuditPage'));
const AdminJobsPage = lazy(() => import('./pages/AdminJobsPage'));
const AdminSettingsPage = lazy(() => import('./pages/AdminSettingsPage'));
const AccountSecurityPage = lazy(() => import('./pages/AccountSecurityPage'));
const NotFoundPage = lazy(() => import('./pages/NotFoundPage'));

function page(Component: LazyExoticComponent<ComponentType>, fullScreen = false) {
  return (
    <Suspense fallback={<LoadingState fullScreen={fullScreen} />}>
      <Component />
    </Suspense>
  );
}

/** Tab segment values accepted by `/cases/:caseId/:tab`. */
export const CASE_TABS = ['overview', 'hearings', 'documents', 'analysis', 'qa', 'drafts', 'members'] as const;

export const routes: RouteObject[] = [
  { path: '/login', element: page(LoginPage, true), errorElement: <RouteErrorPage /> },
  // "Add another account": the sign-in page while signed in (the current account stays signed in).
  { path: ADD_ACCOUNT_PATH, element: page(LoginPage, true), errorElement: <RouteErrorPage /> },
  { path: '/login/mfa', element: page(MfaPage, true), errorElement: <RouteErrorPage /> },
  { path: '/invite/:token', element: page(InviteAcceptPage, true), errorElement: <RouteErrorPage /> },
  // Where the *Send to Verdictum* bookmark brings the eCourts window (FU-47; `ECOURTS_RECEIVE_PATH` of
  // `features/hearings/ecourtsBridge.ts`, not imported here to keep it out of the first bundle): public, it
  // only hands the page text to a waiting case page in the same browser.
  { path: '/ecourts-receive', element: page(EcourtsReceivePage, true), errorElement: <RouteErrorPage /> },
  {
    path: '/',
    element: (
      <RequireAuth>
        <AppLayout />
      </RequireAuth>
    ),
    errorElement: <RouteErrorPage />,
    children: [
      { index: true, element: page(DashboardPage) },
      { path: 'cases', element: page(CasesPage) },
      { path: 'cases/:caseId/documents/:documentId', element: page(DocumentPage) },
      { path: 'cases/:caseId/drafts/:draftId', element: page(DraftEditorPage) },
      // One route object for `/cases/:caseId` and `/cases/:caseId/:tab` so switching tabs keeps
      // the page mounted.
      { path: 'cases/:caseId/:tab?', element: page(CaseDetailPage) },
      // The hearing calendar (India-profile firms; elsewhere the page shows "not found").
      { path: 'calendar', element: page(CalendarPage) },
      { path: 'templates', element: page(TemplatesPage) },
      { path: 'templates/:templateId', element: page(TemplateEditorPage) },
      {
        element: <RequireRole roles={['admin']} />,
        children: [
          { path: 'admin/users', element: page(AdminUsersPage) },
          { path: 'admin/usage', element: page(AdminUsagePage) },
          { path: 'admin/audit', element: page(AdminAuditPage) },
          { path: 'admin/jobs', element: page(AdminJobsPage) },
          { path: 'admin/settings', element: page(AdminSettingsPage) },
        ],
      },
      { path: 'account/security', element: page(AccountSecurityPage) },
      { path: '*', element: page(NotFoundPage) },
    ],
  },
];

export function createAppRouter() {
  return createBrowserRouter(routes);
}

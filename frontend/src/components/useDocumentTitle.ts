/**
 * Browser tab title per page (WCAG 2.4.2 Page Titled): `<page> – Verdictum`, in the UI language.
 *
 * `PageHeader` and `StatusPage` set it from their title, so most pages need nothing else; pages
 * without either (sign-in, two-step verification, invitation, draft editor) call the hook
 * themselves. Pages about one case, document or draft use the generic page name, not the case
 * title or file name: tab titles end up in the browser history and on shared screens.
 */
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';

/** `Sign in – Verdictum`; the app name alone when there is no page title. */
export function documentTitle(page: string | null | undefined, appName: string): string {
  const name = page?.trim();
  return name ? `${name} – ${appName}` : appName;
}

/**
 * Sets `document.title` while the calling component is mounted and puts the app name back when it
 * unmounts, so a page without a title never shows the previous page's one. A `null` or empty
 * `page` leaves the title alone (another component on the page sets it).
 */
export function useDocumentTitle(page: string | null | undefined): void {
  const { t } = useTranslation();
  const appName = t('common:app_name');
  const name = page?.trim() || null;
  useEffect(() => {
    if (name === null) return undefined;
    document.title = documentTitle(name, appName);
    return () => {
      document.title = appName;
    };
  }, [name, appName]);
}

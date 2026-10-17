import { Button } from '@mantine/core';
import { IconLock } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Outlet } from 'react-router';
import type { FirmRole } from '../api/types';
import { StatusPage } from '../components/StatusPage';
import { hasFirmRole, useAuth } from './context';

export interface RequireRoleProps {
  roles: readonly FirmRole[];
  children?: ReactNode;
}

/**
 * Renders the nested route only for the given firm roles; others see a 403 screen.
 * Must be nested inside {@link RequireAuth}. UX only — the API enforces roles.
 */
export function RequireRole({ roles, children }: RequireRoleProps) {
  const { me } = useAuth();
  const { t } = useTranslation();
  if (!hasFirmRole(me, roles)) {
    return (
      <StatusPage
        icon={<IconLock size={32} />}
        code="403"
        color="red"
        title={t('error_pages.forbidden_title')}
        description={t('error_pages.forbidden_text')}
        actions={
          <Button component={Link} to="/" variant="light">
            {t('error_pages.go_home')}
          </Button>
        }
      />
    );
  }
  return <>{children ?? <Outlet />}</>;
}

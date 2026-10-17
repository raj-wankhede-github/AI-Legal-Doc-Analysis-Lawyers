import { Button, Group } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { isRouteErrorResponse, Link, useRouteError } from 'react-router';
import { StatusPage } from '../components/StatusPage';

/**
 * Router `errorElement`: shown when rendering a route throws (including failed lazy chunk
 * loads after a deployment). Never displays the raw error (could contain internals).
 */
export default function RouteErrorPage() {
  const { t } = useTranslation();
  const error = useRouteError();
  const notFound = isRouteErrorResponse(error) && error.status === 404;

  useEffect(() => {
    if (!notFound) console.error('Route rendering failed', error);
  }, [error, notFound]);

  return (
    <StatusPage
      fullScreen
      icon={<IconAlertTriangle size={32} />}
      color={notFound ? 'navy' : 'red'}
      code={notFound ? '404' : undefined}
      title={notFound ? t('error_pages.not_found_title') : t('error_pages.unexpected_title')}
      description={notFound ? t('error_pages.not_found_text') : t('error_pages.unexpected_text')}
      actions={
        <Group>
          <Button onClick={() => window.location.reload()}>{t('error_pages.reload')}</Button>
          <Button component={Link} to="/" variant="light" reloadDocument>
            {t('error_pages.go_home')}
          </Button>
        </Group>
      }
    />
  );
}

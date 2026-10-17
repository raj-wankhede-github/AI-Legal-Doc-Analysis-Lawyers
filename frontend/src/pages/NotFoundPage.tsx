import { Button } from '@mantine/core';
import { IconFileUnknown } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { StatusPage } from '../components/StatusPage';

/** 404 inside the authenticated shell (anonymous visitors are redirected to the login page first). */
export default function NotFoundPage() {
  const { t } = useTranslation();
  return (
    <StatusPage
      icon={<IconFileUnknown size={32} />}
      code="404"
      title={t('error_pages.not_found_title')}
      description={t('error_pages.not_found_text')}
      actions={
        <Button component={Link} to="/" variant="light">
          {t('error_pages.go_home')}
        </Button>
      }
    />
  );
}

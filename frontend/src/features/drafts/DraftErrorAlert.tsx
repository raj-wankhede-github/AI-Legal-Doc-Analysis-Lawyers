import { Alert } from '@mantine/core';
import { IconAlertCircle } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { hasErrorCode } from '../../api/client';
import { ErrorAlert, type ErrorAlertProps } from '../../components';

/**
 * {@link ErrorAlert} that also knows drafting-specific codes which are not (yet) part of the
 * shared `errors` namespace (`draft_final`).
 */
export function DraftErrorAlert(props: ErrorAlertProps) {
  const { t } = useTranslation('drafts');
  if (hasErrorCode(props.error, 'draft_final')) {
    return (
      <Alert
        color="red"
        variant="light"
        icon={<IconAlertCircle size={18} />}
        title={props.title ?? t('errors:alert.title')}
        role="alert"
        data-error-code="draft_final"
      >
        {t('errors.draft_final')}
      </Alert>
    );
  }
  return <ErrorAlert {...props} />;
}

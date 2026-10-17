import { Alert, Button, Stack } from '@mantine/core';
import { IconArrowLeft, IconLock } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';
import { ApiError } from '../api/client';
import { useTemplate } from '../api/templates';
import { useAuth } from '../auth/context';
import { ErrorAlert, LoadingState, PageHeader, StatusBadge } from '../components';
import { TemplateForm } from '../features/templates/TemplateForm';
import { TemplateView } from '../features/templates/TemplateView';

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const NOT_FOUND = new ApiError({ status: 404, code: 'not_found' });

/** `/templates/:templateId` (`new` creates one): admin editor, read-only view for other users. */
export default function TemplateEditorPage() {
  const { t } = useTranslation('templates');
  const { isAdmin } = useAuth();
  const { templateId = '' } = useParams();
  const isNew = templateId === 'new';
  const validId = UUID_PATTERN.test(templateId);
  const query = useTemplate(validId ? templateId : null);
  const template = query.data;

  const breadcrumbs = [
    { label: t('title'), to: '/templates' },
    { label: isNew ? t('editor.new_title') : (template?.name ?? t('editor_title')) },
  ];
  const back = (
    <Button component={Link} to="/templates" variant="default" leftSection={<IconArrowLeft size={16} />}>
      {t('editor.back')}
    </Button>
  );

  if (isNew) {
    return (
      <>
        <PageHeader title={t('editor.new_title')} breadcrumbs={breadcrumbs} actions={back} />
        {isAdmin ? (
          <TemplateForm template={null} />
        ) : (
          <Alert role="note" color="gray" variant="light" icon={<IconLock size={18} />} data-testid="template-read-only">
            {t('editor.read_only')}
          </Alert>
        )}
      </>
    );
  }

  if (!validId || query.isError) {
    return (
      <>
        <PageHeader title={t('editor_title')} breadcrumbs={breadcrumbs} actions={back} />
        <ErrorAlert
          error={validId ? query.error : NOT_FOUND}
          onRetry={validId ? () => void query.refetch() : undefined}
          hideRequestId={!validId}
        />
      </>
    );
  }

  if (!template) return <LoadingState />;

  return (
    <>
      <PageHeader
        title={template.name}
        breadcrumbs={breadcrumbs}
        badge={<StatusBadge status={template.is_active ? 'active' : 'inactive'} />}
        actions={back}
      />
      <Stack gap="md">
        {isAdmin ? (
          <TemplateForm key={`${template.id}:${template.version}:${String(template.is_active)}`} template={template} />
        ) : (
          <TemplateView template={template} />
        )}
      </Stack>
    </>
  );
}

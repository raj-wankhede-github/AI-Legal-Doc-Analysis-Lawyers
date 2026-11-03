import { Alert, Button, Card, Group, List, Modal, Skeleton, Stack, Switch, Text, Title } from '@mantine/core';
import { IconAlertTriangle, IconClockHour4, IconInfoCircle } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useAiModelSettings, useUpdateAiModelSettings, type AiModelSettings } from '../../api/admin';
import { hasFirmRole, useAuth } from '../../auth/context';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';

function BatchDraftingForm({ data }: { data: AiModelSettings }) {
  const { t, i18n } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const update = useUpdateAiModelSettings();
  const batch = data.batch_drafting;
  // The switch the administrator asked for, waiting for the confirmation; null while no dialog is open.
  const [pending, setPending] = useState<boolean | null>(null);
  const unavailable = !batch.available && batch.unavailable_reason !== null;

  const save = async (enabled: boolean): Promise<void> => {
    try {
      await update.mutateAsync({ batch_drafting: enabled });
      notifySuccess(i18n.t(enabled ? 'admin:batch_drafting.saved_on' : 'admin:batch_drafting.saved_off'));
    } catch {
      // Translated through `update.error`.
    }
  };

  return (
    <Stack gap="md" data-testid="batch-drafting-form">
      <Stack gap="xs">
        <Group gap="xs" wrap="nowrap">
          <IconClockHour4 size={18} aria-hidden="true" />
          <Title order={3} size="h5">
            {t('batch_drafting.title')}
          </Title>
        </Group>
        <Text size="sm" c="dimmed" maw={760}>
          {t('batch_drafting.intro')}
        </Text>
      </Stack>
      <Stack gap={4} maw={760}>
        <Text size="sm" fw={500}>
          {t('batch_drafting.tradeoffs_title')}
        </Text>
        <List size="sm" spacing={4} data-testid="batch-drafting-tradeoffs">
          <List.Item>{t('batch_drafting.tradeoff_price')}</List.Item>
          <List.Item>{t('batch_drafting.tradeoff_time')}</List.Item>
          <List.Item>
            {batch.email_enabled ? t('batch_drafting.tradeoff_email') : t('batch_drafting.tradeoff_email_off')}
          </List.Item>
          <List.Item>{t('batch_drafting.tradeoff_fallback')}</List.Item>
          <List.Item>{t('batch_drafting.tradeoff_retention')}</List.Item>
        </List>
      </Stack>
      {data.llm_provider === 'demo' && (
        <Alert
          color="blue"
          variant="light"
          role="note"
          icon={<IconInfoCircle size={18} />}
          maw={760}
          data-testid="batch-drafting-demo"
        >
          {t('batch_drafting.demo_note')}
        </Alert>
      )}
      {unavailable && (
        <Alert
          color="orange"
          variant="light"
          role="note"
          icon={<IconAlertTriangle size={18} />}
          maw={760}
          data-testid="batch-drafting-unavailable"
        >
          {t(`batch_drafting.unavailable_${batch.unavailable_reason}`)}
        </Alert>
      )}
      <Switch
        checked={batch.enabled}
        onChange={(event) => setPending(event.currentTarget.checked)}
        // Switching off stays possible where batches are unavailable (a firm that had it on).
        disabled={update.isPending || (unavailable && !batch.enabled)}
        label={t('batch_drafting.switch_label')}
        description={t('batch_drafting.switch_hint')}
      />
      <ErrorAlert error={update.error} />
      <Modal
        opened={pending !== null}
        onClose={() => setPending(null)}
        title={pending ? t('batch_drafting.confirm_on_title') : t('batch_drafting.confirm_off_title')}
        closeOnClickOutside={!update.isPending}
      >
        <Stack gap="md" data-testid="batch-drafting-confirm">
          <Text size="sm">{pending ? t('batch_drafting.confirm_on_text') : t('batch_drafting.confirm_off_text')}</Text>
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={() => setPending(null)} disabled={update.isPending}>
              {tc('actions.cancel')}
            </Button>
            <Button
              loading={update.isPending}
              color={pending ? undefined : 'gray'}
              onClick={() => {
                const enabled = pending === true;
                setPending(null);
                void save(enabled);
              }}
            >
              {pending ? t('batch_drafting.turn_on') : t('batch_drafting.turn_off')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}

/**
 * Batch drafting (`/api/admin/ai-settings`, `batch_drafting`): new drafts through the Message Batches API at
 * half price. Firm administrators only: for any other role nothing renders and nothing is fetched (the API
 * enforces it as well).
 */
export function BatchDraftingCard() {
  const { t } = useTranslation('admin');
  const { me } = useAuth();
  const isAdmin = hasFirmRole(me, ['admin']);
  const settings = useAiModelSettings(isAdmin);
  if (!isAdmin) return null;
  return (
    <Card data-testid="batch-drafting">
      {settings.isPending ? (
        <Skeleton height={36} />
      ) : settings.isError ? (
        <ErrorAlert error={settings.error} title={t('ai_models.load_error')} onRetry={() => void settings.refetch()} />
      ) : (
        <BatchDraftingForm data={settings.data} />
      )}
    </Card>
  );
}

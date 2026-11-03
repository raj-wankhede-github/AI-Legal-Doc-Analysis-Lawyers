import { Alert, Badge, Group, Loader, Progress, Stack, Text, Tooltip } from '@mantine/core';
import { IconAlertTriangle, IconCircleCheck, IconClockHour4 } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useMeta } from '../../api/auth';
import type { DraftSummary } from '../../api/drafts';

function percent(done: number, total: number): number {
  return total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;
}

/** Translated error code (snake_case only; anything else falls back to the generic text). */
function useErrorText(): (code: string | null) => string {
  const { t } = useTranslation();
  return (code) =>
    code && /^[a-z][a-z0-9_]*$/.test(code)
      ? t(`errors:${code}`, { defaultValue: t('errors:unknown') })
      : t('errors:unknown');
}

export interface GenerationCellProps {
  draft: DraftSummary;
}

/** Compact generation state for the drafts table: progress bar while running. */
export function GenerationCell({ draft }: GenerationCellProps) {
  const { t } = useTranslation('drafts');
  const errorText = useErrorText();
  const { done, total } = draft.generation_progress;

  if (draft.generation_state === 'running') {
    return (
      <Stack gap={4} miw={140} data-testid="draft-generation-running">
        <Progress
          value={percent(done, total)}
          animated
          striped
          size="sm"
          aria-label={t('generation.progress_label')}
        />
        <Group gap={6} wrap="nowrap">
          <Text size="xs" c="dimmed">
            {t('generation.progress', { done, total })}
          </Text>
          {draft.generation_mode === 'batch' && (
            <Tooltip label={t('generation.batch_tooltip')} multiline w={260}>
              <Badge size="xs" variant="light" color="grape" data-testid="draft-generation-batch">
                {t('generation.batch_badge')}
              </Badge>
            </Tooltip>
          )}
        </Group>
      </Stack>
    );
  }
  if (draft.generation_state === 'failed') {
    return (
      <Tooltip label={errorText(draft.generation_error_code)}>
        <Badge
          color="red"
          variant="light"
          leftSection={<IconAlertTriangle size={12} aria-hidden="true" />}
          data-testid="draft-generation-failed"
        >
          {t('generation.failed')}
        </Badge>
      </Tooltip>
    );
  }
  return (
    <Group gap={4} wrap="nowrap">
      <IconCircleCheck size={14} color="var(--mantine-color-teal-6)" aria-hidden="true" />
      <Text size="sm" c="dimmed">
        {t('generation.idle')}
      </Text>
    </Group>
  );
}

export interface GenerationBannerProps {
  draft: DraftSummary;
}

/** The banner of a draft prepared in batch mode (half price, up to 24 hours; an e-mail when it is ready). */
function BatchBanner({ draft }: GenerationBannerProps) {
  const { t } = useTranslation('drafts');
  const { data: meta } = useMeta();
  const { done, total } = draft.generation_progress;
  return (
    <Alert
      role="status"
      color="grape"
      variant="light"
      icon={<IconClockHour4 size={18} aria-hidden="true" />}
      title={t('generation.batch_title')}
      data-testid="generation-banner"
      data-mode="batch"
      aria-live="polite"
    >
      <Stack gap={6}>
        <Text size="sm">{t('generation.batch_text', { done, total })}</Text>
        <Text size="sm" c="dimmed" data-testid="generation-batch-email">
          {meta?.email_enabled ? t('generation.batch_email') : t('generation.batch_no_email')}
        </Text>
        <Progress value={percent(done, total)} striped aria-label={t('generation.progress_label')} />
      </Stack>
    </Alert>
  );
}

/** Editor banner while a generation / revision runs, or after it failed. */
export function GenerationBanner({ draft }: GenerationBannerProps) {
  const { t } = useTranslation('drafts');
  const errorText = useErrorText();
  const { done, total } = draft.generation_progress;
  const hasVersion = draft.current_version_no > 0;

  if (draft.generation_state === 'running' && draft.generation_mode === 'batch') {
    return <BatchBanner draft={draft} />;
  }
  if (draft.generation_state === 'running') {
    return (
      <Alert role="status"
        color="blue"
        variant="light"
        icon={<Loader size={18} type="oval" aria-hidden="true" />}
        title={hasVersion ? t('generation.revising_title') : t('generation.generating_title')}
        data-testid="generation-banner"
        aria-live="polite"
      >
        <Stack gap={6}>
          <Text size="sm">{t('generation.progress_text', { done, total })}</Text>
          <Progress value={percent(done, total)} animated striped aria-label={t('generation.progress_label')} />
        </Stack>
      </Alert>
    );
  }
  if (draft.generation_state === 'failed') {
    return (
      <Alert
        color="red"
        variant="light"
        icon={<IconAlertTriangle size={18} />}
        title={t('generation.failed_title')}
        data-testid="generation-failed"
        role="alert"
      >
        <Stack gap={4}>
          <Text size="sm">{errorText(draft.generation_error_code)}</Text>
          <Text size="sm" c="dimmed">
            {hasVersion ? t('generation.failed_has_version') : t('generation.failed_no_version')}
          </Text>
        </Stack>
      </Alert>
    );
  }
  return null;
}

import { Alert, Button, Group, List, Stack, Text } from '@mantine/core';
import { IconAlertCircle, IconRefresh } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { describeError } from './errorMessages';

export interface ErrorAlertProps {
  /** Any thrown value; `ApiError` codes are translated via the `errors` namespace. */
  error: unknown;
  title?: ReactNode;
  /** Shows a retry button when provided. */
  onRetry?: () => void;
  /** Hide the backend request id line. */
  hideRequestId?: boolean;
}

/** Inline error box. Renders nothing when `error` is null/undefined. */
export function ErrorAlert({ error, title, onRetry, hideRequestId = false }: ErrorAlertProps) {
  const { t, i18n } = useTranslation();
  if (error === null || error === undefined) return null;
  const description = describeError(error, t, i18n.resolvedLanguage ?? i18n.language);
  return (
    <Alert
      color="red"
      variant="light"
      icon={<IconAlertCircle size={18} />}
      title={title ?? t('errors:alert.title')}
      role="alert"
      data-error-code={description.code}
    >
      <Stack gap={6}>
        <Text size="sm">{description.message}</Text>
        {description.hints.length > 0 && (
          <List size="sm" spacing={2}>
            {description.hints.map((hint) => (
              <List.Item key={hint}>{hint}</List.Item>
            ))}
          </List>
        )}
        {!hideRequestId && description.requestId && (
          <Text size="xs" c="dimmed">
            {t('errors:alert.request_id', { id: description.requestId })}
          </Text>
        )}
        {onRetry && (
          <Group>
            <Button
              size="xs"
              variant="light"
              color="red"
              leftSection={<IconRefresh size={14} />}
              onClick={onRetry}
            >
              {t('actions.retry')}
            </Button>
          </Group>
        )}
      </Stack>
    </Alert>
  );
}

import { Center, Loader, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

export interface LoadingStateProps {
  /** Text under the spinner; defaults to "Betöltés…". */
  label?: string;
  /** Fill the viewport (used by route guards before the session is known). */
  fullScreen?: boolean;
  /** Minimum height of the area when not full screen. */
  minHeight?: number | string;
}

/** Accessible loading indicator (`role="status"`, announced politely). */
export function LoadingState({ label, fullScreen = false, minHeight = 160 }: LoadingStateProps) {
  const { t } = useTranslation();
  const text = label ?? t('loading');
  return (
    <Center mih={fullScreen ? '100vh' : minHeight} role="status" aria-live="polite" aria-busy="true">
      <Stack align="center" gap="xs">
        <Loader size="md" aria-hidden="true" />
        <Text size="sm" c="dimmed">
          {text}
        </Text>
      </Stack>
    </Center>
  );
}

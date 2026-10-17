import { Group, Text } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import type { ReactNode } from 'react';

export interface AiDisclaimerProps {
  children: ReactNode;
}

/** One-line notice that AI output must be reviewed by a lawyer (analysis and Q&A tabs). */
export function AiDisclaimer({ children }: AiDisclaimerProps) {
  return (
    <Group gap={6} wrap="nowrap" align="flex-start" data-testid="ai-disclaimer">
      <IconAlertTriangle size={16} color="var(--mantine-color-orange-6)" aria-hidden="true" style={{ flexShrink: 0 }} />
      <Text size="sm" c="dimmed" fs="italic">
        {children}
      </Text>
    </Group>
  );
}

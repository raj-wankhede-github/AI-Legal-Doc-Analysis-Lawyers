import { EmptyState as MantineEmptyState, Paper } from '@mantine/core';
import { IconInbox } from '@tabler/icons-react';
import type { ReactNode } from 'react';

export interface EmptyStateProps {
  title: ReactNode;
  description?: ReactNode;
  /** Icon element; defaults to an inbox icon. */
  icon?: ReactNode;
  /** Primary call to action (e.g. a Button). */
  action?: ReactNode;
  /** Render inside a bordered Paper (default true). */
  framed?: boolean;
}

/** Friendly placeholder for empty lists and not-yet-created content. */
export function EmptyState({ title, description, icon, action, framed = true }: EmptyStateProps) {
  const content = (
    <MantineEmptyState
      title={title}
      description={description}
      icon={icon ?? <IconInbox size={28} stroke={1.5} />}
      variant="light"
      py="xl"
    >
      {action && <MantineEmptyState.Actions>{action}</MantineEmptyState.Actions>}
    </MantineEmptyState>
  );
  return framed ? (
    <Paper withBorder p="xl" radius="md">
      {content}
    </Paper>
  ) : (
    content
  );
}

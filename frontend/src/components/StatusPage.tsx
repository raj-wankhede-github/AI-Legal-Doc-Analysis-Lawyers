import { Center, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import type { ReactNode } from 'react';

export interface StatusPageProps {
  icon: ReactNode;
  /** Large status code shown above the title (e.g. "404"). */
  code?: string;
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  color?: string;
  fullScreen?: boolean;
}

/** Centered full-area message used for 404/403/unexpected error screens. */
export function StatusPage({ icon, code, title, description, actions, color = 'navy', fullScreen = false }: StatusPageProps) {
  return (
    <Center mih={fullScreen ? '100vh' : '60vh'} p="md">
      <Stack align="center" gap="sm" maw={520} ta="center">
        <ThemeIcon size={64} radius="xl" variant="light" color={color}>
          {icon}
        </ThemeIcon>
        {code && (
          <Text fz={40} fw={700} c="dimmed" lh={1}>
            {code}
          </Text>
        )}
        <Title order={2}>{title}</Title>
        {description && <Text c="dimmed">{description}</Text>}
        {actions}
      </Stack>
    </Center>
  );
}

import { Center, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import type { ReactNode } from 'react';
import { useDocumentTitle } from './useDocumentTitle';

export interface StatusPageProps {
  icon: ReactNode;
  /** Large status code shown above the title (e.g. "404"). */
  code?: string;
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  color?: string;
  fullScreen?: boolean;
  /** Page name in the browser tab; defaults to `title` when that is text. */
  documentTitle?: string;
}

/** Centered full-area message used for 404/403/unexpected error screens. */
export function StatusPage({
  icon,
  code,
  title,
  description,
  actions,
  color = 'navy',
  fullScreen = false,
  documentTitle,
}: StatusPageProps) {
  useDocumentTitle(documentTitle ?? (typeof title === 'string' ? title : null));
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

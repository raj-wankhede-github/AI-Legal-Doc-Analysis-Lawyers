import { Badge, Card, Group, Stack, Text, Title } from '@mantine/core';
import type { ReactNode } from 'react';

export interface ResultSectionProps {
  title: ReactNode;
  /** Item count shown next to the title. */
  count?: number;
  description?: ReactNode;
  icon?: ReactNode;
  /** Text shown instead of `children` when the section has no items. */
  emptyText?: ReactNode;
  isEmpty?: boolean;
  children?: ReactNode;
  testId?: string;
}

/** Card wrapper for one part of an analysis result. */
export function ResultSection({ title, count, description, icon, emptyText, isEmpty, children, testId }: ResultSectionProps) {
  return (
    <Card component="section" data-testid={testId}>
      <Stack gap="sm">
        <Stack gap={2}>
          <Group gap="xs" wrap="nowrap">
            {icon}
            <Title order={4}>{title}</Title>
            {count !== undefined && (
              <Badge variant="light" color="gray" radius="sm">
                {count}
              </Badge>
            )}
          </Group>
          {description && (
            <Text size="xs" c="dimmed">
              {description}
            </Text>
          )}
        </Stack>
        {isEmpty ? (
          <Text size="sm" c="dimmed">
            {emptyText}
          </Text>
        ) : (
          children
        )}
      </Stack>
    </Card>
  );
}

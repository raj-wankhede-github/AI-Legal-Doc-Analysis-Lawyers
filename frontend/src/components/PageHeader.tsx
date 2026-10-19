import { Anchor, Box, Breadcrumbs, Group, Stack, Text, Title } from '@mantine/core';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

export interface BreadcrumbItem {
  label: string;
  /** In-app path; omit for the current page. */
  to?: string;
}

export interface PageHeaderProps {
  title: ReactNode;
  description?: ReactNode;
  /** Buttons/menus rendered on the right. */
  actions?: ReactNode;
  breadcrumbs?: BreadcrumbItem[];
  /** Element next to the title (e.g. a StatusBadge). */
  badge?: ReactNode;
}

/** Standard page title block with optional breadcrumbs, description and actions. */
export function PageHeader({ title, description, actions, breadcrumbs, badge }: PageHeaderProps) {
  const { t } = useTranslation();
  return (
    <Box component="header" mb="lg">
      {breadcrumbs && breadcrumbs.length > 0 && (
        <Breadcrumbs mb="xs" aria-label={t('nav.breadcrumbs')} separatorMargin={6}>
          {breadcrumbs.map((item, index) =>
            item.to ? (
              <Anchor key={`${item.label}-${index}`} component={Link} to={item.to} size="sm">
                {item.label}
              </Anchor>
            ) : (
              <Text key={`${item.label}-${index}`} size="sm" c="dimmed" aria-current="page">
                {item.label}
              </Text>
            ),
          )}
        </Breadcrumbs>
      )}
      <Group justify="space-between" align="flex-start" gap="md" wrap="wrap">
        <Stack gap={4} style={{ minWidth: 0, flex: '1 1 320px' }}>
          <Group gap="sm" wrap="nowrap" align="center">
            <Title order={2} style={{ overflowWrap: 'anywhere' }}>
              {title}
            </Title>
            {badge && <Box style={{ flexShrink: 0 }}>{badge}</Box>}
          </Group>
          {description && (
            <Text c="dimmed" size="sm">
              {description}
            </Text>
          )}
        </Stack>
        {actions && (
          <Group gap="sm" wrap="wrap">
            {actions}
          </Group>
        )}
      </Group>
    </Box>
  );
}

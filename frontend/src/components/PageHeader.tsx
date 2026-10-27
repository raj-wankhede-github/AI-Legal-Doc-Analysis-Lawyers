import { Anchor, Box, Breadcrumbs, Group, Stack, Text, Title } from '@mantine/core';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useDocumentTitle } from './useDocumentTitle';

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
  /**
   * Page name in the browser tab (`<name> – Verdictum`). Defaults to `title` when that is text;
   * pages titled with a case title or file name pass their generic page name instead.
   */
  documentTitle?: string;
}

/** Standard page title block with optional breadcrumbs, description and actions. */
export function PageHeader({ title, description, actions, breadcrumbs, badge, documentTitle }: PageHeaderProps) {
  const { t } = useTranslation();
  useDocumentTitle(documentTitle ?? (typeof title === 'string' ? title : null));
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
            // A long unbroken value (a case number, a compound name) wraps instead of widening the page.
            <Text c="dimmed" size="sm" style={{ overflowWrap: 'anywhere' }} data-testid="page-header-description">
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

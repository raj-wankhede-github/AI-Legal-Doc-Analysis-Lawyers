import { Anchor, Card, Group, Stack, Text } from '@mantine/core';
import { IconFiles } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { CaseSummary } from '../../api/cases';
import { useFormatters } from '../../i18n/format';
import { CaseRoleBadge, CaseTaxonomyBadges } from './CaseBadges';
import { casePath } from './caseUtils';

/** Dashboard card for one open case. */
export function CaseCard({ item }: { item: CaseSummary }) {
  const { t } = useTranslation('cases');
  const format = useFormatters();
  return (
    <Card component="article" data-testid="case-card" h="100%" aria-label={item.title}>
      <Stack gap="sm" h="100%" justify="space-between">
        <Stack gap={6}>
          <Anchor
            component={Link}
            to={casePath(item.id)}
            fw={650}
            c="var(--mantine-color-text)"
            style={{ overflowWrap: 'anywhere', lineHeight: 1.35 }}
            aria-label={t('dashboard.open_case', { title: item.title })}
          >
            {item.title}
          </Anchor>
          {(item.reference_no || item.client_name) && (
            <Text size="sm" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
              {[item.reference_no, item.client_name].filter(Boolean).join(' · ')}
            </Text>
          )}
          <CaseTaxonomyBadges caseType={item.case_type} stage={item.procedural_stage} size="xs" />
        </Stack>
        <Group justify="space-between" gap="xs" wrap="wrap">
          <Group gap={6} wrap="nowrap">
            <IconFiles size={16} aria-hidden="true" color="var(--mantine-color-dimmed)" />
            <Text size="xs" c="dimmed">
              {t('dashboard.documents_count', { count: item.document_count })}
            </Text>
          </Group>
          <CaseRoleBadge role={item.my_role} size="xs" />
        </Group>
        <Text size="xs" c="dimmed">
          {t('dashboard.updated', { date: format.dateTime(item.updated_at) })}
        </Text>
      </Stack>
    </Card>
  );
}

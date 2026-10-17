import { Badge, Card, Group, Paper, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core';
import { IconAlertTriangle, IconArrowsDiff, IconListCheck } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { EVIDENCE_STATUSES, type EvidenceResult } from '../../../api/analysis';
import { EVIDENCE_STATUS_COLORS, PRIORITY_COLORS } from '../colors';
import { sortByPriority } from '../format';
import { SectionIcon } from '../SectionIcon';
import { SourcesLine } from '../SourcesLine';

export interface EvidenceResultViewProps {
  data: EvidenceResult;
  caseId: string;
}

const PRE_WRAP = { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' } as const;

/**
 * Step 3 result: prominent "missing evidence" (priority-sorted) and "contradictions" panels,
 * followed by the assertion table with status badges, gaps and recommended evidence.
 */
export function EvidenceResultView({ data, caseId }: EvidenceResultViewProps) {
  const { t } = useTranslation('analysis');
  const missing = sortByPriority(data.missing_evidence);
  const statusCounts = EVIDENCE_STATUSES.map((status) => ({
    status,
    count: data.items.filter((item) => item.status === status).length,
  })).filter(({ count }) => count > 0);

  return (
    <Stack gap="lg" data-testid="evidence-result">
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
        <Paper
          withBorder
          p="md"
          component="section"
          data-testid="missing-evidence"
          style={{ borderColor: 'var(--mantine-color-orange-5)', borderWidth: 2 }}
        >
          <Stack gap="sm">
            <Group gap="xs" wrap="nowrap">
              <SectionIcon color="orange">
                <IconAlertTriangle size={16} />
              </SectionIcon>
              <Title order={4}>{t('evidence.missing')}</Title>
              <Badge color="orange" variant="light" radius="sm">
                {missing.length}
              </Badge>
            </Group>
            {missing.length === 0 ? (
              <Text size="sm" c="dimmed">
                {t('evidence.no_missing')}
              </Text>
            ) : (
              <>
                <Text size="xs" c="dimmed">
                  {t('evidence.missing_hint')}
                </Text>
                <Stack gap="sm">
                  {missing.map((item, index) => (
                    <Stack key={index} gap={4} data-testid="missing-item" data-priority={item.priority}>
                      <Group gap="xs" wrap="nowrap" align="flex-start">
                        <Badge
                          color={PRIORITY_COLORS[item.priority]}
                          variant={item.priority === 'high' ? 'filled' : 'light'}
                          radius="sm"
                          style={{ flexShrink: 0 }}
                        >
                          {t(`evidence.priority.${item.priority}`)}
                        </Badge>
                        <Text size="sm" fw={600} style={PRE_WRAP}>
                          {item.description}
                        </Text>
                      </Group>
                      {item.why_needed && (
                        <Text size="xs" c="dimmed" style={PRE_WRAP}>
                          {t('evidence.why_needed', { reason: item.why_needed })}
                        </Text>
                      )}
                    </Stack>
                  ))}
                </Stack>
              </>
            )}
          </Stack>
        </Paper>

        <Paper
          withBorder
          p="md"
          component="section"
          data-testid="contradictions"
          style={{ borderColor: 'var(--mantine-color-grape-5)', borderWidth: 2 }}
        >
          <Stack gap="sm">
            <Group gap="xs" wrap="nowrap">
              <SectionIcon color="grape">
                <IconArrowsDiff size={16} />
              </SectionIcon>
              <Title order={4}>{t('evidence.contradictions')}</Title>
              <Badge color="grape" variant="light" radius="sm">
                {data.contradictions.length}
              </Badge>
            </Group>
            {data.contradictions.length === 0 ? (
              <Text size="sm" c="dimmed">
                {t('evidence.no_contradictions')}
              </Text>
            ) : (
              <>
                <Text size="xs" c="dimmed">
                  {t('evidence.contradictions_hint')}
                </Text>
                <Stack gap="sm">
                  {data.contradictions.map((contradiction, index) => (
                    <Stack key={index} gap={4} data-support={contradiction.support}>
                      <Text size="sm" style={PRE_WRAP}>
                        {contradiction.description}
                      </Text>
                      <SourcesLine item={contradiction} caseId={caseId} />
                    </Stack>
                  ))}
                </Stack>
              </>
            )}
          </Stack>
        </Paper>
      </SimpleGrid>

      <Card component="section" data-testid="evidence-items">
        <Stack gap="sm">
          <Group justify="space-between" wrap="wrap" gap="xs">
            <Group gap="xs" wrap="nowrap">
              <SectionIcon>
                <IconListCheck size={16} />
              </SectionIcon>
              <Title order={4}>{t('evidence.items')}</Title>
              <Badge variant="light" color="gray" radius="sm">
                {data.items.length}
              </Badge>
            </Group>
            <Group gap={6}>
              {statusCounts.map(({ status, count }) => (
                <Badge key={status} color={EVIDENCE_STATUS_COLORS[status]} variant="dot" tt="none">
                  {`${t(`evidence.statuses.${status}`)}: ${count}`}
                </Badge>
              ))}
            </Group>
          </Group>
          {data.items.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('evidence.no_items')}
            </Text>
          ) : (
            <Table.ScrollContainer minWidth={960} type="native">
              <Table verticalSpacing="sm">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th w="28%">{t('evidence.claim')}</Table.Th>
                    <Table.Th>{t('evidence.status')}</Table.Th>
                    <Table.Th w="20%">{t('evidence.gap')}</Table.Th>
                    <Table.Th w="20%">{t('evidence.recommended')}</Table.Th>
                    <Table.Th>{t('evidence.sources')}</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {data.items.map((item, index) => (
                    <Table.Tr key={index} data-testid="evidence-row" data-status={item.status} data-support={item.support}>
                      <Table.Td style={PRE_WRAP}>
                        <Text size="sm" fw={500}>
                          {item.claim}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        <Badge
                          color={EVIDENCE_STATUS_COLORS[item.status]}
                          variant="light"
                          tt="none"
                          style={{ whiteSpace: 'nowrap' }}
                          data-testid="evidence-status"
                        >
                          {t(`evidence.statuses.${item.status}`)}
                        </Badge>
                      </Table.Td>
                      <Table.Td style={PRE_WRAP}>
                        <Text size="sm" c={item.gap ? undefined : 'dimmed'}>
                          {item.gap || '—'}
                        </Text>
                      </Table.Td>
                      <Table.Td style={PRE_WRAP}>
                        <Text size="sm" c={item.recommended_evidence ? undefined : 'dimmed'}>
                          {item.recommended_evidence || '—'}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        <SourcesLine item={item} caseId={caseId} />
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}
        </Stack>
      </Card>
    </Stack>
  );
}

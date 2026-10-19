import { Accordion, Badge, Button, Card, Group, List, Stack, Text, Title } from '@mantine/core';
import {
  IconArrowsMaximize,
  IconArrowsMinimize,
  IconBook2,
  IconCircleCheck,
  IconCircleMinus,
  IconClipboardList,
  IconScale,
} from '@tabler/icons-react';
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import type { IssuesResult, Point } from '../../../api/analysis';
import { STRENGTH_COLORS } from '../colors';
import { SectionIcon } from '../SectionIcon';
import { SourcesLine } from '../SourcesLine';

/** A legal citation is never cut off: on a narrow screen the badge text wraps onto more lines. */
const WRAPPING_BADGE = {
  root: { height: 'auto', minHeight: 'var(--badge-height)', minWidth: 0, maxWidth: '100%', paddingBlock: 3 },
  label: { whiteSpace: 'normal', overflowWrap: 'anywhere', lineHeight: 1.3 },
} as const;

export interface IssuesResultViewProps {
  data: IssuesResult;
  caseId: string;
}

const PRE_WRAP = { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' } as const;

interface PointListProps {
  title: string;
  icon: ReactNode;
  points: readonly Point[];
  caseId: string;
  emptyText: string;
  testId: string;
}

function PointList({ title, icon, points, caseId, emptyText, testId }: PointListProps) {
  return (
    <Stack gap="xs" data-testid={testId}>
      <Group gap={6}>
        {icon}
        <Text size="sm" fw={600}>
          {title}
        </Text>
      </Group>
      {points.length === 0 ? (
        <Text size="sm" c="dimmed">
          {emptyText}
        </Text>
      ) : (
        <Stack gap="sm" pl="md" style={{ borderLeft: '2px solid var(--mantine-color-default-border)' }}>
          {points.map((point, index) => (
            <Stack key={index} gap={4} data-support={point.support}>
              <Text size="sm" style={PRE_WRAP}>
                {point.text}
              </Text>
              <SourcesLine item={point} caseId={caseId} />
            </Stack>
          ))}
        </Stack>
      )}
    </Stack>
  );
}

/** Step 2 result: preliminary assessment + one accordion item per legal issue. */
export function IssuesResultView({ data, caseId }: IssuesResultViewProps) {
  const { t } = useTranslation('analysis');
  const allValues = data.issues.map((_, index) => String(index));
  // Everything starts expanded: a lawyer reviews every issue, collapsing is a convenience.
  const [opened, setOpened] = useState<string[]>(allValues);
  const allOpen = opened.length === allValues.length;

  return (
    <Stack gap="lg" data-testid="issues-result">
      <Card component="section" bg="var(--mantine-color-default-hover)" data-testid="issues-overall">
        <Stack gap="xs">
          <Group gap="xs">
            <SectionIcon>
              <IconScale size={16} />
            </SectionIcon>
            <Title order={4}>{t('issues.overall')}</Title>
          </Group>
          <Text style={PRE_WRAP}>{data.overall_assessment.trim() || t('facts.none')}</Text>
        </Stack>
      </Card>

      <Stack gap="sm">
        <Group justify="space-between" wrap="wrap">
          <Group gap="xs">
            <Title order={4}>{t('issues.list')}</Title>
            <Badge variant="light" color="gray" radius="sm">
              {data.issues.length}
            </Badge>
          </Group>
          {data.issues.length > 1 && (
            <Button
              variant="subtle"
              size="xs"
              leftSection={allOpen ? <IconArrowsMinimize size={14} /> : <IconArrowsMaximize size={14} />}
              onClick={() => setOpened(allOpen ? [] : allValues)}
            >
              {allOpen ? t('actions.collapse_all') : t('actions.expand_all')}
            </Button>
          )}
        </Group>

        {data.issues.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('issues.empty')}
          </Text>
        ) : (
          <Accordion multiple value={opened} onChange={setOpened} variant="separated" radius="md">
            {data.issues.map((issue, index) => (
              <Accordion.Item key={index} value={String(index)} data-testid="issue-item">
                <Accordion.Control>
                  <Group justify="space-between" wrap="nowrap" gap="sm">
                    <Text fw={600} style={{ overflowWrap: 'anywhere' }}>
                      {`${index + 1}. ${issue.title}`}
                    </Text>
                    <Badge
                      color={STRENGTH_COLORS[issue.position_strength]}
                      variant="light"
                      style={{ flexShrink: 0 }}
                      data-strength={issue.position_strength}
                    >
                      {t(`issues.strength.${issue.position_strength}`)}
                    </Badge>
                  </Group>
                </Accordion.Control>
                <Accordion.Panel>
                  <Stack gap="md">
                    {issue.description && (
                      <Text size="sm" style={PRE_WRAP}>
                        {issue.description}
                      </Text>
                    )}

                    <Stack gap={6}>
                      <Group gap={6}>
                        <IconBook2 size={16} aria-hidden="true" />
                        <Text size="sm" fw={600}>
                          {t('issues.legal_basis')}
                        </Text>
                      </Group>
                      {issue.legal_basis.length === 0 ? (
                        <Text size="sm" c="dimmed">
                          {t('issues.none')}
                        </Text>
                      ) : (
                        <>
                          <Group gap={6} data-testid="legal-basis">
                            {issue.legal_basis.map((basis, basisIndex) => (
                              <Badge
                                key={basisIndex}
                                variant="outline"
                                color="gold"
                                radius="sm"
                                tt="none"
                                size="lg"
                                styles={WRAPPING_BADGE}
                              >
                                {basis}
                              </Badge>
                            ))}
                          </Group>
                          <Text size="xs" c="dimmed">
                            {t('issues.legal_basis_hint')}
                          </Text>
                        </>
                      )}
                    </Stack>

                    <PointList
                      title={t('issues.supporting')}
                      icon={<IconCircleCheck size={16} color="var(--mantine-color-green-7)" aria-hidden="true" />}
                      points={issue.supporting_points}
                      caseId={caseId}
                      emptyText={t('issues.none')}
                      testId="supporting-points"
                    />
                    <PointList
                      title={t('issues.counter')}
                      icon={<IconCircleMinus size={16} color="var(--mantine-color-red-7)" aria-hidden="true" />}
                      points={issue.counter_arguments}
                      caseId={caseId}
                      emptyText={t('issues.none')}
                      testId="counter-arguments"
                    />

                    <Stack gap={6}>
                      <Group gap={6}>
                        <IconClipboardList size={16} aria-hidden="true" />
                        <Text size="sm" fw={600}>
                          {t('issues.evidence_needed')}
                        </Text>
                      </Group>
                      {issue.evidence_needed.length === 0 ? (
                        <Text size="sm" c="dimmed">
                          {t('issues.none')}
                        </Text>
                      ) : (
                        <List size="sm" spacing={4} withPadding>
                          {issue.evidence_needed.map((evidence, evidenceIndex) => (
                            <List.Item key={evidenceIndex} style={PRE_WRAP}>
                              {evidence}
                            </List.Item>
                          ))}
                        </List>
                      )}
                    </Stack>
                  </Stack>
                </Accordion.Panel>
              </Accordion.Item>
            ))}
          </Accordion>
        )}
      </Stack>
    </Stack>
  );
}

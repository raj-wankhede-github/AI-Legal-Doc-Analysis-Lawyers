import { Badge, Button, Card, Group, Loader, Paper, SimpleGrid, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import { IconArrowRight, IconCheck, IconCircleCheck } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { CaseCounts } from '../../api/cases';
import { useCaseAnalysesProgress } from './caseQueries';
import { casePath, computeWorkflow, type WorkflowStepState } from './caseUtils';

const STATE_COLOR: Record<WorkflowStepState, string> = {
  done: 'teal',
  in_progress: 'blue',
  next: 'gold',
  pending: 'gray',
};

export interface WorkflowProgressProps {
  caseId: string;
  counts: CaseCounts;
}

/**
 * Five-step progress (documents → facts → issues → evidence → draft) derived from the case
 * counters and the analysis runs, with a shortcut to the next step. Members only.
 */
export function WorkflowProgress({ caseId, counts }: WorkflowProgressProps) {
  const { t } = useTranslation('cases');
  const analyses = useCaseAnalysesProgress(caseId, true);
  const steps = computeWorkflow(counts, analyses.data);
  const next = steps.find((step) => step.state === 'next' || step.state === 'in_progress');

  return (
    <Card data-testid="workflow-progress">
      <Stack gap="md">
        <Stack gap={2}>
          <Title order={3} size="h4">
            {t('workflow.title')}
          </Title>
          <Text size="sm" c="dimmed">
            {t('workflow.subtitle')}
          </Text>
        </Stack>
        <SimpleGrid
          component="ol"
          cols={{ base: 1, sm: 2, md: 5 }}
          spacing="sm"
          m={0}
          p={0}
          style={{ listStyle: 'none' }}
          aria-label={t('workflow.steps_label')}
        >
          {steps.map((step, index) => (
            <Paper
              component="li"
              key={step.key}
              withBorder
              p="sm"
              radius="md"
              data-step={step.key}
              data-state={step.state}
              aria-current={step.state === 'next' ? 'step' : undefined}
              style={
                step.state === 'next'
                  ? { borderColor: 'var(--mantine-color-gold-5)', boxShadow: '0 0 0 1px var(--mantine-color-gold-5)' }
                  : undefined
              }
            >
              <Stack gap={6}>
                <Group gap="xs" wrap="nowrap">
                  <ThemeIcon
                    radius="xl"
                    size="md"
                    variant={step.state === 'done' ? 'filled' : 'light'}
                    color={STATE_COLOR[step.state]}
                    aria-hidden="true"
                  >
                    {step.state === 'done' ? (
                      <IconCheck size={14} />
                    ) : step.state === 'in_progress' ? (
                      <Loader size={12} type="oval" color="blue" />
                    ) : (
                      <Text span size="xs" fw={700}>
                        {index + 1}
                      </Text>
                    )}
                  </ThemeIcon>
                  <Text size="sm" fw={600} lh={1.3}>
                    {t(`workflow.steps.${step.key}`)}
                  </Text>
                </Group>
                <Text size="xs" c="dimmed">
                  {t(`workflow.descriptions.${step.key}`)}
                </Text>
                <Badge size="xs" variant="light" color={STATE_COLOR[step.state]} w="fit-content">
                  {t(`workflow.state.${step.state}`)}
                </Badge>
              </Stack>
            </Paper>
          ))}
        </SimpleGrid>
        {next ? (
          <Group>
            <Button
              component={Link}
              to={casePath(caseId, next.tab)}
              variant="light"
              rightSection={<IconArrowRight size={16} aria-hidden="true" />}
            >
              {t('workflow.continue', { step: t(`workflow.steps.${next.key}`) })}
            </Button>
          </Group>
        ) : (
          <Group gap="xs" wrap="nowrap">
            <IconCircleCheck size={18} color="var(--mantine-color-teal-6)" aria-hidden="true" />
            <Text size="sm">{t('workflow.all_done')}</Text>
          </Group>
        )}
      </Stack>
    </Card>
  );
}

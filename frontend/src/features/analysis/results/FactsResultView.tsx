import { Badge, Card, Group, List, Paper, Stack, Table, Text, Timeline, Title } from '@mantine/core';
import {
  IconCalendarEvent,
  IconCash,
  IconFileText,
  IconGavel,
  IconHelpCircle,
  IconUsers,
} from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import type { FactsResult } from '../../../api/analysis';
import { SUPPORT_COLORS } from '../../../components';
import { formatEventDate } from '../format';
import { ResultSection } from '../ResultSection';
import { SectionIcon } from '../SectionIcon';
import { SourcesLine } from '../SourcesLine';

export interface FactsResultViewProps {
  data: FactsResult;
  caseId: string;
}

const PRE_WRAP = { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' } as const;

/** Step 1 result: case summary, parties, timeline, amounts, claims, documents, open questions. */
export function FactsResultView({ data, caseId }: FactsResultViewProps) {
  const { t, i18n } = useTranslation('analysis');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const none = t('facts.none');

  return (
    <Stack gap="lg" data-testid="facts-result">
      <Card component="section" data-testid="facts-summary" bg="var(--mantine-color-default-hover)">
        <Stack gap="xs">
          <Title order={4}>{t('facts.summary')}</Title>
          <Text style={PRE_WRAP}>{data.case_summary.trim() || none}</Text>
        </Stack>
      </Card>

      <ResultSection
        title={t('facts.parties')}
        count={data.parties.length}
        icon={
          <SectionIcon>
            <IconUsers size={16} />
          </SectionIcon>
        }
        isEmpty={data.parties.length === 0}
        emptyText={none}
        testId="facts-parties"
      >
        <Table.ScrollContainer minWidth={720} type="native">
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('facts.party_name')}</Table.Th>
                <Table.Th>{t('facts.party_role')}</Table.Th>
                <Table.Th>{t('facts.party_details')}</Table.Th>
                <Table.Th>{t('facts.sources')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {data.parties.map((party, index) => (
                <Table.Tr key={index} data-support={party.support}>
                  <Table.Td fw={600} style={PRE_WRAP}>
                    {party.name}
                  </Table.Td>
                  <Table.Td style={PRE_WRAP}>{party.role}</Table.Td>
                  <Table.Td style={PRE_WRAP}>
                    <Text size="sm" c={party.details ? undefined : 'dimmed'}>
                      {party.details || '—'}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <SourcesLine item={party} caseId={caseId} />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </ResultSection>

      <ResultSection
        title={t('facts.timeline')}
        count={data.timeline.length}
        icon={
          <SectionIcon>
            <IconCalendarEvent size={16} />
          </SectionIcon>
        }
        isEmpty={data.timeline.length === 0}
        emptyText={none}
        testId="facts-timeline"
      >
        <Timeline active={data.timeline.length - 1} bulletSize={16} lineWidth={2} mt="xs">
          {data.timeline.map((event, index) => (
            <Timeline.Item
              key={index}
              color={SUPPORT_COLORS[event.support]}
              title={
                <Text fw={600} size="sm" data-testid="timeline-date">
                  {formatEventDate(event.date, event.date_precision, language) ?? t('facts.unknown_date')}
                </Text>
              }
              data-support={event.support}
            >
              <Stack gap={6} mt={4}>
                <Text size="sm" style={PRE_WRAP}>
                  {event.description}
                </Text>
                <SourcesLine item={event} caseId={caseId} />
              </Stack>
            </Timeline.Item>
          ))}
        </Timeline>
      </ResultSection>

      <ResultSection
        title={t('facts.amounts')}
        count={data.amounts.length}
        icon={
          <SectionIcon>
            <IconCash size={16} />
          </SectionIcon>
        }
        isEmpty={data.amounts.length === 0}
        emptyText={none}
        testId="facts-amounts"
      >
        <Table.ScrollContainer minWidth={640} type="native">
          <Table verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('facts.amount')}</Table.Th>
                <Table.Th>{t('facts.amount_description')}</Table.Th>
                <Table.Th>{t('facts.sources')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {data.amounts.map((amount, index) => (
                <Table.Tr key={index} data-support={amount.support}>
                  <Table.Td fw={600} style={{ whiteSpace: 'nowrap' }}>
                    {amount.amount} {amount.currency.toUpperCase() === 'HUF' ? t('facts.currency_huf') : amount.currency}
                  </Table.Td>
                  <Table.Td style={PRE_WRAP}>{amount.description}</Table.Td>
                  <Table.Td>
                    <SourcesLine item={amount} caseId={caseId} />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </ResultSection>

      <ResultSection
        title={t('facts.claims')}
        description={t('facts.claims_hint')}
        count={data.claims.length}
        icon={
          <SectionIcon>
            <IconGavel size={16} />
          </SectionIcon>
        }
        isEmpty={data.claims.length === 0}
        emptyText={none}
        testId="facts-claims"
      >
        <Stack gap="sm">
          {data.claims.map((claim, index) => (
            <Paper key={index} withBorder p="sm" data-support={claim.support}>
              <Stack gap={6}>
                <Text size="sm" fw={600}>
                  {claim.claimant.trim() || t('facts.unknown_claimant')}
                </Text>
                <Text size="sm" style={PRE_WRAP}>
                  {claim.description}
                </Text>
                <SourcesLine item={claim} caseId={caseId} />
              </Stack>
            </Paper>
          ))}
        </Stack>
      </ResultSection>

      <ResultSection
        title={t('facts.documents')}
        count={data.documents.length}
        icon={
          <SectionIcon>
            <IconFileText size={16} />
          </SectionIcon>
        }
        isEmpty={data.documents.length === 0}
        emptyText={none}
        testId="facts-documents"
      >
        <Stack gap="sm">
          {data.documents.map((document, index) => (
            <Group key={index} gap="sm" wrap="nowrap" align="flex-start">
              <Badge variant="outline" color="navy" radius="sm" style={{ flexShrink: 0 }} tt="none">
                {document.document_ref || '—'}
              </Badge>
              <Stack gap={2}>
                <Text size="sm" fw={600} style={PRE_WRAP}>
                  {document.doc_type}
                </Text>
                <Text size="sm" c="dimmed" style={PRE_WRAP}>
                  {document.summary}
                </Text>
              </Stack>
            </Group>
          ))}
        </Stack>
      </ResultSection>

      <ResultSection
        title={t('facts.open_questions')}
        description={t('facts.open_questions_hint')}
        count={data.open_questions.length}
        icon={
          <SectionIcon>
            <IconHelpCircle size={16} />
          </SectionIcon>
        }
        isEmpty={data.open_questions.length === 0}
        emptyText={none}
        testId="facts-open-questions"
      >
        <List spacing="xs" size="sm" icon={<IconHelpCircle size={16} color="var(--mantine-color-orange-6)" aria-hidden="true" />}>
          {data.open_questions.map((question, index) => (
            <List.Item key={index} style={PRE_WRAP}>
              {question}
            </List.Item>
          ))}
        </List>
      </ResultSection>
    </Stack>
  );
}

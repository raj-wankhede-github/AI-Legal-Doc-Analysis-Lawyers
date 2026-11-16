import { Button, Card, DataList, Grid, Group, Paper, SimpleGrid, Stack, Text, Title, useMantineTheme } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconPencil, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useFirm, useTaxonomyLabel } from '../../api/auth';
import { useDeleteCase, type CaseCounts, type CaseDetail } from '../../api/cases';
import { hasHearingDiary } from '../../api/hearings';
import { isContentLanguage } from '../../api/types';
import { caseRoleAtLeast } from '../../auth/context';
import { ConfirmButton } from '../../components/ConfirmButton';
import { notifySuccess } from '../../components/notify';
import { StatusBadge } from '../../components/StatusBadge';
import { useFormatters } from '../../i18n/format';
import { CourtDetailsCard } from '../hearings/CourtDetailsCard';
import { hasCaseLanguageChoice } from './caseUtils';
import { EditCaseModal } from './EditCaseModal';
import { NonMemberNotice } from './NonMemberNotice';
import { WorkflowProgress } from './WorkflowProgress';

const COUNT_KEYS: readonly (keyof CaseCounts)[] = ['documents', 'analyses', 'questions', 'drafts'];

function CaseCountsCard({ counts }: { counts: CaseCounts }) {
  const { t } = useTranslation('cases');
  const format = useFormatters();
  return (
    <Card h="100%">
      <Stack gap="sm">
        <Title order={3} size="h4">
          {t('overview.counts_title')}
        </Title>
        <SimpleGrid cols={2} spacing="sm">
          {COUNT_KEYS.map((key) => (
            <Paper key={key} withBorder p="sm" radius="md" data-testid={`count-${key}`}>
              <Text fz={26} fw={700} lh={1.1}>
                {format.number(counts[key] ?? 0)}
              </Text>
              <Text size="xs" c="dimmed">
                {t(`overview.counts.${key}`)}
              </Text>
            </Paper>
          ))}
        </SimpleGrid>
      </Stack>
    </Card>
  );
}

function DeleteCaseCard({ caseData }: { caseData: CaseDetail }) {
  const { t } = useTranslation('cases');
  const navigate = useNavigate();
  const deleteCase = useDeleteCase(caseData.id);
  return (
    <Card style={{ borderColor: 'var(--mantine-color-red-3)' }}>
      <Group justify="space-between" align="center" wrap="wrap" gap="md">
        <Stack gap={4} style={{ flex: '1 1 320px' }}>
          <Title order={3} size="h5">
            {t('overview.delete_title')}
          </Title>
          <Text size="sm" c="dimmed">
            {t('overview.delete_text')}
          </Text>
        </Stack>
        <ConfirmButton
          danger
          variant="light"
          leftSection={<IconTrash size={16} aria-hidden="true" />}
          confirmTitle={t('overview.delete_title')}
          confirmMessage={t('overview.delete_confirm', { title: caseData.title })}
          confirmLabel={t('overview.delete')}
          onConfirm={async () => {
            await deleteCase.mutateAsync();
            notifySuccess(t('overview.deleted'));
            void navigate('/cases', { replace: true });
          }}
        >
          {t('overview.delete')}
        </ConfirmButton>
      </Group>
    </Card>
  );
}

export interface OverviewTabProps {
  caseData: CaseDetail;
}

/** Case overview: metadata (editable by owners), counters and workflow progress. */
export function OverviewTab({ caseData }: OverviewTabProps) {
  const { t } = useTranslation('cases');
  const format = useFormatters();
  const taxonomyLabel = useTaxonomyLabel();
  // Hungarian firms write every case in Hungarian: the row would say nothing there.
  const firm = useFirm();
  const showLanguage = hasCaseLanguageChoice(firm);
  const language = caseData.content_language;
  const [editing, setEditing] = useState(false);
  const isMember = caseData.my_role !== null;
  const isOwner = caseRoleAtLeast(caseData.my_role, 'owner');
  const notSet = <Text span c="dimmed">{t('common:not_set')}</Text>;
  // On a phone the label column would leave the values about 125 px: labels go above the values.
  const theme = useMantineTheme();
  const phone = useMediaQuery(`(max-width: ${theme.breakpoints.xs})`) === true;

  return (
    <Stack gap="lg">
      {!isMember && <NonMemberNotice caseId={caseData.id} />}

      <Grid gap="lg">
        <Grid.Col span={{ base: 12, md: 8 }}>
          <Card h="100%">
            <Stack gap="md">
              <Group justify="space-between" align="center">
                <Title order={3} size="h4">
                  {t('overview.details_title')}
                </Title>
                {isOwner && (
                  <Button
                    variant="light"
                    size="xs"
                    leftSection={<IconPencil size={14} aria-hidden="true" />}
                    onClick={() => setEditing(true)}
                  >
                    {t('overview.edit')}
                  </Button>
                )}
              </Group>
              <DataList
                withDivider
                labelWidth="170px"
                orientation={phone ? 'vertical' : 'horizontal'}
                data-testid="case-details"
              >
                <DataList.Item>
                  <DataList.ItemLabel>{t('fields.title')}</DataList.ItemLabel>
                  <DataList.ItemValue>{caseData.title}</DataList.ItemValue>
                </DataList.Item>
                <DataList.Item>
                  <DataList.ItemLabel>{t('fields.reference_no')}</DataList.ItemLabel>
                  <DataList.ItemValue>{caseData.reference_no || notSet}</DataList.ItemValue>
                </DataList.Item>
                <DataList.Item>
                  <DataList.ItemLabel>{t('fields.client_name')}</DataList.ItemLabel>
                  <DataList.ItemValue>{caseData.client_name || notSet}</DataList.ItemValue>
                </DataList.Item>
                <DataList.Item>
                  <DataList.ItemLabel>{t('fields.opposing_party')}</DataList.ItemLabel>
                  <DataList.ItemValue>{caseData.opposing_party || notSet}</DataList.ItemValue>
                </DataList.Item>
                <DataList.Item>
                  <DataList.ItemLabel>{t('fields.case_type')}</DataList.ItemLabel>
                  <DataList.ItemValue>{taxonomyLabel('case_type', caseData.case_type)}</DataList.ItemValue>
                </DataList.Item>
                <DataList.Item>
                  <DataList.ItemLabel>{t('fields.procedural_stage')}</DataList.ItemLabel>
                  <DataList.ItemValue>{taxonomyLabel('procedural_stage', caseData.procedural_stage)}</DataList.ItemValue>
                </DataList.Item>
                {showLanguage && (
                  <DataList.Item data-testid="case-language-row">
                    <DataList.ItemLabel>{t('fields.content_language')}</DataList.ItemLabel>
                    <DataList.ItemValue>
                      {isContentLanguage(language) ? t(`common:content_languages.${language}`) : language}
                    </DataList.ItemValue>
                  </DataList.Item>
                )}
                <DataList.Item>
                  <DataList.ItemLabel>{t('fields.status')}</DataList.ItemLabel>
                  <DataList.ItemValue>
                    <StatusBadge status={caseData.status} />
                  </DataList.ItemValue>
                </DataList.Item>
                <DataList.Item>
                  <DataList.ItemLabel>{t('overview.created_by')}</DataList.ItemLabel>
                  <DataList.ItemValue>
                    {caseData.created_by?.full_name ?? notSet}
                    {' · '}
                    {format.dateTime(caseData.created_at)}
                  </DataList.ItemValue>
                </DataList.Item>
                <DataList.Item>
                  <DataList.ItemLabel>{t('fields.updated_at')}</DataList.ItemLabel>
                  <DataList.ItemValue>{format.dateTime(caseData.updated_at)}</DataList.ItemValue>
                </DataList.Item>
              </DataList>
              <Stack gap={4}>
                <Text size="sm" fw={600}>
                  {t('fields.description')}
                </Text>
                {caseData.description ? (
                  <Text size="sm" className="vd-passage-text">
                    {caseData.description}
                  </Text>
                ) : (
                  <Text size="sm" c="dimmed">
                    {t('overview.no_description')}
                  </Text>
                )}
              </Stack>
            </Stack>
          </Card>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 4 }}>
          <CaseCountsCard counts={caseData.counts} />
        </Grid.Col>
      </Grid>

      {hasHearingDiary(firm) && <CourtDetailsCard caseData={caseData} />}
      {isMember && <WorkflowProgress caseId={caseData.id} counts={caseData.counts} />}
      {isOwner && <DeleteCaseCard caseData={caseData} />}
      {editing && <EditCaseModal caseData={caseData} onClose={() => setEditing(false)} />}
    </Stack>
  );
}

import { Anchor, Card, DataList, Group, Stack, Text, Title, useMantineTheme } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { CaseDetail } from '../../api/cases';
import { caseRoleAtLeast } from '../../auth/context';
import { casePath } from '../cases/caseUtils';
import { ECOURTS_DISTRICT_URL, openEcourtsWindow } from './ecourtsBridge';
import { EcourtsImportModal } from './EcourtsImportModal';
import { EcourtsLookup } from './EcourtsLookup';
import { formatHearingDay, formatHearingTime } from './hearingUtils';

const TEXT_FIELDS = ['court_name', 'court_case_number', 'cnr_number', 'judge_name', 'court_hall'] as const;

/**
 * The court details and the next hearing of a case on its overview (India profile). The next
 * hearing (day and time) is case metadata, so a firm administrator who is no member sees it too;
 * the diary itself is on the *Hearings* tab. Next to a CNR number, *Check on eCourts* copies it and
 * opens the official case status page in a small window ({@link EcourtsLookup}); case editors and owners
 * then bring the page's text back to fill in the details ({@link EcourtsImportModal}, FU-47).
 */
export function CourtDetailsCard({ caseData }: { caseData: CaseDetail }) {
  const { t, i18n } = useTranslation('cases');
  const language = i18n.resolvedLanguage;
  const theme = useMantineTheme();
  const phone = useMediaQuery(`(max-width: ${theme.breakpoints.xs})`) === true;
  const notSet = (
    <Text span c="dimmed">
      {t('common:not_set')}
    </Text>
  );
  const next = caseData.next_hearing;
  // Editors may add the next date from eCourts, owners also the court details (the dialog decides).
  const canImport = caseRoleAtLeast(caseData.my_role, 'editor');
  const [importing, setImporting] = useState(false);
  const [portal, setPortal] = useState<string>(ECOURTS_DISTRICT_URL);
  return (
    <Card data-testid="court-details-card">
      <Stack gap="md">
        <Group justify="space-between" align="center" wrap="wrap">
          <Title order={3} size="h4">
            {t('court.title')}
          </Title>
          {caseData.my_role !== null && (
            <Anchor component={Link} to={casePath(caseData.id, 'hearings')} size="sm">
              {t('hearings.open_diary')}
            </Anchor>
          )}
        </Group>
        <DataList withDivider labelWidth="170px" orientation={phone ? 'vertical' : 'horizontal'}>
          <DataList.Item data-testid="next-hearing-row">
            <DataList.ItemLabel>{t('hearings.next')}</DataList.ItemLabel>
            <DataList.ItemValue>
              {next ? (
                <Text span fw={600}>
                  {formatHearingDay(next.hearing_date, language)}
                  {next.hearing_time ? `, ${formatHearingTime(next.hearing_time, language)}` : ''}
                </Text>
              ) : (
                <Text span c="dimmed">
                  {t('hearings.no_next')}
                </Text>
              )}
            </DataList.ItemValue>
          </DataList.Item>
          {TEXT_FIELDS.map((field) => (
            <DataList.Item key={field} data-testid={`court-${field}`}>
              <DataList.ItemLabel>{t(`fields.${field}`)}</DataList.ItemLabel>
              <DataList.ItemValue>
                {field === 'cnr_number' && caseData.cnr_number ? (
                  <Group gap="xs" wrap="wrap" align="center">
                    <Text span>{caseData.cnr_number}</Text>
                    <EcourtsLookup
                      cnr={caseData.cnr_number}
                      onImport={
                        canImport
                          ? (opened) => {
                              if (opened) setPortal(opened);
                              setImporting(true);
                            }
                          : undefined
                      }
                    />
                  </Group>
                ) : (
                  caseData[field] || notSet
                )}
              </DataList.ItemValue>
            </DataList.Item>
          ))}
          <DataList.Item>
            <DataList.ItemLabel>{t('fields.filing_date')}</DataList.ItemLabel>
            <DataList.ItemValue>
              {caseData.filing_date ? formatHearingDay(caseData.filing_date, language) : notSet}
            </DataList.ItemValue>
          </DataList.Item>
          <DataList.Item>
            <DataList.ItemLabel>{t('fields.opposing_advocate')}</DataList.ItemLabel>
            <DataList.ItemValue>{caseData.opposing_advocate || notSet}</DataList.ItemValue>
          </DataList.Item>
        </DataList>
      </Stack>
      {importing && (
        <EcourtsImportModal caseData={caseData} onReopen={() => openEcourtsWindow(portal)} onClose={() => setImporting(false)} />
      )}
    </Card>
  );
}

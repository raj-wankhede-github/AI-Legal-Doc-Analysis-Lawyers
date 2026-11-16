import { Anchor, Group, Stack, Table, Text, UnstyledButton } from '@mantine/core';
import { IconChevronDown, IconChevronUp, IconSelector } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import { useFirm, useTaxonomyLabel } from '../../api/auth';
import type { CaseSort, CaseSummary, SortOrder } from '../../api/cases';
import { hasHearingDiary } from '../../api/hearings';
import { StatusBadge } from '../../components/StatusBadge';
import { useFormatters } from '../../i18n/format';
import { formatHearingDay, formatHearingTime } from '../hearings/hearingUtils';
import { CaseRoleBadge } from './CaseBadges';
import { casePath } from './caseUtils';

export interface CasesTableProps {
  cases: CaseSummary[];
  /** The list's sort; with `onSort`, the sortable headers are buttons and the sorted one has `aria-sort`. */
  sort?: { key: CaseSort; order: SortOrder };
  /** A sortable header was clicked: sort by `key` (the page toggles the order of the current key). */
  onSort?: (key: CaseSort) => void;
}

interface SortableHeaderProps {
  column: CaseSort;
  sort: CasesTableProps['sort'];
  onSort: CasesTableProps['onSort'];
  children: ReactNode;
}

/** A column header that sorts the list: a button with the column name, `aria-sort` on the sorted column. */
function SortableHeader({ column, sort, onSort, children }: SortableHeaderProps) {
  if (!onSort) return <Table.Th>{children}</Table.Th>;
  const active = sort?.key === column;
  const Icon = !active ? IconSelector : sort.order === 'asc' ? IconChevronUp : IconChevronDown;
  return (
    <Table.Th
      aria-sort={active ? (sort.order === 'asc' ? 'ascending' : 'descending') : undefined}
      data-sort-column={column}
    >
      <UnstyledButton onClick={() => onSort(column)} fw={700} fz="sm">
        <Group gap={4} wrap="nowrap">
          <span>{children}</span>
          <Icon size={14} aria-hidden="true" style={{ flexShrink: 0, opacity: active ? 1 : 0.5 }} />
        </Group>
      </UnstyledButton>
    </Table.Th>
  );
}

/**
 * Case list table; the title is a real link, the whole row is also clickable. Firms with a hearing
 * diary (India) also see each case's next hearing. With `onSort` the title, number, client, case type, stage, next
 * hearing and last-change headers sort the list (the role and document columns do not).
 */
export function CasesTable({ cases, sort, onSort }: CasesTableProps) {
  const { t, i18n } = useTranslation('cases');
  const showHearings = hasHearingDiary(useFirm());
  const format = useFormatters();
  const label = useTaxonomyLabel();
  const navigate = useNavigate();

  return (
    <Table.ScrollContainer minWidth={960}>
      <Table aria-label={t('list.table_label')} verticalSpacing="sm">
        <Table.Thead>
          <Table.Tr>
            <SortableHeader column="title" sort={sort} onSort={onSort}>
              {t('fields.title')}
            </SortableHeader>
            <SortableHeader column="reference_no" sort={sort} onSort={onSort}>
              {t('fields.reference_no')}
            </SortableHeader>
            <SortableHeader column="client" sort={sort} onSort={onSort}>
              {t('fields.client_name')}
            </SortableHeader>
            <SortableHeader column="case_type" sort={sort} onSort={onSort}>
              {t('fields.case_type')}
            </SortableHeader>
            <SortableHeader column="stage" sort={sort} onSort={onSort}>
              {t('fields.procedural_stage')}
            </SortableHeader>
            {showHearings && (
              <SortableHeader column="next_hearing" sort={sort} onSort={onSort}>
                {t('hearings.next')}
              </SortableHeader>
            )}
            <Table.Th>{t('fields.my_role')}</Table.Th>
            <Table.Th ta="right">{t('fields.documents')}</Table.Th>
            <SortableHeader column="updated" sort={sort} onSort={onSort}>
              {t('fields.updated_at')}
            </SortableHeader>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {cases.map((item) => (
            <Table.Tr
              key={item.id}
              data-testid="case-row"
              style={{ cursor: 'pointer' }}
              onClick={(event) => {
                // Let real links (and text selection) behave normally.
                if ((event.target as HTMLElement).closest('a')) return;
                if (window.getSelection()?.toString()) return;
                void navigate(casePath(item.id));
              }}
            >
              <Table.Td style={{ minWidth: 240 }}>
                <Stack gap={4} align="flex-start">
                  <Anchor component={Link} to={casePath(item.id)} fw={600} size="sm" style={{ overflowWrap: 'anywhere' }}>
                    {item.title}
                  </Anchor>
                  {item.status !== 'open' && <StatusBadge status={item.status} size="xs" />}
                </Stack>
              </Table.Td>
              <Table.Td style={{ whiteSpace: 'nowrap' }}>{item.reference_no || '–'}</Table.Td>
              <Table.Td miw={140}>{item.client_name || '–'}</Table.Td>
              <Table.Td>{label('case_type', item.case_type)}</Table.Td>
              <Table.Td>{label('procedural_stage', item.procedural_stage)}</Table.Td>
              {showHearings && (
                <Table.Td data-testid="case-next-hearing">
                  {item.next_hearing ? (
                    <Stack gap={0}>
                      <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
                        {formatHearingDay(item.next_hearing.hearing_date, i18n.resolvedLanguage)}
                      </Text>
                      {item.next_hearing.hearing_time && (
                        <Text size="xs" c="dimmed">
                          {formatHearingTime(item.next_hearing.hearing_time, i18n.resolvedLanguage)}
                        </Text>
                      )}
                    </Stack>
                  ) : (
                    '–'
                  )}
                </Table.Td>
              )}
              <Table.Td>
                <CaseRoleBadge role={item.my_role} size="sm" />
              </Table.Td>
              <Table.Td ta="right">{format.number(item.document_count)}</Table.Td>
              <Table.Td>
                <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
                  {format.date(item.updated_at)}
                </Text>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

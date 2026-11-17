import { Anchor, Group, Stack, Table, Text, UnstyledButton, VisuallyHidden } from '@mantine/core';
import { IconChevronDown, IconChevronUp, IconSelector } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import { useFirm, useTaxonomyLabel } from '../../api/auth';
import type { CaseSort, CaseSummary, SortOrder } from '../../api/cases';
import { hasHearingDiary } from '../../api/hearings';
import type { CaseRole } from '../../api/types';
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
 * The user's role under a case's title: the badge, read out as "My role: Owner" (the list has no role column, OB-28);
 * "Not a member" for a firm administrator outside the case.
 */
function RoleInTitle({ role }: { role: CaseRole | null }) {
  const { t } = useTranslation('cases');
  if (!role) {
    return (
      <Text span size="xs" c="dimmed">
        {t('list.not_member')}
      </Text>
    );
  }
  return (
    <span>
      <VisuallyHidden>{t('detail.my_role', { role: t(`common:case_roles.${role}`) })}</VisuallyHidden>
      <span aria-hidden="true">
        <CaseRoleBadge role={role} size="sm" />
      </span>
    </span>
  );
}

/**
 * Case list table; the title is a real link, the whole row is also clickable, and the user's role and a closed or
 * archived status are badges under the title. Firms with a hearing diary (India) also see each case's next hearing.
 * With `onSort` the title, number, client, case type, stage, next hearing and last-change headers sort the list (the
 * document column does not). The role has no column of its own so that the list of an Indian firm, with its *Next
 * hearing* column, fits its card from a 1366 px wide window and a Hungarian one from 1280 px (OB-28); below that the
 * table scrolls sideways.
 */
export function CasesTable({ cases, sort, onSort }: CasesTableProps) {
  const { t, i18n } = useTranslation('cases');
  const showHearings = hasHearingDiary(useFirm());
  const format = useFormatters();
  const label = useTaxonomyLabel();
  const navigate = useNavigate();

  return (
    <Table.ScrollContainer minWidth={880}>
      <Table aria-label={t('list.table_label')} verticalSpacing="sm" horizontalSpacing={8}>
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
              <Table.Td style={{ minWidth: 220 }}>
                <Stack gap={4} align="flex-start">
                  <Anchor component={Link} to={casePath(item.id)} fw={600} size="sm" style={{ overflowWrap: 'anywhere' }}>
                    {item.title}
                  </Anchor>
                  <Group gap={6} wrap="wrap">
                    <RoleInTitle role={item.my_role} />
                    {item.status !== 'open' && <StatusBadge status={item.status} size="sm" />}
                  </Group>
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

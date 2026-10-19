import { Anchor, Table, Text, VisuallyHidden } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { DraftSummary } from '../../api/drafts';
import { StatusBadge } from '../../components';
import { useFormatters } from '../../i18n/format';
import { draftEditorPath } from './draftUtils';
import { GenerationCell } from './GenerationIndicator';

export interface DraftListProps {
  caseId: string;
  drafts: DraftSummary[];
}

/** Drafts of a case: title (link to the editor), template, status, version, generation state. */
export function DraftList({ caseId, drafts }: DraftListProps) {
  const { t } = useTranslation('drafts');
  const format = useFormatters();
  return (
    <Table.ScrollContainer minWidth={760}>
      <Table>
        <Table.Caption>
          <VisuallyHidden>{t('list.caption')}</VisuallyHidden>
        </Table.Caption>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{t('list.title')}</Table.Th>
            <Table.Th>{t('list.template')}</Table.Th>
            <Table.Th>{t('list.status')}</Table.Th>
            <Table.Th>{t('list.version')}</Table.Th>
            <Table.Th>{t('list.generation')}</Table.Th>
            <Table.Th>{t('list.updated')}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {drafts.map((draft) => (
            <Table.Tr key={draft.id} data-testid="draft-row" data-generation={draft.generation_state}>
              <Table.Td>
                <Anchor
                  component={Link}
                  to={draftEditorPath(draft.case_id || caseId, draft.id)}
                  fw={600}
                  aria-label={t('list.open', { title: draft.title })}
                  style={{ overflowWrap: 'anywhere' }}
                >
                  {draft.title}
                </Anchor>
              </Table.Td>
              <Table.Td>
                <Text size="sm">{draft.template.name}</Text>
              </Table.Td>
              <Table.Td>
                <StatusBadge status={draft.status} />
              </Table.Td>
              <Table.Td>
                {draft.current_version_no > 0 ? (
                  <Text size="sm">{t('version_short', { version: draft.current_version_no })}</Text>
                ) : (
                  <Text size="sm" c="dimmed">
                    {t('list.no_version')}
                  </Text>
                )}
              </Table.Td>
              <Table.Td>
                <GenerationCell draft={draft} />
              </Table.Td>
              <Table.Td>
                <Text size="sm">{format.dateTime(draft.updated_at)}</Text>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

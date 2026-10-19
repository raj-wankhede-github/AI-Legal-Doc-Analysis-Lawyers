import { Anchor, Table, Text, VisuallyHidden } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useTaxonomyLabel } from '../../api/auth';
import type { Template } from '../../api/templates';
import { StatusBadge } from '../../components';
import { useFormatters } from '../../i18n/format';

export interface TemplatesTableProps {
  templates: Template[];
}

/** Template list (name links to the editor, or to the read-only view for non-admins). */
export function TemplatesTable({ templates }: TemplatesTableProps) {
  const { t } = useTranslation('templates');
  const label = useTaxonomyLabel();
  const format = useFormatters();
  const any = (
    <Text span c="dimmed" size="sm">
      {t('list.any')}
    </Text>
  );
  return (
    <Table.ScrollContainer minWidth={820}>
      <Table striped>
        <Table.Caption>
          <VisuallyHidden>{t('list.caption')}</VisuallyHidden>
        </Table.Caption>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{t('fields.name')}</Table.Th>
            <Table.Th>{t('fields.case_type')}</Table.Th>
            <Table.Th>{t('fields.procedural_stage')}</Table.Th>
            <Table.Th>{t('fields.objective')}</Table.Th>
            <Table.Th>{t('fields.sections')}</Table.Th>
            <Table.Th>{t('fields.version')}</Table.Th>
            <Table.Th>{t('fields.status')}</Table.Th>
            <Table.Th>{t('fields.updated')}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {templates.map((template) => (
            <Table.Tr key={template.id} data-testid="template-row">
              <Table.Td>
                <Anchor
                  component={Link}
                  to={`/templates/${encodeURIComponent(template.id)}`}
                  fw={600}
                  aria-label={t('list.open', { name: template.name })}
                >
                  {template.name}
                </Anchor>
                {template.description && (
                  <Text size="xs" c="dimmed" lineClamp={1} title={template.description}>
                    {template.description}
                  </Text>
                )}
              </Table.Td>
              <Table.Td>{template.case_type ? label('case_type', template.case_type) : any}</Table.Td>
              <Table.Td style={{ whiteSpace: 'nowrap' }}>
                {template.procedural_stage ? label('procedural_stage', template.procedural_stage) : any}
              </Table.Td>
              <Table.Td>{template.objective ? label('objective', template.objective) : any}</Table.Td>
              <Table.Td>{template.sections.length}</Table.Td>
              <Table.Td>v{template.version}</Table.Td>
              <Table.Td>
                <StatusBadge status={template.is_active ? 'active' : 'inactive'} />
              </Table.Td>
              <Table.Td>
                <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
                  {format.date(template.updated_at)}
                </Text>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

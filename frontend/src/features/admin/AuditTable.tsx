import { Anchor, Button, Code, Group, Stack, Table, Text, Tooltip } from '@mantine/core';
import { IconChevronDown, IconChevronRight } from '@tabler/icons-react';
import { Fragment, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { AuditEntry } from '../../api/admin';
import { useFormatters } from '../../i18n/format';
import { auditActionKey, codeKey, formatDetails } from './adminUtils';

const COLUMN_COUNT = 6;

function ActionCell({ action, details }: { action: string; details: AuditEntry['details'] }) {
  const { t, i18n } = useTranslation('admin');
  const key = auditActionKey(action, details);
  const label = key && i18n.exists(`admin:audit.actions.${key}`) ? t(`audit.actions.${key}`) : '';
  return (
    <Stack gap={2}>
      {label && (
        <Text size="sm" fw={500}>
          {label}
        </Text>
      )}
      <Code fz="xs" style={{ alignSelf: 'flex-start' }}>
        {action}
      </Code>
    </Stack>
  );
}

/** The translated kind of the affected object (`user`, `audit_log` …); an unknown type stays a code. */
function TargetType({ type }: { type: string }) {
  const { t, i18n } = useTranslation('admin');
  const key = codeKey(type);
  if (key && i18n.exists(`admin:audit.targets.${key}`)) {
    return (
      <Text size="sm" data-testid="audit-target-type" data-type={type}>
        {t(`audit.targets.${key}`)}
      </Text>
    );
  }
  return (
    <Code fz="xs" style={{ alignSelf: 'flex-start' }} data-testid="audit-target-type" data-type={type}>
      {type}
    </Code>
  );
}

function AuditRow({ entry }: { entry: AuditEntry }) {
  const { t } = useTranslation('admin');
  const format = useFormatters();
  const [open, setOpen] = useState(false);
  const details = formatDetails(entry.details);
  const detailsId = `audit-details-${entry.id}`;

  return (
    <Fragment>
      <Table.Tr data-testid="audit-row" data-action={entry.action}>
        <Table.Td style={{ whiteSpace: 'nowrap' }}>
          <Text size="sm">{format.dateTime(entry.created_at)}</Text>
        </Table.Td>
        <Table.Td>
          <ActionCell action={entry.action} details={entry.details} />
        </Table.Td>
        <Table.Td>
          {entry.actor ? (
            <Stack gap={0}>
              <Text size="sm">{entry.actor.full_name}</Text>
              <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                {entry.actor.email}
              </Text>
            </Stack>
          ) : (
            <Text size="sm" c="dimmed">
              {t('audit.system_actor')}
            </Text>
          )}
        </Table.Td>
        <Table.Td>
          {entry.target_type || entry.target_id ? (
            <Stack gap={0}>
              {entry.target_type && <TargetType type={entry.target_type} />}
              {entry.target_id && (
                <Tooltip label={entry.target_id}>
                  <Text size="xs" c="dimmed" ff="monospace">
                    {entry.target_id.length > 13 ? `${entry.target_id.slice(0, 8)}…` : entry.target_id}
                  </Text>
                </Tooltip>
              )}
            </Stack>
          ) : (
            <Text size="sm" c="dimmed">
              –
            </Text>
          )}
        </Table.Td>
        <Table.Td>
          <Text size="xs" ff="monospace">
            {entry.ip ?? '–'}
          </Text>
        </Table.Td>
        <Table.Td ta="right">
          <Button
            size="compact-xs"
            variant="subtle"
            onClick={() => setOpen((value) => !value)}
            aria-expanded={open}
            aria-controls={open ? detailsId : undefined}
            leftSection={open ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
          >
            {open ? t('audit.hide_details') : t('audit.show_details')}
          </Button>
        </Table.Td>
      </Table.Tr>
      {open && (
        <Table.Tr id={detailsId} data-testid="audit-details-row">
          <Table.Td colSpan={COLUMN_COUNT} bg="var(--mantine-color-default-hover)">
            <Stack gap="xs">
              {entry.case_id && (
                <Group gap="xs">
                  <Text size="xs" c="dimmed">
                    {t('audit.case')}:
                  </Text>
                  <Anchor component={Link} to={`/cases/${encodeURIComponent(entry.case_id)}`} size="xs">
                    {t('audit.open_case')}
                  </Anchor>
                </Group>
              )}
              {details ? (
                <Code block fz="xs" aria-label={t('audit.details_label')} data-testid="audit-details-json">
                  {details}
                </Code>
              ) : (
                <Text size="xs" c="dimmed">
                  {t('audit.no_details')}
                </Text>
              )}
            </Stack>
          </Table.Td>
        </Table.Tr>
      )}
    </Fragment>
  );
}

/** Audit entries with expandable JSON details (rendered as plain text). */
export function AuditTable({ items }: { items: AuditEntry[] }) {
  const { t } = useTranslation('admin');
  return (
    <Table.ScrollContainer minWidth={900}>
      <Table verticalSpacing="xs" aria-label={t('audit.table_label')}>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{t('audit.columns.time')}</Table.Th>
            <Table.Th>{t('audit.columns.action')}</Table.Th>
            <Table.Th>{t('audit.columns.actor')}</Table.Th>
            <Table.Th>{t('audit.columns.target')}</Table.Th>
            <Table.Th>{t('audit.columns.ip')}</Table.Th>
            <Table.Th ta="right">{t('audit.columns.details')}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {items.map((entry) => (
            <AuditRow key={entry.id} entry={entry} />
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

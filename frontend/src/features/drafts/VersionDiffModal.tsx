import { Alert, Badge, Box, Checkbox, Group, Modal, NativeSelect, Paper, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { IconInfoCircle } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useDraftVersion, type DraftVersionInfo } from '../../api/drafts';
import { LoadingState } from '../../components';
import { useFormatters } from '../../i18n/format';
import { DiffText } from './DiffText';
import { DraftErrorAlert } from './DraftErrorAlert';
import { countDiffWords, diffVersions, type SectionDiffStatus } from './draftUtils';

export interface VersionDiffModalProps {
  opened: boolean;
  onClose: () => void;
  draftId: string;
  /** Newest first. */
  versions: DraftVersionInfo[];
  /** Version shown on the "newer" side when the dialog opens. */
  defaultTo: number;
}

const STATUS_COLORS: Record<SectionDiffStatus, string> = {
  unchanged: 'gray',
  changed: 'yellow',
  added: 'green',
  removed: 'red',
};

/** "Összehasonlítás": word-level diff between any two versions, section by section. */
export function VersionDiffModal({ opened, onClose, ...props }: VersionDiffModalProps) {
  const { t } = useTranslation('drafts');
  return (
    <Modal opened={opened} onClose={onClose} title={t('diff.title')} size="xl">
      {opened && <VersionDiff {...props} />}
    </Modal>
  );
}

function VersionDiff({ draftId, versions, defaultTo }: Omit<VersionDiffModalProps, 'opened' | 'onClose'>) {
  const { t } = useTranslation('drafts');
  const format = useFormatters();
  const [toNo, setToNo] = useState<number>(defaultTo);
  const [fromNo, setFromNo] = useState<number>(
    () => versions.find((version) => version.version_no < defaultTo)?.version_no ?? defaultTo,
  );
  const [changedOnly, setChangedOnly] = useState(true);
  const fromQuery = useDraftVersion(draftId, fromNo);
  const toQuery = useDraftVersion(draftId, toNo);

  const options = versions.map((version) => ({
    value: String(version.version_no),
    label: t('version_select.option', {
      version: version.version_no,
      source: t(`source.${version.source}`),
      date: format.dateTime(version.created_at),
    }),
  }));

  const diffs = useMemo(
    () => (fromQuery.data && toQuery.data ? diffVersions(fromQuery.data.content, toQuery.data.content) : null),
    [fromQuery.data, toQuery.data],
  );
  const counts = diffs ? countDiffWords(diffs) : { added: 0, removed: 0 };
  const visible = diffs ? diffs.filter((section) => !changedOnly || section.status !== 'unchanged') : [];
  const error = fromQuery.error ?? toQuery.error;

  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
        <NativeSelect
          label={t('diff.from')}
          data={options}
          value={String(fromNo)}
          onChange={(event) => setFromNo(Number(event.currentTarget.value))}
        />
        <NativeSelect
          label={t('diff.to')}
          data={options}
          value={String(toNo)}
          onChange={(event) => setToNo(Number(event.currentTarget.value))}
        />
      </SimpleGrid>
      <Group justify="space-between" wrap="wrap" gap="sm">
        <Group gap="md">
          <Group gap={6}>
            <Box component="ins" px={4} style={{ background: 'var(--mantine-color-green-light)', color: 'var(--mantine-color-green-light-color)', textDecoration: 'none', borderRadius: 3 }}>
              abc
            </Box>
            <Text size="xs">{t('diff.legend_added')}</Text>
          </Group>
          <Group gap={6}>
            <Box component="del" px={4} style={{ background: 'var(--mantine-color-red-light)', color: 'var(--mantine-color-red-light-color)', borderRadius: 3 }}>
              abc
            </Box>
            <Text size="xs">{t('diff.legend_removed')}</Text>
          </Group>
        </Group>
        <Checkbox
          size="xs"
          label={t('diff.changed_only')}
          checked={changedOnly}
          onChange={(event) => setChangedOnly(event.currentTarget.checked)}
        />
      </Group>

      {fromNo === toNo ? (
        <Alert role="note" color="gray" variant="light" icon={<IconInfoCircle size={16} />}>
          {t('diff.same')}
        </Alert>
      ) : error ? (
        <DraftErrorAlert error={error} />
      ) : !diffs ? (
        <LoadingState label={t('diff.loading')} minHeight={120} />
      ) : (
        <Stack gap="sm" data-testid="version-diff">
          <Text size="sm" fw={500} data-testid="diff-summary">
            {counts.added === 0 && counts.removed === 0
              ? t('diff.no_changes')
              : t('diff.summary', { added: counts.added, removed: counts.removed })}
          </Text>
          {visible.map((section) => (
            <Paper key={`${section.status}-${section.key}`} withBorder p="sm" data-testid="diff-section" data-status={section.status}>
              <Stack gap={6}>
                <Group gap="xs" wrap="wrap">
                  <Title order={5} style={{ overflowWrap: 'anywhere' }}>
                    {section.title || section.key}
                  </Title>
                  <Badge size="xs" variant="light" color={STATUS_COLORS[section.status]}>
                    {t(`diff.section_${section.status}`)}
                  </Badge>
                </Group>
                <DiffText parts={section.parts} />
              </Stack>
            </Paper>
          ))}
        </Stack>
      )}
    </Stack>
  );
}

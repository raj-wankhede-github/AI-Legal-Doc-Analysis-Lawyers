import { Badge, Button, Group, Paper, Spoiler, Stack, Text, Title, Tooltip, UnstyledButton } from '@mantine/core';
import { IconArrowsDiff, IconHistory } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import type { DraftVersionInfo } from '../../api/drafts';
import { useFormatters } from '../../i18n/format';
import { SELECTED_META_COLOR } from '../../theme';
import { VERSION_SOURCE_COLORS } from './draftUtils';

export interface VersionHistoryProps {
  /** Newest first. */
  versions: DraftVersionInfo[];
  currentNo: number;
  selectedNo: number | null;
  onSelect: (versionNo: number) => void;
  onCompare: () => void;
  /** Version switching is locked (edit mode). */
  locked?: boolean;
}

/** Version list: source badge, revision feedback, author and time; opens the diff view. */
export function VersionHistory({ versions, currentNo, selectedNo, onSelect, onCompare, locked = false }: VersionHistoryProps) {
  const { t } = useTranslation('drafts');
  const format = useFormatters();
  const canCompare = versions.length >= 2;

  return (
    <Paper withBorder p="md" data-testid="version-history">
      <Stack gap="sm">
        <Group justify="space-between" wrap="nowrap">
          <Group gap="xs">
            <IconHistory size={18} aria-hidden="true" />
            <Title order={4}>{t('history.title')}</Title>
          </Group>
          <Tooltip label={t('history.compare_hint')} disabled={canCompare}>
            <Button
              size="xs"
              variant="light"
              leftSection={<IconArrowsDiff size={14} />}
              onClick={onCompare}
              disabled={!canCompare}
            >
              {t('history.compare')}
            </Button>
          </Tooltip>
        </Group>
        {versions.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('history.empty')}
          </Text>
        ) : (
          <Stack gap={0} component="ol" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
            {versions.map((version) => {
              const selected = version.version_no === selectedNo;
              const source = t(`source.${version.source}`);
              return (
                <Stack
                  key={version.version_no}
                  component="li"
                  gap={4}
                  py="xs"
                  px="xs"
                  data-testid="version-item"
                  data-version={version.version_no}
                  style={{
                    borderTop: '1px solid var(--mantine-color-default-border)',
                    background: selected ? 'var(--mantine-color-navy-light)' : undefined,
                    borderRadius: 4,
                  }}
                >
                  <Group justify="space-between" wrap="nowrap" gap="xs">
                    {/*
                      The accessible name starts with the text the button shows, the version and its source ("v3,
                      Manual edit: view this version"; WCAG 2.5.3 "label in name", axe label-content-name-mismatch,
                      OB-18), so "click v3" works with speech input.
                    */}
                    <UnstyledButton
                      onClick={() => onSelect(version.version_no)}
                      disabled={locked || selected}
                      aria-label={t('history.show', { version: version.version_no, source })}
                      aria-current={selected ? 'true' : undefined}
                    >
                      <Group gap={6} wrap="wrap">
                        <Text fw={700} size="sm">
                          {t('version_short', { version: version.version_no })}
                        </Text>
                        {/*
                          axe joins the text of the version and the badge without a space ("v3Manual edit"), which is
                          no word of the name: this space keeps them apart. A flex container does not render text
                          that is only white space.
                        */}
                        {' '}
                        <Badge size="sm" variant="light" color={VERSION_SOURCE_COLORS[version.source]} data-source={version.source}>
                          {source}
                        </Badge>
                      </Group>
                    </UnstyledButton>
                    <Group gap={4} wrap="nowrap">
                      {version.version_no === currentNo && (
                        <Badge size="xs" color="teal" variant="filled">
                          {t('history.current')}
                        </Badge>
                      )}
                      {selected && (
                        <Badge size="xs" color="navy" variant="outline">
                          {t('history.viewing')}
                        </Badge>
                      )}
                    </Group>
                  </Group>
                  {/* On the selected version's navy-light background the dimmed grey reaches only 4.45:1. */}
                  <Text size="xs" c={selected ? SELECTED_META_COLOR : 'dimmed'}>
                    {t('history.by', {
                      name: version.created_by?.full_name || t('history.unknown_author'),
                      date: format.dateTime(version.created_at),
                    })}
                  </Text>
                  {version.feedback && (
                    <Spoiler maxHeight={60} showLabel={t('common:actions.show_more')} hideLabel={t('common:actions.show_less')}>
                      <Text size="xs" fs="italic" style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }} data-testid="version-feedback">
                        <Text span fw={600} fs="normal" size="xs">
                          {t('history.feedback')}:{' '}
                        </Text>
                        {version.feedback}
                      </Text>
                    </Spoiler>
                  )}
                </Stack>
              );
            })}
          </Stack>
        )}
      </Stack>
    </Paper>
  );
}

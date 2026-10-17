import { Code, Group, Paper, Stack, Text, Title } from '@mantine/core';
import { IconBraces } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { ALLOWED_PLACEHOLDERS } from '../../api/templates';
import { CopyTextButton } from '../../components';
import { placeholderLabelKey } from './templateModel';

/** Reference card of the allow-listed fixed-text placeholders (spec §5). */
export function PlaceholderHelp() {
  const { t } = useTranslation('templates');
  return (
    <Paper withBorder p="md" data-testid="placeholder-help">
      <Stack gap="sm">
        <Group gap="xs" wrap="nowrap">
          <IconBraces size={18} aria-hidden="true" />
          <Title order={4}>{t('placeholders.title')}</Title>
        </Group>
        <Text size="sm" c="dimmed">
          {t('placeholders.intro')}
        </Text>
        <Stack gap={6} component="ul" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {ALLOWED_PLACEHOLDERS.map((placeholder) => {
            const token = `{{${placeholder}}}`;
            return (
              <Group key={placeholder} component="li" gap="xs" wrap="nowrap" justify="space-between">
                <Stack gap={0} style={{ minWidth: 0 }}>
                  <Code>{token}</Code>
                  <Text size="xs" c="dimmed">
                    {t(`placeholders.${placeholderLabelKey(placeholder)}`)}
                  </Text>
                </Stack>
                <CopyTextButton value={token} label={t('placeholders.copy', { placeholder: token })} />
              </Group>
            );
          })}
        </Stack>
      </Stack>
    </Paper>
  );
}

import { Button, List, Paper, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import { IconMessageQuestion } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useProfileContext } from '../../api/auth';

/** Example questions per legal profile: a Hungarian construction case, an Indian cheque dishonour. */
const EXAMPLE_KEYS = {
  hu: ['examples.handover', 'examples.fee', 'examples.defects', 'examples.penalty'],
  in: ['examples_in.dishonour', 'examples_in.notice', 'examples_in.security', 'examples_in.cash'],
} as const;

export interface QAEmptyStateProps {
  /** Editors get clickable examples that fill in the question box. */
  canAsk: boolean;
  onPickExample: (question: string) => void;
}

/** First-use state of the Q&A tab with example questions that fit the firm's legal profile. */
export function QAEmptyState({ canAsk, onPickExample }: QAEmptyStateProps) {
  const { t } = useTranslation('qa');
  const profile = useProfileContext() ?? 'hu';
  const examples = EXAMPLE_KEYS[profile].map((key) => t(key));
  return (
    <Paper withBorder p="xl" radius="md" data-testid="qa-empty">
      <Stack align="center" gap="md" ta="center">
        <ThemeIcon variant="light" size={48} radius="xl" aria-hidden="true">
          <IconMessageQuestion size={28} stroke={1.5} />
        </ThemeIcon>
        <Stack gap={4} align="center">
          <Title order={4}>{t('empty.title')}</Title>
          <Text size="sm" c="dimmed" maw={560}>
            {t('empty.description')}
          </Text>
        </Stack>
        <Stack gap="xs" align="center" w="100%">
          <Text size="xs" fw={600} c="dimmed" tt="uppercase">
            {t('empty.examples_title')}
          </Text>
          {canAsk ? (
            <>
              <Stack gap={6} align="center" w="100%" data-testid="qa-examples">
                {examples.map((example) => (
                  <Button
                    key={example}
                    variant="light"
                    color="gray"
                    size="sm"
                    radius="xl"
                    onClick={() => onPickExample(example)}
                    styles={{ label: { whiteSpace: 'normal', textAlign: 'center' } }}
                    h="auto"
                    py={6}
                  >
                    {example}
                  </Button>
                ))}
              </Stack>
              <Text size="xs" c="dimmed">
                {t('empty.examples_hint')}
              </Text>
            </>
          ) : (
            <List size="sm" spacing={4} ta="left" data-testid="qa-examples">
              {examples.map((example) => (
                <List.Item key={example}>{example}</List.Item>
              ))}
            </List>
          )}
        </Stack>
      </Stack>
    </Paper>
  );
}

import { Group, Paper, Stack, Text } from '@mantine/core';

export interface QuestionBubbleProps {
  question: string;
  /** "Name, time" line under the question. */
  meta?: string;
}

/** The user's question, right-aligned like a chat message. */
export function QuestionBubble({ question, meta }: QuestionBubbleProps) {
  return (
    <Group justify="flex-end">
      <Paper p="sm" radius="md" maw="85%" bg="var(--mantine-primary-color-light)" data-testid="qa-question">
        <Stack gap={4}>
          <Text size="sm" fw={500} style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
            {question}
          </Text>
          {meta && (
            <Text size="xs" c="var(--vd-question-meta)" ta="right">
              {meta}
            </Text>
          )}
        </Stack>
      </Paper>
    </Group>
  );
}

import { Group, Paper, Stack, Text, Textarea } from '@mantine/core';
import { IconSend } from '@tabler/icons-react';
import { useState, type FormEvent, type KeyboardEvent, type Ref } from 'react';
import { useTranslation } from 'react-i18next';
import { MAX_QUESTION_LENGTH } from '../../api/qa';
import { AiButton } from '../../components/AiPaused';
import { useAiPaused } from '../../components/useAiPaused';

export interface QuestionFormProps {
  value: string;
  onChange: (value: string) => void;
  /** Called with the trimmed, validated question. */
  onSubmit: (question: string) => void;
  pending: boolean;
  inputRef?: Ref<HTMLTextAreaElement>;
}

/**
 * Question box (editors and owners). Ctrl/Cmd + Enter submits. While the firm's AI budget is used up the question
 * can still be typed, but not sent.
 */
export function QuestionForm({ value, onChange, onSubmit, pending, inputRef }: QuestionFormProps) {
  const { t } = useTranslation('qa');
  const aiPaused = useAiPaused() !== null;
  const [error, setError] = useState<string | null>(null);
  const length = value.length;

  const submit = () => {
    if (pending || aiPaused) return;
    const question = value.trim();
    if (!question) {
      setError(t('required'));
      return;
    }
    if (question.length > MAX_QUESTION_LENGTH) {
      setError(t('too_long', { max: MAX_QUESTION_LENGTH }));
      return;
    }
    setError(null);
    onSubmit(question);
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    submit();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <Paper withBorder p="md" radius="md" component="form" onSubmit={handleSubmit} noValidate data-testid="qa-form">
      <Stack gap="xs">
        <Textarea
          ref={inputRef}
          label={t('question_label')}
          placeholder={t('placeholder')}
          value={value}
          onChange={(event) => {
            onChange(event.currentTarget.value);
            if (error) setError(null);
          }}
          onKeyDown={handleKeyDown}
          maxLength={MAX_QUESTION_LENGTH}
          autosize
          minRows={2}
          maxRows={8}
          error={error}
          disabled={pending}
          data-testid="qa-input"
        />
        <Group justify="space-between" wrap="wrap" gap="xs">
          <Text size="xs" c={length > MAX_QUESTION_LENGTH ? 'red' : 'dimmed'} data-testid="qa-counter">
            {t('counter', { count: length, max: MAX_QUESTION_LENGTH })} · {t('submit_hint')}
          </Text>
          <AiButton type="submit" leftSection={<IconSend size={16} />} loading={pending} data-testid="qa-submit">
            {t('ask')}
          </AiButton>
        </Group>
      </Stack>
    </Paper>
  );
}

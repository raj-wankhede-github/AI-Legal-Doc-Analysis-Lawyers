import { Alert, Chip, Group, Paper, Stack, Text, Textarea, Title } from '@mantine/core';
import { IconInfoCircle, IconWand } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  MAX_REVISE_SECTIONS,
  MAX_REVISION_FEEDBACK,
  useReviseDraft,
  type DraftSection,
} from '../../api/drafts';
import { useProfileContext } from '../../api/auth';
import { notifySuccess } from '../../components';
import { AiButton, AiPausedNotice } from '../../components/AiPaused';
import { useAiPaused } from '../../components/useAiPaused';
import { DraftErrorAlert } from './DraftErrorAlert';
import { cleanMultiline } from './draftUtils';

export interface RevisionBoxProps {
  draftId: string;
  /** AI sections of the current version (revision targets). */
  sections: DraftSection[];
  /** Why revising is not possible right now (null = allowed). */
  disabledReason: string | null;
}

/**
 * "Átdolgozás MI-vel": lawyer feedback (≤ 4000 characters) and an optional set of AI sections.
 * Submitting starts the `draft.revise` job; the editor then polls until the new version exists. While the firm's
 * AI budget is used up, a notice says so and *Start revision* is disabled (the feedback can still be written).
 */
export function RevisionBox({ draftId, sections, disabledReason }: RevisionBoxProps) {
  const { t } = useTranslation('drafts');
  const profile = useProfileContext();
  const [feedback, setFeedback] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [submitted, setSubmitted] = useState(false);
  const revise = useReviseDraft(draftId);
  const disabled = disabledReason !== null;
  const aiPaused = useAiPaused() !== null;

  // Only keys that still exist in the current version are sent.
  const validKeys = new Set(sections.map((section) => section.key));
  const sectionKeys = selected.filter((key) => validKeys.has(key));
  const cleaned = cleanMultiline(feedback);
  const feedbackError = !cleaned
    ? submitted
      ? t('revise.feedback_required')
      : undefined
    : cleaned.length > MAX_REVISION_FEEDBACK
      ? t('paragraph.too_long', { max: MAX_REVISION_FEEDBACK })
      : undefined;
  const tooManySections = sectionKeys.length > MAX_REVISE_SECTIONS;

  const submit = (): void => {
    if (aiPaused) return;
    setSubmitted(true);
    if (disabled || !cleaned || cleaned.length > MAX_REVISION_FEEDBACK || tooManySections) return;
    revise.mutate(
      { feedback: cleaned, ...(sectionKeys.length > 0 ? { section_keys: sectionKeys } : {}) },
      {
        onSuccess: () => {
          notifySuccess(t('revise.started'));
          setFeedback('');
          setSelected([]);
          setSubmitted(false);
        },
      },
    );
  };

  return (
    <Paper withBorder p="md" data-testid="revision-box">
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <Stack gap="sm">
          <Group gap="xs">
            <IconWand size={18} aria-hidden="true" />
            <Title order={4}>{t('revise.title')}</Title>
          </Group>
          <AiPausedNotice />
          {disabledReason && (
            <Alert role="note" color="gray" variant="light" icon={<IconInfoCircle size={16} />} data-testid="revise-disabled">
              {disabledReason}
            </Alert>
          )}
          <Stack gap={2}>
            <Textarea
              label={t('revise.feedback_label')}
              placeholder={t('revise.feedback_placeholder', { context: profile })}
              value={feedback}
              onChange={(event) => setFeedback(event.currentTarget.value)}
              error={feedbackError}
              disabled={disabled || revise.isPending}
              required
              minRows={3}
              maxRows={10}
            />
            <Text size="xs" c={cleaned.length > MAX_REVISION_FEEDBACK ? 'red' : 'dimmed'} ta="right">
              {t('counter', { count: feedback.length, max: MAX_REVISION_FEEDBACK })}
            </Text>
          </Stack>
          {sections.length > 0 && (
            <Stack gap={6} role="group" aria-labelledby={`revise-sections-${draftId}`}>
              <Text size="sm" fw={500} id={`revise-sections-${draftId}`}>
                {t('revise.sections_label')}
              </Text>
              <Chip.Group multiple value={selected} onChange={setSelected}>
                <Group gap={6} wrap="wrap">
                  {sections.map((section) => (
                    <Chip
                      key={section.key}
                      value={section.key}
                      size="xs"
                      variant="outline"
                      disabled={disabled || revise.isPending}
                    >
                      {section.title || section.key}
                    </Chip>
                  ))}
                </Group>
              </Chip.Group>
              <Text size="xs" c={tooManySections ? 'red' : 'dimmed'}>
                {tooManySections
                  ? t('revise.too_many_sections', { max: MAX_REVISE_SECTIONS })
                  : t('revise.sections_hint')}
              </Text>
            </Stack>
          )}
          <DraftErrorAlert error={revise.error} />
          <AiButton
            type="submit"
            leftSection={<IconWand size={16} />}
            loading={revise.isPending}
            disabled={disabled}
          >
            {t('revise.submit')}
          </AiButton>
        </Stack>
      </form>
    </Paper>
  );
}

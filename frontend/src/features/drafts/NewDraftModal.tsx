import {
  Alert,
  Button,
  Group,
  Modal,
  Paper,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core';
import { IconAlertTriangle, IconFilterOff, IconInfoCircle, IconSparkles } from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useProfileContext } from '../../api/auth';
import { hasErrorCode } from '../../api/client';
import { MAX_DRAFT_INSTRUCTIONS, MAX_DRAFT_TITLE, useCreateDraft, type DraftSummary } from '../../api/drafts';
import { templateKeys, useTemplates } from '../../api/templates';
import type { TaxonomyKind } from '../../api/types';
import { EmptyState, LoadingState, notifySuccess } from '../../components';
import { AiButton, AiPausedNotice } from '../../components/AiPaused';
import { useAiPaused } from '../../components/useAiPaused';
import { TaxonomySelect } from '../templates/TaxonomySelect';
import { DraftErrorAlert } from './DraftErrorAlert';
import { cleanLine, cleanMultiline } from './draftUtils';
import { TemplatePicker } from './TemplatePicker';

type Filters = Record<TaxonomyKind, string>;
const FILTER_KINDS: readonly TaxonomyKind[] = ['case_type', 'procedural_stage', 'objective'];

export interface NewDraftModalProps {
  caseId: string;
  opened: boolean;
  onClose: () => void;
  /** Case taxonomy used to pre-fill the template filters. */
  caseType: string | null;
  proceduralStage: string | null;
  onCreated?: (draft: DraftSummary) => void;
}

/**
 * "Új tervezet" dialog: template picker filtered by taxonomy, optional title and guidance. While the firm's AI
 * budget is used up, a notice at the top says so and *Generate draft* is disabled.
 */
export function NewDraftModal({ opened, onClose, ...props }: NewDraftModalProps) {
  const { t } = useTranslation('drafts');
  return (
    <Modal opened={opened} onClose={onClose} title={t('new.title')} size="xl" closeOnClickOutside={false}>
      {/* Mounted only while open, so every opening starts from the case's own filters. */}
      {opened && <NewDraftForm onClose={onClose} {...props} />}
    </Modal>
  );
}

function NewDraftForm({
  caseId,
  onClose,
  caseType,
  proceduralStage,
  onCreated,
}: Omit<NewDraftModalProps, 'opened'>) {
  const { t } = useTranslation('drafts');
  const profile = useProfileContext();
  const [filters, setFilters] = useState<Filters>({
    case_type: caseType ?? '',
    procedural_stage: proceduralStage ?? '',
    objective: '',
  });
  const [selected, setSelected] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [instructions, setInstructions] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const queryClient = useQueryClient();
  const templatesQuery = useTemplates(filters);
  const createDraft = useCreateDraft(caseId);
  const aiPaused = useAiPaused() !== null;
  // The chosen template was deactivated after the list was loaded: a business condition, not a failure.
  const templateInactive = hasErrorCode(createDraft.error, 'template_inactive');

  const templates = templatesQuery.data ?? [];
  // A template hidden by a filter change is no longer a valid choice.
  const selectedTemplate = templates.find((template) => template.id === selected) ?? null;
  const hasFilters = FILTER_KINDS.some((kind) => filters[kind] !== '');
  const titleValue = cleanLine(title);
  const instructionsValue = cleanMultiline(instructions);
  const titleError = titleValue.length > MAX_DRAFT_TITLE ? t('title_field.too_long') : undefined;
  const instructionsError =
    instructionsValue.length > MAX_DRAFT_INSTRUCTIONS
      ? t('paragraph.too_long', { max: MAX_DRAFT_INSTRUCTIONS })
      : undefined;

  const submit = (): void => {
    if (aiPaused) return;
    setSubmitted(true);
    if (!selectedTemplate || titleError || instructionsError) return;
    createDraft.mutate(
      {
        template_id: selectedTemplate.id,
        ...(titleValue ? { title: titleValue } : {}),
        ...(instructionsValue ? { instructions: instructionsValue } : {}),
      },
      {
        onSuccess: (draft) => {
          notifySuccess(t('new.started'));
          onCreated?.(draft);
          onClose();
        },
        onError: (error) => {
          if (!hasErrorCode(error, 'template_inactive')) return;
          // Drop the stale choice and reload the templates, so the deactivated one is no longer offered.
          setSelected(null);
          setSubmitted(false);
          void queryClient.invalidateQueries({ queryKey: templateKeys.all });
        },
      },
    );
  };

  const selectTemplate = (id: string): void => {
    setSelected(id);
    if (templateInactive) createDraft.reset(); // the notice is answered by the new choice
  };

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <Stack gap="md">
        <AiPausedNotice />
        <Paper withBorder p="sm" bg="var(--mantine-color-default-hover)">
          <Stack gap="xs">
            <Group justify="space-between" wrap="nowrap">
              <Title order={5}>{t('new.filters_title')}</Title>
              {hasFilters && (
                <Button
                  variant="subtle"
                  size="compact-xs"
                  leftSection={<IconFilterOff size={14} />}
                  onClick={() => setFilters({ case_type: '', procedural_stage: '', objective: '' })}
                >
                  {t('new.clear_filters')}
                </Button>
              )}
            </Group>
            <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
              {FILTER_KINDS.map((kind) => (
                <TaxonomySelect
                  key={kind}
                  kind={kind}
                  label={t(`templates:fields.${kind}`)}
                  emptyLabel={t('new.any')}
                  value={filters[kind]}
                  onChange={(value) => setFilters((current) => ({ ...current, [kind]: value }))}
                />
              ))}
            </SimpleGrid>
            <Text size="xs" c="dimmed">
              {t('new.filters_hint')}
            </Text>
          </Stack>
        </Paper>

        {templatesQuery.isPending ? (
          <LoadingState minHeight={120} />
        ) : templatesQuery.isError ? (
          <DraftErrorAlert error={templatesQuery.error} onRetry={() => void templatesQuery.refetch()} />
        ) : templates.length === 0 ? (
          <EmptyState
            title={t('new.no_templates')}
            action={
              hasFilters ? (
                <Button
                  variant="light"
                  leftSection={<IconFilterOff size={16} />}
                  onClick={() => setFilters({ case_type: '', procedural_stage: '', objective: '' })}
                >
                  {t('new.clear_filters')}
                </Button>
              ) : undefined
            }
          />
        ) : (
          <TemplatePicker
            templates={templates}
            value={selectedTemplate?.id ?? null}
            onChange={selectTemplate}
            error={submitted && !selectedTemplate ? t('new.template_required') : undefined}
          />
        )}

        <TextInput
          label={t('new.title_label')}
          description={t('new.title_hint')}
          placeholder={
            selectedTemplate
              ? t('new.title_placeholder', { name: selectedTemplate.name })
              : t('new.title_placeholder_empty')
          }
          value={title}
          onChange={(event) => setTitle(event.currentTarget.value)}
          error={titleError}
          maxLength={MAX_DRAFT_TITLE}
        />
        <Stack gap={2}>
          <Textarea
            label={t('new.instructions_label')}
            description={t('new.instructions_hint')}
            placeholder={t('new.instructions_placeholder', { context: profile })}
            value={instructions}
            onChange={(event) => setInstructions(event.currentTarget.value)}
            error={instructionsError}
            minRows={3}
            maxRows={10}
          />
          <Text size="xs" c={instructionsError ? 'red' : 'dimmed'} ta="right">
            {t('counter', { count: instructions.length, max: MAX_DRAFT_INSTRUCTIONS })}
          </Text>
        </Stack>
        <Alert role="note" color="gold" variant="light" icon={<IconInfoCircle size={18} />}>
          {t('new.ai_notice')}
        </Alert>
        {templateInactive ? (
          <Alert
            role="alert"
            color="yellow"
            variant="light"
            icon={<IconAlertTriangle size={18} />}
            data-testid="template-inactive-notice"
          >
            {t('new.template_inactive')}
          </Alert>
        ) : (
          <DraftErrorAlert error={createDraft.error} />
        )}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={onClose} disabled={createDraft.isPending}>
            {t('common:actions.cancel')}
          </Button>
          <AiButton type="submit" leftSection={<IconSparkles size={16} />} loading={createDraft.isPending}>
            {t('new.submit')}
          </AiButton>
        </Group>
      </Stack>
    </form>
  );
}

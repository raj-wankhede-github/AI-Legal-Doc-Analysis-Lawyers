import {
  ActionIcon,
  Alert,
  Badge,
  Grid,
  Group,
  Paper,
  SegmentedControl,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Tooltip,
} from '@mantine/core';
import { IconAlertTriangle, IconArrowDown, IconArrowUp, IconTrash } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import {
  MAX_SECTION_FIXED_TEXT,
  MAX_SECTION_INSTRUCTIONS,
  MAX_SECTION_TITLE,
  type SectionKind,
} from '../../api/templates';
import { unknownPlaceholders, type FieldError, type FormErrors, type SectionFormValue } from './templateModel';

export interface SectionEditorProps {
  section: SectionFormValue;
  index: number;
  total: number;
  errors: FormErrors;
  onChange: (patch: Partial<Omit<SectionFormValue, 'uid'>>) => void;
  onMoveUp: () => void;
  onMoveDown: () => void;
  onRemove: () => void;
  disabled?: boolean;
}

/** Editor card of one template section (key, title, kind, instructions / fixed text, required). */
export function SectionEditor({
  section,
  index,
  total,
  errors,
  onChange,
  onMoveUp,
  onMoveDown,
  onRemove,
  disabled = false,
}: SectionEditorProps) {
  const { t } = useTranslation('templates');
  const number = index + 1;
  const path = `sections.${index}`;
  const message = (error: FieldError | undefined): string | undefined =>
    error ? t(`validation.${error.code}`, { max: error.max }) : undefined;
  const unknown = section.kind === 'fixed' ? unknownPlaceholders(section.fixed_text) : [];

  return (
    <Paper withBorder p="md" data-testid="template-section" aria-label={t('sections.number', { index: number })}>
      <Stack gap="sm">
        <Group justify="space-between" wrap="nowrap">
          <Group gap="xs">
            <Text fw={600}>{t('sections.number', { index: number })}</Text>
            <Badge variant="light" color={section.kind === 'ai' ? 'navy' : 'gold'}>
              {section.kind === 'ai' ? t('sections.kind_ai') : t('sections.kind_fixed')}
            </Badge>
          </Group>
          <Group gap={4} wrap="nowrap">
            <Tooltip label={t('sections.move_up', { index: number })}>
              <ActionIcon
                variant="subtle"
                color="gray"
                onClick={onMoveUp}
                disabled={disabled || index === 0}
                aria-label={t('sections.move_up', { index: number })}
              >
                <IconArrowUp size={16} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label={t('sections.move_down', { index: number })}>
              <ActionIcon
                variant="subtle"
                color="gray"
                onClick={onMoveDown}
                disabled={disabled || index === total - 1}
                aria-label={t('sections.move_down', { index: number })}
              >
                <IconArrowDown size={16} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label={t('sections.remove', { index: number })}>
              <ActionIcon
                variant="subtle"
                color="red"
                onClick={onRemove}
                disabled={disabled || total <= 1}
                aria-label={t('sections.remove', { index: number })}
              >
                <IconTrash size={16} />
              </ActionIcon>
            </Tooltip>
          </Group>
        </Group>

        <Grid gap="sm">
          <Grid.Col span={{ base: 12, sm: 4 }}>
            <TextInput
              label={t('sections.key')}
              description={t('sections.key_hint')}
              value={section.key}
              onChange={(event) => onChange({ key: event.currentTarget.value })}
              error={message(errors[`${path}.key`])}
              required
              disabled={disabled}
              maxLength={40}
              autoComplete="off"
              spellCheck={false}
              styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)' } }}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 12, sm: 8 }}>
            <TextInput
              label={t('sections.title_label')}
              value={section.title}
              onChange={(event) => onChange({ title: event.currentTarget.value })}
              error={message(errors[`${path}.title`])}
              required
              disabled={disabled}
              maxLength={MAX_SECTION_TITLE}
            />
          </Grid.Col>
        </Grid>

        <Group gap="lg" align="flex-end" wrap="wrap">
          <Stack gap={4}>
            <Text size="sm" fw={500} id={`section-kind-${section.uid}`}>
              {t('sections.kind')}
            </Text>
            <SegmentedControl
              aria-labelledby={`section-kind-${section.uid}`}
              value={section.kind}
              onChange={(value) => onChange({ kind: value as SectionKind })}
              disabled={disabled}
              data={[
                { value: 'ai', label: t('sections.kind_ai') },
                { value: 'fixed', label: t('sections.kind_fixed') },
              ]}
            />
          </Stack>
          <Tooltip label={t('sections.required_hint')} maw={360}>
            <Switch
              label={t('sections.required')}
              checked={section.required}
              onChange={(event) => onChange({ required: event.currentTarget.checked })}
              disabled={disabled}
            />
          </Tooltip>
        </Group>

        {section.kind === 'ai' ? (
          <Textarea
            label={t('sections.instructions')}
            description={t('sections.instructions_hint')}
            value={section.instructions}
            onChange={(event) => onChange({ instructions: event.currentTarget.value })}
            error={message(errors[`${path}.instructions`])}
            required
            disabled={disabled}
            minRows={3}
            maxRows={14}
          />
        ) : (
          <Stack gap={6}>
            <Textarea
              label={t('sections.fixed_text')}
              description={t('sections.fixed_text_hint')}
              value={section.fixed_text}
              onChange={(event) => onChange({ fixed_text: event.currentTarget.value })}
              error={message(errors[`${path}.fixed_text`])}
              required
              disabled={disabled}
              minRows={3}
              maxRows={14}
            />
            {unknown.length > 0 && (
              <Alert role="note"
                color="orange"
                variant="light"
                icon={<IconAlertTriangle size={16} />}
                data-testid="unknown-placeholders"
              >
                {t('sections.unknown_placeholders', { list: unknown.join(', ') })}
              </Alert>
            )}
          </Stack>
        )}
        <Text size="xs" c="dimmed" ta="right">
          {section.kind === 'ai'
            ? t('sections.counter', { count: section.instructions.length, max: MAX_SECTION_INSTRUCTIONS })
            : t('sections.counter', { count: section.fixed_text.length, max: MAX_SECTION_FIXED_TEXT })}
        </Text>
      </Stack>
    </Paper>
  );
}

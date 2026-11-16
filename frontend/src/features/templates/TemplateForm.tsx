import {
  Alert,
  Badge,
  Button,
  Grid,
  Group,
  NativeSelect,
  Paper,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core';
import { IconAlertCircle, IconCopy, IconDeviceFloppy, IconInfoCircle, IconPlus, IconTrash } from '@tabler/icons-react';
import { useReducer, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { hasErrorCode } from '../../api/client';
import {
  MAX_TEMPLATE_DESCRIPTION,
  MAX_TEMPLATE_NAME,
  MAX_TEMPLATE_SECTIONS,
  TEMPLATE_IN_USE,
  copyTemplateName,
  useCopyTemplate,
  useCreateTemplate,
  useDeactivateTemplate,
  useDeleteTemplate,
  useUpdateTemplate,
  type Template,
} from '../../api/templates';
import { useAuth } from '../../auth/context';
import { ConfirmButton, ErrorAlert, notifySuccess, useNotifyError } from '../../components';
import { UnsavedChangesDialog } from '../drafts/UnsavedChangesDialog';
import { useUnsavedChangesGuard } from '../drafts/useUnsavedChangesGuard';
import { PlaceholderHelp } from './PlaceholderHelp';
import { SectionEditor } from './SectionEditor';
import { StarterNotice } from './StarterTemplate';
import { TaxonomySelect } from './TaxonomySelect';
import {
  defaultTemplateLanguage,
  emptySection,
  emptyTemplateForm,
  formFromTemplate,
  isFormDirty,
  newSectionUid,
  serverFieldErrors,
  templateLanguageOptions,
  toTemplateInput,
  validateTemplateForm,
  type FieldError,
  type FormErrors,
  type SectionFormValue,
  type TemplateFormValues,
} from './templateModel';

type TextField = 'name' | 'description' | 'case_type' | 'procedural_stage' | 'objective' | 'language';

type Action =
  | { type: 'field'; field: TextField; value: string }
  | { type: 'active'; value: boolean }
  | { type: 'section'; index: number; patch: Partial<Omit<SectionFormValue, 'uid'>> }
  | { type: 'add'; uid: string }
  | { type: 'move'; index: number; delta: -1 | 1 }
  | { type: 'remove'; index: number };

function reducer(state: TemplateFormValues, action: Action): TemplateFormValues {
  switch (action.type) {
    case 'field':
      return { ...state, [action.field]: action.value };
    case 'active':
      return { ...state, is_active: action.value };
    case 'section':
      return {
        ...state,
        sections: state.sections.map((section, index) =>
          index === action.index ? { ...section, ...action.patch } : section,
        ),
      };
    case 'add':
      if (state.sections.length >= MAX_TEMPLATE_SECTIONS) return state;
      return { ...state, sections: [...state.sections, emptySection(action.uid)] };
    case 'move': {
      const target = action.index + action.delta;
      if (target < 0 || target >= state.sections.length) return state;
      const sections = [...state.sections];
      const [moved] = sections.splice(action.index, 1);
      if (!moved) return state;
      sections.splice(target, 0, moved);
      return { ...state, sections };
    }
    case 'remove':
      if (state.sections.length <= 1) return state;
      return { ...state, sections: state.sections.filter((_, index) => index !== action.index) };
    default:
      return state;
  }
}

export interface TemplateFormProps {
  /** Existing template (PUT), or null to create a new one (POST). */
  template: Template | null;
}

/**
 * Admin editor of a drafting template (create / replace / copy / deactivate / delete permanently). The
 * permanent delete is offered only for a template no draft of the firm was made from (`draft_count` 0);
 * for one that drafts use, a note says why it can only be deactivated.
 */
export function TemplateForm({ template }: TemplateFormProps) {
  const { t } = useTranslation('templates');
  const navigate = useNavigate();
  const firm = useAuth().me?.firm;
  const [initial] = useState<TemplateFormValues>(() =>
    template ? formFromTemplate(template) : emptyTemplateForm(defaultTemplateLanguage(firm)),
  );
  const [values, dispatch] = useReducer(reducer, initial);
  const [submitted, setSubmitted] = useState(false);
  const [serverErrors, setServerErrors] = useState<FormErrors>({});
  const createMutation = useCreateTemplate();
  const updateMutation = useUpdateTemplate(template?.id ?? 'new');
  const deactivateMutation = useDeactivateTemplate(template?.id ?? 'new');
  const deleteMutation = useDeleteTemplate(template?.id ?? 'new');
  const reviewMutation = useUpdateTemplate(template?.id ?? 'new');
  const copyMutation = useCopyTemplate(template?.id ?? 'new');
  const notifyError = useNotifyError();
  const mutation = template ? updateMutation : createMutation;

  const clientErrors = submitted ? validateTemplateForm(values) : {};
  const errors: FormErrors = { ...serverErrors, ...clientErrors };
  const hasErrors = Object.keys(errors).length > 0;
  const dirty = isFormDirty(values, initial);
  const { blocker, release } = useUnsavedChangesGuard(dirty && !mutation.isSuccess);

  const message = (error: FieldError | undefined): string | undefined =>
    error ? t(`validation.${error.code}`, { max: error.max }) : undefined;
  // The drafts' language is content: its options follow the firm's legal profile, its labels the UI language.
  const languageOptions = templateLanguageOptions(firm, values.language).map((code) => ({
    value: code,
    label: t(`languages.${code}`, { defaultValue: code }),
  }));

  const update = (action: Action): void => {
    if (Object.keys(serverErrors).length > 0) setServerErrors({});
    if (mutation.isError) mutation.reset();
    dispatch(action);
  };

  const save = async (): Promise<void> => {
    setSubmitted(true);
    const validation = validateTemplateForm(values);
    if (Object.keys(validation).length > 0) return;
    setServerErrors({});
    let saved: Template;
    try {
      // mutateAsync (not per-call callbacks): a successful PUT bumps the version, which remounts
      // this form with the saved values before per-call callbacks would run.
      saved = await mutation.mutateAsync(toTemplateInput(values));
    } catch (error) {
      setServerErrors(serverFieldErrors(error));
      return;
    }
    release();
    if (template) {
      notifySuccess(t('editor.saved', { version: saved.version }));
    } else {
      notifySuccess(t('editor.created'));
      void navigate(`/templates/${encodeURIComponent(saved.id)}`, { replace: true });
    }
  };

  /**
   * "Mark as reviewed": replaces the stored template unchanged except for the starter flag (a new
   * version); the server then also drops the "must be reviewed" starter notice the description
   * starts with. Disabled while the form has unsaved changes, which the replacement would not contain.
   */
  const markReviewed = async (): Promise<void> => {
    if (!template || reviewMutation.isPending) return;
    try {
      await reviewMutation.mutateAsync({ ...toTemplateInput(formFromTemplate(template)), is_starter: false });
      notifySuccess(t('starter.reviewed'));
    } catch (error) {
      notifyError(error);
    }
  };

  /**
   * Permanent delete. On success the editor leaves for the template list. A `409 template_in_use` (a
   * draft was made from the template meanwhile) reloads the template, so the note replaces the button,
   * and a notification says why; any other error stays in the confirmation dialog.
   */
  const deletePermanently = async (): Promise<void> => {
    try {
      await deleteMutation.mutateAsync();
    } catch (error) {
      if (!hasErrorCode(error, TEMPLATE_IN_USE)) throw error;
      notifyError(error);
      return;
    }
    release();
    notifySuccess(t('editor.deleted'));
    void navigate('/templates', { replace: true });
  };

  /**
   * "Copy template": the server makes an inactive copy of the stored template (version 1), named after the
   * original with the UI language's suffix; the editor then opens the copy. Disabled while the form has
   * unsaved changes, which the copy would not contain.
   */
  const copy = async (): Promise<void> => {
    if (!template || copyMutation.isPending) return;
    let copied: Template;
    try {
      copied = await copyMutation.mutateAsync(copyTemplateName(template.name, t('editor.copy_suffix')));
    } catch (error) {
      notifyError(error);
      return;
    }
    notifySuccess(t('editor.copied'));
    void navigate(`/templates/${encodeURIComponent(copied.id)}`);
  };

  const sectionsError = errors['sections'];
  const draftCount = template?.draft_count ?? null;

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Grid gap="lg">
        <Grid.Col span={{ base: 12, md: 8 }}>
          <Stack gap="lg">
            {template && !template.is_active && (
              <Alert role="note" color="gray" variant="light" icon={<IconInfoCircle size={18} />} data-testid="template-inactive">
                {t('editor.inactive_notice')}
              </Alert>
            )}
            {template?.is_starter && (
              <StarterNotice
                onMarkReviewed={() => void markReviewed()}
                markingReviewed={reviewMutation.isPending}
                markDisabled={dirty || mutation.isPending}
              />
            )}
            <Paper withBorder p="md">
              <Stack gap="sm">
                <Title order={4}>{t('editor.basics')}</Title>
                <TextInput
                  label={t('fields.name')}
                  value={values.name}
                  onChange={(event) => update({ type: 'field', field: 'name', value: event.currentTarget.value })}
                  error={message(errors['name'])}
                  required
                  maxLength={MAX_TEMPLATE_NAME}
                />
                <Textarea
                  label={t('fields.description')}
                  description={t('editor.description_hint')}
                  value={values.description}
                  onChange={(event) =>
                    update({ type: 'field', field: 'description', value: event.currentTarget.value })
                  }
                  error={message(errors['description'])}
                  minRows={2}
                  maxRows={6}
                />
                <Text size="xs" c="dimmed" ta="right">
                  {t('sections.counter', { count: values.description.length, max: MAX_TEMPLATE_DESCRIPTION })}
                </Text>
                <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
                  <TaxonomySelect
                    kind="case_type"
                    label={t('fields.case_type')}
                    emptyLabel={t('list.any')}
                    value={values.case_type}
                    onChange={(value) => update({ type: 'field', field: 'case_type', value })}
                    error={message(errors['case_type'])}
                  />
                  <TaxonomySelect
                    kind="procedural_stage"
                    label={t('fields.procedural_stage')}
                    emptyLabel={t('list.any')}
                    value={values.procedural_stage}
                    onChange={(value) => update({ type: 'field', field: 'procedural_stage', value })}
                    error={message(errors['procedural_stage'])}
                  />
                  <TaxonomySelect
                    kind="objective"
                    label={t('fields.objective')}
                    emptyLabel={t('list.any')}
                    value={values.objective}
                    onChange={(value) => update({ type: 'field', field: 'objective', value })}
                    error={message(errors['objective'])}
                  />
                </SimpleGrid>
                <Text size="xs" c="dimmed">
                  {t('editor.taxonomy_hint')}
                </Text>
                <Group gap="xl" align="flex-end" wrap="wrap">
                  <NativeSelect
                    label={t('fields.language')}
                    data={languageOptions}
                    value={values.language}
                    onChange={(event) =>
                      update({ type: 'field', field: 'language', value: event.currentTarget.value })
                    }
                    error={message(errors['language'])}
                    disabled={languageOptions.length <= 1}
                    w={180}
                  />
                  <Switch
                    label={t('fields.is_active')}
                    description={t('editor.is_active_hint')}
                    checked={values.is_active}
                    onChange={(event) => update({ type: 'active', value: event.currentTarget.checked })}
                  />
                </Group>
              </Stack>
            </Paper>

            <Stack gap="sm">
              <Group justify="space-between" align="flex-end">
                <Stack gap={2}>
                  <Title order={4}>{t('sections.title')}</Title>
                  <Text size="sm" c="dimmed">
                    {t('sections.intro')}
                  </Text>
                </Stack>
                <Badge variant="light" color="gray">
                  {values.sections.length} / {MAX_TEMPLATE_SECTIONS}
                </Badge>
              </Group>
              {sectionsError && (
                <Text c="red" size="sm" role="alert">
                  {message(sectionsError)}
                </Text>
              )}
              {values.sections.map((section, index) => (
                <SectionEditor
                  key={section.uid}
                  section={section}
                  index={index}
                  total={values.sections.length}
                  errors={errors}
                  onChange={(patch) => update({ type: 'section', index, patch })}
                  onMoveUp={() => update({ type: 'move', index, delta: -1 })}
                  onMoveDown={() => update({ type: 'move', index, delta: 1 })}
                  onRemove={() => update({ type: 'remove', index })}
                />
              ))}
              <Group>
                <Button
                  variant="light"
                  leftSection={<IconPlus size={16} />}
                  onClick={() => update({ type: 'add', uid: newSectionUid() })}
                  disabled={values.sections.length >= MAX_TEMPLATE_SECTIONS}
                >
                  {t('sections.add')}
                </Button>
                {values.sections.length >= MAX_TEMPLATE_SECTIONS && (
                  <Text size="sm" c="dimmed">
                    {t('sections.max_reached', { max: MAX_TEMPLATE_SECTIONS })}
                  </Text>
                )}
              </Group>
            </Stack>

            {submitted && hasErrors && (
              <Alert color="red" variant="light" icon={<IconAlertCircle size={18} />} data-testid="template-form-invalid">
                {t('editor.validation_failed')}
              </Alert>
            )}
            <ErrorAlert error={mutation.error} />
            <Group justify="space-between" wrap="wrap">
              <Group gap="sm">
                <Button type="submit" leftSection={<IconDeviceFloppy size={16} />} loading={mutation.isPending}>
                  {template ? t('editor.save') : t('editor.create')}
                </Button>
                {template && (
                  <Button
                    variant="default"
                    leftSection={<IconCopy size={16} aria-hidden="true" />}
                    disabled={dirty}
                    loading={copyMutation.isPending}
                    onClick={() => void copy()}
                    data-testid="template-copy"
                  >
                    {t('editor.copy')}
                  </Button>
                )}
              </Group>
              {template && (template.is_active || draftCount === 0) && (
                <Group gap="sm">
                  {template.is_active && (
                    // Red, but not `danger`: deactivation is a soft delete that can be undone, so the dialog
                    // must not add "This action cannot be undone".
                    <ConfirmButton
                      variant="light"
                      color="red"
                      disabled={dirty}
                      confirmTitle={t('editor.deactivate_confirm_title')}
                      confirmMessage={t('editor.deactivate_confirm_text')}
                      confirmLabel={t('editor.deactivate')}
                      onConfirm={async () => {
                        await deactivateMutation.mutateAsync();
                        notifySuccess(t('editor.deactivated'));
                      }}
                    >
                      {t('editor.deactivate')}
                    </ConfirmButton>
                  )}
                  {draftCount === 0 && (
                    <ConfirmButton
                      danger
                      variant="light"
                      disabled={dirty}
                      leftSection={<IconTrash size={16} aria-hidden="true" />}
                      confirmTitle={t('editor.delete_confirm_title')}
                      confirmMessage={t('editor.delete_confirm_text')}
                      confirmLabel={t('editor.delete')}
                      onConfirm={deletePermanently}
                    >
                      {t('editor.delete')}
                    </ConfirmButton>
                  )}
                </Group>
              )}
            </Group>
            {draftCount !== null && draftCount > 0 && (
              <Text size="sm" c="dimmed" data-testid="template-in-use">
                {t('editor.in_use', { count: draftCount })}
              </Text>
            )}
          </Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 4 }}>
          <Stack gap="md" style={{ position: 'sticky', top: 'calc(var(--app-shell-header-height, 60px) + 16px)' }}>
            {template && (
              <Text size="sm" c="dimmed" data-testid="template-version-info">
                {t('editor.version_info', { version: template.version })}
              </Text>
            )}
            <PlaceholderHelp />
          </Stack>
        </Grid.Col>
      </Grid>
      <UnsavedChangesDialog blocker={blocker} />
    </form>
  );
}

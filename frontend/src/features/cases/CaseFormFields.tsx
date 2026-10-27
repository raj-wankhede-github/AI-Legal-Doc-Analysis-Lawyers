import { Button, Group, NativeSelect, Select, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { profileContext, useFirm, useTaxonomyLabel } from '../../api/auth';
import { CASE_STATUSES, isCaseStatus } from '../../api/cases';
import { isContentLanguage } from '../../api/types';
import { useTaxonomyOptions, type SelectOption } from './caseQueries';
import {
  CASE_FIELD_LIMITS,
  caseLanguageOptions,
  hasCaseLanguageChoice,
  type CaseFormErrors,
  type CaseFormField,
  type CaseFormValues,
} from './caseUtils';

export interface CaseFormFieldsProps {
  values: CaseFormValues;
  errors: CaseFormErrors;
  onChange: <K extends CaseFormField>(field: K, value: CaseFormValues[K]) => void;
  /** Show the status select (editing an existing case). */
  showStatus?: boolean;
  disabled?: boolean;
}

/** Keeps a currently stored but now inactive taxonomy key selectable and visible. */
/** The options plus the stored value when it is no longer active (deactivated taxonomy item). */
function withCurrent(options: SelectOption[], current: string, inactiveLabel: (key: string) => string): SelectOption[] {
  if (!current || options.some((option) => option.value === current)) return options;
  return [...options, { value: current, label: inactiveLabel(current) }];
}

/**
 * Fields shared by the create and edit case forms. The case language select appears only for firms
 * whose legal profile offers several case languages (India); examples in the placeholders follow
 * the profile.
 */
export function CaseFormFields({ values, errors, onChange, showStatus = false, disabled = false }: CaseFormFieldsProps) {
  const { t } = useTranslation('cases');
  const firm = useFirm();
  const context = profileContext(firm);
  const taxonomy = useTaxonomyOptions();
  const errorText = (field: CaseFormField): string | undefined => {
    const error = errors[field];
    return error ? t(error.key, error.values) : undefined;
  };
  // A deactivated case type or stage keeps its label: "Labour law (inactive)", not the key.
  const label = useTaxonomyLabel();
  const inactiveLabel = (kind: 'case_type' | 'procedural_stage') => (key: string): string =>
    t('form.inactive_option', { key: label(kind, key) });

  return (
    <Stack gap="md">
      <TextInput
        label={t('fields.title')}
        placeholder={t('form.title_placeholder', { context })}
        value={values.title}
        onChange={(event) => onChange('title', event.currentTarget.value)}
        error={errorText('title')}
        maxLength={CASE_FIELD_LIMITS.title + 50}
        withAsterisk
        required
        disabled={disabled}
        data-autofocus
      />
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
        <Select
          label={t('fields.case_type')}
          placeholder={t('form.case_type_placeholder')}
          data={withCurrent(taxonomy.caseTypes, values.case_type, inactiveLabel('case_type'))}
          value={values.case_type || null}
          onChange={(value) => onChange('case_type', value ?? '')}
          error={errorText('case_type')}
          searchable
          nothingFoundMessage={t('form.nothing_found')}
          withAsterisk
          required
          disabled={disabled || taxonomy.isPending}
          comboboxProps={{ withinPortal: true }}
        />
        <Select
          label={t('fields.procedural_stage')}
          placeholder={t('form.procedural_stage_placeholder')}
          data={withCurrent(taxonomy.stages, values.procedural_stage, inactiveLabel('procedural_stage'))}
          value={values.procedural_stage || null}
          onChange={(value) => onChange('procedural_stage', value ?? '')}
          error={errorText('procedural_stage')}
          searchable
          nothingFoundMessage={t('form.nothing_found')}
          withAsterisk
          required
          disabled={disabled || taxonomy.isPending}
          comboboxProps={{ withinPortal: true }}
        />
        <TextInput
          label={t('fields.reference_no')}
          placeholder={t('form.reference_no_placeholder', { context })}
          value={values.reference_no}
          onChange={(event) => onChange('reference_no', event.currentTarget.value)}
          error={errorText('reference_no')}
          maxLength={CASE_FIELD_LIMITS.reference_no + 50}
          disabled={disabled}
        />
        <TextInput
          label={t('fields.client_name')}
          placeholder={t('form.client_name_placeholder')}
          value={values.client_name}
          onChange={(event) => onChange('client_name', event.currentTarget.value)}
          error={errorText('client_name')}
          maxLength={CASE_FIELD_LIMITS.client_name + 50}
          disabled={disabled}
        />
        <TextInput
          label={t('fields.opposing_party')}
          placeholder={t('form.opposing_party_placeholder')}
          value={values.opposing_party}
          onChange={(event) => onChange('opposing_party', event.currentTarget.value)}
          error={errorText('opposing_party')}
          maxLength={CASE_FIELD_LIMITS.opposing_party + 50}
          disabled={disabled}
        />
        {hasCaseLanguageChoice(firm) && (
          <NativeSelect
            label={t('fields.content_language')}
            description={t('form.content_language_hint')}
            value={values.content_language}
            onChange={(event) => {
              const value = event.currentTarget.value;
              if (isContentLanguage(value)) onChange('content_language', value);
            }}
            data={caseLanguageOptions(firm, values.content_language).map((code) => ({
              value: code,
              label: t(`common:content_languages.${code}`),
            }))}
            error={errorText('content_language')}
            disabled={disabled}
            data-testid="case-language"
          />
        )}
        {showStatus ? (
          <NativeSelect
            label={t('fields.status')}
            value={values.status}
            onChange={(event) => {
              const value = event.currentTarget.value;
              if (isCaseStatus(value)) onChange('status', value);
            }}
            data={CASE_STATUSES.map((status) => ({ value: status, label: t(`common:status.${status}`) }))}
            error={errorText('status')}
            disabled={disabled}
          />
        ) : null}
      </SimpleGrid>
      <Textarea
        label={t('fields.description')}
        placeholder={t('form.description_placeholder')}
        value={values.description}
        onChange={(event) => onChange('description', event.currentTarget.value)}
        error={errorText('description')}
        minRows={3}
        maxRows={10}
        autosize
        maxLength={CASE_FIELD_LIMITS.description + 200}
        disabled={disabled}
      />
      {taxonomy.error !== null && (
        <Group gap="xs">
          <Text size="sm" c="red.7" role="alert">
            {t('form.taxonomy_error')}
          </Text>
          <Button variant="subtle" size="compact-sm" onClick={() => void taxonomy.refetch()}>
            {t('common:actions.retry')}
          </Button>
        </Group>
      )}
    </Stack>
  );
}

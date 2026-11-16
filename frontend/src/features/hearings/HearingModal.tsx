import { Button, Divider, Group, Modal, SimpleGrid, Stack, Text, Textarea, TextInput, Title } from '@mantine/core';
import { TimeInput } from '@mantine/dates';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { hasErrorCode } from '../../api/client';
import {
  HEARING_LIMITS,
  useCreateHearing,
  useUpdateHearing,
  type Hearing,
} from '../../api/hearings';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { DayInput } from '../admin/DayInput';
import {
  EMPTY_HEARING_FORM,
  formatHearingDay,
  formatHearingTime,
  hearingFormFrom,
  hearingServerFields,
  MIN_HEARING_DAY,
  toHearingRequest,
  toHearingUpdate,
  validateHearingForm,
  type HearingFormErrors,
  type HearingFormField,
  type HearingFormValues,
} from './hearingUtils';

/** `add`: a new hearing; `edit`: change one; `outcome`: record what happened, and the next date. */
export type HearingDialog = { mode: 'add' } | { mode: 'edit'; hearing: Hearing } | { mode: 'outcome'; hearing: Hearing };

export interface HearingModalProps {
  caseId: string;
  dialog: HearingDialog;
  /** Today in the firm's timezone (from the hearing list). */
  today: string;
  onClose: () => void;
}

interface FieldsProps {
  values: HearingFormValues;
  errors: HearingFormErrors;
  onChange: (field: HearingFormField, value: string) => void;
  disabled: boolean;
  /** Prefix of the test ids (`hearing` or `next`). */
  prefix: string;
  dateRequired: boolean;
  showOutcome: boolean;
}

function HearingFields({ values, errors, onChange, disabled, prefix, dateRequired, showOutcome }: FieldsProps) {
  const { t } = useTranslation('cases');
  const errorText = (field: HearingFormField): string | undefined => {
    const error = errors[field];
    return error ? t(error.key, error.values) : undefined;
  };
  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="md">
        <DayInput
          label={t('hearings.fields.date')}
          value={values.hearing_date}
          onChange={(value) => onChange('hearing_date', value)}
          error={errorText('hearing_date')}
          clearable={!dateRequired}
          w="100%"
          minDate={MIN_HEARING_DAY}
          withAsterisk={dateRequired}
          disabled={disabled}
        />
        <TimeInput
          label={t('hearings.fields.time')}
          description={t('hearings.fields.time_hint')}
          value={values.hearing_time}
          onChange={(event) => onChange('hearing_time', event.currentTarget.value)}
          error={errorText('hearing_time')}
          disabled={disabled}
          data-testid={`${prefix}-time`}
        />
      </SimpleGrid>
      <TextInput
        label={t('hearings.fields.purpose')}
        placeholder={t('hearings.fields.purpose_placeholder')}
        value={values.purpose}
        onChange={(event) => onChange('purpose', event.currentTarget.value)}
        error={errorText('purpose')}
        maxLength={HEARING_LIMITS.purpose + 50}
        disabled={disabled}
        data-testid={`${prefix}-purpose`}
      />
      {showOutcome && (
        <Textarea
          label={t('hearings.fields.outcome')}
          placeholder={t('hearings.fields.outcome_placeholder')}
          value={values.outcome}
          onChange={(event) => onChange('outcome', event.currentTarget.value)}
          error={errorText('outcome')}
          minRows={3}
          maxRows={8}
          autosize
          maxLength={HEARING_LIMITS.outcome + 200}
          disabled={disabled}
          data-testid={`${prefix}-outcome`}
        />
      )}
    </Stack>
  );
}

/**
 * Adds or changes a hearing of a case (case editors and owners). *Record outcome* stores what
 * happened at a hearing and can add the next date in the same step, as a lawyer notes it after
 * court. Mount it only while open, so the form starts from the latest data.
 */
export function HearingModal({ caseId, dialog, today, onClose }: HearingModalProps) {
  const { t, i18n } = useTranslation('cases');
  const createHearing = useCreateHearing(caseId);
  const updateHearing = useUpdateHearing(caseId);
  const [original] = useState<HearingFormValues>(() =>
    dialog.mode === 'add' ? EMPTY_HEARING_FORM : hearingFormFrom(dialog.hearing),
  );
  const [values, setValues] = useState<HearingFormValues>(original);
  const [next, setNext] = useState<HearingFormValues>(EMPTY_HEARING_FORM);
  const [errors, setErrors] = useState<HearingFormErrors>({});
  const [nextErrors, setNextErrors] = useState<HearingFormErrors>({});
  const [submitError, setSubmitError] = useState<unknown>(null);
  const pending = createHearing.isPending || updateHearing.isPending;

  const close = (): void => {
    if (!pending) onClose();
  };
  const changer =
    (set: typeof setValues, setErr: typeof setErrors) =>
    (field: HearingFormField, value: string): void => {
      set((current) => ({ ...current, [field]: value }));
      setErr((current) => {
        if (!current[field]) return current;
        const copy = { ...current };
        delete copy[field];
        return copy;
      });
    };

  const title =
    dialog.mode === 'add' ? t('hearings.add') : dialog.mode === 'edit' ? t('hearings.edit') : t('hearings.record_outcome');
  // A past day may carry its outcome when it is added or changed; a coming one has none yet.
  const showOutcome = dialog.mode !== 'add' || (values.hearing_date !== '' && values.hearing_date < today);

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (pending) return;
    const validation = validateHearingForm(values);
    const nextValidation = dialog.mode === 'outcome' ? validateHearingForm(next, false) : {};
    if (dialog.mode === 'outcome' && !next.hearing_date && (next.hearing_time || next.purpose.trim())) {
      nextValidation.hearing_date = { key: 'validation.select_required' };
    }
    setErrors(validation);
    setNextErrors(nextValidation);
    setSubmitError(null);
    if (Object.keys(validation).length > 0 || Object.keys(nextValidation).length > 0) return;
    try {
      if (dialog.mode === 'add') {
        const body = toHearingRequest(showOutcome ? values : { ...values, outcome: '' });
        await createHearing.mutateAsync(body);
        notifySuccess(t('hearings.added'));
      } else {
        const body = toHearingUpdate(values, original);
        if (Object.keys(body).length > 0) await updateHearing.mutateAsync({ hearingId: dialog.hearing.id, body });
        if (dialog.mode === 'outcome' && next.hearing_date) {
          await createHearing.mutateAsync(toHearingRequest({ ...next, outcome: '' }));
        }
        notifySuccess(t('hearings.saved'));
      }
      onClose();
    } catch (error) {
      setSubmitError(error);
      if (hasErrorCode(error, 'validation_error')) {
        const fieldErrors: HearingFormErrors = {};
        for (const field of hearingServerFields(error.fieldNames)) fieldErrors[field] = { key: 'form.server_field_error' };
        setErrors(fieldErrors);
      }
    }
  };

  return (
    <Modal opened onClose={close} title={title} size="lg" closeOnClickOutside={!pending}>
      <form onSubmit={(event) => void submit(event)} noValidate aria-label={title}>
        <Stack gap="md">
          {dialog.mode === 'outcome' ? (
            <>
              <Text size="sm" fw={600} data-testid="outcome-hearing">
                {[
                  formatHearingDay(dialog.hearing.hearing_date, i18n.resolvedLanguage),
                  formatHearingTime(dialog.hearing.hearing_time, i18n.resolvedLanguage),
                  dialog.hearing.purpose,
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </Text>
              <Textarea
                label={t('hearings.fields.outcome')}
                placeholder={t('hearings.fields.outcome_placeholder')}
                value={values.outcome}
                onChange={(event) => changer(setValues, setErrors)('outcome', event.currentTarget.value)}
                error={errors.outcome ? t(errors.outcome.key, errors.outcome.values) : undefined}
                minRows={3}
                maxRows={8}
                autosize
                maxLength={HEARING_LIMITS.outcome + 200}
                disabled={pending}
                data-autofocus
                data-testid="hearing-outcome"
              />
              <Divider />
              <Stack gap={4}>
                <Title order={3} size="h5">
                  {t('hearings.next_date_title')}
                </Title>
                <Text size="sm" c="dimmed">
                  {t('hearings.next_date_hint')}
                </Text>
              </Stack>
              <HearingFields
                values={next}
                errors={nextErrors}
                onChange={changer(setNext, setNextErrors)}
                disabled={pending}
                prefix="next"
                dateRequired={false}
                showOutcome={false}
              />
            </>
          ) : (
            <HearingFields
              values={values}
              errors={errors}
              onChange={changer(setValues, setErrors)}
              disabled={pending}
              prefix="hearing"
              dateRequired
              showOutcome={showOutcome}
            />
          )}
          <ErrorAlert error={submitError} />
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={close} disabled={pending}>
              {t('common:actions.cancel')}
            </Button>
            <Button type="submit" loading={pending}>
              {t('common:actions.save')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

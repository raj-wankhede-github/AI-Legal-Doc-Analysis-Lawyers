import { Button, Group, Modal, Stack, Text } from '@mantine/core';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useFirm } from '../../api/auth';
import { useCreateCase } from '../../api/cases';
import { hasErrorCode } from '../../api/client';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { CaseFormFields } from './CaseFormFields';
import {
  casePath,
  defaultCaseLanguage,
  newCaseForm,
  serverFieldErrors,
  toCreateCaseRequest,
  validateCaseForm,
  type CaseFormErrors,
  type CaseFormField,
  type CaseFormValues,
} from './caseUtils';

export interface CreateCaseModalProps {
  opened: boolean;
  onClose: () => void;
}

/** "Új ügy" dialog: validates, creates the case and opens it. */
export function CreateCaseModal({ opened, onClose }: CreateCaseModalProps) {
  const { t } = useTranslation('cases');
  const navigate = useNavigate();
  const createCase = useCreateCase();
  const firm = useFirm();
  const [state, setValues] = useState<CaseFormValues>(() => newCaseForm(firm));
  // The firm default fills in a case language that is still empty (the firm may load after mounting).
  const values: CaseFormValues = state.content_language
    ? state
    : { ...state, content_language: defaultCaseLanguage(firm) };
  const [errors, setErrors] = useState<CaseFormErrors>({});
  const [submitError, setSubmitError] = useState<unknown>(null);

  const reset = (): void => {
    setValues(newCaseForm(firm));
    setErrors({});
    setSubmitError(null);
    createCase.reset();
  };

  const close = (): void => {
    if (createCase.isPending) return;
    reset();
    onClose();
  };

  const change = <K extends CaseFormField>(field: K, value: CaseFormValues[K]): void => {
    setValues((current) => ({ ...current, [field]: value }));
    setErrors((current) => {
      if (!current[field]) return current;
      const next = { ...current };
      delete next[field];
      return next;
    });
  };

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (createCase.isPending) return;
    const validation = validateCaseForm(values);
    setErrors(validation);
    setSubmitError(null);
    if (Object.keys(validation).length > 0) return;
    try {
      const created = await createCase.mutateAsync(toCreateCaseRequest(values));
      notifySuccess(t('create.success'));
      reset();
      onClose();
      void navigate(casePath(created.id));
    } catch (error) {
      setSubmitError(error);
      if (hasErrorCode(error, 'validation_error')) {
        const fieldErrors: CaseFormErrors = {};
        for (const field of serverFieldErrors(error.fieldNames)) fieldErrors[field] = { key: 'form.server_field_error' };
        setErrors(fieldErrors);
      }
    }
  };

  return (
    <Modal opened={opened} onClose={close} title={t('create.title')} size="lg" closeOnClickOutside={!createCase.isPending}>
      <form onSubmit={(event) => void submit(event)} noValidate aria-label={t('create.title')}>
        <Stack gap="md">
          <Text size="sm" c="dimmed">
            {t('create.intro')}
          </Text>
          <CaseFormFields values={values} errors={errors} onChange={change} disabled={createCase.isPending} />
          <ErrorAlert error={submitError} />
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={close} disabled={createCase.isPending}>
              {t('common:actions.cancel')}
            </Button>
            <Button type="submit" loading={createCase.isPending}>
              {t('create.submit')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

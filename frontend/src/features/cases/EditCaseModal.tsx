import { Button, Group, Modal, Stack, Text } from '@mantine/core';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { useUpdateCase, type CaseDetail } from '../../api/cases';
import { hasErrorCode } from '../../api/client';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { CaseFormFields } from './CaseFormFields';
import {
  caseFormFromDetail,
  serverFieldErrors,
  toUpdateCaseRequest,
  validateCaseForm,
  type CaseFormErrors,
  type CaseFormField,
  type CaseFormValues,
} from './caseUtils';

export interface EditCaseModalProps {
  caseData: CaseDetail;
  onClose: () => void;
}

/**
 * Edit dialog for case metadata (owners). Mount it only while open so the form always starts
 * from the latest server data. Sends only the changed fields.
 */
export function EditCaseModal({ caseData, onClose }: EditCaseModalProps) {
  const { t } = useTranslation('cases');
  const updateCase = useUpdateCase(caseData.id);
  const [original] = useState<CaseFormValues>(() => caseFormFromDetail(caseData));
  const [values, setValues] = useState<CaseFormValues>(original);
  const [errors, setErrors] = useState<CaseFormErrors>({});
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [noChanges, setNoChanges] = useState(false);

  const close = (): void => {
    if (!updateCase.isPending) onClose();
  };

  const change = <K extends CaseFormField>(field: K, value: CaseFormValues[K]): void => {
    setNoChanges(false);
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
    if (updateCase.isPending) return;
    const validation = validateCaseForm(values);
    setErrors(validation);
    setSubmitError(null);
    if (Object.keys(validation).length > 0) return;
    const body = toUpdateCaseRequest(values, original);
    if (Object.keys(body).length === 0) {
      setNoChanges(true);
      return;
    }
    try {
      await updateCase.mutateAsync(body);
      notifySuccess(t('overview.saved'));
      onClose();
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
    <Modal opened onClose={close} title={t('overview.edit_title')} size="lg" closeOnClickOutside={!updateCase.isPending}>
      <form onSubmit={(event) => void submit(event)} noValidate aria-label={t('overview.edit_title')}>
        <Stack gap="md">
          <CaseFormFields values={values} errors={errors} onChange={change} showStatus disabled={updateCase.isPending} />
          {noChanges && (
            <Text size="sm" c="dimmed" role="status">
              {t('overview.no_changes')}
            </Text>
          )}
          <ErrorAlert error={submitError} />
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={close} disabled={updateCase.isPending}>
              {t('common:actions.cancel')}
            </Button>
            <Button type="submit" loading={updateCase.isPending}>
              {t('common:actions.save')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

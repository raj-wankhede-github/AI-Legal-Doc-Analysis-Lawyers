import { Alert, Button, Card, Divider, Group, NumberInput, Skeleton, Stack, Switch, Text, TextInput, Title } from '@mantine/core';
import { IconAlertTriangle, IconBuilding, IconDeviceFloppy, IconShieldLock, IconWallet } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { useFirmSettings, useUpdateFirmSettings, type FirmSettings, type UpdateFirmSettingsRequest } from '../../api/admin';
import { useAuth } from '../../auth/context';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { MAX_BUDGET_USD, parseBudgetInput } from './adminUtils';

const FIRM_NAME_MAX_LENGTH = 200;

function FirmSettingsForm({ initial }: { initial: FirmSettings }) {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const { me } = useAuth();
  const update = useUpdateFirmSettings();
  const [name, setName] = useState(initial.name);
  const [mfaRequired, setMfaRequired] = useState(initial.mfa_required);
  const [budget, setBudget] = useState<number | string>(initial.monthly_ai_budget_usd ?? '');
  const [submitted, setSubmitted] = useState(false);

  const trimmedName = name.trim();
  const nameError =
    trimmedName.length > FIRM_NAME_MAX_LENGTH
      ? t('settings.firm.name_too_long')
      : submitted && trimmedName.length === 0
        ? t('settings.firm.name_required')
        : undefined;
  const budgetResult = parseBudgetInput(budget);
  const budgetError = budgetResult.ok ? undefined : t(`settings.budget.errors.${budgetResult.error}`);

  const changes: UpdateFirmSettingsRequest = {};
  if (trimmedName !== initial.name) changes.name = trimmedName;
  if (mfaRequired !== initial.mfa_required) changes.mfa_required = mfaRequired;
  if (budgetResult.ok && budgetResult.value !== initial.monthly_ai_budget_usd) {
    changes.monthly_ai_budget_usd = budgetResult.value;
  }
  const dirty = Object.keys(changes).length > 0;
  const enforcingWithoutOwnMfa = mfaRequired && !initial.mfa_required && me?.mfa_enabled === false;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    const valid = trimmedName.length > 0 && trimmedName.length <= FIRM_NAME_MAX_LENGTH && budgetResult.ok;
    if (!valid || !dirty || update.isPending) return;
    try {
      // mutateAsync: the saved values remount this form (keyed by the data), which would drop
      // per-call mutate() callbacks.
      await update.mutateAsync(changes);
      notifySuccess(i18n.t('admin:settings.saved'));
    } catch {
      // Translated through `update.error`.
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} noValidate aria-label={t('settings.title')}>
      <Stack gap="lg">
        <Stack gap="sm">
          <Group gap="xs" wrap="nowrap">
            <IconBuilding size={18} aria-hidden="true" />
            <Title order={3} size="h5">
              {t('settings.firm.title')}
            </Title>
          </Group>
          <TextInput
            label={t('settings.firm.name')}
            required
            maxLength={FIRM_NAME_MAX_LENGTH + 20}
            value={name}
            onChange={(event) => setName(event.currentTarget.value)}
            error={nameError}
            maw={520}
          />
        </Stack>
        <Divider />
        <Stack gap="sm">
          <Group gap="xs" wrap="nowrap">
            <IconShieldLock size={18} aria-hidden="true" />
            <Title order={3} size="h5">
              {t('settings.security.title')}
            </Title>
          </Group>
          <Switch
            checked={mfaRequired}
            onChange={(event) => setMfaRequired(event.currentTarget.checked)}
            label={t('settings.security.mfa_required')}
            description={t('settings.security.mfa_required_help')}
            size="md"
            maw={760}
          />
          {enforcingWithoutOwnMfa && (
            <Alert color="orange" variant="light" icon={<IconAlertTriangle size={18} />} maw={760} data-testid="mfa-self-warning">
              {t('settings.security.self_warning')}
            </Alert>
          )}
        </Stack>
        <Divider />
        <Stack gap="sm">
          <Group gap="xs" wrap="nowrap">
            <IconWallet size={18} aria-hidden="true" />
            <Title order={3} size="h5">
              {t('settings.budget.title')}
            </Title>
          </Group>
          <NumberInput
            label={t('settings.budget.label')}
            description={t('settings.budget.help')}
            placeholder={t('settings.budget.placeholder')}
            value={budget}
            onChange={setBudget}
            min={0}
            max={MAX_BUDGET_USD}
            clampBehavior="none"
            allowNegative={false}
            decimalScale={2}
            decimalSeparator={language.startsWith('hu') ? ',' : '.'}
            allowedDecimalSeparators={['.', ',']}
            prefix="$ "
            hideControls
            error={budgetError}
            maw={520}
          />
        </Stack>
        <ErrorAlert error={update.error} />
        <Group justify="space-between" wrap="wrap">
          <Text size="sm" c="dimmed">
            {dirty ? t('settings.unsaved') : ''}
          </Text>
          <Button type="submit" loading={update.isPending} disabled={!dirty} leftSection={<IconDeviceFloppy size={16} />}>
            {t('settings.save')}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

/** Firm name, MFA policy and monthly AI budget (`/api/admin/settings`). */
export function FirmSettingsCard() {
  const { t } = useTranslation('admin');
  const settings = useFirmSettings();
  return (
    <Card data-testid="firm-settings">
      {settings.isPending ? (
        <Stack gap="sm">
          <Skeleton height={36} />
          <Skeleton height={36} />
          <Skeleton height={36} />
        </Stack>
      ) : settings.isError ? (
        <ErrorAlert error={settings.error} title={t('settings.load_error')} onRetry={() => void settings.refetch()} />
      ) : (
        <FirmSettingsForm
          key={`${settings.data.name}\u0000${String(settings.data.mfa_required)}\u0000${String(settings.data.monthly_ai_budget_usd)}`}
          initial={settings.data}
        />
      )}
    </Card>
  );
}

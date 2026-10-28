import {
  Alert,
  Button,
  Card,
  Divider,
  Group,
  Modal,
  NativeSelect,
  NumberInput,
  Skeleton,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import {
  IconAlertTriangle,
  IconBuilding,
  IconDeviceFloppy,
  IconDownload,
  IconScale,
  IconShieldLock,
  IconWallet,
} from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import {
  useFirmSettings,
  useInstallDefaults,
  useUpdateFirmSettings,
  type FirmSettings,
  type UpdateFirmSettingsRequest,
} from '../../api/admin';
import { useMeta } from '../../api/auth';
import {
  isContentLanguage,
  isLegalProfile,
  LEGAL_PROFILE_SPECS,
  LEGAL_PROFILES,
  type ContentLanguage,
  type LegalProfile,
} from '../../api/types';
import { useAuth } from '../../auth/context';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess, useNotifyError } from '../../components/notify';
import { formatRate, formatRupees, moneyInputFormat, type MoneyDisplay } from '../../i18n/format';
import { useMoney } from '../../i18n/useMoney';
import { budgetInputValue, maxBudgetInput, parseBudgetInput } from './adminUtils';

const FIRM_NAME_MAX_LENGTH = 200;

/**
 * True when saving `changes` switches the firm's AI vision fallback off as a side effect: the new
 * profile's firms start without it (India), the firm has it on, and the same request does not set
 * it (the server then turns it off; a switch never turns it on).
 */
function switchTurnsVisionOff(initial: FirmSettings, changes: UpdateFirmSettingsRequest): boolean {
  if (changes.legal_profile === undefined || changes.ocr_vision_fallback !== undefined) return false;
  return initial.ocr_vision_fallback && !LEGAL_PROFILE_SPECS[changes.legal_profile].vision_fallback_default;
}

/** "Install missing defaults": the current profile's categories and starter templates that are missing. */
function InstallDefaultsButton({ disabled }: { disabled: boolean }) {
  const { t, i18n } = useTranslation('admin');
  const install = useInstallDefaults();
  const notifyError = useNotifyError();
  const run = async (): Promise<void> => {
    try {
      const installed = await install.mutateAsync();
      notifySuccess(
        i18n.t('admin:settings.installed', {
          taxonomy: installed.taxonomy_keys.length,
          templates: installed.template_names.length,
        }),
      );
    } catch (error) {
      notifyError(error);
    }
  };
  return (
    <Button
      variant="default"
      size="xs"
      leftSection={<IconDownload size={14} aria-hidden="true" />}
      loading={install.isPending}
      disabled={disabled}
      onClick={() => void run()}
    >
      {t('settings.install_defaults')}
    </Button>
  );
}

function FirmSettingsForm({ initial, money }: { initial: FirmSettings; money: MoneyDisplay }) {
  const { t, i18n } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const { me } = useAuth();
  const { data: meta } = useMeta();
  const update = useUpdateFirmSettings();
  const [name, setName] = useState(initial.name);
  const [mfaRequired, setMfaRequired] = useState(initial.mfa_required);
  // The budget input shows the stored US$ budget in the display currency (whole rupees in English,
  // Hindi and Marathi); saving converts it back to US$.
  const initialBudget = budgetInputValue(initial.monthly_ai_budget_usd, money);
  const [budget, setBudget] = useState<number | string>(initialBudget);
  const [legalProfile, setLegalProfile] = useState<LegalProfile>(initial.legal_profile);
  const [defaultLanguage, setDefaultLanguage] = useState<ContentLanguage>(initial.default_content_language);
  const [visionFallback, setVisionFallback] = useState(initial.ocr_vision_fallback);
  const [submitted, setSubmitted] = useState(false);
  const [confirming, setConfirming] = useState(false);

  const trimmedName = name.trim();
  const nameError =
    trimmedName.length > FIRM_NAME_MAX_LENGTH
      ? t('settings.firm.name_too_long')
      : submitted && trimmedName.length === 0
        ? t('settings.firm.name_required')
        : undefined;
  const budgetMax = maxBudgetInput(money);
  const budgetResult = parseBudgetInput(budget, money);
  const budgetError = budgetResult.ok
    ? undefined
    : t(`settings.budget.errors.${budgetResult.error}`, { max: formatRupees(budgetMax, 0) });
  // The default document language comes from the (possibly newly chosen) profile's output languages.
  const languageOptions = LEGAL_PROFILE_SPECS[legalProfile].output_languages;
  // The deployment switch is the master switch: when it is off, the firm switch has no effect, so it
  // is shown off and disabled; the note under it says whether the firm's own setting is on.
  const deploymentVisionOff = meta?.ocr_vision_fallback === false;
  const moneyFormat = moneyInputFormat(money);

  const changes: UpdateFirmSettingsRequest = {};
  if (trimmedName !== initial.name) changes.name = trimmedName;
  if (mfaRequired !== initial.mfa_required) changes.mfa_required = mfaRequired;
  // An untouched rupee budget is no change, even when its rupees convert back to another cent.
  if (budgetResult.ok && budgetResult.value !== initial.monthly_ai_budget_usd && budget !== initialBudget) {
    changes.monthly_ai_budget_usd = budgetResult.value;
  }
  if (legalProfile !== initial.legal_profile) changes.legal_profile = legalProfile;
  if (defaultLanguage !== initial.default_content_language) changes.default_content_language = defaultLanguage;
  if (visionFallback !== initial.ocr_vision_fallback) changes.ocr_vision_fallback = visionFallback;
  const dirty = Object.keys(changes).length > 0;
  const enforcingWithoutOwnMfa = mfaRequired && !initial.mfa_required && me?.mfa_enabled === false;

  const changeProfile = (value: string): void => {
    if (!isLegalProfile(value)) return;
    setLegalProfile(value);
    // As the server does: a default the new profile does not allow moves to the profile default.
    const spec = LEGAL_PROFILE_SPECS[value];
    if (!spec.output_languages.includes(defaultLanguage)) setDefaultLanguage(spec.default_content_language);
  };

  const save = async (): Promise<void> => {
    try {
      // mutateAsync: the saved values remount this form (keyed by the data), which would drop
      // per-call mutate() callbacks.
      await update.mutateAsync(changes);
      notifySuccess(i18n.t('admin:settings.saved'));
    } catch {
      // Translated through `update.error`.
    }
  };

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    const valid = trimmedName.length > 0 && trimmedName.length <= FIRM_NAME_MAX_LENGTH && budgetResult.ok;
    if (!valid || !dirty || update.isPending) return;
    // A profile switch adds categories and starter templates: the admin confirms it first.
    if (changes.legal_profile !== undefined) {
      setConfirming(true);
      return;
    }
    await save();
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
        <Stack gap="sm" data-testid="legal-profile-settings">
          <Group gap="xs" wrap="nowrap">
            <IconScale size={18} aria-hidden="true" />
            <Title order={3} size="h5">
              {t('settings.profile')}
            </Title>
          </Group>
          <Group align="flex-end" gap="md" wrap="wrap">
            <NativeSelect
              label={t('settings.profile')}
              description={t('settings.profile_hint')}
              value={legalProfile}
              onChange={(event) => changeProfile(event.currentTarget.value)}
              data={LEGAL_PROFILES.map((code) => ({ value: code, label: tc(`legal_profiles.${code}`) }))}
              maw={520}
              style={{ flex: '1 1 320px' }}
            />
            <InstallDefaultsButton disabled={legalProfile !== initial.legal_profile} />
          </Group>
          {languageOptions.length > 1 && (
            <NativeSelect
              label={t('settings.default_language')}
              value={defaultLanguage}
              onChange={(event) => {
                const value = event.currentTarget.value;
                if (isContentLanguage(value)) setDefaultLanguage(value);
              }}
              data={languageOptions.map((code) => ({ value: code, label: tc(`content_languages.${code}`) }))}
              maw={320}
              data-testid="default-language"
            />
          )}
          <Switch
            checked={visionFallback && !deploymentVisionOff}
            onChange={(event) => setVisionFallback(event.currentTarget.checked)}
            label={t('settings.vision_fallback')}
            description={t('settings.vision_fallback_hint')}
            disabled={deploymentVisionOff}
            size="md"
            maw={760}
          />
          {deploymentVisionOff && (
            <Text size="xs" c="dimmed" data-testid="vision-deployment-off">
              {visionFallback
                ? t('settings.vision_fallback_deployment_off_firm_on')
                : t('settings.vision_fallback_deployment_off')}
            </Text>
          )}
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
            label={money.currency === 'INR' ? t('settings.budget.label_inr') : t('settings.budget.label')}
            description={t('settings.budget.help')}
            placeholder={t('settings.budget.placeholder')}
            value={budget}
            onChange={setBudget}
            min={0}
            max={budgetMax}
            clampBehavior="none"
            allowNegative={false}
            allowDecimal={moneyFormat.decimalScale > 0}
            decimalScale={moneyFormat.decimalScale}
            fixedDecimalScale={moneyFormat.decimalScale > 0}
            decimalSeparator={moneyFormat.decimalSeparator}
            allowedDecimalSeparators={['.', ',']}
            thousandSeparator={moneyFormat.thousandSeparator}
            thousandsGroupStyle={moneyFormat.thousandsGroupStyle}
            prefix={moneyFormat.prefix}
            suffix={moneyFormat.suffix}
            hideControls
            error={budgetError}
            maw={520}
          />
          {money.currency === 'INR' && money.rate !== null && (
            <Text size="xs" c="dimmed" maw={520} data-testid="budget-rate-hint">
              {t('money.rate_hint', { rate: formatRate(money.rate) })}
            </Text>
          )}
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
      <Modal
        opened={confirming}
        onClose={() => setConfirming(false)}
        title={t('settings.profile_confirm_title')}
        closeOnClickOutside={!update.isPending}
      >
        <Stack gap="md" data-testid="profile-confirm">
          <Text size="sm">{t('settings.profile_confirm_text')}</Text>
          {switchTurnsVisionOff(initial, changes) && (
            <Alert color="orange" variant="light" icon={<IconAlertTriangle size={18} />} data-testid="profile-confirm-vision-off">
              {deploymentVisionOff
                ? t('settings.profile_confirm_vision_off_deployment_off')
                : t('settings.profile_confirm_vision_off')}
            </Alert>
          )}
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={() => setConfirming(false)} disabled={update.isPending}>
              {tc('actions.cancel')}
            </Button>
            <Button
              loading={update.isPending}
              onClick={() => {
                setConfirming(false);
                void save();
              }}
            >
              {t('settings.save')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </form>
  );
}

/**
 * Firm name, legal profile (languages, categories, starter templates), AI vision for scans, MFA
 * policy and monthly AI budget (`/api/admin/settings`).
 */
export function FirmSettingsCard() {
  const { t } = useTranslation('admin');
  const settings = useFirmSettings();
  const money = useMoney();
  return (
    <Card data-testid="firm-settings">
      {settings.isPending || money.pending ? (
        <Stack gap="sm">
          <Skeleton height={36} />
          <Skeleton height={36} />
          <Skeleton height={36} />
        </Stack>
      ) : settings.isError ? (
        <ErrorAlert error={settings.error} title={t('settings.load_error')} onRetry={() => void settings.refetch()} />
      ) : (
        <FirmSettingsForm
          key={[
            settings.data.name,
            String(settings.data.mfa_required),
            String(settings.data.monthly_ai_budget_usd),
            settings.data.legal_profile,
            settings.data.default_content_language,
            String(settings.data.ocr_vision_fallback),
            money.currency,
            String(money.rate),
          ].join('\u0000')}
          initial={settings.data}
          money={money}
        />
      )}
    </Card>
  );
}

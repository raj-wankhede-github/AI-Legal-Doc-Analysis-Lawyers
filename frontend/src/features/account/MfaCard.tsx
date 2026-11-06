import {
  Alert,
  Badge,
  Box,
  Button,
  Card,
  Code,
  CopyButton,
  Group,
  Image,
  Paper,
  PasswordInput,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import {
  IconAlertTriangle,
  IconCheck,
  IconCopy,
  IconDownload,
  IconKey,
  IconLockOpen,
  IconShieldCheck,
  IconShieldLock,
} from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { authKeys, useRegenerateRecoveryCodes } from '../../api/auth';
import { hasErrorCode, saveBlob } from '../../api/client';
import type { Me } from '../../api/types';
import { TOTP_CODE_PATTERN } from '../../auth/codes';
import { CopyTextButton } from '../../components/CopyTextButton';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import {
  groupSecret,
  isBase32Secret,
  isOtpauthUri,
  recoveryCodesText,
  sanitizeRecoveryCodes,
} from './accountUtils';
import { useMfaDisableAction, useMfaEnrolmentConfirm, useMfaEnrolmentStart } from './accountMutations';
import { otpauthQrDataUrl } from './qr';

/** Raised locally when the setup response does not look like a TOTP enrolment. */
class MalformedEnrolmentError extends Error {
  constructor() {
    super('Malformed MFA setup response');
    this.name = 'MalformedEnrolmentError';
  }
}

// ---------------------------------------------------------------------------------------------
// Setup flow (QR + manual key + confirmation code)
// ---------------------------------------------------------------------------------------------

interface Enrolment {
  secret: string;
  /** PNG data URL rendered locally from the provisioning URI; `null` if rendering failed. */
  qrDataUrl: string | null;
}

interface MfaSetupFlowProps {
  enrolment: Enrolment;
  onEnabled: (recoveryCodes: string[]) => void;
  onCancel: () => void;
}

function MfaSetupFlow({ enrolment, onEnabled, onCancel }: MfaSetupFlowProps) {
  const { t, i18n } = useTranslation('account');
  const enable = useMfaEnrolmentConfirm();
  const [code, setCode] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const normalized = code.replace(/\s+/g, '');
  const formatOk = TOTP_CODE_PATTERN.test(normalized);

  const confirm = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    if (!formatOk || enable.isPending) return;
    try {
      // mutateAsync (not mutate callbacks): the result must reach the parent even though the
      // `me` refresh triggered by the hook re-renders the page while the request completes.
      const result = await enable.mutateAsync({ code: normalized });
      const codes = sanitizeRecoveryCodes(result.recovery_codes);
      enable.reset();
      notifySuccess(i18n.t('account:mfa.enabled_success'));
      onEnabled(codes);
    } catch {
      // Shown through `enable.error` (e.g. invalid_mfa_code, too_many_attempts).
    }
  };

  return (
    <Stack gap="md" data-testid="mfa-setup">
      <Title order={4} size="h5">
        {t('mfa.setup_title')}
      </Title>
      <Group align="flex-start" gap="xl" wrap="wrap">
        <Stack gap="xs" align="center">
          <Text size="sm" fw={500} style={{ alignSelf: 'flex-start' }}>
            {t('mfa.step_scan')}
          </Text>
          {enrolment.qrDataUrl ? (
            <Paper withBorder p="xs" radius="md" bg="white">
              <Image
                src={enrolment.qrDataUrl}
                alt={t('mfa.qr_alt')}
                w={200}
                h={200}
                fit="contain"
                data-testid="mfa-qr"
              />
            </Paper>
          ) : (
            <Alert color="orange" variant="light" icon={<IconAlertTriangle size={18} />} maw={260}>
              {t('mfa.qr_failed')}
            </Alert>
          )}
        </Stack>
        <Stack gap="sm" style={{ flex: '1 1 280px', minWidth: 0 }}>
          <Text size="sm">{t('mfa.step_manual')}</Text>
          <Group gap="xs" wrap="nowrap">
            <Code
              fz="sm"
              aria-label={t('mfa.secret_label')}
              data-testid="mfa-secret"
              style={{ letterSpacing: '0.06em', overflowWrap: 'anywhere' }}
            >
              {groupSecret(enrolment.secret)}
            </Code>
            <CopyTextButton value={enrolment.secret} label={t('mfa.copy_secret')} />
          </Group>
          <form onSubmit={(event) => void confirm(event)} noValidate aria-label={t('mfa.setup_title')}>
            <Stack gap="sm">
              <Text size="sm" fw={500}>
                {t('mfa.step_code')}
              </Text>
              <TextInput
                label={t('mfa.code_label')}
                name="totp"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={8}
                maw={220}
                value={code}
                onChange={(event) => setCode(event.currentTarget.value)}
                error={submitted && !formatOk ? t('mfa.code_invalid_format') : undefined}
                styles={{ input: { letterSpacing: '0.2em', fontVariantNumeric: 'tabular-nums' } }}
              />
              <ErrorAlert error={enable.error} />
              <Group gap="sm">
                <Button type="submit" loading={enable.isPending} leftSection={<IconShieldCheck size={16} />}>
                  {t('mfa.confirm')}
                </Button>
                <Button variant="default" onClick={onCancel} disabled={enable.isPending}>
                  {t('mfa.cancel')}
                </Button>
              </Group>
            </Stack>
          </form>
        </Stack>
      </Group>
    </Stack>
  );
}

// ---------------------------------------------------------------------------------------------
// Recovery codes (shown once)
// ---------------------------------------------------------------------------------------------

interface RecoveryCodesPanelProps {
  codes: string[];
  email: string;
  /** A new set that replaced the earlier codes, which no longer work (the panel says so). */
  replaced?: boolean;
  onDone: () => void;
}

function RecoveryCodesPanel({ codes, email, replaced = false, onDone }: RecoveryCodesPanelProps) {
  const { t } = useTranslation('account');
  const { t: tc } = useTranslation();
  const plainList = codes.join('\n');

  const download = (): void => {
    const text = recoveryCodesText(codes, t('mfa.recovery_file_header', { email }), t('mfa.recovery_file_note'));
    saveBlob(new Blob([text], { type: 'text/plain;charset=utf-8' }), t('mfa.recovery_file_name'));
  };

  return (
    <Stack gap="md" data-testid="mfa-recovery-codes">
      <Alert
        color="orange"
        variant="light"
        icon={<IconAlertTriangle size={18} />}
        title={t('mfa.recovery_title')}
        role="alert"
      >
        {replaced && (
          <Text size="sm" fw={600} mb={4} data-testid="mfa-old-codes-invalid">
            {t('mfa.new_codes_replaced')}
          </Text>
        )}
        {t('mfa.recovery_warning')}
      </Alert>
      <SimpleGrid
        cols={{ base: 1, xs: 2 }}
        spacing="xs"
        verticalSpacing="xs"
        role="list"
        aria-label={t('mfa.recovery_list_label')}
        maw={420}
      >
        {codes.map((code) => (
          <Box role="listitem" key={code}>
            <Code fz="md" style={{ letterSpacing: '0.08em' }}>
              {code}
            </Code>
          </Box>
        ))}
      </SimpleGrid>
      <Group gap="sm">
        <CopyButton value={plainList} timeout={2_000}>
          {({ copied, copy }) => (
            <Button
              variant="light"
              color={copied ? 'teal' : undefined}
              leftSection={copied ? <IconCheck size={16} /> : <IconCopy size={16} />}
              onClick={copy}
            >
              {copied ? tc('actions.copied') : t('mfa.recovery_copy')}
            </Button>
          )}
        </CopyButton>
        <Button variant="light" leftSection={<IconDownload size={16} />} onClick={download}>
          {t('mfa.recovery_download')}
        </Button>
        <Button onClick={onDone} leftSection={<IconCheck size={16} />}>
          {t('mfa.recovery_done')}
        </Button>
      </Group>
    </Stack>
  );
}

// ---------------------------------------------------------------------------------------------
// Password + code confirmation (new recovery codes, disable)
// ---------------------------------------------------------------------------------------------

interface PasswordAndCode {
  password: string;
  code: string;
}

interface PasswordAndCodeFormProps {
  me: Me;
  /** Form heading and accessible name. */
  title: string;
  text: string;
  submitLabel: string;
  submitColor?: string;
  pending: boolean;
  error: unknown;
  testId: string;
  onSubmit: (body: PasswordAndCode) => void;
  onCancel: () => void;
}

/** Asks for the password and an authenticator or recovery code (sent trimmed, lower-case, without spaces). */
function PasswordAndCodeForm({
  me,
  title,
  text,
  submitLabel,
  submitColor,
  pending,
  error,
  testId,
  onSubmit,
  onCancel,
}: PasswordAndCodeFormProps) {
  const { t } = useTranslation('account');
  const { t: tc } = useTranslation();
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const trimmedCode = code.trim();
  const missing = password.length === 0 || trimmedCode.length < 6;

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    setSubmitted(true);
    if (missing || pending) return;
    onSubmit({ password, code: trimmedCode.toLowerCase().replace(/\s+/g, '') });
  };

  return (
    <Paper withBorder p="md" radius="md" data-testid={testId}>
      <form onSubmit={submit} noValidate aria-label={title}>
        <Stack gap="sm">
          <Text size="sm" fw={600}>
            {title}
          </Text>
          <Text size="sm" c="dimmed">
            {text}
          </Text>
          <input type="email" name="username" autoComplete="username" value={me.email} readOnly hidden />
          <PasswordInput
            label={t('mfa.disable_password')}
            name="password"
            autoComplete="current-password"
            maxLength={1024}
            value={password}
            onChange={(event) => setPassword(event.currentTarget.value)}
            error={submitted && password.length === 0 ? t('mfa.disable_required') : undefined}
          />
          <TextInput
            label={t('mfa.disable_code')}
            name="mfa-code"
            autoComplete="one-time-code"
            maxLength={32}
            maw={260}
            value={code}
            onChange={(event) => setCode(event.currentTarget.value)}
            error={submitted && trimmedCode.length < 6 ? t('mfa.disable_required') : undefined}
          />
          <ErrorAlert error={error} />
          <Group gap="sm">
            <Button type="submit" color={submitColor} loading={pending}>
              {submitLabel}
            </Button>
            <Button variant="default" disabled={pending} onClick={onCancel}>
              {tc('actions.cancel')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Paper>
  );
}

// ---------------------------------------------------------------------------------------------
// New recovery codes
// ---------------------------------------------------------------------------------------------

interface NewRecoveryCodesFormProps {
  me: Me;
  onCreated: (recoveryCodes: string[]) => void;
  onClose: () => void;
}

function NewRecoveryCodesForm({ me, onCreated, onClose }: NewRecoveryCodesFormProps) {
  const { t, i18n } = useTranslation('account');
  const queryClient = useQueryClient();
  const regenerate = useRegenerateRecoveryCodes();

  const submit = async (body: PasswordAndCode): Promise<void> => {
    try {
      // mutateAsync: the codes go to the card's state at once and do not stay in the mutation cache.
      const result = await regenerate.mutateAsync(body);
      const codes = sanitizeRecoveryCodes(result.recovery_codes);
      regenerate.reset();
      notifySuccess(i18n.t('account:mfa.new_codes_success'));
      onCreated(codes);
    } catch (error) {
      // `me` was stale (two-step verification was turned off elsewhere): show the real state.
      if (hasErrorCode(error, 'mfa_not_enabled')) void queryClient.invalidateQueries({ queryKey: authKeys.me });
    }
  };

  return (
    <PasswordAndCodeForm
      me={me}
      title={t('mfa.new_codes')}
      text={t('mfa.new_codes_text')}
      submitLabel={t('mfa.new_codes_submit')}
      pending={regenerate.isPending}
      error={regenerate.error}
      testId="mfa-new-codes-form"
      onSubmit={(body) => void submit(body)}
      onCancel={() => {
        regenerate.reset();
        onClose();
      }}
    />
  );
}

// ---------------------------------------------------------------------------------------------
// Disable
// ---------------------------------------------------------------------------------------------

function DisableMfaForm({ me, onClose }: { me: Me; onClose: () => void }) {
  const { t, i18n } = useTranslation('account');
  const queryClient = useQueryClient();
  const disable = useMfaDisableAction();

  const submit = async (body: PasswordAndCode): Promise<void> => {
    try {
      await disable.mutateAsync(body);
      disable.reset();
      notifySuccess(i18n.t('account:mfa.disabled_success'));
    } catch (error) {
      // The firm may have started enforcing MFA after `me` was loaded: refresh the policy.
      if (hasErrorCode(error, 'mfa_required_by_firm')) {
        void queryClient.invalidateQueries({ queryKey: authKeys.me });
      }
    }
  };

  return (
    <PasswordAndCodeForm
      me={me}
      title={t('mfa.disable')}
      text={t('mfa.disable_text')}
      submitLabel={t('mfa.disable_submit')}
      submitColor="red"
      pending={disable.isPending}
      error={disable.error}
      testId="mfa-disable-form"
      onSubmit={(body) => void submit(body)}
      onCancel={() => {
        disable.reset();
        onClose();
      }}
    />
  );
}

// ---------------------------------------------------------------------------------------------
// Two-step verification on: new recovery codes, disable
// ---------------------------------------------------------------------------------------------

type OpenForm = 'none' | 'new_codes' | 'disable';

/**
 * The actions of an enabled two-step verification: new recovery codes (also when the firm requires two-step
 * verification) and disabling it (not then). One form is open at a time.
 */
function MfaEnabledSection({ me, onNewCodes }: { me: Me; onNewCodes: (recoveryCodes: string[]) => void }) {
  const { t } = useTranslation('account');
  const [open, setOpen] = useState<OpenForm>('none');
  const close = (): void => setOpen('none');
  const requiredByFirm = me.firm.mfa_required;

  let actions;
  if (open === 'new_codes') {
    actions = <NewRecoveryCodesForm me={me} onCreated={onNewCodes} onClose={close} />;
  } else if (open === 'disable' && !requiredByFirm) {
    actions = <DisableMfaForm me={me} onClose={close} />;
  } else {
    actions = (
      <Group gap="sm">
        <Button variant="light" leftSection={<IconKey size={16} />} onClick={() => setOpen('new_codes')}>
          {t('mfa.new_codes')}
        </Button>
        {!requiredByFirm && (
          <Button
            variant="light"
            color="red"
            leftSection={<IconLockOpen size={16} />}
            onClick={() => setOpen('disable')}
          >
            {t('mfa.disable')}
          </Button>
        )}
      </Group>
    );
  }

  return (
    <Stack gap="md">
      <Text size="sm">{t('mfa.enabled_text')}</Text>
      {actions}
      {requiredByFirm && (
        <Alert color="blue" variant="light" icon={<IconShieldLock size={18} />} data-testid="mfa-required-by-firm">
          {t('mfa.required_by_firm')}
        </Alert>
      )}
    </Stack>
  );
}

// ---------------------------------------------------------------------------------------------
// Card
// ---------------------------------------------------------------------------------------------

type FlowState =
  | { step: 'idle' }
  | { step: 'setup'; enrolment: Enrolment }
  /** `replaced`: a new set made on Account security; the earlier codes no longer work. */
  | { step: 'codes'; codes: string[]; replaced: boolean };

export interface MfaCardProps {
  me: Me;
}

/**
 * Two-step verification: enrolment (setup → QR / manual key → confirm code → recovery codes shown
 * once), a new set of recovery codes (password + code; shown once, the earlier codes stop working)
 * and disabling (password + code). The TOTP secret and recovery codes live only in this component's
 * state; the mutations are reset as soon as their data has been taken over.
 */
export function MfaCard({ me }: MfaCardProps) {
  const { t } = useTranslation('account');
  const queryClient = useQueryClient();
  const setup = useMfaEnrolmentStart();
  const [flow, setFlow] = useState<FlowState>({ step: 'idle' });
  const [setupError, setSetupError] = useState<unknown>(null);
  const [preparing, setPreparing] = useState(false);

  const start = async (): Promise<void> => {
    setSetupError(null);
    setPreparing(true);
    try {
      const data = await setup.mutateAsync();
      setup.reset();
      if (!isBase32Secret(data.secret) || !isOtpauthUri(data.otpauth_uri)) throw new MalformedEnrolmentError();
      const qrDataUrl = await otpauthQrDataUrl(data.otpauth_uri);
      setFlow({ step: 'setup', enrolment: { secret: data.secret, qrDataUrl } });
    } catch (error) {
      setSetupError(error);
      // `me` was stale (enabled elsewhere): refresh so the card shows the real state.
      if (hasErrorCode(error, 'mfa_already_enabled')) void queryClient.invalidateQueries({ queryKey: authKeys.me });
    } finally {
      setPreparing(false);
    }
  };

  const enabled = me.mfa_enabled;
  const statusBadge =
    flow.step === 'codes' || enabled ? (
      <Badge color="teal" variant="light" leftSection={<IconShieldCheck size={12} />} data-testid="mfa-status">
        {t('mfa.status_on')}
      </Badge>
    ) : (
      <Badge color="gray" variant="light" data-testid="mfa-status">
        {t('mfa.status_off')}
      </Badge>
    );

  let body;
  if (flow.step === 'codes') {
    body = (
      <RecoveryCodesPanel
        codes={flow.codes}
        email={me.email}
        replaced={flow.replaced}
        onDone={() => setFlow({ step: 'idle' })}
      />
    );
  } else if (flow.step === 'setup') {
    body = (
      <MfaSetupFlow
        enrolment={flow.enrolment}
        onEnabled={(codes) => setFlow({ step: 'codes', codes, replaced: false })}
        onCancel={() => setFlow({ step: 'idle' })}
      />
    );
  } else if (enabled) {
    body = <MfaEnabledSection me={me} onNewCodes={(codes) => setFlow({ step: 'codes', codes, replaced: true })} />;
  } else {
    body = (
      <Stack gap="md">
        <Text size="sm">{t('mfa.intro')}</Text>
        <ErrorAlert error={setupError} />
        <Group>
          <Button
            onClick={() => void start()}
            loading={preparing}
            leftSection={<IconShieldLock size={16} />}
          >
            {t('mfa.start')}
          </Button>
        </Group>
      </Stack>
    );
  }

  return (
    <Card data-testid="mfa-card">
      <Stack gap="md">
        <Group justify="space-between" wrap="wrap" gap="xs">
          <Group gap="xs" wrap="nowrap">
            <IconShieldLock size={20} aria-hidden="true" />
            <Title order={3} size="h4">
              {t('mfa.title')}
            </Title>
          </Group>
          {statusBadge}
        </Group>
        {body}
      </Stack>
    </Card>
  );
}

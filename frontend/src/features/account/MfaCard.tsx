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
  IconLockOpen,
  IconShieldCheck,
  IconShieldLock,
} from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { authKeys } from '../../api/auth';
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

const RECOVERY_FILE_NAME = 'verdictum-helyreallitasi-kodok.txt';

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
  onDone: () => void;
}

function RecoveryCodesPanel({ codes, email, onDone }: RecoveryCodesPanelProps) {
  const { t } = useTranslation('account');
  const { t: tc } = useTranslation();
  const plainList = codes.join('\n');

  const download = (): void => {
    const text = recoveryCodesText(codes, t('mfa.recovery_file_header', { email }), t('mfa.recovery_file_note'));
    saveBlob(new Blob([text], { type: 'text/plain;charset=utf-8' }), RECOVERY_FILE_NAME);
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
// Disable
// ---------------------------------------------------------------------------------------------

function DisableMfaSection({ me }: { me: Me }) {
  const { t, i18n } = useTranslation('account');
  const { t: tc } = useTranslation();
  const queryClient = useQueryClient();
  const disable = useMfaDisableAction();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [submitted, setSubmitted] = useState(false);

  if (me.firm.mfa_required) {
    return (
      <Alert color="blue" variant="light" icon={<IconShieldLock size={18} />} data-testid="mfa-required-by-firm">
        {t('mfa.required_by_firm')}
      </Alert>
    );
  }

  const trimmedCode = code.trim();
  const missing = password.length === 0 || trimmedCode.length < 6;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    if (missing || disable.isPending) return;
    try {
      await disable.mutateAsync({ password, code: trimmedCode.toLowerCase().replace(/\s+/g, '') });
      disable.reset();
      notifySuccess(i18n.t('account:mfa.disabled_success'));
    } catch (error) {
      // The firm may have started enforcing MFA after `me` was loaded: refresh the policy.
      if (hasErrorCode(error, 'mfa_required_by_firm')) {
        void queryClient.invalidateQueries({ queryKey: authKeys.me });
      }
    }
  };

  if (!open) {
    return (
      <Group>
        <Button variant="light" color="red" leftSection={<IconLockOpen size={16} />} onClick={() => setOpen(true)}>
          {t('mfa.disable')}
        </Button>
      </Group>
    );
  }

  return (
    <Paper withBorder p="md" radius="md">
      <form onSubmit={(event) => void submit(event)} noValidate aria-label={t('mfa.disable')}>
        <Stack gap="sm">
          <Text size="sm" fw={600}>
            {t('mfa.disable')}
          </Text>
          <Text size="sm" c="dimmed">
            {t('mfa.disable_text')}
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
          <ErrorAlert error={disable.error} />
          <Group gap="sm">
            <Button type="submit" color="red" loading={disable.isPending}>
              {t('mfa.disable_submit')}
            </Button>
            <Button
              variant="default"
              disabled={disable.isPending}
              onClick={() => {
                setOpen(false);
                setPassword('');
                setCode('');
                setSubmitted(false);
                disable.reset();
              }}
            >
              {tc('actions.cancel')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Paper>
  );
}

// ---------------------------------------------------------------------------------------------
// Card
// ---------------------------------------------------------------------------------------------

type FlowState = { step: 'idle' } | { step: 'setup'; enrolment: Enrolment } | { step: 'codes'; codes: string[] };

export interface MfaCardProps {
  me: Me;
}

/**
 * Two-step verification: enrolment (setup → QR / manual key → confirm code → recovery codes shown
 * once) and disabling (password + code). The TOTP secret and recovery codes live only in this
 * component's state; the mutations are reset as soon as their data has been taken over.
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
    body = <RecoveryCodesPanel codes={flow.codes} email={me.email} onDone={() => setFlow({ step: 'idle' })} />;
  } else if (flow.step === 'setup') {
    body = (
      <MfaSetupFlow
        enrolment={flow.enrolment}
        onEnabled={(codes) => setFlow({ step: 'codes', codes })}
        onCancel={() => setFlow({ step: 'idle' })}
      />
    );
  } else if (enabled) {
    body = (
      <Stack gap="md">
        <Text size="sm">{t('mfa.enabled_text')}</Text>
        <DisableMfaSection me={me} />
      </Stack>
    );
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

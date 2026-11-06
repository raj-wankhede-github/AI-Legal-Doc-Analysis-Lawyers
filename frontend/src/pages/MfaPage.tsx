import { Alert, Anchor, Box, Button, Center, Group, Paper, PinInput, Stack, Text, TextInput, ThemeIcon, Title } from '@mantine/core';
import { IconAlertCircle, IconShieldLock } from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useNavigate, useSearchParams } from 'react-router';
import { returnPathOwner, signedOutHere, useLogout, useVerifyMfa } from '../api/auth';
import { isApiError } from '../api/client';
import { normalizeRecoveryCode, RECOVERY_CODE_PATTERN, TOTP_CODE_PATTERN } from '../auth/codes';
import { useAuth } from '../auth/context';
import { loginPath, returnPathFor, safeNextPath } from '../auth/redirect';
import { ErrorAlert } from '../components/ErrorAlert';
import { LanguageSwitch } from '../components/LanguageSwitch';
import { LoadingState } from '../components/LoadingState';
import { useNotifyError } from '../components/notify';
import { useDocumentTitle } from '../components/useDocumentTitle';
import { Wordmark } from '../components/Wordmark';

type Mode = 'totp' | 'recovery';

/** Errors that mean "the code was wrong", as opposed to lockouts or server failures. */
const SESSION_CODES = new Set(['not_authenticated', 'session_expired', 'too_many_attempts', 'rate_limited']);

function isWrongCodeError(error: unknown): boolean {
  return isApiError(error) && (error.status === 400 || error.status === 401 || error.status === 422) && !SESSION_CODES.has(error.code);
}

/** Second sign-in step: TOTP code (or a single-use recovery code) for MFA-enabled accounts. */
export default function MfaPage() {
  const { t } = useTranslation('auth');
  const { me, status } = useAuth();
  const [searchParams] = useSearchParams();
  const next = safeNextPath(searchParams.get('next'));
  const queryClient = useQueryClient();
  // `next` is the page of the account this tab showed before: when another tab added an account and this tab
  // followed it here, that account goes to the dashboard instead of a page of the previous one.
  const nextFor = (userId: string | null | undefined): string => returnPathFor(next, userId, returnPathOwner(queryClient));
  const navigate = useNavigate();
  const verify = useVerifyMfa();
  const logout = useLogout();
  const notifyError = useNotifyError();
  const [mode, setMode] = useState<Mode>('totp');
  const [code, setCode] = useState('');
  const [recoveryCode, setRecoveryCode] = useState('');
  const [localError, setLocalError] = useState<string | null>(null);
  useDocumentTitle(t('mfa.title'));

  if (status === 'loading') return <LoadingState fullScreen />;
  // Cancelled here with nobody left (`signedOutHere`): the sign-in page without a return path, as after Sign out.
  if (status === 'anonymous') return <Navigate to={loginPath(signedOutHere(queryClient) ? null : next)} replace />;
  if ((status === 'authenticated' || status === 'enrollment_required') && !verify.isPending && !logout.isPending) {
    return <Navigate to={nextFor(me?.id)} replace />;
  }

  const submitCode = (value: string): void => {
    if (verify.isPending) return;
    setLocalError(null);
    verify.mutate(
      { code: value },
      {
        onSuccess: (data) => void navigate(nextFor(data.user.id), { replace: true }),
        onError: () => {
          setCode('');
          setRecoveryCode('');
        },
      },
    );
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (mode === 'totp') {
      if (!TOTP_CODE_PATTERN.test(code)) {
        setLocalError(t('mfa.code_incomplete'));
        return;
      }
      submitCode(code);
      return;
    }
    const normalized = normalizeRecoveryCode(recoveryCode);
    if (!RECOVERY_CODE_PATTERN.test(normalized)) {
      setLocalError(t('mfa.recovery_invalid_format'));
      return;
    }
    submitCode(normalized);
  };

  const switchMode = (): void => {
    setMode(mode === 'totp' ? 'recovery' : 'totp');
    setLocalError(null);
    setCode('');
    setRecoveryCode('');
    verify.reset();
  };

  // Cancelling while adding another account hands the browser back to the account signed in before
  // (the server makes it the active one again): back to the application, not to the sign-in page.
  const cancel = (): void => {
    if (logout.isPending) return;
    logout.mutate(undefined, {
      onSuccess: ({ next: takenOverBy }) => void navigate(takenOverBy ? '/' : '/login', { replace: true }),
      onError: (error) => notifyError(error, t('logout_failed')),
    });
  };

  const serverError = verify.error;

  return (
    <Center mih="100vh" p="md" style={{ position: 'relative' }}>
      <Box style={{ position: 'absolute', top: 20, right: 24 }}>
        <LanguageSwitch />
      </Box>
      <Stack w="100%" maw={440} gap="lg">
        <Wordmark size="md" />
        <Paper withBorder shadow="sm" radius="lg" p={{ base: 'lg', sm: 32 }}>
          <form onSubmit={handleSubmit} noValidate aria-labelledby="mfa-title">
            <Stack gap="lg">
              <Group gap="md" wrap="nowrap" align="flex-start">
                <ThemeIcon size={44} radius="md" variant="light" color="navy" aria-hidden="true">
                  <IconShieldLock size={24} />
                </ThemeIcon>
                <Stack gap={4}>
                  <Title order={2} id="mfa-title">
                    {t('mfa.title')}
                  </Title>
                  <Text size="sm" c="dimmed">
                    {mode === 'totp' ? t('mfa.subtitle') : t('mfa.recovery_subtitle')}
                  </Text>
                </Stack>
              </Group>

              {serverError &&
                (isWrongCodeError(serverError) ? (
                  <Alert color="red" variant="light" icon={<IconAlertCircle size={18} />} role="alert">
                    {t('mfa.invalid_code')}
                  </Alert>
                ) : (
                  <ErrorAlert error={serverError} />
                ))}
              {localError && (
                <Text size="sm" c="red" role="alert">
                  {localError}
                </Text>
              )}

              {mode === 'totp' ? (
                <Stack gap={6} align="center">
                  <Text size="sm" fw={500} id="mfa-code-label" style={{ alignSelf: 'flex-start' }}>
                    {t('mfa.code_label')}
                  </Text>
                  <PinInput
                    length={6}
                    type="number"
                    inputMode="numeric"
                    oneTimeCode
                    autoFocus
                    size="lg"
                    value={code}
                    onChange={setCode}
                    onComplete={submitCode}
                    disabled={verify.isPending}
                    error={!!serverError || !!localError}
                    ariaLabel={t('mfa.code_label')}
                  />
                </Stack>
              ) : (
                <TextInput
                  label={t('mfa.recovery_label')}
                  placeholder="xxxx-xxxx"
                  name="recovery-code"
                  autoComplete="one-time-code"
                  autoCapitalize="none"
                  spellCheck={false}
                  autoFocus
                  maxLength={20}
                  value={recoveryCode}
                  onChange={(event) => setRecoveryCode(event.currentTarget.value)}
                  size="md"
                />
              )}

              <Button type="submit" size="md" fullWidth loading={verify.isPending}>
                {t('mfa.submit')}
              </Button>

              <Group justify="space-between" gap="xs">
                <Anchor component="button" type="button" size="sm" onClick={switchMode}>
                  {mode === 'totp' ? t('mfa.use_recovery') : t('mfa.use_totp')}
                </Anchor>
                <Anchor component="button" type="button" size="sm" c="dimmed" onClick={cancel}>
                  {t('mfa.cancel')}
                </Anchor>
              </Group>
            </Stack>
          </form>
        </Paper>
      </Stack>
    </Center>
  );
}

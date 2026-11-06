import {
  Box,
  Button,
  Center,
  Group,
  List,
  Paper,
  PasswordInput,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  ThemeIcon,
  Title,
} from '@mantine/core';
import { IconCircleCheck, IconCircleDashed, IconMailOff } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams } from 'react-router';
import { useAcceptInvitation, useInvitation } from '../api/auth';
import { hasErrorCode } from '../api/client';
import { allChecksPass, checkPassword, PASSWORD_MAX_LENGTH } from '../auth/passwordPolicy';
import { ErrorAlert } from '../components/ErrorAlert';
import { LanguageSwitch } from '../components/LanguageSwitch';
import { LoadingState } from '../components/LoadingState';
import { StatusPage } from '../components/StatusPage';
import { useDocumentTitle } from '../components/useDocumentTitle';
import { Wordmark } from '../components/Wordmark';
import { currentLanguage } from '../i18n';
import { useFormatters } from '../i18n/format';

/** Invitation tokens are URL-safe base64 (`secrets.token_urlsafe`); anything else is rejected locally. */
const TOKEN_PATTERN = /^[A-Za-z0-9_-]{16,512}$/;
const MAX_NAME_LENGTH = 200;

function PolicyItem({ ok, label }: { ok: boolean; label: string }) {
  return (
    <List.Item
      icon={
        <ThemeIcon size={18} radius="xl" variant="light" color={ok ? 'teal' : 'gray'} aria-hidden="true">
          {ok ? <IconCircleCheck size={13} /> : <IconCircleDashed size={13} />}
        </ThemeIcon>
      }
      data-ok={ok}
    >
      <Text size="sm" c={ok ? undefined : 'dimmed'}>
        {label}
      </Text>
    </List.Item>
  );
}

/** Public page where an invited user sets their name and password (spec §5 invitations). */
export default function InviteAcceptPage() {
  const { t } = useTranslation('auth');
  const { t: tc } = useTranslation('common');
  const format = useFormatters();
  const { token = '' } = useParams();
  const tokenValid = TOKEN_PATTERN.test(token);
  const accept = useAcceptInvitation(token);
  // Never looked up again once it is being accepted: a used invitation answers 404 (see useAcceptInvitation).
  const invitation = useInvitation(tokenValid ? token : undefined, {
    enabled: !(accept.isPending || accept.isSuccess),
  });
  const navigate = useNavigate();
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [submitted, setSubmitted] = useState(false);

  const invalid = !tokenValid || (invitation.isError && hasErrorCode(invitation.error, 'not_found', 'conflict', 'bad_request', 'validation_error'));
  // The invalid-invitation screen (a StatusPage) names itself.
  useDocumentTitle(invalid ? null : t('invite.title'));

  if (invalid) {
    return (
      <StatusPage
        fullScreen
        icon={<IconMailOff size={32} />}
        color="orange"
        title={t('invite.invalid_title')}
        description={t('invite.invalid_text')}
        actions={
          <Button component={Link} to="/login" variant="light">
            {t('invite.to_login')}
          </Button>
        }
      />
    );
  }
  if (invitation.isPending) return <LoadingState fullScreen />;

  const info = invitation.data;
  const checks = checkPassword(password, confirmation, info?.email);
  const nameMissing = fullName.trim().length === 0;

  const handleSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    setSubmitted(true);
    if (nameMissing || !allChecksPass(checks) || accept.isPending) return;
    accept.mutate(
      // The new account keeps the language used on this page (English unless Magyar was picked).
      { full_name: fullName.trim(), password, locale: currentLanguage() },
      { onSuccess: () => void navigate('/', { replace: true }) },
    );
  };

  return (
    <Center mih="100vh" p="md" style={{ position: 'relative' }}>
      <Box style={{ position: 'absolute', top: 20, right: 24 }}>
        <LanguageSwitch />
      </Box>
      <Stack w="100%" maw={520} gap="lg" py="xl">
        <Wordmark size="md" />
        <Paper withBorder shadow="sm" radius="lg" p={{ base: 'lg', sm: 32 }}>
          <Stack gap="lg">
            <Stack gap={4}>
              <Title order={2} id="invite-title">
                {t('invite.title')}
              </Title>
              {info && (
                <Text size="sm" c="dimmed">
                  {t('invite.subtitle', { firm: info.firm_name })}
                </Text>
              )}
            </Stack>

            <ErrorAlert error={invitation.isError ? invitation.error : null} onRetry={() => void invitation.refetch()} />

            {info && (
              <Paper withBorder radius="md" p="md" bg="var(--mantine-color-default-hover)">
                <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="sm" verticalSpacing="xs">
                  <Stack gap={0}>
                    <Text size="xs" c="dimmed">
                      {t('invite.firm')}
                    </Text>
                    <Text size="sm" fw={600}>
                      {info.firm_name}
                    </Text>
                  </Stack>
                  <Stack gap={0}>
                    <Text size="xs" c="dimmed">
                      {t('invite.email')}
                    </Text>
                    <Text size="sm" fw={600} style={{ overflowWrap: 'anywhere' }}>
                      {info.email}
                    </Text>
                  </Stack>
                  <Stack gap={0}>
                    <Text size="xs" c="dimmed">
                      {t('invite.role')}
                    </Text>
                    <Text size="sm" fw={600}>
                      {tc(`roles.${info.role}`)}
                    </Text>
                  </Stack>
                  <Stack gap={0}>
                    <Text size="xs" c="dimmed">
                      {t('invite.expires')}
                    </Text>
                    <Text size="sm" fw={600}>
                      {format.dateTime(info.expires_at)}
                    </Text>
                  </Stack>
                </SimpleGrid>
              </Paper>
            )}

            {info && (
              <form onSubmit={handleSubmit} noValidate aria-labelledby="invite-title">
                <Stack gap="md">
                  <ErrorAlert error={accept.error} />
                  {/* Hidden username field helps password managers store the right account. */}
                  <input type="email" name="username" autoComplete="username" value={info.email} readOnly hidden />
                  <TextInput
                    label={t('invite.full_name')}
                    placeholder={t('invite.full_name_placeholder')}
                    name="name"
                    autoComplete="name"
                    required
                    maxLength={MAX_NAME_LENGTH}
                    value={fullName}
                    onChange={(event) => setFullName(event.currentTarget.value)}
                    error={submitted && nameMissing ? t('invite.full_name_required') : undefined}
                    size="md"
                  />
                  <PasswordInput
                    label={t('invite.password')}
                    name="new-password"
                    autoComplete="new-password"
                    required
                    maxLength={PASSWORD_MAX_LENGTH * 2}
                    value={password}
                    onChange={(event) => setPassword(event.currentTarget.value)}
                    error={submitted && !(checks.minLength && checks.maxLength && checks.notEmail) ? t('invite.policy_not_met') : undefined}
                    size="md"
                  />
                  <PasswordInput
                    label={t('invite.password_confirm')}
                    name="confirm-password"
                    autoComplete="new-password"
                    required
                    maxLength={PASSWORD_MAX_LENGTH * 2}
                    value={confirmation}
                    onChange={(event) => setConfirmation(event.currentTarget.value)}
                    error={submitted && !checks.match ? t('invite.policy_match') : undefined}
                    size="md"
                  />
                  <Stack gap={6} aria-live="polite">
                    <Text size="sm" fw={600}>
                      {t('invite.policy_title')}
                    </Text>
                    <List spacing={4} center data-testid="password-policy">
                      <PolicyItem ok={checks.minLength} label={t('invite.policy_min_length')} />
                      <PolicyItem ok={checks.maxLength && password.length > 0} label={t('invite.policy_max_length')} />
                      <PolicyItem ok={checks.notEmail && password.length > 0} label={t('invite.policy_not_email')} />
                      <PolicyItem ok={checks.match} label={t('invite.policy_match')} />
                    </List>
                    <Text size="xs" c="dimmed">
                      {t('invite.policy_hint')}
                    </Text>
                  </Stack>
                  <Group>
                    <Button type="submit" size="md" fullWidth loading={accept.isPending}>
                      {t('invite.submit')}
                    </Button>
                  </Group>
                </Stack>
              </form>
            )}
          </Stack>
        </Paper>
      </Stack>
    </Center>
  );
}

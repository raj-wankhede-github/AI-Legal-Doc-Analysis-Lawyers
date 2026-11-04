import {
  Anchor,
  Avatar,
  Box,
  Button,
  Center,
  Divider,
  Group,
  Paper,
  PasswordInput,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  ThemeIcon,
  Title,
  UnstyledButton,
} from '@mantine/core';
import {
  IconChevronRight,
  IconFileCheck,
  IconLock,
  IconQuote,
  IconShieldCheck,
  IconShieldLock,
  type Icon,
} from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useMatch, useNavigate, useSearchParams } from 'react-router';
import { lastShownUser, useAccounts, useLogin, useSwitchAccount } from '../api/auth';
import type { BrowserAccount } from '../api/types';
import { useAuth } from '../auth/context';
import { ADD_ACCOUNT_PATH, mfaPath, returnPathFor, safeNextPath } from '../auth/redirect';
import { ErrorAlert } from '../components/ErrorAlert';
import { LanguageSwitch } from '../components/LanguageSwitch';
import { LoadingState } from '../components/LoadingState';
import { useDocumentTitle } from '../components/useDocumentTitle';
import { Wordmark } from '../components/Wordmark';
import { BRAND_NAVY } from '../theme';

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const MAX_EMAIL_LENGTH = 254;

interface FieldErrors {
  email?: string;
  password?: string;
}

function ValueProp({ icon: ValueIcon, title, text }: { icon: Icon; title: string; text: string }) {
  return (
    <Group align="flex-start" gap="md" wrap="nowrap">
      <ThemeIcon size={42} radius="md" variant="light" color="gold" aria-hidden="true">
        <ValueIcon size={22} stroke={1.6} />
      </ThemeIcon>
      <Stack gap={4}>
        <Text fw={600} c="white">
          {title}
        </Text>
        <Text size="sm" c="rgba(255, 255, 255, 0.72)" lh={1.55}>
          {text}
        </Text>
      </Stack>
    </Group>
  );
}

/** One account still signed in to this browser, offered on the sign-in page ("Continue as"). */
function ContinueAsItem({
  account,
  disabled,
  onSelect,
}: {
  account: BrowserAccount;
  disabled: boolean;
  onSelect: (account: BrowserAccount) => void;
}) {
  return (
    <UnstyledButton
      onClick={() => onSelect(account)}
      disabled={disabled}
      data-testid="continue-as-item"
      p="xs"
      style={{ borderRadius: 'var(--mantine-radius-md)', border: '1px solid var(--mantine-color-default-border)' }}
    >
      <Group gap="sm" wrap="nowrap">
        <Avatar name={account.full_name} color="initials" radius="xl" size={34} />
        <Stack gap={0} style={{ flex: 1, minWidth: 0 }}>
          <Text size="sm" fw={600} truncate="end">
            {account.full_name}
          </Text>
          <Text size="xs" c="dimmed" truncate="end">
            {account.email} · {account.firm.name}
          </Text>
        </Stack>
        <IconChevronRight size={16} aria-hidden="true" />
      </Group>
    </UnstyledButton>
  );
}

/**
 * Public sign-in page (no self-registration: accounts come from firm invitations). Signed out, it offers the
 * accounts still signed in to this browser ("Continue as"). At `/login/add` while signed in it adds another
 * account: the current one stays signed in in the background (signed out, `/login/add` is the normal page).
 */
export default function LoginPage() {
  const { t } = useTranslation('auth');
  const { me, status } = useAuth();
  const [searchParams] = useSearchParams();
  const next = safeNextPath(searchParams.get('next'));
  const queryClient = useQueryClient();
  // `next` is the page of the account this tab showed before; another account goes to the dashboard instead.
  const nextFor = (userId: string | null | undefined): string => returnPathFor(next, userId, lastShownUser(queryClient));
  const navigate = useNavigate();
  const login = useLogin();
  const switchAccount = useSwitchAccount();
  const accounts = useAccounts();
  const addRoute = useMatch(ADD_ACCOUNT_PATH) !== null;
  const signedIn = status === 'authenticated' || status === 'enrollment_required';
  const addMode = addRoute && signedIn && !!me;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  useDocumentTitle(addMode ? t('login.add_title') : t('login.title'));

  if (status === 'loading') return <LoadingState fullScreen />;
  if (status === 'mfa_pending') return <Navigate to={mfaPath(next)} replace />;
  if (signedIn && !addMode && !login.isPending && !switchAccount.isPending) {
    return <Navigate to={nextFor(me?.id)} replace />;
  }

  // Signed out: the accounts still signed in to this browser (the active one is gone), one click away.
  const continueAs = addMode ? [] : (accounts.data?.accounts ?? []).filter((account) => !account.mfa_pending);
  const continueWith = (account: BrowserAccount): void => {
    if (switchAccount.isPending) return;
    switchAccount.mutate(account.session_id, {
      onSuccess: (data) => void navigate(nextFor(data.user.id), { replace: true }),
    });
  };

  const validate = (): FieldErrors => {
    const errors: FieldErrors = {};
    const trimmed = email.trim();
    if (!trimmed) errors.email = t('login.email_required');
    else if (trimmed.length > MAX_EMAIL_LENGTH || !EMAIL_PATTERN.test(trimmed)) errors.email = t('login.email_invalid');
    if (!password) errors.password = t('login.password_required');
    return errors;
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (login.isPending) return;
    const errors = validate();
    setFieldErrors(errors);
    if (errors.email || errors.password) return;
    login.mutate(
      addMode ? { email: email.trim(), password, add_account: true } : { email: email.trim(), password },
      {
        onSuccess: (data) => {
          setPassword('');
          void navigate(data.mfa_required ? mfaPath(next) : nextFor(data.user?.id), { replace: true });
        },
        onError: () => setPassword(''),
      },
    );
  };

  return (
    <SimpleGrid cols={{ base: 1, md: 2 }} spacing={0} mih="100vh">
      <Box
        visibleFrom="md"
        p={56}
        style={{
          background: `linear-gradient(160deg, ${BRAND_NAVY} 0%, #14203a 60%, #0d172b 100%)`,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
        }}
      >
        <Wordmark inverted size="lg" />
        <Stack gap={40} maw={520}>
          <Title order={1} c="white" fz={34} lh={1.25} fw={650}>
            {t('brand.tagline')}
          </Title>
          <Stack gap="xl">
            <ValueProp icon={IconQuote} title={t('brand.value_sources_title')} text={t('brand.value_sources_text')} />
            <ValueProp
              icon={IconFileCheck}
              title={t('brand.value_templates_title')}
              text={t('brand.value_templates_text')}
            />
            <ValueProp
              icon={IconShieldLock}
              title={t('brand.value_security_title')}
              text={t('brand.value_security_text')}
            />
          </Stack>
        </Stack>
        <Group gap="xs" wrap="nowrap">
          <IconShieldCheck size={16} color="var(--vd-brand-gold)" aria-hidden="true" />
          <Text size="sm" c="rgba(255, 255, 255, 0.65)">
            {t('brand.human_review')}
          </Text>
        </Group>
      </Box>

      <Center p={{ base: 'md', sm: 'xl' }} style={{ position: 'relative' }}>
        <Box style={{ position: 'absolute', top: 20, right: 24 }}>
          <LanguageSwitch />
        </Box>
        <Stack w="100%" maw={420} gap="lg" py="xl">
          <Box hiddenFrom="md">
            <Wordmark size="md" />
            <Text size="sm" c="dimmed" mt="xs">
              {t('brand.tagline')}
            </Text>
          </Box>
          <Paper withBorder shadow="sm" radius="lg" p={{ base: 'lg', sm: 32 }}>
            <Stack gap="lg">
              <Stack gap={4}>
                <Title order={2} id="login-title">
                  {addMode ? t('login.add_title') : t('login.title')}
                </Title>
                <Text c="dimmed" size="sm">
                  {addMode && me ? t('login.add_subtitle', { name: me.full_name }) : t('login.subtitle')}
                </Text>
              </Stack>
              {continueAs.length > 0 && (
                <Stack gap="xs" role="group" aria-labelledby="login-continue-as">
                  <Text size="sm" fw={600} id="login-continue-as">
                    {t('login.continue_as')}
                  </Text>
                  <ErrorAlert error={switchAccount.error} />
                  {continueAs.map((account) => (
                    <ContinueAsItem
                      key={account.session_id}
                      account={account}
                      disabled={switchAccount.isPending}
                      onSelect={continueWith}
                    />
                  ))}
                  <Divider label={t('login.other_account')} labelPosition="center" mt="xs" />
                </Stack>
              )}
              <form onSubmit={handleSubmit} noValidate aria-labelledby="login-title">
                <Stack gap="md">
                  <ErrorAlert error={login.error} />
                  <TextInput
                    label={t('login.email')}
                    placeholder={t('login.email_placeholder')}
                    type="email"
                    name="email"
                    autoComplete="username"
                    inputMode="email"
                    autoCapitalize="none"
                    spellCheck={false}
                    autoFocus
                    required
                    maxLength={MAX_EMAIL_LENGTH}
                    value={email}
                    onChange={(event) => setEmail(event.currentTarget.value)}
                    error={fieldErrors.email}
                    size="md"
                  />
                  <PasswordInput
                    label={t('login.password')}
                    name="password"
                    autoComplete="current-password"
                    required
                    maxLength={1024}
                    value={password}
                    onChange={(event) => setPassword(event.currentTarget.value)}
                    error={fieldErrors.password}
                    size="md"
                  />
                  <Button type="submit" size="md" fullWidth loading={login.isPending} mt="xs">
                    {t('login.submit')}
                  </Button>
                </Stack>
              </form>
              {addMode ? (
                <Anchor component={Link} to="/" size="sm" ta="center">
                  {t('login.add_cancel')}
                </Anchor>
              ) : (
                <Text size="xs" c="dimmed" ta="center">
                  {t('login.no_registration')}
                </Text>
              )}
            </Stack>
          </Paper>
          <Group gap={6} justify="center">
            <IconLock size={14} aria-hidden="true" color="var(--mantine-color-dimmed)" />
            <Text size="xs" c="dimmed">
              {t('login.secure_connection')}
            </Text>
          </Group>
        </Stack>
      </Center>
    </SimpleGrid>
  );
}

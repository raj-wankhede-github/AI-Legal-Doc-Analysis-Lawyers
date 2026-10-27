import {
  Box,
  Button,
  Center,
  Group,
  Paper,
  PasswordInput,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  ThemeIcon,
  Title,
} from '@mantine/core';
import {
  IconFileCheck,
  IconLock,
  IconQuote,
  IconShieldCheck,
  IconShieldLock,
  type Icon,
} from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useNavigate, useSearchParams } from 'react-router';
import { useLogin } from '../api/auth';
import { useAuth } from '../auth/context';
import { mfaPath, safeNextPath } from '../auth/redirect';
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

/** Public sign-in page (no self-registration: accounts come from firm invitations). */
export default function LoginPage() {
  const { t } = useTranslation('auth');
  const { status } = useAuth();
  const [searchParams] = useSearchParams();
  const next = safeNextPath(searchParams.get('next'));
  const navigate = useNavigate();
  const login = useLogin();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  useDocumentTitle(t('login.title'));

  if (status === 'loading') return <LoadingState fullScreen />;
  if (status === 'mfa_pending') return <Navigate to={mfaPath(next)} replace />;
  if ((status === 'authenticated' || status === 'enrollment_required') && !login.isPending) {
    return <Navigate to={next} replace />;
  }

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
      { email: email.trim(), password },
      {
        onSuccess: (data) => {
          setPassword('');
          void navigate(data.mfa_required ? mfaPath(next) : next, { replace: true });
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
                  {t('login.title')}
                </Title>
                <Text c="dimmed" size="sm">
                  {t('login.subtitle')}
                </Text>
              </Stack>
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
              <Text size="xs" c="dimmed" ta="center">
                {t('login.no_registration')}
              </Text>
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

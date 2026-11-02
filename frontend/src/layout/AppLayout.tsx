import {
  ActionIcon,
  AppShell,
  Avatar,
  Badge,
  Box,
  Burger,
  Container,
  Divider,
  Group,
  Menu,
  NavLink,
  ScrollArea,
  Stack,
  Text,
  Tooltip,
  UnstyledButton,
  useComputedColorScheme,
  useMantineColorScheme,
} from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import {
  IconBriefcase,
  IconChartBar,
  IconChevronDown,
  IconClipboardList,
  IconLayoutDashboard,
  IconListCheck,
  IconLogout,
  IconMoon,
  IconSettings,
  IconShieldCheck,
  IconShieldLock,
  IconSun,
  IconTemplate,
  IconUsers,
  type Icon,
} from '@tabler/icons-react';
import { lazy, Suspense } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Outlet, useMatch, useNavigate } from 'react-router';
import { useLogout, useMeta } from '../api/auth';
import type { Me } from '../api/types';
import { useAuth } from '../auth/context';
import { LanguageSwitch } from '../components/LanguageSwitch';
import { LoadingState } from '../components/LoadingState';
import { notifySuccess, useNotifyError } from '../components/notify';
import { Wordmark } from '../components/Wordmark';

/**
 * Firm administrators only, so the admin code it needs stays out of everyone else's first download.
 * The notice is a hint: if its chunk fails to load, it is left out instead of taking the page down.
 */
const AdminBudgetNotice = lazy(() =>
  import('../features/admin/AdminBudgetNotice').then(
    (module) => ({ default: module.AdminBudgetNotice }),
    () => ({ default: () => null }),
  ),
);

interface NavItemProps {
  to: string;
  label: string;
  icon: Icon;
  /** Match the path exactly (used for the dashboard `/`). */
  end?: boolean;
  onNavigate?: () => void;
}

function NavItem({ to, label, icon: ItemIcon, end = false, onNavigate }: NavItemProps) {
  const match = useMatch({ path: to, end });
  return (
    <NavLink
      component={Link}
      to={to}
      label={label}
      active={match !== null}
      leftSection={<ItemIcon size={18} stroke={1.6} aria-hidden="true" />}
      onClick={onNavigate}
      aria-current={match ? 'page' : undefined}
      variant="light"
      style={{ borderRadius: 'var(--mantine-radius-md)' }}
      mb={2}
    />
  );
}

/** The colour scheme switch: the label and icon name the scheme it switches to. */
function useColorSchemeSwitch() {
  const { t } = useTranslation();
  const { setColorScheme } = useMantineColorScheme();
  const computed = useComputedColorScheme('light', { getInitialValueInEffect: true });
  const dark = computed === 'dark';
  return {
    label: dark ? t('nav.light_mode') : t('nav.dark_mode'),
    Icon: dark ? IconSun : IconMoon,
    toggle: () => setColorScheme(dark ? 'light' : 'dark'),
  };
}

function ColorSchemeToggle() {
  const { label, Icon, toggle } = useColorSchemeSwitch();
  return (
    <Tooltip label={label}>
      <ActionIcon variant="subtle" color="gray" size="lg" aria-label={label} onClick={toggle}>
        <Icon size={18} />
      </ActionIcon>
    </Tooltip>
  );
}

/**
 * Signs out. The confirmation appears only once the server has ended the session. When that fails
 * the user stays signed in and on this page, and is told so: on a shared computer a false "signed
 * out" would leave the session open for the next person.
 */
function useSignOut() {
  const { t } = useTranslation();
  const logout = useLogout();
  const navigate = useNavigate();
  const notifyError = useNotifyError();
  const signOut = (): void => {
    logout.mutate(undefined, {
      onSuccess: () => {
        notifySuccess(t('auth:logged_out'));
        void navigate('/login', { replace: true });
      },
      onError: (error) => notifyError(error, t('auth:logout_failed')),
    });
  };
  return { signOut, pending: logout.isPending };
}

function UserMenu({ me }: { me: Me }) {
  const { t } = useTranslation();
  const { signOut, pending } = useSignOut();

  return (
    <Menu position="bottom-end" width={260} withinPortal shadow="md">
      <Menu.Target>
        <UnstyledButton aria-label={t('nav.user_menu')} data-testid="user-menu">
          <Group gap="xs" wrap="nowrap">
            <Avatar name={me.full_name} color="initials" radius="xl" size={34} />
            <Stack gap={0} visibleFrom="md" style={{ maxWidth: 200 }}>
              <Text size="sm" fw={600} truncate="end">
                {me.full_name}
              </Text>
              <Text size="xs" c="dimmed" truncate="end">
                {me.firm.name}
              </Text>
            </Stack>
            {/* Phones show the avatar alone, so every header control fits (see AppLayout). */}
            <Box visibleFrom="xs" lh={0}>
              <IconChevronDown size={14} aria-hidden="true" />
            </Box>
          </Group>
        </UnstyledButton>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>
          <Text size="xs" truncate="end">
            {me.email}
          </Text>
          <Text size="xs" c="dimmed">
            {t(`roles.${me.role}`)} · {me.firm.name}
          </Text>
        </Menu.Label>
        <Menu.Divider />
        <Menu.Item component={Link} to="/account/security" leftSection={<IconShieldLock size={16} />}>
          {t('nav.account_security')}
        </Menu.Item>
        <Menu.Item color="red" leftSection={<IconLogout size={16} />} onClick={signOut} disabled={pending}>
          {t('nav.logout')}
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  );
}

/** The demo-mode badge; gold shade 8 keeps the white label at 5.1:1 (shade 7 gave 3.7:1). */
const DEMO_BADGE_PROPS = { color: 'gold.8', variant: 'filled', radius: 'sm' } as const;

interface PhoneDrawerSectionProps {
  me: Me | null | undefined;
  /** Account security is already the only navigation entry while MFA enrolment is pending. */
  showAccountSecurity: boolean;
  demoMode: boolean;
  onNavigate: () => void;
}

/**
 * Phone-width part of the burger drawer (hidden from `sm` up): what the header has no room for on
 * a phone (demo badge, colour scheme switch) plus account security and sign-out, so these stay
 * reachable even where the header row is cut off (narrow screens, enlarged text).
 */
function PhoneDrawerSection({ me, showAccountSecurity, demoMode, onNavigate }: PhoneDrawerSectionProps) {
  const { t } = useTranslation();
  const scheme = useColorSchemeSwitch();
  const { signOut, pending } = useSignOut();
  return (
    <Box hiddenFrom="sm" role="group" aria-labelledby="vd-drawer-account" data-testid="drawer-account">
      <Text id="vd-drawer-account" size="xs" fw={700} c="dimmed" tt="uppercase" mt="lg" mb={6} px="sm">
        {t('nav.account')}
      </Text>
      {me && (
        <Text size="xs" c="dimmed" px="sm" mb={6} style={{ overflowWrap: 'anywhere' }}>
          {me.full_name} · {me.firm.name}
        </Text>
      )}
      {showAccountSecurity && (
        <NavItem to="/account/security" label={t('nav.account_security')} icon={IconShieldLock} onNavigate={onNavigate} />
      )}
      <NavLink
        component="button"
        type="button"
        label={scheme.label}
        leftSection={<scheme.Icon size={18} stroke={1.6} aria-hidden="true" />}
        onClick={scheme.toggle}
        style={{ borderRadius: 'var(--mantine-radius-md)' }}
        mb={2}
      />
      {me && (
        <NavLink
          component="button"
          type="button"
          label={t('nav.logout')}
          leftSection={<IconLogout size={18} stroke={1.6} aria-hidden="true" />}
          onClick={signOut}
          disabled={pending}
          styles={{ label: { color: 'var(--mantine-color-red-text)' } }}
          style={{ borderRadius: 'var(--mantine-radius-md)' }}
          mb={2}
        />
      )}
      {demoMode && (
        <Stack gap={4} px="sm" mt="sm" align="flex-start" data-testid="drawer-demo-mode">
          <Badge {...DEMO_BADGE_PROPS}>{t('demo_mode')}</Badge>
          <Text size="xs" c="dimmed">
            {t('demo_mode_hint')}
          </Text>
        </Stack>
      )}
    </Box>
  );
}

/** Authenticated application shell: header, navigation and routed content. */
export function AppLayout() {
  const { t } = useTranslation();
  const { me, status, isAdmin } = useAuth();
  const [navbarOpened, { toggle: toggleNavbar, close: closeNavbar }] = useDisclosure(false);
  const meta = useMeta();
  const fullyAuthenticated = status === 'authenticated';

  return (
    <AppShell
      header={{ height: 60 }}
      navbar={{ width: 268, breakpoint: 'sm', collapsed: { mobile: !navbarOpened } }}
      padding="lg"
    >
      <a href="#main-content" className="vd-skip-link">
        {t('nav.skip_to_content')}
      </a>
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger
              opened={navbarOpened}
              onClick={toggleNavbar}
              hiddenFrom="sm"
              size="sm"
              aria-label={t('nav.toggle_navigation')}
            />
            <UnstyledButton component={Link} to="/" aria-label="Verdictum">
              <Wordmark size="sm" />
            </UnstyledButton>
          </Group>
          {/*
            Below `sm` (where the navigation becomes the burger drawer) the header keeps only the
            language and the user menu; the demo badge and the colour scheme switch move into the
            drawer (PhoneDrawerSection), so the row fits a 360 px phone and the user menu stays
            tappable.
          */}
          <Group gap="sm" wrap="nowrap">
            {meta.data?.demo_mode && (
              <Tooltip label={t('demo_mode_hint')}>
                <Badge {...DEMO_BADGE_PROPS} visibleFrom="sm" data-testid="demo-badge">
                  {t('demo_mode')}
                </Badge>
              </Tooltip>
            )}
            <LanguageSwitch persist />
            <Box visibleFrom="sm" lh={0} data-testid="header-color-scheme">
              <ColorSchemeToggle />
            </Box>
            {me && <UserMenu me={me} />}
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="sm" aria-label={t('nav.main')}>
        <AppShell.Section grow component={ScrollArea}>
          <nav aria-label={t('nav.main')}>
            {fullyAuthenticated ? (
              <>
                <NavItem to="/" end label={t('nav.dashboard')} icon={IconLayoutDashboard} onNavigate={closeNavbar} />
                <NavItem to="/cases" label={t('nav.cases')} icon={IconBriefcase} onNavigate={closeNavbar} />
                <NavItem to="/templates" label={t('nav.templates')} icon={IconTemplate} onNavigate={closeNavbar} />
                {isAdmin && (
                  <>
                    <Text size="xs" fw={700} c="dimmed" tt="uppercase" mt="lg" mb={6} px="sm">
                      {t('nav.admin')}
                    </Text>
                    <NavItem to="/admin/users" label={t('nav.admin_users')} icon={IconUsers} onNavigate={closeNavbar} />
                    <NavItem to="/admin/usage" label={t('nav.admin_usage')} icon={IconChartBar} onNavigate={closeNavbar} />
                    <NavItem
                      to="/admin/audit"
                      label={t('nav.admin_audit')}
                      icon={IconClipboardList}
                      onNavigate={closeNavbar}
                    />
                    <NavItem to="/admin/jobs" label={t('nav.admin_jobs')} icon={IconListCheck} onNavigate={closeNavbar} />
                    <NavItem
                      to="/admin/settings"
                      label={t('nav.admin_settings')}
                      icon={IconSettings}
                      onNavigate={closeNavbar}
                    />
                  </>
                )}
              </>
            ) : (
              <NavItem
                to="/account/security"
                label={t('nav.account_security')}
                icon={IconShieldLock}
                onNavigate={closeNavbar}
              />
            )}
          </nav>
          <PhoneDrawerSection
            me={me}
            showAccountSecurity={fullyAuthenticated}
            demoMode={meta.data?.demo_mode === true}
            onNavigate={closeNavbar}
          />
        </AppShell.Section>
        <AppShell.Section>
          <Divider my="sm" />
          <Group gap={6} px="xs" wrap="nowrap" align="flex-start">
            <IconShieldCheck size={14} color="var(--vd-brand-gold)" style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <Text size="xs" c="dimmed">
              {t('ai_review_notice')}
            </Text>
          </Group>
          {meta.data?.version && (
            <Text size="xs" c="dimmed" px="xs" mt={6}>
              Verdictum v{meta.data.version}
            </Text>
          )}
        </AppShell.Section>
      </AppShell.Navbar>

      <AppShell.Main id="main-content">
        <Container size="xl" px={0}>
          {/* The monthly AI budget is nearly or fully used (firm administrators only). */}
          {isAdmin && fullyAuthenticated && (
            <Suspense fallback={null}>
              <AdminBudgetNotice />
            </Suspense>
          )}
          <Suspense fallback={<LoadingState />}>
            <Outlet />
          </Suspense>
        </Container>
      </AppShell.Main>
    </AppShell>
  );
}

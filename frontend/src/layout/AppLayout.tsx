import {
  ActionIcon,
  AppShell,
  Avatar,
  Badge,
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
import { Suspense } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Outlet, useMatch, useNavigate } from 'react-router';
import { useLogout, useMeta } from '../api/auth';
import type { Me } from '../api/types';
import { useAuth } from '../auth/context';
import { LanguageSwitch } from '../components/LanguageSwitch';
import { LoadingState } from '../components/LoadingState';
import { notifySuccess } from '../components/notify';
import { Wordmark } from '../components/Wordmark';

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

function ColorSchemeToggle() {
  const { t } = useTranslation();
  const { setColorScheme } = useMantineColorScheme();
  const computed = useComputedColorScheme('light', { getInitialValueInEffect: true });
  const nextLabel = computed === 'dark' ? t('nav.light_mode') : t('nav.dark_mode');
  return (
    <Tooltip label={nextLabel}>
      <ActionIcon
        variant="subtle"
        color="gray"
        size="lg"
        aria-label={nextLabel}
        onClick={() => setColorScheme(computed === 'dark' ? 'light' : 'dark')}
      >
        {computed === 'dark' ? <IconSun size={18} /> : <IconMoon size={18} />}
      </ActionIcon>
    </Tooltip>
  );
}

function UserMenu({ me }: { me: Me }) {
  const { t } = useTranslation();
  const logout = useLogout();
  const navigate = useNavigate();

  const signOut = (): void => {
    logout.mutate(undefined, {
      onSettled: () => {
        notifySuccess(t('auth:logged_out'));
        void navigate('/login', { replace: true });
      },
    });
  };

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
            <IconChevronDown size={14} aria-hidden="true" />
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
        <Menu.Item color="red" leftSection={<IconLogout size={16} />} onClick={signOut} disabled={logout.isPending}>
          {t('nav.logout')}
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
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
          <Group gap="sm" wrap="nowrap">
            {meta.data?.demo_mode && (
              <Tooltip label={t('demo_mode_hint')}>
                <Badge color="gold" variant="filled" radius="sm" data-testid="demo-badge">
                  {t('demo_mode')}
                </Badge>
              </Tooltip>
            )}
            <LanguageSwitch persist />
            <ColorSchemeToggle />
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
                {isAdmin && (
                  <NavItem to="/templates" label={t('nav.templates')} icon={IconTemplate} onNavigate={closeNavbar} />
                )}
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
          <Suspense fallback={<LoadingState />}>
            <Outlet />
          </Suspense>
        </Container>
      </AppShell.Main>
    </AppShell>
  );
}

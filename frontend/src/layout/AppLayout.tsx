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
import { notifications } from '@mantine/notifications';
import {
  IconBriefcase,
  IconCalendarEvent,
  IconChartBar,
  IconChevronDown,
  IconClipboardList,
  IconLayoutDashboard,
  IconListCheck,
  IconLogout,
  IconLogout2,
  IconMoon,
  IconSettings,
  IconShieldCheck,
  IconShieldLock,
  IconSun,
  IconTemplate,
  IconUser,
  IconUserCheck,
  IconUserPlus,
  IconUsers,
  type Icon,
} from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { lazy, Suspense, useCallback, useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Outlet, useMatch, useNavigate } from 'react-router';
import {
  DEFAULT_MAX_ACCOUNTS,
  lastShownUser,
  rememberShownUser,
  useAccounts,
  useLogout,
  useLogoutAll,
  useMeta,
  useSwitchAccount,
} from '../api/auth';
import { hasErrorCode } from '../api/client';
import { hasHearingDiary } from '../api/hearings';
import type { BrowserAccount, Me } from '../api/types';
import { useAuth } from '../auth/context';
import { ADD_ACCOUNT_PATH } from '../auth/redirect';
import { AccountLines } from '../components/AccountLines';
import { LanguageSwitch } from '../components/LanguageSwitch';
import { LoadingState } from '../components/LoadingState';
import { notifySuccess, notifyWarning, useNotifyError } from '../components/notify';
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

/** Says that `userId` is the account signed in now, when the action that made it so has not said it itself. */
type AnnounceIdentity = (userId: string) => void;

function identityNoticeId(userId: string): string {
  return `verdictum-identity-${userId}`;
}

/**
 * The text of a notice shown as the browser changes to another account. It is translated when it renders, so it
 * follows the interface language when that changes to the new account's, instead of keeping the language of the
 * account before (OB-25).
 */
function SignedInAsNotice({ name, firm }: { name: string; firm: string }) {
  const { t } = useTranslation();
  return <>{t('nav.signed_in_as', { name, firm })}</>;
}

/** The notice of a sign-out that handed over to the next account; translated when it renders, as above. */
function SignedOutSwitchedNotice({ previous, next }: { previous: string; next: string }) {
  const { t } = useTranslation();
  return <>{t('auth:logged_out_switched', { previous, next })}</>;
}

/**
 * Follows the browser's active account. When it changes from one user to another while the layout is shown (an
 * account switch here or in another tab, a sign-out that handed over to the next account, a stale tab told by
 * `409 account_changed`), the page shown belongs to the previous account: move to the dashboard and say who is
 * signed in now. The switch itself therefore neither navigates nor notifies. The user shown is remembered beyond
 * the layout (`rememberShownUser`), so a change made while the tab was on the sign-in pages (another tab added an
 * account that still needed its second factor) is caught when the layout mounts again. Returns the function an
 * action calls when it has told the user already (a sign-out names both accounts), so the notice is not shown
 * twice.
 */
function useIdentityChangeWatcher(me: Me | null | undefined): AnnounceIdentity {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const userId = me?.id ?? null;
  const previousId = useRef(lastShownUser(queryClient) ?? userId);
  const announced = useRef<string | null>(null);
  useEffect(() => {
    const previous = previousId.current;
    previousId.current = userId;
    if (userId) rememberShownUser(queryClient, userId);
    if (!previous || !me || previous === me.id) return;
    const alreadyAnnounced = announced.current === me.id;
    announced.current = null;
    void navigate('/', { replace: true });
    if (alreadyAnnounced) return;
    notifications.show({
      id: identityNoticeId(me.id),
      color: 'teal',
      icon: <IconUserCheck size={18} />,
      message: <SignedInAsNotice name={me.full_name} firm={me.firm.name} />,
      autoClose: 8_000,
    });
  }, [userId, me, navigate, queryClient]);
  return useCallback((id: string) => {
    announced.current = id;
    notifications.hide(identityNoticeId(id));
  }, []);
}

/**
 * Signs out of the current account, or of every account of the browser. The confirmation appears only once the
 * server has ended the session(s). When that fails the user stays signed in and on this page, and is told so: on
 * a shared computer a false "signed out" would leave the session open for the next person. When another account
 * of the browser takes over, the user stays in the application as that account and is told both names.
 *
 * The move to `/login` is rendered at once (`flushSync`), not as a transition (OB-21): a transition keeps the
 * previous page on screen while the sign-in page's code loads, and Back pressed in that moment returned to an entry
 * the router saw as unchanged, so nothing redirected and the tab stayed blank at the case's address.
 */
function useSignOut(announce: AnnounceIdentity) {
  const { t } = useTranslation();
  const logout = useLogout();
  const logoutAll = useLogoutAll();
  const navigate = useNavigate();
  const notifyError = useNotifyError();
  const signOut = (): void => {
    logout.mutate(undefined, {
      onSuccess: ({ signedOut, next }) => {
        if (!next) {
          notifySuccess(t('auth:logged_out'));
          void navigate('/login', { replace: true, flushSync: true });
          return;
        }
        announce(next.id);
        notifySuccess(
          signedOut ? (
            <SignedOutSwitchedNotice previous={signedOut.full_name} next={next.full_name} />
          ) : (
            <SignedInAsNotice name={next.full_name} firm={next.firm.name} />
          ),
        );
        void navigate('/', { replace: true });
      },
      onError: (error) => {
        // Another tab switched the browser to another account: nothing was signed out, and this tab now
        // follows the account the browser is signed in to (AuthProvider, identity watcher).
        if (hasErrorCode(error, 'account_changed')) notifyWarning(t('auth:logout_account_changed'));
        else notifyError(error, t('auth:logout_failed'));
      },
    });
  };
  const signOutAll = (): void => {
    logoutAll.mutate(undefined, {
      onSuccess: () => {
        notifySuccess(t('auth:logged_out_all'));
        void navigate('/login', { replace: true, flushSync: true });
      },
      onError: (error) => notifyError(error, t('auth:logout_failed')),
    });
  };
  return { signOut, signOutAll, pending: logout.isPending || logoutAll.isPending };
}

/** The browser's other signed-in accounts and what the user may do with them. */
function useAccountSwitcher() {
  const { t } = useTranslation();
  const accounts = useAccounts();
  const switchAccount = useSwitchAccount();
  const notifyError = useNotifyError();
  const list = accounts.data?.accounts ?? [];
  const maxAccounts = accounts.data?.max_accounts ?? DEFAULT_MAX_ACCOUNTS;
  const switchTo = (account: BrowserAccount): void => {
    if (switchAccount.isPending) return;
    switchAccount.mutate(account.session_id, { onError: (error) => notifyError(error, t('nav.switch_failed')) });
  };
  return {
    /** The accounts the user can switch to (the active one is the one shown). */
    others: list.filter((account) => !account.active && !account.mfa_pending),
    /** False once the browser holds the most accounts allowed at once. */
    canAdd: list.length < maxAccounts,
    maxAccounts,
    /** "Sign out of all accounts" is offered only when there is more than one. */
    several: list.length > 1,
    switchTo,
    switching: switchAccount.isPending,
  };
}

/**
 * The sign-out entries' red text: the theme's red text colour (red-9 on the light menu, 5.5:1; red-4 on the dark
 * one). Mantine's `color="red"` writes red-6 in both schemes: 3.3:1 on white (axe color-contrast).
 */
const SIGN_OUT_TEXT = 'var(--mantine-color-red-text)';

function UserMenu({ me, announce }: { me: Me; announce: AnnounceIdentity }) {
  const { t } = useTranslation();
  const { signOut, signOutAll, pending } = useSignOut(announce);
  const switcher = useAccountSwitcher();

  return (
    <Menu position="bottom-end" width={310} withinPortal shadow="md">
      <Menu.Target>
        {/*
          The accessible name starts with the visible name and firm (WCAG 2.5.3 "label in name", axe
          label-content-name-mismatch), so "click Dr. Kovács Anna" works with speech input. The avatar shows a
          person icon, not the initials: axe counts initials as visible text that the name would have to repeat
          (OB-16; the product owner chose the icon on 2026-11-12). The name still picks the avatar's colour, and
          the avatar is hidden from assistive technology.
        */}
        <UnstyledButton aria-label={t('nav.user_menu', { name: me.full_name, firm: me.firm.name })} data-testid="user-menu">
          <Group gap="xs" wrap="nowrap">
            <Avatar name={me.full_name} color="initials" radius="xl" size={34} aria-hidden="true">
              <IconUser size={20} stroke={1.75} />
            </Avatar>
            <Stack gap={0} visibleFrom="md" style={{ maxWidth: 200 }}>
              <Text size="sm" fw={600} truncate="end">
                {me.full_name}
              </Text>
              {/*
                axe joins the text of the two lines without a space ("AnnaKovács"), which is no word of the name:
                this space keeps them apart. A flex container does not render text that is only white space.
              */}
              {' '}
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
        {switcher.others.length > 0 && (
          <>
            <Menu.Divider />
            <Menu.Label>{t('nav.switch_account')}</Menu.Label>
            {switcher.others.map((account) => (
              <Menu.Item
                key={account.session_id}
                data-testid="switch-account-item"
                // The label is a flex child: without `minWidth: 0` the truncated lines keep their full width and
                // a long e-mail or firm name pushes the menu (and the page) wider than the screen.
                styles={{ itemLabel: { minWidth: 0 } }}
                leftSection={<Avatar name={account.full_name} color="initials" radius="xl" size={28} />}
                onClick={() => switcher.switchTo(account)}
                disabled={switcher.switching}
              >
                <AccountLines account={account} />
              </Menu.Item>
            ))}
          </>
        )}
        <Menu.Divider />
        {switcher.canAdd ? (
          <Menu.Item component={Link} to={ADD_ACCOUNT_PATH} leftSection={<IconUserPlus size={16} />}>
            {t('nav.add_account')}
          </Menu.Item>
        ) : (
          <Menu.Item leftSection={<IconUserPlus size={16} />} disabled data-testid="add-account-disabled">
            <Text size="sm">{t('nav.add_account')}</Text>
            <Text size="xs" c="dimmed">
              {t('nav.add_account_limit', { max: switcher.maxAccounts })}
            </Text>
          </Menu.Item>
        )}
        <Menu.Item component={Link} to="/account/security" leftSection={<IconShieldLock size={16} />}>
          {t('nav.account_security')}
        </Menu.Item>
        <Menu.Item color="red" c={SIGN_OUT_TEXT} leftSection={<IconLogout size={16} />} onClick={signOut} disabled={pending}>
          {t('nav.logout')}
        </Menu.Item>
        {switcher.several && (
          <Menu.Item
            color="red"
            c={SIGN_OUT_TEXT}
            leftSection={<IconLogout2 size={16} />}
            onClick={signOutAll}
            disabled={pending}
          >
            {t('nav.logout_all')}
          </Menu.Item>
        )}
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
  announce: AnnounceIdentity;
}

const DRAWER_LINK_STYLE = { borderRadius: 'var(--mantine-radius-md)' } as const;

/**
 * Phone-width part of the burger drawer (hidden from `sm` up): what the header has no room for on
 * a phone (demo badge, colour scheme switch) plus the user menu's entries (switch account, add another
 * account, account security, sign-out), so these stay reachable even where the header row is cut off
 * (narrow screens, enlarged text).
 */
function PhoneDrawerSection({ me, showAccountSecurity, demoMode, onNavigate, announce }: PhoneDrawerSectionProps) {
  const { t } = useTranslation();
  const scheme = useColorSchemeSwitch();
  const { signOut, signOutAll, pending } = useSignOut(announce);
  const switcher = useAccountSwitcher();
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
      {me && switcher.others.length > 0 && (
        <>
          <Text size="xs" c="dimmed" px="sm" mt="xs" mb={4}>
            {t('nav.switch_account')}
          </Text>
          {switcher.others.map((account) => (
            <NavLink
              key={account.session_id}
              component="button"
              type="button"
              data-testid="drawer-switch-account-item"
              label={account.full_name}
              description={<AccountLines account={account} withoutName />}
              leftSection={<Avatar name={account.full_name} color="initials" radius="xl" size={26} />}
              onClick={() => {
                onNavigate();
                switcher.switchTo(account);
              }}
              disabled={switcher.switching}
              style={DRAWER_LINK_STYLE}
              mb={2}
            />
          ))}
        </>
      )}
      {me &&
        (switcher.canAdd ? (
          <NavItem to={ADD_ACCOUNT_PATH} label={t('nav.add_account')} icon={IconUserPlus} onNavigate={onNavigate} />
        ) : (
          <NavLink
            component="button"
            type="button"
            label={t('nav.add_account')}
            description={t('nav.add_account_limit', { max: switcher.maxAccounts })}
            leftSection={<IconUserPlus size={18} stroke={1.6} aria-hidden="true" />}
            // Mantine's NavLink marks `disabled` for styling only: no action is attached, and assistive
            // technology is told it is unavailable.
            disabled
            aria-disabled
            style={DRAWER_LINK_STYLE}
            mb={2}
          />
        ))}
      {showAccountSecurity && (
        <NavItem to="/account/security" label={t('nav.account_security')} icon={IconShieldLock} onNavigate={onNavigate} />
      )}
      <NavLink
        component="button"
        type="button"
        label={scheme.label}
        leftSection={<scheme.Icon size={18} stroke={1.6} aria-hidden="true" />}
        onClick={scheme.toggle}
        style={DRAWER_LINK_STYLE}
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
          style={DRAWER_LINK_STYLE}
          mb={2}
        />
      )}
      {me && switcher.several && (
        <NavLink
          component="button"
          type="button"
          label={t('nav.logout_all')}
          leftSection={<IconLogout2 size={18} stroke={1.6} aria-hidden="true" />}
          onClick={signOutAll}
          disabled={pending}
          styles={{ label: { color: 'var(--mantine-color-red-text)' } }}
          style={DRAWER_LINK_STYLE}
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
  const announceIdentity = useIdentityChangeWatcher(me);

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
            {me && <UserMenu me={me} announce={announceIdentity} />}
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
                {hasHearingDiary(me?.firm) && (
                  <NavItem to="/calendar" label={t('nav.calendar')} icon={IconCalendarEvent} onNavigate={closeNavbar} />
                )}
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
            announce={announceIdentity}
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

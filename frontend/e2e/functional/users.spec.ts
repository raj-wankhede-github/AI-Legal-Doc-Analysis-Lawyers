/**
 * Journeys 16 and 17: user management on Admin > Users, by firm B's admin, on the worker's account
 * user (a fresh lawyer, `support-g1.ts`).
 *
 * - 16: roles: lawyer to assistant to admin and back, each confirmed with its message (the warning
 *   when someone becomes an admin), audited with the previous and the new role, and in effect at the
 *   user's next page load (what the navigation and the cases page offer, what the API allows); the
 *   admin's own role with its warning, and the server keeping the last active administrator
 *   (`409 last_admin`, shown in the dialog); *Revoke sessions* signing the user out everywhere (and
 *   disabled once no session is left).
 * - 17: the admin cannot deactivate or reset themselves (no menu entry, and the API refuses);
 *   *Deactivate* ends the user's session and the sign-in is refused with the usual message;
 *   *Reactivate* lets the same password in again; *Reset two-step verification* (of an enrolment whose
 *   recovery codes were downloaded as a file) ends the session and the next sign-in needs the password
 *   only. Each with its audit entry.
 *
 * The journeys type the account user's password and 17 shows its TOTP key and recovery codes, so this
 * file keeps no Playwright trace and takes no failure screenshot (as `mfa.spec.ts`).
 *
 * Data: both leave the account user as they found it (an active lawyer without two-step verification).
 * Limits used per run: 17 causes one failed password sign-in (the deactivated account).
 */
import type { Page } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { tr } from '../support/i18n';
import {
  adminUsers,
  api,
  apiResponse,
  closePage,
  deactivateUserByEmail,
  downloadBytes,
  errorCodeOf,
  findUser,
  freshTotp,
  lastTotpStep,
  mainNavigation,
  me,
  newSignedInPage,
  notificationWith,
  openAccountSecurity,
  pageHeading,
  rememberTotpStep,
  runDeferredCleanups,
  signInAs,
  waitForDownload,
  type FirmRole,
} from './support';
import {
  ADMIN_B_EMAIL,
  adminUserPath,
  attemptSignIn,
  auditMark,
  auditSince,
  closePages,
  confirmUserAction,
  errorBox,
  expect,
  expectAtBaseline,
  expectSessionEnded,
  expectSignedInAs,
  openAdminUsers,
  openUserActions,
  test,
  userActionDialog,
  userRow,
  type AccountUser,
} from './support-g1';

// No trace and no failure screenshot: they would hold the password, the TOTP key and the codes.
test.use({ trace: 'off', screenshot: 'off' });

test.afterEach(({ browser }) => runDeferredCleanups(browser));

/** The role select of the user `name` in the firm users table. */
function roleSelect(admin: Page, email: string, name: string) {
  return userRow(admin, email).getByLabel(tr('admin:users.role_select_label', { name }), { exact: true });
}

/** What the account user's browser offers and the API allows with `role`, after a page load. */
async function expectRoleInEffect(page: Page, user: AccountUser, role: FirmRole): Promise<void> {
  await page.goto('/cases');
  await expect(pageHeading(page, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  expect((await me(page)).role, `the role of ${user.email} as the server sees it`).toBe(role);
  const navigation = mainNavigation(page);
  const newCase = page.getByRole('button', { name: tr('cases:new_case'), exact: true });
  const adminUsersLink = navigation.getByRole('link', { name: tr('nav.admin_users'), exact: true });
  if (role === 'admin') await expect(adminUsersLink).toBeVisible();
  else await expect(adminUsersLink).toHaveCount(0);
  if (role === 'assistant') await expect(newCase).toHaveCount(0);
  else await expect(newCase.first()).toBeVisible();
  // The server agrees: the admin API only for an admin; an assistant may not create a case (the empty
  // body would be refused anyway, so nothing is created whatever the answer).
  const adminApi = await api(page, '/api/admin/users');
  expect(adminApi.status, 'GET /api/admin/users').toBe(role === 'admin' ? 200 : 403);
  if (role === 'assistant') {
    const created = await api(page, '/api/cases', { method: 'POST', json: {} });
    expect(created.status, 'POST /api/cases as an assistant').toBe(403);
    expect(created.code).toBe('forbidden');
  }
  await openAccountSecurity(page);
  await expect(page.getByTestId('profile-card')).toContainText(` · ${tr(`roles.${role}`)}`);
}

/**
 * Enables two-step verification on Account security (the key of the setup step gives the code), and
 * before the recovery codes are put away downloads them with *Download (.txt)*: the file is named as
 * the app names it and holds the codes shown, under a header naming the account. (`enrolMfa` of
 * `./support` checks the rest of the enrolment; journey 14 uses it.) Records the code's time step.
 * The key and the codes are compared without being printed.
 */
async function enrolMfaWithDownload(page: Page, email: string): Promise<void> {
  await openAccountSecurity(page);
  const card = page.getByTestId('mfa-card');
  await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_off'));
  await card.getByRole('button', { name: tr('account:mfa.start'), exact: true }).click();
  const setup = card.getByTestId('mfa-setup');
  await expect(setup.getByTestId('mfa-qr')).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const secret = ((await setup.getByTestId('mfa-secret').textContent()) ?? '').replace(/\s/g, '');
  const code = await freshTotp(secret, lastTotpStep(email));
  await setup.getByLabel(tr('account:mfa.code_label'), { exact: true }).fill(code.code);
  const [enabled] = await Promise.all([
    apiResponse(page, 'POST', '/api/auth/mfa/enable'),
    setup.getByRole('button', { name: tr('account:mfa.confirm'), exact: true }).click(),
  ]);
  expect(enabled.status(), 'POST /api/auth/mfa/enable with the computed code').toBe(200);
  rememberTotpStep(email, code.step);
  const recovery = card.getByTestId('mfa-recovery-codes');
  const items = recovery
    .getByRole('list', { name: tr('account:mfa.recovery_list_label'), exact: true })
    .getByRole('listitem');
  await expect(items).toHaveCount(10);
  const shown = (await items.allTextContents()).map((item) => item.trim());
  const download = await waitForDownload(page, () =>
    recovery.getByRole('button', { name: tr('account:mfa.recovery_download'), exact: true }).click(),
  );
  expect(download.suggestedFilename()).toBe(tr('account:mfa.recovery_file_name'));
  const lines = (await downloadBytes(download)).toString('utf8').split('\r\n');
  expect(lines[0]).toBe(tr('account:mfa.recovery_file_header', { email }));
  const listed = lines.slice(2, 2 + shown.length).join('\n') === shown.join('\n');
  expect(listed, 'the file lists the codes shown').toBe(true);
  expect(lines).toContain(tr('account:mfa.recovery_file_note'));
  await recovery.getByRole('button', { name: tr('account:mfa.recovery_done'), exact: true }).click();
  await expect(recovery).toHaveCount(0);
  await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_on'));
}

// ---------------------------------------------------------------------------------------------
// 16 Roles, the last administrator and revoking sessions
// ---------------------------------------------------------------------------------------------

test('16 roles, the last admin and revoking sessions', async ({ browser, accountUser }) => {
  const admin = await newSignedInPage(browser, ADMIN_B_EMAIL);
  const pages: Page[] = [];
  try {
    const adminAccount = await me(admin);
    const user = await accountUser.get(browser, admin);
    const mark = await auditMark(admin);
    const page = await newSignedInPage(browser, user.email, { password: user.password });
    pages.push(page);

    /** Changes the account user's role `from` → `to` on Admin > Users and checks the dialog, the answer and the audit entry. */
    const changeRole = async (from: FirmRole, to: FirmRole): Promise<void> => {
      await openAdminUsers(admin);
      await expect(roleSelect(admin, user.email, user.fullName)).toHaveValue(from);
      await roleSelect(admin, user.email, user.fullName).selectOption(to);
      const dialog = await userActionDialog(admin, 'role');
      await expect(dialog).toContainText(
        tr('admin:users.action.role.message', { name: user.fullName, from: tr(`roles.${from}`), to: tr(`roles.${to}`) }),
      );
      const adminWarning = dialog.getByText(tr('admin:users.action.role.admin_warning'), { exact: true });
      if (to === 'admin') await expect(adminWarning).toBeVisible();
      else await expect(adminWarning).toHaveCount(0);
      await expect(dialog.getByText(tr('admin:users.action.role.self_warning'), { exact: true })).toHaveCount(0);
      const changed = await confirmUserAction(admin, 'role', 'PATCH', adminUserPath(user.id));
      expect(changed.status(), `changing the role to ${to}`).toBe(200);
      await expect(
        notificationWith(admin, tr('admin:users.action.role.success', { name: user.fullName })),
      ).toBeVisible();
      await expect(admin.getByTestId('user-action-modal')).toHaveCount(0);
      await expect(roleSelect(admin, user.email, user.fullName)).toHaveValue(to);
      const [entry] = await auditSince(admin, mark, 'user.updated', user.id);
      expect(entry?.details, 'the audit entry of the role change').toEqual({ field: 'role', from, to });
      expect(entry?.actor?.id).toBe(adminAccount.id);
    };

    await test.step('lawyer to assistant: the user can no longer create cases', async () => {
      await expectRoleInEffect(page, user, 'lawyer');
      await changeRole('lawyer', 'assistant');
      await expectRoleInEffect(page, user, 'assistant');
    });

    await test.step('assistant to admin, with the warning: the user gets the administration', async () => {
      await changeRole('assistant', 'admin');
      await expectRoleInEffect(page, user, 'admin');
    });

    await test.step('admin back to lawyer', async () => {
      await changeRole('admin', 'lawyer');
      await expectRoleInEffect(page, user, 'lawyer');
    });

    await test.step("the admin's own role: the warning, and the last administrator is kept", async () => {
      // Test users that a killed run left as active administrators would let the demotion through:
      // deactivate them first (noted as the annotation `cleanup`).
      const others = (await adminUsers(admin)).filter(
        (row) => row.role === 'admin' && row.is_active && row.id !== adminAccount.id,
      );
      for (const leftover of others.filter((row) => row.email.startsWith('e2e-'))) {
        test.info().annotations.push({ type: 'cleanup', description: `deactivated the left-over admin ${leftover.email}` });
        expect(await deactivateUserByEmail(admin, leftover.email), `deactivating ${leftover.email}`).toBe(true);
      }
      const activeAdmins = (await adminUsers(admin)).filter((row) => row.role === 'admin' && row.is_active);
      expect(
        activeAdmins.map((row) => row.email),
        'firm B has one active administrator, the seed one (the check below must be refused)',
      ).toEqual([ADMIN_B_EMAIL]);

      await openAdminUsers(admin);
      await expect(userRow(admin, ADMIN_B_EMAIL)).toContainText(tr('admin:users.you'));
      await roleSelect(admin, ADMIN_B_EMAIL, adminAccount.full_name).selectOption('lawyer');
      const dialog = await userActionDialog(admin, 'role');
      await expect(dialog).toContainText(tr('admin:users.action.role.self_warning'));
      const refused = await confirmUserAction(admin, 'role', 'PATCH', adminUserPath(adminAccount.id));
      expect(refused.status(), 'the last administrator demoting themselves').toBe(409);
      expect(await errorCodeOf(refused)).toBe('last_admin');
      // The dialog stays open with the translated reason; cancelling leaves the role unchanged.
      await expect(errorBox(dialog, 'last_admin')).toContainText(tr('errors:last_admin'));
      await dialog.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
      await expect(admin.getByTestId('user-action-modal')).toHaveCount(0);
      await expect(roleSelect(admin, ADMIN_B_EMAIL, adminAccount.full_name)).toHaveValue('admin');
      expect((await me(admin)).role).toBe('admin');
      expect(await auditSince(admin, mark, 'user.updated', adminAccount.id)).toHaveLength(0);
    });

    await test.step('Revoke sessions signs the user out in every browser', async () => {
      const second = await newSignedInPage(browser, user.email, { password: user.password });
      pages.push(second);
      await openAdminUsers(admin);
      const sessions = (await findUser(admin, user.email))?.active_sessions ?? 0;
      expect(sessions, 'active sessions of the account user (two browsers)').toBeGreaterThanOrEqual(2);
      const menu = await openUserActions(admin, user.email, user.fullName);
      await menu.getByRole('menuitem', { name: tr('admin:users.action.revoke_sessions.menu'), exact: true }).click();
      const dialog = await userActionDialog(admin, 'revoke_sessions');
      await expect(dialog).toContainText(
        tr('admin:users.action.revoke_sessions.message', { name: user.fullName, count: sessions }),
      );
      const revoked = await confirmUserAction(admin, 'revoke_sessions', 'POST', adminUserPath(user.id, 'revoke-sessions'));
      expect(revoked.status(), 'revoking the sessions').toBe(200);
      await expect(
        notificationWith(admin, tr('admin:users.action.revoke_sessions.success', { name: user.fullName })),
      ).toBeVisible();
      await expectSessionEnded(page);
      await expectSessionEnded(second);
      expect((await findUser(admin, user.email))?.active_sessions).toBe(0);
      // With no session left the entry is disabled.
      await openAdminUsers(admin);
      await openUserActions(admin, user.email, user.fullName);
      await expect(
        admin.getByRole('menuitem', { name: tr('admin:users.action.revoke_sessions.menu'), exact: true }),
      ).toBeDisabled();
      await admin.keyboard.press('Escape');
      const [entry] = await auditSince(admin, mark, 'auth.session.revoked', user.id);
      expect(entry?.details?.['by_admin']).toBe(true);
      expect(entry?.details?.['scope']).toBe('all');
      expect(Number(entry?.details?.['revoked'] ?? 0)).toBeGreaterThanOrEqual(2);
      // The admin's own session is not touched.
      await expectSignedInAs(admin, ADMIN_B_EMAIL);
    });

    await closePages(pages);
    await expectAtBaseline(admin, user);
  } finally {
    await closePages(pages);
    await closePage(admin);
  }
});

// ---------------------------------------------------------------------------------------------
// 17 Deactivation, reactivation and the two-step reset
// ---------------------------------------------------------------------------------------------

test('17 deactivation, reactivation and the two-step reset', async ({ browser, accountUser }) => {
  const admin = await newSignedInPage(browser, ADMIN_B_EMAIL);
  const pages: Page[] = [];
  try {
    const adminAccount = await me(admin);
    const user = await accountUser.get(browser, admin);
    const mark = await auditMark(admin);
    const page = await newSignedInPage(browser, user.email, { password: user.password });
    pages.push(page);
    const menuItem = (key: string) => admin.getByRole('menuitem', { name: tr(`admin:users.action.${key}.menu`), exact: true });

    await test.step('the admin cannot deactivate or reset themselves', async () => {
      await openAdminUsers(admin);
      await openUserActions(admin, ADMIN_B_EMAIL, adminAccount.full_name);
      await expect(menuItem('revoke_sessions')).toBeVisible();
      await expect(menuItem('deactivate')).toHaveCount(0);
      await expect(menuItem('reset_mfa')).toHaveCount(0);
      await admin.keyboard.press('Escape');
      // The API refuses what the menu does not offer.
      const deactivated = await api(admin, `/api/admin/users/${adminAccount.id}`, {
        method: 'PATCH',
        json: { is_active: false },
      });
      expect(deactivated.status, 'an admin deactivating themselves').toBe(409);
      expect(deactivated.code).toBe('cannot_modify_self');
      const reset = await api(admin, `/api/admin/users/${adminAccount.id}/reset-mfa`, { method: 'POST' });
      expect(reset.status, 'an admin resetting their own two-step verification').toBe(409);
      expect(reset.code).toBe('cannot_modify_self');
      await expectSignedInAs(admin, ADMIN_B_EMAIL);
    });

    await test.step('Deactivate ends the session, and the sign-in is refused like a wrong password', async () => {
      await openUserActions(admin, user.email, user.fullName);
      await menuItem('deactivate').click();
      const dialog = await userActionDialog(admin, 'deactivate');
      await expect(dialog).toContainText(tr('admin:users.action.deactivate.message', { name: user.fullName }));
      const deactivated = await confirmUserAction(admin, 'deactivate', 'PATCH', adminUserPath(user.id));
      expect(deactivated.status(), 'deactivating the user').toBe(200);
      await expect(
        notificationWith(admin, tr('admin:users.action.deactivate.success', { name: user.fullName })),
      ).toBeVisible();
      const row = userRow(admin, user.email);
      await expect(row).toHaveAttribute('data-active', 'false');
      await expect(row).toContainText(tr('admin:users.inactive'));
      await expectSessionEnded(page);
      // The same answer as a wrong password: the sign-in page does not tell that the account exists.
      const refused = await attemptSignIn(page, user.email, user.password);
      expect(refused.status(), 'signing in to the deactivated account').toBe(401);
      expect(await errorCodeOf(refused)).toBe('invalid_credentials');
      await expect(errorBox(page, 'invalid_credentials')).toContainText(tr('errors:invalid_credentials'));
      await expect(page.getByTestId('user-menu')).toHaveCount(0);
      const [entry] = await auditSince(admin, mark, 'user.deactivated', user.id);
      expect(Number(entry?.details?.['revoked_sessions'] ?? 0), 'sessions ended by the deactivation').toBeGreaterThanOrEqual(1);
      const [failure] = await auditSince(admin, mark, 'auth.login.failure', user.id);
      expect(failure?.details?.['reason']).toBe('inactive');
    });

    await test.step('Reactivate: the same password signs in again', async () => {
      await openUserActions(admin, user.email, user.fullName);
      await expect(menuItem('deactivate')).toHaveCount(0);
      await menuItem('activate').click();
      const dialog = await userActionDialog(admin, 'activate');
      await expect(dialog).toContainText(tr('admin:users.action.activate.message', { name: user.fullName }));
      const activated = await confirmUserAction(admin, 'activate', 'PATCH', adminUserPath(user.id));
      expect(activated.status(), 'reactivating the user').toBe(200);
      await expect(
        notificationWith(admin, tr('admin:users.action.activate.success', { name: user.fullName })),
      ).toBeVisible();
      await expect(userRow(admin, user.email)).toHaveAttribute('data-active', 'true');
      await signInAs(page, user.email, { password: user.password });
      await expectSignedInAs(page, user.email);
      expect(await auditSince(admin, mark, 'user.reactivated', user.id)).toHaveLength(1);
    });

    await test.step('Reset two-step verification: the session ends, the next sign-in needs the password only', async () => {
      await enrolMfaWithDownload(page, user.email);
      await openAdminUsers(admin);
      const row = userRow(admin, user.email);
      await expect(row).toContainText(tr('admin:users.mfa_on'));
      await openUserActions(admin, user.email, user.fullName);
      await menuItem('reset_mfa').click();
      const dialog = await userActionDialog(admin, 'reset_mfa');
      await expect(dialog).toContainText(tr('admin:users.action.reset_mfa.message', { name: user.fullName }));
      const reset = await confirmUserAction(admin, 'reset_mfa', 'POST', adminUserPath(user.id, 'reset-mfa'));
      expect(reset.status(), 'resetting two-step verification').toBe(200);
      await expect(
        notificationWith(admin, tr('admin:users.action.reset_mfa.success', { name: user.fullName })),
      ).toBeVisible();
      await expect(row).toContainText(tr('admin:users.mfa_off'));
      await expectSessionEnded(page);
      const login = await attemptSignIn(page, user.email, user.password);
      expect(login.status(), 'signing in after the reset').toBe(200);
      expect(((await login.json()) as { mfa_required?: boolean }).mfa_required, 'a second step asked for').toBe(false);
      await expectSignedInAs(page, user.email);
      await openAccountSecurity(page);
      await expect(page.getByTestId('mfa-card').getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_off'));
      const [entry] = await auditSince(admin, mark, 'user.mfa_reset', user.id);
      expect(entry?.details?.['mfa_was_enabled']).toBe(true);
      expect(Number(entry?.details?.['revoked_sessions'] ?? 0)).toBeGreaterThanOrEqual(1);
    });

    await closePages(pages);
    await expectAtBaseline(admin, user);
  } finally {
    await closePages(pages);
    await closePage(admin);
  }
});

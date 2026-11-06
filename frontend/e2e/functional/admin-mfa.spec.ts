/**
 * Journey 21: *Require two-step verification for every user* on *Admin > Settings* of firm B
 * (Horváth Legal Kft.), by a fresh administrator: firm B's admin invites a new admin without two-step
 * verification (`createUser`), who does everything below, so firm B's own admin never enrols (the
 * product owner's answer of 2026-11-05, "6b": every journey makes its own fresh user). A file of its own
 * because it keeps no trace and no failure screenshot: the journey types the new admin's password, shows
 * a TOTP key and types a recovery code (Playwright allows these two options only per file).
 *
 * The new admin switches the policy on (the form warns that they have not set it up themselves; the
 * switch put back is no change) and saves it: from then on the new admin is held on *Account security*
 * (every other page leads there, the page shows only the two-step card with the explanation, and the
 * API answers `403 mfa_enrollment_required`, the admin API included) until two-step verification is
 * set up, and so is every other user without it (firm B's admin). Set up, the app is available again,
 * and the new admin can make new recovery codes but cannot switch two-step verification off while the
 * firm requires it (`400 mfa_required_by_firm`; the card says so instead of offering it). Then the
 * policy is switched off again in the page, and the new admin's own two-step verification is turned off
 * on *Account security* (an empty form and a wrong code refused first) with a recovery code. Firm B's
 * admin then deactivates the new admin: firm B is as the seed left it, for journeys 01, 07 and 08.
 *
 * The restore is kept with `deferCleanup` from before the change and runs before the new admin's
 * deactivation; for whatever state a failure leaves (held without two-step verification, or with it)
 * it ends with the policy off and the new admin's two-step verification off, signing in with the TOTP
 * key once it exists. A run killed outright can leave the policy on with a new admin nobody can sign in
 * as: the next run then puts firm B back as its own admin (enrolled through the API, then switched off
 * again), and says so in the annotation `cleanup`. Two-step attempts per run (the new admin): one
 * enrolment code, one wrong and one right recovery code (20 per user per 15 minutes). One invitation
 * accepted.
 */
import type { Locator, Page } from '@playwright/test';
import { CONTENT_TIMEOUT, demoPassword } from '../support/app';
import { escapeRegExp, tr } from '../support/i18n';
import {
  api,
  apiJson,
  apiResponse,
  type CleanupAccount,
  closePage,
  createUser,
  deferCleanup,
  dismissNotifications,
  enrolMfa,
  expect,
  findUser,
  firmSettings,
  flipSwitch,
  formField,
  freshTotp,
  lastTotpStep,
  mainNavigation,
  me,
  type NewUser,
  notificationWith,
  openAccountSecurity,
  pageHeading,
  rememberTotpStep,
  runCleanup,
  runDeferredCleanups,
  settleCleanup,
  signInAs,
  test,
  trySignOut,
  updateFirmSettings,
} from './support';
import { auditIds, FIRM_B_ADMIN, newAuditEntries, openAdminPage } from './support-g2';

test.use({ trace: 'off', screenshot: 'off' });

// A failed, timed-out or interrupted journey still gets firm B's policy and the new admin's two-step
// verification back, then the new admin deactivated (see `deferCleanup`).
test.afterEach(({ browser }) => runDeferredCleanups(browser));

const RESTORE_TWO_STEP = '21 firm B two-step policy';
const RESTORE_WHAT = "firm B's two-step policy and the admin's own two-step verification off";

/** What the restore needs (secrets, never printed). */
interface TwoStepState {
  /** Unused recovery codes of the signed-in admin's enrolment. */
  recoveryCodes: string[];
  /** The password of the account the restore signs in as. */
  password: string;
}

/**
 * Puts firm B back: the policy off and the signed-in admin's own two-step verification off, from any
 * state a failure leaves (`page` signed in as a firm B admin). A held admin sets two-step verification
 * up through the API first, as the admin API refuses them otherwise; then the policy goes off, then
 * two-step verification, with a recovery code. Reads both back.
 */
async function resetTwoStep(page: Page, state: TwoStepState): Promise<void> {
  let account = await me(page);
  if (account.mfa_enrollment_required) {
    const setup = await apiJson<{ secret: string }>(page, '/api/auth/mfa/setup', { method: 'POST' });
    const code = await freshTotp(setup.secret, lastTotpStep(account.email));
    const enabled = await apiJson<{ recovery_codes: string[] }>(page, '/api/auth/mfa/enable', {
      method: 'POST',
      json: { code: code.code },
    });
    rememberTotpStep(account.email, code.step);
    state.recoveryCodes = [...enabled.recovery_codes];
  }
  if ((await firmSettings(page)).mfa_required) await updateFirmSettings(page, { mfa_required: false });
  account = await me(page);
  if (account.mfa_enabled) {
    const code = state.recoveryCodes.shift();
    if (!code) throw new Error('no unused recovery code left to turn two-step verification off');
    const disabled = await api(page, '/api/auth/mfa/disable', {
      method: 'POST',
      json: { password: state.password, code },
    });
    if (disabled.status !== 204) throw new Error(`POST /api/auth/mfa/disable answered HTTP ${disabled.status}`);
  }
  if ((await firmSettings(page)).mfa_required) throw new Error('the policy is still on');
  if ((await me(page)).mfa_enabled) throw new Error("the admin's two-step verification is still on");
}

/** The settings page's switch *Require two-step verification for every user* (named with its description too). */
function policySwitch(page: Page): Locator {
  return page
    .getByTestId('firm-settings')
    .getByRole('switch', { name: new RegExp(`^${escapeRegExp(tr('admin:settings.security.mfa_required'))}`) });
}

/** Saves the firm settings form and returns the `PATCH /api/admin/settings` request body. */
async function saveSettings(page: Page): Promise<unknown> {
  await dismissNotifications(page);
  const [patched] = await Promise.all([
    apiResponse(page, 'PATCH', '/api/admin/settings'),
    page.getByTestId('firm-settings').getByRole('button', { name: tr('admin:settings.save'), exact: true }).click(),
  ]);
  expect(patched.status(), 'PATCH /api/admin/settings').toBe(200);
  return patched.request().postDataJSON();
}

test('21 two-step verification required for every user', async ({ page, browser }) => {
  // Firm B's admin: invites the new admin and deactivates them at the end.
  await signInAs(page, FIRM_B_ADMIN);
  const state: TwoStepState = { recoveryCodes: [], password: demoPassword() };
  /** (Re-)registers the restore as `account`; it keeps its place before the new admin's deactivation. */
  const restoreAs = (account: CleanupAccount, password: string): void => {
    state.password = password;
    deferCleanup(RESTORE_TWO_STEP, account, RESTORE_WHAT, (p) => resetTwoStep(p, state));
  };
  let held: NewUser | null = null;
  try {
    const own = await me(page);
    if (own.firm.mfa_required || own.mfa_enabled) {
      // Left by a run killed outright (held without two-step verification): put firm B back first.
      test.info().annotations.push({ type: 'cleanup', description: "firm B's two-step policy was on; reset first" });
      await resetTwoStep(page, state);
    }
    expect((await firmSettings(page)).mfa_required, "firm B's policy must start off").toBe(false);
    expect((await me(page)).mfa_enabled, `${FIRM_B_ADMIN} must start without two-step verification`).toBe(false);
    const updatesBefore = await auditIds(page, 'settings.updated');
    const enabledBefore = await auditIds(page, 'auth.mfa.enabled');
    const disabledBefore = await auditIds(page, 'auth.mfa.disabled');
    // Registered before the new admin exists, so it runs before their deactivation (the clean-ups run in
    // the order of their first registration); as firm B's admin until the new admin takes over.
    restoreAs({ email: FIRM_B_ADMIN }, demoPassword());
    held = await createUser(browser, page, { role: 'admin', prefix: 'e2e-policy-admin' });
    const user = held;
    const admin = held.page;
    expect((await me(admin)).mfa_enabled, 'the new admin starts without two-step verification').toBe(false);

    await test.step('the policy switched on: the form warns the admin who has not set it up', async () => {
      await openAdminPage(admin, 'settings');
      const toggle = policySwitch(admin);
      const form = admin.getByTestId('firm-settings');
      const warning = form.getByTestId('mfa-self-warning');
      const save = form.getByRole('button', { name: tr('admin:settings.save'), exact: true });
      await expect(toggle).not.toBeChecked({ timeout: CONTENT_TIMEOUT });
      await flipSwitch(admin, toggle);
      await expect(toggle).toBeChecked();
      await expect(warning).toHaveText(tr('admin:settings.security.self_warning'));
      // Put back, it is no change: no warning, nothing to save.
      await flipSwitch(admin, toggle);
      await expect(warning).toHaveCount(0);
      await expect(save).toBeDisabled();
      await flipSwitch(admin, toggle);
      await expect(warning).toBeVisible();

      restoreAs({ email: user.email, password: user.password }, user.password);
      expect(await saveSettings(admin)).toEqual({ mfa_required: true });
    });

    await test.step('held on Account security until two-step verification is set up', async () => {
      // Saved, the admin's next request is held: the app leads to Account security.
      await expect(admin).toHaveURL(/\/account\/security$/, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(admin, tr('account:security.title'))).toBeVisible();
      const alert = admin.getByTestId('mfa-enrollment-alert');
      await expect(alert).toContainText(tr('account:enrollment_title'));
      await expect(alert).toContainText(`${tr('account:enrollment_required')} ${tr('account:enrollment_hint')}`);
      await expect(admin.getByTestId('mfa-card').getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_off'));
      // Only the two-step card: no password change, no sessions.
      await expect(admin.getByRole('heading', { name: tr('account:password.title'), exact: true })).toHaveCount(0);
      await expect(admin.getByRole('heading', { name: tr('account:sessions.title'), exact: true })).toHaveCount(0);

      for (const path of ['/cases', '/admin/settings', '/']) {
        await admin.goto(path);
        await expect(admin, `${path} while held`).toHaveURL(/\/account\/security$/, { timeout: CONTENT_TIMEOUT });
        await expect(admin.getByTestId('mfa-enrollment-alert')).toBeVisible();
      }
      const account = await me(admin);
      expect(account.mfa_enrollment_required).toBe(true);
      expect(account.firm.mfa_required).toBe(true);
      for (const path of ['/api/cases', '/api/admin/settings', '/api/admin/users']) {
        const refused = await api(admin, path);
        expect(refused.status, `GET ${path} while held`).toBe(403);
        expect(refused.code).toBe('mfa_enrollment_required');
      }
      const write = await api(admin, '/api/admin/settings', { method: 'PATCH', json: { mfa_required: false } });
      expect(write.status, 'the held admin turning the policy off').toBe(403);
      expect(write.code).toBe('mfa_enrollment_required');
      // Every user: firm B's own admin, signed in before, is held as well.
      expect((await me(page)).mfa_enrollment_required, `${FIRM_B_ADMIN} while the policy is on`).toBe(true);
      const other = await api(page, '/api/cases');
      expect(other.status, `GET /api/cases as ${FIRM_B_ADMIN} while the policy is on`).toBe(403);
      expect(other.code).toBe('mfa_enrollment_required');
    });

    await test.step('set up: the app is available again, two-step verification cannot be turned off', async () => {
      const enrolment = await enrolMfa(admin);
      state.recoveryCodes = [...enrolment.recoveryCodes];
      // From now on the restore signs in with the TOTP key.
      restoreAs({ email: user.email, password: user.password, totpSecret: enrolment.secret }, user.password);
      const [enabled] = await newAuditEntries(admin, 'auth.mfa.enabled', enabledBefore);
      expect(enabled?.actor?.email).toBe(user.email);

      await expect(admin.getByTestId('mfa-enrollment-alert')).toHaveCount(0);
      await expect(admin.getByRole('heading', { name: tr('account:password.title'), exact: true })).toBeVisible();
      const card = admin.getByTestId('mfa-card');
      await expect(card.getByTestId('mfa-required-by-firm')).toHaveText(tr('account:mfa.required_by_firm'));
      await expect(card.getByRole('button', { name: tr('account:mfa.disable'), exact: true })).toHaveCount(0);
      // New recovery codes stay available while the firm requires two-step verification.
      await expect(card.getByRole('button', { name: tr('account:mfa.new_codes'), exact: true })).toBeVisible();
      expect((await me(admin)).mfa_enrollment_required).toBe(false);
      expect((await api(admin, '/api/cases')).status).toBe(200);
      await mainNavigation(admin).getByRole('link', { name: tr('nav.cases'), exact: true }).click();
      await expect(pageHeading(admin, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });

      // Past the UI, the firm's policy refuses it before the code is even checked.
      const code = state.recoveryCodes[0];
      const refused = await api(admin, '/api/auth/mfa/disable', {
        method: 'POST',
        json: { password: user.password, code },
      });
      expect(refused.status, 'turning two-step verification off while the firm requires it').toBe(400);
      expect(refused.code).toBe('mfa_required_by_firm');
      expect((await me(admin)).mfa_enabled).toBe(true);
    });

    await test.step('the policy switched off in the page', async () => {
      await openAdminPage(admin, 'settings');
      const toggle = policySwitch(admin);
      await expect(toggle).toBeChecked({ timeout: CONTENT_TIMEOUT });
      await flipSwitch(admin, toggle);
      await expect(toggle).not.toBeChecked();
      expect(await saveSettings(admin)).toEqual({ mfa_required: false });
      await expect(notificationWith(admin, tr('admin:settings.saved'))).toBeVisible();
      expect((await firmSettings(admin)).mfa_required).toBe(false);
      const updates = await newAuditEntries(admin, 'settings.updated', updatesBefore);
      expect(updates.map((entry) => [entry.actor?.email, entry.details])).toEqual([
        [user.email, { changes: { mfa_required: { from: true, to: false } } }],
        [user.email, { changes: { mfa_required: { from: false, to: true } } }],
      ]);
      // Firm B's admin is free again.
      expect((await me(page)).mfa_enrollment_required).toBe(false);
      expect((await api(page, '/api/cases')).status).toBe(200);
    });

    await test.step("the admin's own two-step verification turned off with a recovery code", async () => {
      await openAccountSecurity(admin);
      const card = admin.getByTestId('mfa-card');
      await expect(card.getByTestId('mfa-required-by-firm')).toHaveCount(0);
      await card.getByRole('button', { name: tr('account:mfa.disable'), exact: true }).click();
      const form = card.getByRole('form', { name: tr('account:mfa.disable'), exact: true });
      const submit = form.getByRole('button', { name: tr('account:mfa.disable_submit'), exact: true });
      // Empty: refused in the form.
      await submit.click();
      await expect(form.getByText(tr('account:mfa.disable_required'), { exact: true })).toHaveCount(2);
      await formField(form, tr('account:mfa.disable_password')).fill(user.password);
      // A wrong code: refused by the server, two-step verification stays on.
      await formField(form, tr('account:mfa.disable_code')).fill('zzzz-zzzz');
      const [wrong] = await Promise.all([apiResponse(admin, 'POST', '/api/auth/mfa/disable'), submit.click()]);
      expect(wrong.status()).toBe(400);
      await expect(form.getByText(tr('errors:invalid_mfa_code'), { exact: true })).toBeVisible();
      expect((await me(admin)).mfa_enabled).toBe(true);

      const code = state.recoveryCodes[1];
      if (!code) throw new Error('the enrolment gave fewer than two recovery codes');
      await formField(form, tr('account:mfa.disable_code')).fill(code);
      await dismissNotifications(admin);
      const [disabled] = await Promise.all([apiResponse(admin, 'POST', '/api/auth/mfa/disable'), submit.click()]);
      expect(disabled.status()).toBe(204);
      await expect(notificationWith(admin, tr('account:mfa.disabled_success'))).toBeVisible();
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_off'));
      expect((await me(admin)).mfa_enabled).toBe(false);
      settleCleanup(RESTORE_TWO_STEP);
      const [audited] = await newAuditEntries(admin, 'auth.mfa.disabled', disabledBefore);
      expect(audited?.details).toEqual({ self_service: true });
    });

    await test.step("firm B's admin deactivates the new admin: firm B is as the seed left it", async () => {
      await closePage(admin);
      await runCleanup(page, user.cleanupKey);
      expect((await findUser(page, user.email))?.is_active, `${user.email} deactivated`).toBe(false);
      expect((await firmSettings(page)).mfa_required).toBe(false);
      expect((await me(page)).mfa_enabled).toBe(false);
    });
  } finally {
    if (held) await closePage(held.page);
    await trySignOut(page);
  }
});

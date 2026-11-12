/**
 * Journeys 11 to 15 and 19: accounts and sign-in, on fresh users of firm B (Horváth Legal).
 *
 * - 11: invitation links: the invite form's checks, a revoked link, an expired link (expired with the
 *   test-only CLI command `expire-invitation`, through `E2E_CLI`; skipped with the annotation `E2E_CLI`
 *   when it is unset) and a link replaced by a second invitation show the invalid-invitation page, and the
 *   server refuses to accept the expired one; the accept page's password rules (checked in the page,
 *   nothing sent) and the server's refusal of a common password, translated; the language picked on the
 *   accept page stays with the account, and the page does not look the used invitation up again after
 *   the accept; the used link is invalid.
 * - 12: password change on Account security: a wrong current password, a common and an unchanged new
 *   one are refused; the change keeps this browser signed in and ends the other one; the old password
 *   is refused at sign-in, the new one works.
 * - 13: the sessions list: *Sign out all other devices*, then one other session ended from the list;
 *   each of those browsers is signed out by the server.
 * - 14: two-step verification: a wrong enrolment code refused and the setup cancelled; *Cancel and
 *   sign out* on the two-step page; a recovery code instead of the authenticator code, the same code
 *   refused the second time; *Make new recovery codes* (an empty form, a wrong password and a wrong code
 *   refused; ten new codes shown once, downloaded, audited by count only; the session and the user's other
 *   browser stay signed in); the old unused codes refused at sign-in and a new one accepted; two-step
 *   verification turned off with the password and a new code.
 * - 15: the sign-in form's own checks; lockout: five wrong passwords lock the account, the correct one
 *   is refused with the translated wait; with the test-only CLI command `expire-lock` (through `E2E_CLI`;
 *   skipped with the annotation `E2E_CLI` when it is unset) each lock ends at once with the count of failed
 *   sign-ins kept, and each further wrong password doubles the lock up to 4 hours (the user sees "Please try
 *   again in 30 minutes." and, past the cap, "… in 4 hours."); the admin's *Unlock sign-in* lets the user
 *   in at once. Chromium only.
 * - 19: the return address of the sign-in (a page opened signed out is shown after it, an outside
 *   address is not) and the language picked on the sign-in page, saved to the account; the profile: the
 *   name checked and saved (shown in the header and to the admin), the interface language chosen in the
 *   profile applied and saved. *Sign out* on a deep page (a case's documents) leaves no return address,
 *   also after Back (within the page load and into an earlier one); the page's link typed in afterwards
 *   keeps it as the return address, which another account does not follow (its dashboard instead); a
 *   session ended elsewhere keeps the page as the return address, which the same account follows and
 *   another account does not.
 *
 * The journeys type fresh users' passwords and show TOTP keys and recovery codes, so this file keeps no
 * Playwright trace and takes no failure screenshot (as `mfa.spec.ts`). Never print a password, a key, a
 * code or an invitation link.
 *
 * Data: 11 adds one user (deactivated at the end) and four invitations (two revoked, one expired, one
 * used) to firm B; 12 to 15 and 19 change the account user of `support-g1.ts` (a fresh one each, unless
 * `SHARE_ACCOUNT_USER`) and leave it as they found it; 19 makes a case of the user's own and deletes it.
 * Limits used per run: 11 accepts two invitations (one refused) and tries one expired one, the account
 * users one each; 12 causes one failed password sign-in and 15 six (five wrong passwords and the correct
 * one while locked), 13 with `E2E_CLI` (five more wrong passwords and the correct one twice more; see
 * `LAST_FAILED_COUNT` and `WAIT_SHOWN_AT`); 14 makes up to 15 two-step attempts with a shared user (20 with a
 * fresh one, the limit per user; see `OLD_CODES_TRIED_AT_SIGN_IN`).
 */
import type { Locator, Page, Response } from '@playwright/test';
import { CONTENT_TIMEOUT, demoPassword, ensureLanguage } from '../support/app';
import { escapeRegExp, tr } from '../support/i18n';
import {
  api,
  apiResponse,
  cleanUpCase,
  closePage,
  completeMfa,
  countRequests,
  createCaseViaApi,
  DASHBOARD_URL,
  deactivateUserByEmail,
  deferCleanup,
  deleteCase,
  dismissNotifications,
  documentTitle,
  downloadBytes,
  enrolMfa,
  errorCodeOf,
  failOnRateLimit,
  fillInvitation,
  findUser,
  formField,
  freshTotp,
  invalidTotp,
  inviteUser,
  lastTotpStep,
  mainNavigation,
  me,
  MFA_URL,
  mfaCodeFields,
  newPage,
  newSignedInPage,
  notificationWith,
  openAccountSecurity,
  openInvitation,
  pageHeading,
  randomPassword,
  RECOVERY_CODE,
  rememberTotpStep,
  revokeInvitation,
  RUN_STAMP,
  runCleanup,
  runDeferredCleanups,
  settleCleanup,
  signInAs,
  signOut,
  submitInvitation,
  submitLogin,
  uniqueName,
  waitForDownload,
} from './support';
import {
  ADMIN_B_EMAIL,
  adminUserPath,
  attemptSignIn,
  auditMark,
  auditSince,
  closePages,
  confirmUserAction,
  currentSessionId,
  errorBox,
  expect,
  expectAtBaseline,
  expectSessionEnded,
  expectSignedInAs,
  FIRM_B_DOMAIN,
  LOGIN_URL,
  openAdminUsers,
  openUserActions,
  retryAfterHint,
  SHARE_ACCOUNT_USER,
  test,
  userActionDialog,
  userRow,
  type AuditEntry,
} from './support-g1';
import { cliAvailable, runCli } from './support-cli';

// No trace and no failure screenshot: they would hold the passwords, the codes and the TOTP keys.
test.use({ trace: 'off', screenshot: 'off' });

// Restores and deactivations the journeys left (see `deferCleanup`), also after a timeout.
test.afterEach(({ browser }) => runDeferredCleanups(browser));

/**
 * A password of the server's blocklist (`backend/verdictum/security/common_passwords.txt`) that passes
 * every rule the page checks itself (12 characters or more, not the e-mail address), so only the
 * server refuses it.
 */
const COMMON_PASSWORD = 'password1234';

/** Placeholder for the device name in the sessions list's labels (no character that a RegExp escapes). */
const DEVICE_MARK = 'DEVICEMARK';

/** The sign-in page without a return address (`next`). */
const LOGIN_WITHOUT_RETURN_PATH = /\/login$/;

/** The invitation page's lookup of its token (`GET /api/invitations/{token}`). */
const INVITATION_LOOKUP = /^\/api\/invitations\/[^/]+$/;

/**
 * How many of the old unused recovery codes journey 14 tries at sign-in after making new ones (each is
 * refused; the first ones and the last): seven of the eight with a fresh user per journey
 * (`SHARE_ACCOUNT_USER = false`, see `support-g1.ts`), so that the journey makes at most 20 two-step attempts,
 * the limit per user and 15 minutes (`MFA_USER_LIMIT` of `api/auth.py`), even when the authenticator code
 * needs its one retry (`completeMfa`): the product owner's answer of 2026-11-06, "21b", in
 * `docs/design/indic/USER_DECISIONS.md`. All eight (`Number.POSITIVE_INFINITY`) would need 21 then, which only
 * a stack with the rate limits off allows. Two with a shared user, which journey 17 enrols after this one.
 */
const OLD_CODES_TRIED_AT_SIGN_IN = SHARE_ACCOUNT_USER ? 2 : 7;

/** Whether a field is empty, without the field's value ever reaching an assertion message. */
async function isEmpty(field: Locator): Promise<boolean> {
  return field.evaluate((element) => (element as HTMLInputElement).value === '');
}

/** Fills and submits the sign-in form of the open sign-in page (keeping its `next`), and waits for the signed-in app. */
async function signInWithForm(page: Page, email: string, password: string): Promise<void> {
  await expect(page.locator('input[name="email"]')).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await page.locator('input[name="email"]').fill(email);
  await page.locator('input[name="password"]').fill(password);
  const [login] = await Promise.all([
    apiResponse(page, 'POST', '/api/auth/login'),
    page.locator('form button[type="submit"]').click(),
  ]);
  expect(login.status(), `signing in as ${email}`).toBe(200);
  await expect(page.getByTestId('user-menu')).toBeVisible({ timeout: CONTENT_TIMEOUT });
}

// ---------------------------------------------------------------------------------------------
// 11 Invitation links and the password rules
// ---------------------------------------------------------------------------------------------

/**
 * Opens the invitation link `path` and expects the invalid-invitation page (title, text, tab title,
 * no form), after the API answered the page's lookup of the token with `404 not_found`: the same
 * answer for a revoked, replaced, used or expired link. (Each lookup counts against the 30 invitation
 * page views per 15 minutes and IP address, so the page's own is checked rather than one more.)
 */
async function expectInvalidInvitation(page: Page, path: string): Promise<void> {
  const [lookup] = await Promise.all([apiResponse(page, 'GET', INVITATION_LOOKUP), page.goto(path)]);
  expect(lookup.status(), 'GET /api/invitations/{token} of the invalid link').toBe(404);
  expect(await errorCodeOf(lookup)).toBe('not_found');
  await expect(pageHeading(page, tr('auth:invite.invalid_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.getByText(tr('auth:invite.invalid_text'), { exact: true })).toBeVisible();
  await expect(page).toHaveTitle(documentTitle(tr('auth:invite.invalid_title')));
  await expect(page.getByRole('button', { name: tr('auth:invite.submit'), exact: true })).toHaveCount(0);
}

test('11 invitation links and the password rules', async ({ browser }) => {
  const admin = await newSignedInPage(browser, ADMIN_B_EMAIL);
  const pages: Page[] = [];
  const email = `${uniqueName('e2e-invitee')}@${FIRM_B_DOMAIN}`;
  const fullName = `E2E Invitee ${RUN_STAMP}`;
  const password = randomPassword();
  const deactivateKey = `11 deactivate ${email}`;
  try {
    const { firm, full_name: adminName } = await me(admin);
    const inviteForm = admin.getByRole('form', { name: tr('admin:invitations.form_label'), exact: true });
    const inviteEmail = inviteForm.getByLabel(tr('admin:invitations.email'), { exact: true });
    const inviteSubmit = inviteForm.getByRole('button', { name: tr('admin:invitations.submit'), exact: true });

    await test.step('the invite form refuses a malformed address and one that has an account', async () => {
      await openAdminUsers(admin);
      const created = countRequests(admin, 'POST', '/api/admin/invitations');
      await inviteEmail.fill('not-an-address');
      await inviteSubmit.click();
      await expect(inviteForm.getByText(tr('admin:invitations.email_invalid'), { exact: true })).toBeVisible();
      expect(created.count(), 'the form sent a malformed address').toBe(0);
      // An address that has an account (in any firm) is refused by the server, without saying where.
      await inviteEmail.fill(ADMIN_B_EMAIL);
      const [refused] = await Promise.all([apiResponse(admin, 'POST', '/api/admin/invitations'), inviteSubmit.click()]);
      expect(refused.status(), 'inviting an address that has an account').toBe(409);
      expect(await errorCodeOf(refused)).toBe('email_in_use');
      await expect(errorBox(inviteForm, 'email_in_use')).toContainText(tr('errors:email_in_use'));
      await expect(admin.getByTestId('invite-link-result')).toHaveCount(0);
    });

    await test.step('a revoked link shows the invalid-invitation page', async () => {
      const revokedEmail = `${uniqueName('e2e-revoked')}@${FIRM_B_DOMAIN}`;
      const invitation = await inviteUser(admin, revokedEmail);
      const revokeKey = `11 revoke ${revokedEmail}`;
      deferCleanup(revokeKey, ADMIN_B_EMAIL, `revoke the invitation of ${revokedEmail}`, (page) =>
        revokeInvitation(page, invitation.id).catch(() => undefined),
      );
      await openAdminUsers(admin);
      const row = admin.getByTestId('invitation-row').filter({ hasText: revokedEmail });
      await expect(row).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
      await expect(row).toContainText(tr('roles.lawyer'));
      // Invited by the admin.
      await expect(row).toContainText(adminName);
      await row
        .getByRole('button', { name: tr('admin:invitations.revoke_label', { email: revokedEmail }), exact: true })
        .click();
      const dialog = admin.getByRole('dialog');
      await expect(dialog).toContainText(tr('admin:invitations.revoke_title'));
      await expect(dialog).toContainText(tr('admin:invitations.revoke_message', { email: revokedEmail }));
      await expect(dialog).toContainText(tr('confirm.irreversible'));
      const [revoked] = await Promise.all([
        apiResponse(admin, 'DELETE', `/api/admin/invitations/${invitation.id}`),
        dialog.getByRole('button', { name: tr('admin:invitations.revoke'), exact: true }).click(),
      ]);
      expect(revoked.status(), 'revoking the invitation').toBe(204);
      settleCleanup(revokeKey);
      await expect(notificationWith(admin, tr('admin:invitations.revoked'))).toBeVisible();
      await expect(row).toHaveCount(0);

      const page = await newPage(browser);
      pages.push(page);
      await expectInvalidInvitation(page, invitation.path);
      // The way out of the invalid-invitation page.
      await page.getByRole('link', { name: tr('auth:invite.to_login'), exact: true }).click();
      await expect(page).toHaveURL(LOGIN_URL);
      await expect(pageHeading(page, tr('auth:login.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    });

    await test.step('an expired link (the test-only CLI command) shows the invalid-invitation page', async () => {
      if (!cliAvailable('expiring an invitation with expire-invitation')) return;
      const expiredEmail = `${uniqueName('e2e-expired')}@${FIRM_B_DOMAIN}`;
      const invitation = await inviteUser(admin, expiredEmail);
      const revokeKey = `11 revoke ${expiredEmail}`;
      deferCleanup(revokeKey, ADMIN_B_EMAIL, `revoke the invitation of ${expiredEmail}`, (page) =>
        revokeInvitation(page, invitation.id).catch(() => undefined),
      );
      const mark = await auditMark(admin);
      await openAdminUsers(admin);
      const row = admin.getByTestId('invitation-row').filter({ hasText: expiredEmail });
      await expect(row).toHaveCount(1, { timeout: CONTENT_TIMEOUT });

      // The link's validity runs out now (`expires_at` set to the present), as if its 7 days had passed.
      const expired = await runCli(['expire-invitation', '--invitation-id', invitation.id]);
      expect(expired.exitCode, `expire-invitation exited with ${expired.exitCode}: ${expired.stderr.trim()}`).toBe(0);
      expect(expired.stdout).toContain(`Expired invitation ${invitation.id} for ${expiredEmail} in firm `);
      settleCleanup(revokeKey);
      // Admin > Users lists the invitations that can still be accepted: the expired one has left the list.
      await openAdminUsers(admin);
      await expect(row).toHaveCount(0);
      const [entry] = await auditSince(admin, mark, 'invitation.expired', invitation.id);
      expect(entry, 'the audit entry invitation.expired').toBeDefined();
      expect(entry?.actor, 'written by the command, without a user').toBeNull();
      expect(entry?.details).toEqual({ email: expiredEmail, role: 'lawyer', via: 'cli' });

      const page = await newPage(browser);
      pages.push(page);
      await expectInvalidInvitation(page, invitation.path);
      // Past the page, the server refuses to accept it, as it does an unknown link; no account is made.
      const token = invitation.path.slice('/invite/'.length);
      const accepted = await api(page, `/api/invitations/${token}/accept`, {
        method: 'POST',
        json: { full_name: `E2E Expired ${RUN_STAMP}`, password: randomPassword() },
      });
      failOnRateLimit('Accepting the expired invitation', 'invitation', accepted.status, accepted.retryAfter);
      expect(accepted.status, 'accepting the expired invitation').toBe(404);
      expect(accepted.code).toBe('not_found');
      expect(await findUser(admin, expiredEmail), 'an account was made from the expired link').toBeNull();
      // Run again, the command finds no invitation it could still expire.
      const again = await runCli(['expire-invitation', '--invitation-id', invitation.id]);
      expect(again.exitCode, 'expire-invitation of an expired invitation').toBe(2);
      expect(again.stderr).toContain('no pending invitation matches');
      expect(again.stdout).toBe('');
    });

    const invitePath = await test.step('a second invitation replaces the first link', async () => {
      const first = await inviteUser(admin, email);
      const second = await inviteUser(admin, email);
      // Registered as soon as the invitation exists: the user deactivated, or the invitation revoked.
      deferCleanup(deactivateKey, ADMIN_B_EMAIL, `deactivate the invitee ${email}`, async (page) => {
        if (!(await deactivateUserByEmail(page, email, second.id))) throw new Error(`${email} could not be deactivated`);
      });
      expect(second.id).not.toBe(first.id);
      const page = await newPage(browser);
      pages.push(page);
      await expectInvalidInvitation(page, first.path);
      await openAdminUsers(admin);
      await expect(admin.getByTestId('invitation-row').filter({ hasText: email })).toHaveCount(1, {
        timeout: CONTENT_TIMEOUT,
      });
      return second.path;
    });

    const invitee = await newPage(browser);
    pages.push(invitee);
    const policy = invitee.getByTestId('password-policy');
    const rule = (key: string) => policy.getByRole('listitem').filter({ hasText: tr(`auth:invite.${key}`) });
    // The field errors are checked by their text: a failed assertion on a password field would print
    // the field, value included.
    const policyNotMet = invitee.getByText(tr('auth:invite.policy_not_met'), { exact: true });
    // "Both passwords match" is a rule of the list and, when it fails, the confirmation field's error.
    const matchTexts = invitee.getByText(tr('auth:invite.policy_match'), { exact: true });
    const createButton = invitee.getByRole('button', { name: tr('auth:invite.submit'), exact: true });
    const accepts = countRequests(invitee, 'POST', /^\/api\/invitations\/[^/]+\/accept$/);

    await test.step('the accept page checks the password rules before it sends anything', async () => {
      await openInvitation(invitee, invitePath);
      await expect(invitee.getByText(tr('auth:invite.subtitle', { firm: firm.name }), { exact: true })).toBeVisible();
      await expect(invitee.getByText(email, { exact: true })).toBeVisible();
      await expect(invitee.getByText(tr('roles.lawyer'), { exact: true })).toBeVisible();

      // Empty: the name is required.
      await createButton.click();
      await expect(invitee.getByText(tr('auth:invite.full_name_required'), { exact: true })).toBeVisible();
      // Too short.
      await fillInvitation(invitee, { fullName, password: 'Short-pw-1' });
      await expect(rule('policy_min_length')).toHaveAttribute('data-ok', 'false');
      await createButton.click();
      await expect(policyNotMet).toBeVisible();
      // Long enough, but it contains the user name part of the e-mail address.
      await fillInvitation(invitee, { fullName, password: `${email.split('@')[0]}-Passphrase` });
      await expect(rule('policy_min_length')).toHaveAttribute('data-ok', 'true');
      await expect(rule('policy_not_email')).toHaveAttribute('data-ok', 'false');
      await createButton.click();
      await expect(policyNotMet).toBeVisible();
      // A good password that is not repeated the same.
      await fillInvitation(invitee, { fullName, password, confirmation: `${password}x` });
      await expect(rule('policy_not_email')).toHaveAttribute('data-ok', 'true');
      await expect(rule('policy_match')).toHaveAttribute('data-ok', 'false');
      await createButton.click();
      await expect(policyNotMet).toHaveCount(0);
      await expect(matchTexts).toHaveCount(2);
      expect(accepts.count(), 'the page sent a password that breaks its own rules').toBe(0);
    });

    await test.step('a common password is refused by the server with the translated reason', async () => {
      await fillInvitation(invitee, { fullName, password: COMMON_PASSWORD });
      // Every rule the page checks is met: only the server's blocklist refuses it.
      await expect(policy.locator('[data-ok="true"]')).toHaveCount(4);
      const lookups = countRequests(invitee, 'GET', INVITATION_LOOKUP);
      const refused = await submitInvitation(invitee);
      expect(refused.status(), 'accepting with a common password').toBe(422);
      expect(await errorCodeOf(refused)).toBe('weak_password');
      const alert = errorBox(invitee, 'weak_password');
      await expect(alert).toContainText(tr('errors:weak_password'));
      await expect(alert).toContainText(tr('errors:password_reasons.password_too_common'));
      await expect(pageHeading(invitee, tr('auth:invite.title'))).toBeVisible();
      expect(await findUser(admin, email), 'an account was made with the common password').toBeNull();
      // The refused accept keeps the form and the invitation it showed: no new lookup.
      expect(lookups.count(), 'invitation lookups after the refused accept').toBe(0);
    });

    await test.step('the language picked on the accept page stays with the account', async () => {
      await ensureLanguage(invitee, 'hu');
      await expect(pageHeading(invitee, tr('auth:invite.title', {}, 'hu'))).toBeVisible();
      // The server's refusal is translated by the app: it follows the language too.
      await expect(errorBox(invitee, 'weak_password')).toContainText(tr('errors:weak_password', {}, 'hu'));
      await fillInvitation(invitee, { fullName, password });
      // The page stops looking the invitation up once it accepts it: the used link would answer 404 and the
      // invalid-invitation page would flash before the dashboard (defect fixed on 2026-11-05).
      const lookups = countRequests(invitee, 'GET', INVITATION_LOOKUP);
      const accepted = await submitInvitation(invitee);
      expect(accepted.status(), 'accepting the invitation').toBe(200);
      await expect(pageHeading(invitee, tr('dashboard.title', {}, 'hu'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect(lookups.count(), 'invitation lookups after the successful accept').toBe(0);
      await expect(invitee.locator('html')).toHaveAttribute('lang', 'hu');
      await expect(
        mainNavigation(invitee, 'hu').getByRole('link', { name: tr('nav.cases', {}, 'hu'), exact: true }),
      ).toBeVisible();
      const account = await me(invitee);
      expect(account.email).toBe(email);
      expect(account.role).toBe('lawyer');
      expect(account.locale, 'the language saved on the new account').toBe('hu');

      // A browser of its own (English until someone signs in): the account's language wins.
      const again = await newPage(browser);
      pages.push(again);
      await again.goto('/login');
      await expect(pageHeading(again, tr('auth:login.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await signInAs(again, email, { password, language: null });
      await expect(again.locator('html')).toHaveAttribute('lang', 'hu', { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(again, tr('dashboard.title', {}, 'hu'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect((await findUser(admin, email))?.locale).toBe('hu');
      expect(lookups.count(), 'invitation lookups by the invitee page since the accept').toBe(0);
    });

    await test.step('the used link shows the invalid-invitation page', async () => {
      const page = await newPage(browser);
      pages.push(page);
      await expectInvalidInvitation(page, invitePath);
      await openAdminUsers(admin);
      await expect(admin.getByTestId('invitation-row').filter({ hasText: email })).toHaveCount(0);
      const row = userRow(admin, email);
      await expect(row).toHaveAttribute('data-active', 'true');
      await expect(row).toContainText(fullName);
      expect(accepts.count(), 'acceptances sent by the invitee page (the refused one and the accepted one)').toBe(2);
    });

    await closePages(pages);
    await runCleanup(admin, deactivateKey);
    expect((await findUser(admin, email))?.is_active, `${email} deactivated at the end`).toBe(false);
  } finally {
    await closePages(pages);
    await closePage(admin);
  }
});

// ---------------------------------------------------------------------------------------------
// 12 Password change
// ---------------------------------------------------------------------------------------------

/** Fills the password card of Account security. */
async function fillPasswordChange(
  page: Page,
  values: { current: string; next: string; confirmation?: string },
): Promise<void> {
  const card = page.getByTestId('password-card');
  await formField(card, tr('account:password.current')).fill(values.current);
  await formField(card, tr('account:password.new')).fill(values.next);
  await formField(card, tr('account:password.confirm')).fill(values.confirmation ?? values.next);
}

/** Clicks *Change password* and returns the answer to `POST /api/auth/password`. */
async function submitPasswordChange(page: Page): Promise<Response> {
  const card = page.getByTestId('password-card');
  const [response] = await Promise.all([
    apiResponse(page, 'POST', '/api/auth/password'),
    card.getByRole('button', { name: tr('account:password.submit'), exact: true }).click(),
  ]);
  return response;
}

test('12 password change ends the other sessions', async ({ browser, accountUser }) => {
  const admin = await newSignedInPage(browser, ADMIN_B_EMAIL);
  const pages: Page[] = [];
  try {
    const user = await accountUser.get(browser, admin);
    const mark = await auditMark(admin);
    const page = await newSignedInPage(browser, user.email, { password: user.password });
    pages.push(page);
    const other = await newSignedInPage(browser, user.email, { password: user.password });
    pages.push(other);
    const card = page.getByTestId('password-card');
    const previous = user.password;

    await test.step('a wrong current password is refused and both browsers stay signed in', async () => {
      await openAccountSecurity(page);
      await expect(card).toContainText(tr('account:password.intro'));
      await fillPasswordChange(page, { current: `wrong-${randomPassword()}`, next: randomPassword() });
      const refused = await submitPasswordChange(page);
      expect(refused.status(), 'changing the password with a wrong current one').toBe(400);
      expect(await errorCodeOf(refused)).toBe('invalid_current_password');
      await expect(errorBox(card, 'invalid_current_password')).toContainText(tr('errors:invalid_current_password'));
      await expectSignedInAs(page, user.email);
      await expectSignedInAs(other, user.email);
    });

    await test.step('the new password is checked in the page and by the server', async () => {
      const sent = countRequests(page, 'POST', '/api/auth/password');
      // Not repeated the same: refused in the page.
      await fillPasswordChange(page, { current: previous, next: randomPassword(), confirmation: randomPassword() });
      await card.getByRole('button', { name: tr('account:password.submit'), exact: true }).click();
      await expect(card.getByText(tr('account:password.mismatch'), { exact: true })).toBeVisible();
      expect(sent.count(), 'the page sent a password change whose two new passwords differ').toBe(0);
      // A common password: refused by the server with the translated reason.
      await fillPasswordChange(page, { current: previous, next: COMMON_PASSWORD });
      const common = await submitPasswordChange(page);
      expect(common.status(), 'a common new password').toBe(422);
      expect(await errorCodeOf(common)).toBe('weak_password');
      await expect(errorBox(card, 'weak_password')).toContainText(tr('errors:password_reasons.password_too_common'));
      // The current password again: refused as unchanged.
      await fillPasswordChange(page, { current: previous, next: previous });
      const unchanged = await submitPasswordChange(page);
      expect(unchanged.status(), 'the current password as the new one').toBe(422);
      await expect(errorBox(card, 'weak_password')).toContainText(tr('errors:password_reasons.password_unchanged'));
    });

    await test.step('the change keeps this browser signed in and signs the other one out', async () => {
      const next = randomPassword();
      await fillPasswordChange(page, { current: previous, next });
      const changed = await submitPasswordChange(page);
      expect(changed.status(), 'changing the password').toBe(204);
      user.password = next;
      await expect(notificationWith(page, tr('account:password.changed'))).toBeVisible();
      // The form is emptied (checked without printing the field's value).
      await expect.poll(() => isEmpty(formField(card, tr('account:password.current')))).toBe(true);
      await expect(card.locator('[role="alert"][data-error-code]')).toHaveCount(0);
      await expectSignedInAs(page, user.email);
      await expectSessionEnded(other);
      // The server's own record: the other session was ended by the change.
      const [entry] = await auditSince(admin, mark, 'auth.password.changed', user.id);
      expect(entry, 'the audit entry auth.password.changed').toBeDefined();
      expect(Number(entry?.details?.['other_sessions_revoked'] ?? 0)).toBeGreaterThanOrEqual(1);
      expect(await auditSince(admin, mark, 'auth.password.failure', user.id)).toHaveLength(1);
    });

    await test.step('the old password is refused at sign-in, the new one works', async () => {
      const fresh = await newPage(browser);
      pages.push(fresh);
      const refused = await attemptSignIn(fresh, user.email, previous);
      expect(refused.status(), 'signing in with the old password').toBe(401);
      expect(await errorCodeOf(refused)).toBe('invalid_credentials');
      await expect(errorBox(fresh, 'invalid_credentials')).toContainText(tr('errors:invalid_credentials'));
      await expect(fresh.getByTestId('user-menu')).toHaveCount(0);
      await signInAs(fresh, user.email, { password: user.password });
      await expectSignedInAs(fresh, user.email);
    });

    await closePages(pages);
    await expectAtBaseline(admin, user);
  } finally {
    await closePages(pages);
    await closePage(admin);
  }
});

// ---------------------------------------------------------------------------------------------
// 13 Sessions list
// ---------------------------------------------------------------------------------------------

test('13 sessions list ends other browsers', async ({ browser, accountUser }) => {
  const admin = await newSignedInPage(browser, ADMIN_B_EMAIL);
  const pages: Page[] = [];
  try {
    const user = await accountUser.get(browser, admin);
    const mark = await auditMark(admin);
    const signedIn = async (): Promise<Page> => {
      const page = await newSignedInPage(browser, user.email, { password: user.password });
      pages.push(page);
      return page;
    };
    const page = await signedIn();
    const second = await signedIn();
    const third = await signedIn();
    const card = page.getByTestId('sessions-card');
    const rows = card.getByTestId('session-row');
    const currentRow = card.locator('[data-testid="session-row"][data-current="true"]');
    const otherRows = card.locator('[data-testid="session-row"][data-current="false"]');

    await test.step('"Sign out all other devices" ends every other browser of the account', async () => {
      await openAccountSecurity(page);
      const listed = (await api<{ id: string; current: boolean }[]>(page, '/api/auth/sessions')).body ?? [];
      const others = listed.filter((session) => !session.current).length;
      expect(others, 'other sessions of the account (two browsers of this journey)').toBeGreaterThanOrEqual(2);
      await expect(rows).toHaveCount(listed.length, { timeout: CONTENT_TIMEOUT });
      await expect(currentRow).toHaveCount(1);
      await expect(currentRow).toContainText(tr('account:sessions.current'));
      await expect(currentRow.getByRole('button')).toHaveCount(0);

      await card.getByRole('button', { name: tr('account:sessions.revoke_others'), exact: true }).click();
      const dialog = page.getByRole('dialog');
      await expect(dialog).toContainText(tr('account:sessions.revoke_others_message', { count: others }));
      const ended = countRequests(page, 'DELETE', /^\/api\/auth\/sessions\/[^/]+$/);
      await dialog.getByRole('button', { name: tr('account:sessions.revoke_others'), exact: true }).click();
      await expect(notificationWith(page, tr('account:sessions.revoked_others'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect(ended.count(), 'one DELETE per other session').toBe(others);
      await expect(rows).toHaveCount(1);
      await expect(card.getByText(tr('account:sessions.empty'), { exact: true })).toBeVisible();
      await expectSessionEnded(second);
      await expectSessionEnded(third);
      await expectSignedInAs(page, user.email);
    });

    await test.step('a session ended in the list ends that browser', async () => {
      const fourth = await signedIn();
      const endedId = await currentSessionId(fourth);
      // The list as loaded now: this browser and the new one.
      await page.reload();
      await expect(rows).toHaveCount(2, { timeout: CONTENT_TIMEOUT });
      await expect(otherRows).toHaveCount(1);
      const label = new RegExp(
        `^${escapeRegExp(tr('account:sessions.revoke_label', { device: DEVICE_MARK })).replace(DEVICE_MARK, '(.+)')}$`,
      );
      const button = otherRows.getByRole('button', { name: label });
      const device = label.exec((await button.getAttribute('aria-label')) ?? '')?.[1] ?? '';
      expect(device, 'the device named on the sign-out button').not.toBe('');
      await button.click();
      const dialog = page.getByRole('dialog');
      await expect(dialog).toContainText(tr('account:sessions.revoke_title'));
      await expect(dialog).toContainText(tr('account:sessions.revoke_message', { device }));
      const [deleted] = await Promise.all([
        apiResponse(page, 'DELETE', `/api/auth/sessions/${endedId}`),
        dialog.getByRole('button', { name: tr('account:sessions.revoke'), exact: true }).click(),
      ]);
      expect(deleted.status(), 'ending the session from the list').toBe(204);
      await expect(notificationWith(page, tr('account:sessions.revoked'))).toBeVisible();
      await expect(otherRows).toHaveCount(0);
      await expect(card.getByText(tr('account:sessions.empty'), { exact: true })).toBeVisible();
      await expectSessionEnded(fourth);
      // The server: the session is gone, and ending it again is a 404.
      const again = await api(page, `/api/auth/sessions/${endedId}`, { method: 'DELETE' });
      expect(again.status, 'ending the ended session again').toBe(404);
      expect(await auditSince(admin, mark, 'auth.session.revoked', endedId)).toHaveLength(1);
      await expectSignedInAs(page, user.email);
    });

    await closePages(pages);
    await expectAtBaseline(admin, user);
  } finally {
    await closePages(pages);
    await closePage(admin);
  }
});

// ---------------------------------------------------------------------------------------------
// 14 Recovery codes and turning two-step verification off
// ---------------------------------------------------------------------------------------------

/** On the two-step page: switches to the recovery code, types `code` and returns the answer to the verify call. */
async function verifyRecoveryCode(page: Page, code: string): Promise<Response> {
  const field = formField(page, tr('auth:mfa.recovery_label'));
  if (!(await field.isVisible())) {
    await page.getByRole('button', { name: tr('auth:mfa.use_recovery'), exact: true }).click();
  }
  await expect(page.getByText(tr('auth:mfa.recovery_subtitle'), { exact: true })).toBeVisible();
  await field.fill(code);
  const [response] = await Promise.all([
    apiResponse(page, 'POST', '/api/auth/mfa/verify'),
    page.getByRole('button', { name: tr('auth:mfa.submit'), exact: true }).click(),
  ]);
  return response;
}

test('14 recovery codes and turning two-step verification off', async ({ browser, accountUser }) => {
  const admin = await newSignedInPage(browser, ADMIN_B_EMAIL);
  const pages: Page[] = [];
  try {
    const user = await accountUser.get(browser, admin);
    const mark = await auditMark(admin);
    const page = await newSignedInPage(browser, user.email, { password: user.password });
    pages.push(page);

    await test.step('a wrong code does not enable two-step verification, and Cancel leaves it off', async () => {
      await openAccountSecurity(page);
      const card = page.getByTestId('mfa-card');
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_off'));
      await card.getByRole('button', { name: tr('account:mfa.start'), exact: true }).click();
      const setup = card.getByTestId('mfa-setup');
      await expect(setup.getByTestId('mfa-qr')).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const secret = ((await setup.getByTestId('mfa-secret').textContent()) ?? '').replace(/\s/g, '');
      const codeField = setup.getByLabel(tr('account:mfa.code_label'), { exact: true });
      const confirm = setup.getByRole('button', { name: tr('account:mfa.confirm'), exact: true });
      // Too short: refused in the page.
      const sent = countRequests(page, 'POST', '/api/auth/mfa/enable');
      await codeField.fill('123');
      await confirm.click();
      await expect(setup.getByText(tr('account:mfa.code_invalid_format'), { exact: true })).toBeVisible();
      expect(sent.count(), 'the page sent an incomplete code').toBe(0);
      // Six digits that are not the key's code: refused by the server.
      await codeField.fill(invalidTotp(secret));
      const [refused] = await Promise.all([apiResponse(page, 'POST', '/api/auth/mfa/enable'), confirm.click()]);
      expect(refused.status(), 'enabling with a wrong code').toBe(400);
      expect(await errorCodeOf(refused)).toBe('invalid_mfa_code');
      await expect(errorBox(setup, 'invalid_mfa_code')).toContainText(tr('errors:invalid_mfa_code'));
      await setup.getByRole('button', { name: tr('account:mfa.cancel'), exact: true }).click();
      await expect(setup).toHaveCount(0);
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_off'));
      expect((await me(page)).mfa_enabled).toBe(false);
    });

    const enrolment = await test.step('the user enables two-step verification', () => enrolMfa(page));
    // The first code signs in below and the last one a second browser; the others stay unused until new
    // codes replace them.
    const [firstCode, ...unusedCodes] = enrolment.recoveryCodes;
    const otherBrowserCode = unusedCodes.pop();
    if (firstCode === undefined || otherBrowserCode === undefined || unusedCodes.length < 2) {
      throw new Error('fewer than four recovery codes');
    }

    await test.step('"Cancel and sign out" on the two-step page ends the unfinished sign-in', async () => {
      await signOut(page);
      await submitLogin(page, user.email, user.password);
      await expect(page).toHaveURL(MFA_URL, { timeout: CONTENT_TIMEOUT });
      const [loggedOut] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/logout'),
        page.getByRole('button', { name: tr('auth:mfa.cancel'), exact: true }).click(),
      ]);
      expect(loggedOut.status(), 'cancelling the second step').toBe(204);
      await expect(page).toHaveURL(LOGIN_URL, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('auth:login.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect((await api(page, '/api/auth/me')).status, 'GET /api/auth/me after cancelling').toBe(401);
    });

    await test.step('a recovery code replaces the authenticator code', async () => {
      await submitLogin(page, user.email, user.password);
      await expect(page).toHaveURL(MFA_URL, { timeout: CONTENT_TIMEOUT });
      await page.getByRole('button', { name: tr('auth:mfa.use_recovery'), exact: true }).click();
      await expect(mfaCodeFields(page)).toHaveCount(0);
      // A malformed code is refused in the page; nothing is sent.
      const sent = countRequests(page, 'POST', '/api/auth/mfa/verify');
      await formField(page, tr('auth:mfa.recovery_label')).fill('abc');
      await page.getByRole('button', { name: tr('auth:mfa.submit'), exact: true }).click();
      await expect(page.getByRole('alert').filter({ hasText: tr('auth:mfa.recovery_invalid_format') })).toBeVisible();
      expect(sent.count(), 'the page sent a malformed recovery code').toBe(0);

      const verified = await verifyRecoveryCode(page, firstCode);
      expect(verified.status(), 'signing in with a recovery code').toBe(200);
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectSignedInAs(page, user.email);
      const [entry] = await auditSince(admin, mark, 'auth.mfa.verified', user.id);
      expect(entry?.details?.['method'], 'how the second step was passed').toBe('recovery_code');
      expect(entry?.details?.['recovery_codes_remaining']).toBe(enrolment.recoveryCodes.length - 1);
    });

    await test.step('the same recovery code is refused the second time', async () => {
      await signOut(page);
      await submitLogin(page, user.email, user.password);
      await expect(page).toHaveURL(MFA_URL, { timeout: CONTENT_TIMEOUT });
      const refused = await verifyRecoveryCode(page, firstCode);
      expect(refused.status(), 'the used recovery code again').toBe(400);
      expect(await errorCodeOf(refused)).toBe('invalid_mfa_code');
      await expect(page.getByRole('alert').filter({ hasText: tr('auth:mfa.invalid_code') })).toBeVisible();
      await expect(page).toHaveURL(MFA_URL);
      await expect(page.getByTestId('user-menu')).toHaveCount(0);
      await expect.poll(() => isEmpty(formField(page, tr('auth:mfa.recovery_label')))).toBe(true);
      // Back to the authenticator code, which still works.
      await page.getByRole('button', { name: tr('auth:mfa.use_totp'), exact: true }).click();
      await expect(mfaCodeFields(page)).toHaveCount(6);
      await completeMfa(page, user.email, enrolment.secret);
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    });

    const newCodes = await test.step('new recovery codes: the password and a code, shown once', async () => {
      // A second browser of the user, signed in with a recovery code: it stays signed in ("18a").
      const other = await newPage(browser);
      pages.push(other);
      await submitLogin(other, user.email, user.password);
      await expect(other).toHaveURL(MFA_URL, { timeout: CONTENT_TIMEOUT });
      expect((await verifyRecoveryCode(other, otherBrowserCode)).status(), 'the second browser').toBe(200);
      await expectSignedInAs(other, user.email);
      await openAccountSecurity(page);
      const sessionBefore = await currentSessionId(page);
      const card = page.getByTestId('mfa-card');
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_on'));
      await card.getByRole('button', { name: tr('account:mfa.new_codes'), exact: true }).click();
      const form = card
        .getByTestId('mfa-new-codes-form')
        .getByRole('form', { name: tr('account:mfa.new_codes'), exact: true });
      await expect(form).toContainText(tr('account:mfa.new_codes_text'));
      // One form at a time: the disable action waits until this one is closed.
      await expect(card.getByRole('button', { name: tr('account:mfa.disable'), exact: true })).toHaveCount(0);
      const submit = form.getByRole('button', { name: tr('account:mfa.new_codes_submit'), exact: true });
      const password = formField(form, tr('account:mfa.disable_password'));
      const code = formField(form, tr('account:mfa.disable_code'));
      const sent = countRequests(page, 'POST', '/api/auth/mfa/recovery-codes');
      // Empty: both fields are required, nothing is sent.
      await submit.click();
      await expect(form.getByText(tr('account:mfa.disable_required'), { exact: true })).toHaveCount(2);
      expect(sent.count(), 'the page sent an empty form').toBe(0);
      // A wrong password (with a valid recovery code, which stays unused): refused.
      await password.fill(`wrong-${randomPassword()}`);
      await code.fill(unusedCodes[0] ?? '');
      const [badPassword] = await Promise.all([apiResponse(page, 'POST', '/api/auth/mfa/recovery-codes'), submit.click()]);
      expect(badPassword.status(), 'new codes with a wrong password').toBe(400);
      expect(await errorCodeOf(badPassword)).toBe('invalid_password');
      await expect(errorBox(form, 'invalid_password')).toContainText(tr('errors:invalid_password'));
      // The right password with a wrong code: refused.
      await password.fill(user.password);
      await code.fill(invalidTotp(enrolment.secret));
      const [badCode] = await Promise.all([apiResponse(page, 'POST', '/api/auth/mfa/recovery-codes'), submit.click()]);
      expect(badCode.status(), 'new codes with a wrong code').toBe(400);
      expect(await errorCodeOf(badCode)).toBe('invalid_mfa_code');
      await expect(errorBox(form, 'invalid_mfa_code')).toContainText(tr('errors:invalid_mfa_code'));
      await expect(card.getByTestId('mfa-recovery-codes')).toHaveCount(0);

      // The password and the authenticator's code: ten new codes, shown once.
      const totpCode = await freshTotp(enrolment.secret, lastTotpStep(user.email));
      await code.fill(totpCode.code);
      await dismissNotifications(page);
      const [made] = await Promise.all([apiResponse(page, 'POST', '/api/auth/mfa/recovery-codes'), submit.click()]);
      expect(made.status(), 'new recovery codes').toBe(200);
      rememberTotpStep(user.email, totpCode.step);
      await expect(notificationWith(page, tr('account:mfa.new_codes_success'))).toBeVisible();
      const panel = card.getByTestId('mfa-recovery-codes');
      await expect(panel.getByTestId('mfa-old-codes-invalid')).toHaveText(tr('account:mfa.new_codes_replaced'));
      await expect(panel.getByRole('alert')).toContainText(tr('account:mfa.recovery_warning'));
      const items = panel.getByRole('list', { name: tr('account:mfa.recovery_list_label'), exact: true }).getByRole('listitem');
      await expect(items).toHaveCount(10);
      const shown = (await items.allTextContents()).map((item) => item.trim());
      // Compared without printing a code.
      expect(shown.every((item) => RECOVERY_CODE.test(item)), 'every new code has the form xxxx-xxxx').toBe(true);
      expect(new Set(shown).size, 'ten different codes').toBe(10);
      expect(shown.some((item) => enrolment.recoveryCodes.includes(item)), 'a new code repeats an old one').toBe(false);
      const answered = ((await made.json()) as { recovery_codes?: string[] }).recovery_codes ?? [];
      expect(answered.join('\n') === shown.join('\n'), 'the page shows the codes the server made').toBe(true);
      const download = await waitForDownload(page, () =>
        panel.getByRole('button', { name: tr('account:mfa.recovery_download'), exact: true }).click(),
      );
      expect(download.suggestedFilename()).toBe(tr('account:mfa.recovery_file_name'));
      const lines = (await downloadBytes(download)).toString('utf8').split('\r\n');
      expect(lines[0]).toBe(tr('account:mfa.recovery_file_header', { email: user.email }));
      expect(lines.slice(2, 12).join('\n') === shown.join('\n'), 'the file lists the new codes').toBe(true);
      await panel.getByRole('button', { name: tr('account:mfa.recovery_done'), exact: true }).click();
      await expect(panel).toHaveCount(0);
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_on'));
      // Shown once: a reload shows no codes (the server keeps only their hashes).
      await page.reload();
      await expect(pageHeading(page, tr('account:security.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_on'));
      await expect(card.getByTestId('mfa-recovery-codes')).toHaveCount(0);
      expect(sent.count(), 'requests sent: the wrong password, the wrong code and the accepted one').toBe(3);
      // This session goes on as it was, and the user's other browser stays signed in.
      expect(await currentSessionId(page), 'the session after making new codes').toBe(sessionBefore);
      await other.reload();
      await expectSignedInAs(other, user.email);
      expect((await api(other, '/api/cases')).status, 'the second browser after the new codes').toBe(200);

      const [entry] = await auditSince(admin, mark, 'auth.mfa.recovery_codes_regenerated', user.id);
      expect(entry?.details, 'the audit entry counts the codes, never names them').toEqual({
        method: 'totp',
        new_codes: 10,
        unused_codes_replaced: unusedCodes.length,
      });
      const failures = (await auditSince(admin, mark, 'auth.mfa.failure', user.id)).filter(
        (failure) => failure.details?.['stage'] === 'recovery_codes',
      );
      expect(failures.map((failure) => failure.details?.['reason']).sort()).toEqual(['bad_code', 'bad_password']);
      return shown;
    });
    const [signInCode, disableCode] = newCodes;
    if (signInCode === undefined || disableCode === undefined) throw new Error('fewer than two new recovery codes');

    await test.step('the old codes are refused at sign-in, a new one is accepted', async () => {
      await signOut(page);
      await submitLogin(page, user.email, user.password);
      await expect(page).toHaveURL(MFA_URL, { timeout: CONTENT_TIMEOUT });
      // As many old unused codes as `OLD_CODES_TRIED_AT_SIGN_IN` says: the first ones and the last.
      const tried =
        unusedCodes.length <= OLD_CODES_TRIED_AT_SIGN_IN
          ? unusedCodes
          : [...unusedCodes.slice(0, Math.max(0, OLD_CODES_TRIED_AT_SIGN_IN - 1)), unusedCodes[unusedCodes.length - 1] ?? ''];
      for (const [index, old] of tried.entries()) {
        const refused = await verifyRecoveryCode(page, old);
        expect(refused.status(), `old unused recovery code ${index + 1} of ${tried.length}`).toBe(400);
        expect(await errorCodeOf(refused)).toBe('invalid_mfa_code');
        await expect(page).toHaveURL(MFA_URL);
      }
      await expect(page.getByTestId('user-menu')).toHaveCount(0);
      const verified = await verifyRecoveryCode(page, signInCode);
      expect(verified.status(), 'signing in with a new recovery code').toBe(200);
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectSignedInAs(page, user.email);
      const [entry] = await auditSince(admin, mark, 'auth.mfa.verified', user.id);
      expect(entry?.details?.['method']).toBe('recovery_code');
      expect(entry?.details?.['recovery_codes_remaining'], 'new codes left').toBe(newCodes.length - 1);
    });

    await test.step('two-step verification is turned off with the password and a code', async () => {
      await openAccountSecurity(page);
      const card = page.getByTestId('mfa-card');
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_on'));
      await card.getByRole('button', { name: tr('account:mfa.disable'), exact: true }).click();
      const form = card.getByRole('form', { name: tr('account:mfa.disable'), exact: true });
      await expect(form).toContainText(tr('account:mfa.disable_text'));
      const submit = form.getByRole('button', { name: tr('account:mfa.disable_submit'), exact: true });
      const sent = countRequests(page, 'POST', '/api/auth/mfa/disable');
      // Empty: both fields are required.
      await submit.click();
      await expect(form.getByText(tr('account:mfa.disable_required'), { exact: true })).toHaveCount(2);
      expect(sent.count(), 'the page sent an empty form').toBe(0);
      // A wrong password: refused, and the code is not used up.
      await formField(form, tr('account:mfa.disable_password')).fill(`wrong-${randomPassword()}`);
      await formField(form, tr('account:mfa.disable_code')).fill(disableCode);
      const [refused] = await Promise.all([apiResponse(page, 'POST', '/api/auth/mfa/disable'), submit.click()]);
      expect(refused.status(), 'turning it off with a wrong password').toBe(400);
      expect(await errorCodeOf(refused)).toBe('invalid_password');
      await expect(errorBox(form, 'invalid_password')).toContainText(tr('errors:invalid_password'));
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_on'));
      // The password and the second of the new recovery codes.
      await formField(form, tr('account:mfa.disable_password')).fill(user.password);
      await formField(form, tr('account:mfa.disable_code')).fill(disableCode);
      const [disabled] = await Promise.all([apiResponse(page, 'POST', '/api/auth/mfa/disable'), submit.click()]);
      expect(disabled.status(), 'turning two-step verification off').toBe(204);
      await expect(notificationWith(page, tr('account:mfa.disabled_success'))).toBeVisible();
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_off'));
      await expect(card.getByRole('button', { name: tr('account:mfa.start'), exact: true })).toBeVisible();
      expect((await me(page)).mfa_enabled).toBe(false);
      const [entry] = await auditSince(admin, mark, 'auth.mfa.disabled', user.id);
      expect(entry?.details?.['self_service']).toBe(true);
    });

    await test.step('the next sign-in asks for the password only', async () => {
      await signOut(page);
      const login = await attemptSignIn(page, user.email, user.password);
      expect(login.status()).toBe(200);
      expect(((await login.json()) as { mfa_required?: boolean }).mfa_required).toBe(false);
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectSignedInAs(page, user.email);
    });

    await closePages(pages);
    await expectAtBaseline(admin, user);
  } finally {
    await closePages(pages);
    await closePage(admin);
  }
});

// ---------------------------------------------------------------------------------------------
// 15 Lockout and unlock
// ---------------------------------------------------------------------------------------------

/** Consecutive wrong passwords that lock an account (`LOCKOUT_THRESHOLD` of `api/auth.py`). */
const LOCKOUT_THRESHOLD = 5;
/** The first lock and the cap of its doubling, in seconds (`LOCKOUT_BASE` and `LOCKOUT_MAX` of `api/auth.py`). */
const LOCKOUT_BASE_S = 15 * 60;
const LOCKOUT_MAX_S = 4 * 60 * 60;
/**
 * With `E2E_CLI` (FU-29): after the first lock the journey ends each lock with the test-only command
 * `expire-lock` (the count of failed sign-ins stays) and types one more wrong password, up to this count:
 * 6 locks for 30 minutes, 7 for 60, 8 for 2 hours, 9 for 4 hours (the cap reached) and 10 still for 4
 * hours, not 8. Each wrong password is one failed sign-in of the IP; a lower count stops earlier.
 */
const LAST_FAILED_COUNT = 10;
/**
 * The counts after which the user tries the correct password and sees the translated wait ("Please try
 * again in 30 minutes.", then "… in 4 hours."); each try is one more failed sign-in of the IP. The other
 * locks are checked in the audit entries (`lock_seconds`).
 */
const WAIT_SHOWN_AT: readonly number[] = [LOCKOUT_THRESHOLD + 1, LAST_FAILED_COUNT];

/** The lock after `failedCount` consecutive failures, in seconds (`_lock_duration` of `api/auth.py`). */
function lockSeconds(failedCount: number): number {
  const exponent = Math.min(Math.max(failedCount - LOCKOUT_THRESHOLD, 0), 8);
  return Math.min(LOCKOUT_BASE_S * 2 ** exponent, LOCKOUT_MAX_S);
}

/** The details of audit entries that carry `failed_count`, ordered by it (entries of one second keep no order). */
function byFailedCount(entries: readonly AuditEntry[]): (Record<string, unknown> | null)[] {
  const count = (entry: AuditEntry) => Number(entry.details?.['failed_count']);
  return [...entries].sort((a, b) => count(a) - count(b)).map((entry) => entry.details);
}

/**
 * The correct password, typed while the account is locked for `lockS` seconds, is refused with
 * `429 too_many_attempts`, a `Retry-After` of at most `lockS` (and less than a minute below it) and the
 * translated wait; the page stays signed out.
 */
async function expectRefusedWhileLocked(page: Page, email: string, password: string, lockS: number): Promise<void> {
  const refused = await attemptSignIn(page, email, password);
  expect(refused.status(), 'the correct password while locked').toBe(429);
  expect(await errorCodeOf(refused)).toBe('too_many_attempts');
  const retryAfter = Number(refused.headers()['retry-after']);
  expect(retryAfter).toBeGreaterThan(lockS - 60);
  expect(retryAfter).toBeLessThanOrEqual(lockS);
  const alert = errorBox(page, 'too_many_attempts');
  await expect(alert).toContainText(tr('errors:too_many_attempts'));
  // For example "Please try again in 30 minutes." (the wait rounded up, so the whole lock's length).
  await expect(alert).toContainText(retryAfterHint(retryAfter));
  expect(retryAfterHint(retryAfter)).toBe(retryAfterHint(lockS));
  await expect(page.getByTestId('user-menu')).toHaveCount(0);
  expect((await api(page, '/api/auth/me')).status).toBe(401);
}

test('15 lockout after five wrong passwords and the admin unlocks', async ({ browser, accountUser }) => {
  // Chromium only (the product owner's answer of 2026-11-05, "5a"): the lockout is server logic, and
  // its 6 failed sign-ins per browser (13 with `E2E_CLI`) would take the three browsers of
  // `npm run e2e:browsers` over the 20 per 15 minutes and IP address. Delete this line to run it in
  // Firefox and WebKit as well.
  test.skip(test.info().project.name !== 'functional', 'the lockout journey runs in Chromium only');
  const admin = await newSignedInPage(browser, ADMIN_B_EMAIL);
  const pages: Page[] = [];
  try {
    const user = await accountUser.get(browser, admin);
    const mark = await auditMark(admin);
    const unlockItem = admin.getByRole('menuitem', { name: tr('admin:users.action.unlock.menu'), exact: true });
    /** What the journey did, for the audit check at the end (more with `E2E_CLI`). */
    let failedCount = 0;
    let lockedRefusals = 0;
    let endedLocks = 0;

    await test.step('the sign-in form checks its fields before it sends anything', async () => {
      const form = await newPage(browser);
      pages.push(form);
      const sent = countRequests(form, 'POST', '/api/auth/login');
      await form.goto('/login');
      await expect(pageHeading(form, tr('auth:login.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await form.locator('form button[type="submit"]').click();
      await expect(form.getByText(tr('auth:login.email_required'), { exact: true })).toBeVisible();
      await expect(form.getByText(tr('auth:login.password_required'), { exact: true })).toBeVisible();
      await form.locator('input[name="email"]').fill('not-an-address');
      await form.locator('input[name="password"]').fill('anything');
      await form.locator('form button[type="submit"]').click();
      await expect(form.getByText(tr('auth:login.email_invalid'), { exact: true })).toBeVisible();
      expect(sent.count(), 'sign-ins sent with missing or malformed fields').toBe(0);
    });

    await test.step('the admin is offered no unlock while the account is not locked', async () => {
      await openAdminUsers(admin);
      await expect(userRow(admin, user.email)).not.toContainText(tr('admin:users.locked'));
      await openUserActions(admin, user.email, user.fullName);
      await expect(unlockItem).toHaveCount(0);
      await admin.keyboard.press('Escape');
    });

    const page = await newPage(browser);
    pages.push(page);

    /** One more wrong password, refused with the same message as every other. */
    const typeWrongPassword = async () => {
      failedCount += 1;
      const refused = await attemptSignIn(page, user.email, `wrong-${failedCount}-${randomPassword()}`);
      expect(refused.status(), `wrong password ${failedCount}`).toBe(401);
      expect(await errorCodeOf(refused)).toBe('invalid_credentials');
      await expect(errorBox(page, 'invalid_credentials')).toContainText(tr('errors:invalid_credentials'));
    };

    await test.step('five wrong passwords: each refused with the same message, the fifth locks', async () => {
      while (failedCount < LOCKOUT_THRESHOLD) await typeWrongPassword();
      const row = await findUser(admin, user.email);
      expect(row?.failed_login_count).toBe(LOCKOUT_THRESHOLD);
      expect(row?.locked_until, 'locked after the fifth wrong password').not.toBeNull();
    });

    await test.step('the correct password is refused while locked, with the translated wait', async () => {
      // The first lock lasts 15 minutes (`LOCKOUT_BASE`): "Please try again in 15 minutes."
      await expectRefusedWhileLocked(page, user.email, user.password, LOCKOUT_BASE_S);
      lockedRefusals += 1;
    });

    await test.step('each further wrong password doubles the lock, up to 4 hours (expire-lock)', async () => {
      if (!cliAvailable('ending the sign-in lock with expire-lock (the doubled lock and the 4-hour cap)')) return;
      while (failedCount < LAST_FAILED_COUNT) {
        // The running lock ends now, as if it had run out (the test-only CLI command); the count stays.
        const ended = await runCli(['expire-lock', '--email', user.email]);
        expect(ended.exitCode, `expire-lock exited with ${ended.exitCode}: ${ended.stderr.trim()}`).toBe(0);
        expect(ended.stdout).toContain(`Ended the sign-in lock of ${user.email.toLowerCase()} in firm `);
        expect(ended.stdout).toContain(`failed_login_count ${failedCount} kept`);
        endedLocks += 1;
        if (endedLocks === 1) {
          // Admin > Users: the badge has gone with the lock, and the count of failed sign-ins is kept.
          await openAdminUsers(admin);
          await expect(userRow(admin, user.email)).not.toContainText(tr('admin:users.locked'));
          const row = await findUser(admin, user.email);
          expect(row?.locked_until, 'the lock ended by expire-lock').toBeNull();
          expect(row?.failed_login_count).toBe(LOCKOUT_THRESHOLD);
        }
        await typeWrongPassword();
        const row = await findUser(admin, user.email);
        expect(row?.failed_login_count).toBe(failedCount);
        expect(row?.locked_until, `locked again after wrong password ${failedCount}`).not.toBeNull();
        if (WAIT_SHOWN_AT.includes(failedCount)) {
          // 6: "Please try again in 30 minutes."; 10: "Please try again in 4 hours." (the cap, not 8 hours).
          await expectRefusedWhileLocked(page, user.email, user.password, lockSeconds(failedCount));
          lockedRefusals += 1;
        }
      }
      const ends = await auditSince(admin, mark, 'user.lock_expired', user.id);
      expect(ends.map((entry) => entry.actor), 'written by the command, without a user').toEqual(
        Array<null>(endedLocks).fill(null),
      );
      expect(byFailedCount(ends)).toEqual(
        Array.from({ length: endedLocks }, (_, i) => ({ failed_count: LOCKOUT_THRESHOLD + i, via: 'cli' })),
      );
    });

    await test.step('Admin > Users shows the lock; Unlock sign-in lets the user in at once', async () => {
      await openAdminUsers(admin);
      await expect(userRow(admin, user.email)).toContainText(tr('admin:users.locked'));
      await openUserActions(admin, user.email, user.fullName);
      await unlockItem.click();
      const dialog = await userActionDialog(admin, 'unlock');
      await expect(dialog).toContainText(tr('admin:users.action.unlock.message', { name: user.fullName }));
      const unlocked = await confirmUserAction(admin, 'unlock', 'POST', adminUserPath(user.id, 'unlock'));
      expect(unlocked.status(), 'unlocking the account').toBe(200);
      await expect(
        notificationWith(admin, tr('admin:users.action.unlock.success', { name: user.fullName })),
      ).toBeVisible();
      await expect(userRow(admin, user.email)).not.toContainText(tr('admin:users.locked'));
      const row = await findUser(admin, user.email);
      expect(row?.locked_until).toBeNull();
      expect(row?.failed_login_count).toBe(0);

      await signInAs(page, user.email, { password: user.password });
      await expectSignedInAs(page, user.email);
      // One lock per wrong password from the fifth on: 15 minutes, then doubled up to 4 hours.
      const locks = await auditSince(admin, mark, 'auth.login.locked', user.id);
      expect(byFailedCount(locks)).toEqual(
        Array.from({ length: failedCount - LOCKOUT_THRESHOLD + 1 }, (_, i) => ({
          failed_count: LOCKOUT_THRESHOLD + i,
          lock_seconds: lockSeconds(LOCKOUT_THRESHOLD + i),
        })),
      );
      const [unlockEntry] = await auditSince(admin, mark, 'user.unlocked', user.id);
      expect(unlockEntry?.details?.['was_locked']).toBe(true);
      const failures = await auditSince(admin, mark, 'auth.login.failure', user.id);
      expect(failures.map((entry) => entry.details?.['reason']).sort()).toEqual([
        ...Array<string>(failedCount).fill('bad_password'),
        ...Array<string>(lockedRefusals).fill('locked'),
      ]);
    });

    await closePages(pages);
    await expectAtBaseline(admin, user);
  } finally {
    await closePages(pages);
    await closePage(admin);
  }
});

// ---------------------------------------------------------------------------------------------
// 19 Profile: name and interface language
// ---------------------------------------------------------------------------------------------

test('19 sign-in return address and language, profile name and language', async ({ browser, accountUser }) => {
  const admin = await newSignedInPage(browser, ADMIN_B_EMAIL);
  const pages: Page[] = [];
  let caseId: string | null = null;
  /** A browser of the case's owner (the user), for the clean-up. */
  let owner: Page | null = null;
  try {
    const user = await accountUser.get(browser, admin);
    const mark = await auditMark(admin);
    const page = await newPage(browser);
    pages.push(page);

    await test.step('a page opened signed out is shown after the sign-in; an outside address is not', async () => {
      // An outside return address (as a phishing link would carry) ends on the dashboard.
      await page.goto(`/login?next=${encodeURIComponent('https://example.org/account/security')}`);
      await signInWithForm(page, user.email, user.password);
      await expect(page).toHaveURL(DASHBOARD_URL, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await signOut(page);
      // A page of the app opened signed out: the sign-in page keeps it as the return address.
      await page.goto('/account/security');
      await expect(page).toHaveURL(/\/login\?next=%2Faccount%2Fsecurity$/, { timeout: CONTENT_TIMEOUT });
      await signInWithForm(page, user.email, user.password);
      await expect(page).toHaveURL(/\/account\/security$/, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('account:security.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    });

    await test.step('the language picked on the sign-in page is saved to the account', async () => {
      await signOut(page);
      await ensureLanguage(page, 'hu');
      await expect(pageHeading(page, tr('auth:login.title', {}, 'hu'))).toBeVisible();
      expect((await findUser(admin, user.email))?.locale, 'nothing saved before the sign-in').toBe('en');
      const saved = page.waitForResponse(
        (response) => response.request().method() === 'PATCH' && new URL(response.url()).pathname === '/api/auth/me',
        { timeout: CONTENT_TIMEOUT },
      );
      await signInWithForm(page, user.email, user.password);
      expect((await saved).status(), 'saving the sign-in page language on the account').toBe(200);
      await expect(page.locator('html')).toHaveAttribute('lang', 'hu');
      // An explicit sign-out leaves no return address: the dashboard, not the page signed out of.
      await expect(page).toHaveURL(DASHBOARD_URL, { timeout: CONTENT_TIMEOUT });
      await expect(
        mainNavigation(page, 'hu').getByRole('link', { name: tr('nav.dashboard', {}, 'hu'), exact: true }),
      ).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect((await me(page)).locale).toBe('hu');
      await ensureLanguage(page, 'en');
      expect((await me(page)).locale).toBe('en');
    });

    const firm = (await me(page)).firm;
    const card = page.getByTestId('profile-card');
    const nameField = (language: 'en' | 'hu' = 'en') => formField(card, tr('account:profile.full_name', {}, language));
    const saveButton = (language: 'en' | 'hu' = 'en') =>
      card.getByRole('button', { name: tr('account:profile.save', {}, language), exact: true });
    const renamed = `E2E Renamed ${RUN_STAMP}`;

    await test.step('the profile shows the account and refuses an empty or too long name', async () => {
      await openAccountSecurity(page);
      await expect(card).toContainText(user.email);
      await expect(card).toContainText(`${firm.name} · ${tr('roles.lawyer')}`);
      await expect(card.getByTestId('profile-legal-profile')).toContainText(tr(`legal_profiles.${firm.legal_profile}`));
      await expect(nameField()).toHaveValue(user.fullName);
      await expect(saveButton(), 'nothing to save yet').toBeDisabled();
      const sent = countRequests(page, 'PATCH', '/api/auth/me');
      await nameField().fill('');
      await saveButton().click();
      await expect(card.getByText(tr('account:profile.full_name_required'), { exact: true })).toBeVisible();
      await nameField().fill('x'.repeat(201));
      await expect(card.getByText(tr('account:profile.full_name_too_long'), { exact: true })).toBeVisible();
      await saveButton().click();
      expect(sent.count(), 'the page saved an empty or too long name').toBe(0);
    });

    await test.step('a new name is saved and shown in the header and to the admin', async () => {
      await nameField().fill(renamed);
      const [saved] = await Promise.all([apiResponse(page, 'PATCH', '/api/auth/me'), saveButton().click()]);
      expect(saved.status(), 'saving the name').toBe(200);
      await expect(notificationWith(page, tr('account:profile.saved'))).toBeVisible();
      await expect(page.getByTestId('user-menu')).toContainText(renamed);
      expect((await me(page)).full_name).toBe(renamed);
      expect((await findUser(admin, user.email))?.full_name).toBe(renamed);
      const [entry] = await auditSince(admin, mark, 'user.updated', user.id);
      expect(entry?.details).toEqual({ fields: ['full_name'], self_service: true });
    });

    await test.step('the interface language chosen in the profile applies at once and is saved', async () => {
      const language = card.getByTestId('profile-language');
      // Hindi is machine-translated: the field says so before anything is saved.
      await language.selectOption('hi');
      await expect(card.getByText(tr('languages_review_hint'), { exact: true })).toBeVisible();
      await language.selectOption('hu');
      await expect(card.getByText(tr('languages_review_hint'), { exact: true })).toHaveCount(0);
      const [saved] = await Promise.all([apiResponse(page, 'PATCH', '/api/auth/me'), saveButton().click()]);
      expect(saved.status(), 'saving the interface language').toBe(200);
      await expect(page.locator('html')).toHaveAttribute('lang', 'hu', { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('account:security.title', {}, 'hu'))).toBeVisible();
      await expect(page).toHaveTitle(documentTitle(tr('account:security.title', {}, 'hu'), 'hu'));
      expect((await me(page)).locale).toBe('hu');
      // After a reload the account's language stays.
      await page.reload();
      await expect(pageHeading(page, tr('account:security.title', {}, 'hu'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      // Back to English, and the name back to the account user's own.
      await card.getByTestId('profile-language').selectOption('en');
      await nameField('hu').fill(user.fullName);
      const [restored] = await Promise.all([apiResponse(page, 'PATCH', '/api/auth/me'), saveButton('hu').click()]);
      expect(restored.status(), 'saving English and the name').toBe(200);
      await expect(page.locator('html')).toHaveAttribute('lang', 'en', { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('account:security.title'))).toBeVisible();
      await expect(page.getByTestId('user-menu')).toContainText(user.fullName);
      const account = await me(page);
      expect([account.locale, account.full_name]).toEqual(['en', user.fullName]);
    });

    // A deep page: the documents of a case of the user's own (a lawyer may make one; deleted at the end).
    const own = await createCaseViaApi(page, { title: uniqueName('E2E return address') });
    caseId = own.id;
    const documentsPath = `/cases/${own.id}/documents`;
    const withReturnPath = new RegExp(`/login\\?next=${escapeRegExp(encodeURIComponent(documentsPath))}$`);
    // A second browser of the user: it ends the first one's session "elsewhere" and deletes the case.
    const other = await newSignedInPage(browser, user.email, { password: user.password });
    pages.push(other);
    owner = other;

    await test.step('Sign out on a deep page leaves no return address, also after Back', async () => {
      // Opened (a page load of its own), then its Documents tab inside the app, as a user does.
      await page.goto(`/cases/${own.id}`);
      await expect(pageHeading(page, own.title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const documentsTab = page.getByRole('tab', { name: new RegExp(`^${escapeRegExp(tr('cases:tabs.documents'))}`) });
      await documentsTab.click();
      await expect(page).toHaveURL(new RegExp(`${escapeRegExp(documentsPath)}$`));
      // Signed out at once, before the Documents tab has rendered, and Back pressed before the sign-in page has
      // rendered: until OB-21 was fixed (docs/open-bugs.md), that left a blank page at the case's address in WebKit
      // and Chromium. Do not wait for the tab or the sign-in heading here: the journey checks that fix.
      await signOut(page);
      await expect(page).toHaveURL(LOGIN_WITHOUT_RETURN_PATH);
      await expect(notificationWith(page, tr('auth:logged_out'))).toBeVisible();
      // Back to the case (this page load), then to Account security (an earlier page load): the sign-in
      // page each time, without a return address (the product owner's answer of 2026-11-05, "17b").
      for (const back of ['the case', 'Account security, an earlier page load']) {
        await page.goBack();
        await expect(page, `Back to ${back}`).toHaveURL(LOGIN_WITHOUT_RETURN_PATH, { timeout: CONTENT_TIMEOUT });
        await expect(pageHeading(page, tr('auth:login.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      }
      await expect(page.getByTestId('user-menu')).toHaveCount(0);
    });

    await test.step('a link typed in after the sign-out: another account gets its own dashboard', async () => {
      // A link typed or pasted in keeps its return address, which only the account that signed out follows
      // ("16a"); journey 19's first step shows that account following one.
      await page.goto(documentsPath);
      await expect(page).toHaveURL(withReturnPath, { timeout: CONTENT_TIMEOUT });
      await signInWithForm(page, ADMIN_B_EMAIL, demoPassword());
      await expect(page).toHaveURL(DASHBOARD_URL, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect(page.url(), "the previous account's case in the address").not.toContain(own.id);
      expect((await me(page)).email).toBe(ADMIN_B_EMAIL);
      await signOut(page);
      await expect(page).toHaveURL(LOGIN_WITHOUT_RETURN_PATH);
    });

    /** With the user on the deep page: ends that session from the other browser and reloads the page. */
    const sessionEndedElsewhere = async (): Promise<void> => {
      await expect(pageHeading(page, own.title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect((await me(page)).email).toBe(user.email);
      const sessionId = await currentSessionId(page);
      const ended = await api(other, `/api/auth/sessions/${sessionId}`, { method: 'DELETE' });
      expect(ended.status, 'ending the session from the other browser').toBe(204);
      await page.reload();
      // The session ended without this browser signing out: the sign-in page keeps the page as `next`.
      await expect(page).toHaveURL(withReturnPath, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('auth:login.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    };

    await test.step('a session ended elsewhere keeps the return address: the same account follows it', async () => {
      await signInWithForm(page, user.email, user.password);
      await page.goto(documentsPath);
      await sessionEndedElsewhere();
      await signInWithForm(page, user.email, user.password);
      await expect(page).toHaveURL(new RegExp(`${escapeRegExp(documentsPath)}$`), { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, own.title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
    });

    await test.step('another account does not follow the return address', async () => {
      await sessionEndedElsewhere();
      await signInWithForm(page, ADMIN_B_EMAIL, demoPassword());
      await expect(page).toHaveURL(DASHBOARD_URL, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect(page.url(), "the previous account's case in the address").not.toContain(own.id);
      expect((await me(page)).email).toBe(ADMIN_B_EMAIL);
      await signOut(page);
    });

    await deleteCase(other, own.id);
    caseId = null;
    await closePages(pages);
    await expectAtBaseline(admin, user);
  } finally {
    // Best effort, as the owner in a browser of its own.
    if (caseId !== null && owner !== null) await cleanUpCase(owner, caseId);
    await closePages(pages);
    await closePage(admin);
  }
});

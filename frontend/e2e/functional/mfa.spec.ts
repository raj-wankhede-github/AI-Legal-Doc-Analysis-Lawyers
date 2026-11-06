/**
 * Journey 01: signing in with two-step verification.
 *
 * Firm B's admin invites a fresh lawyer on Admin > Users. The invitee opens the one-time link in a
 * browser of their own, sets name and password, and enables two-step verification on Account
 * security: the TOTP code is computed here from the key the setup step shows, and the recovery codes
 * are shown once. Signed out and in again, the password alone leads to the two-step page and opens
 * no data; a wrong code is refused with the translated error and the page stays; the code that
 * enabled two-step verification is refused once more (the replay guard: the server accepts each time
 * step once; the annotation `replay-guard` says whether the server's window still held that step); a
 * code of a later time step opens the dashboard. The admin then sees two-step verification on for the
 * account and deactivates it.
 *
 * The journey types the invitee's password and TOTP codes and shows the TOTP key and the recovery
 * codes, so this file keeps no Playwright trace and takes no failure screenshot (Playwright allows
 * these two options only for a whole file, hence a file of its own). Never print the password, the
 * key, a code or the invitation link.
 *
 * Data: one user (and its invitation) is added to firm B per run and deactivated at the end (in
 * `finally` through the API should the journey stop before).
 */
import type { Page } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { tr } from '../support/i18n';
import {
  api,
  apiResponse,
  closePage,
  DASHBOARD_URL,
  deactivateUserByEmail,
  enrolMfa,
  enterMfaCode,
  errorCodeOf,
  expect,
  failOnRateLimit,
  fillInvitation,
  freshTotp,
  INVITE_PATH,
  invalidTotp,
  mainNavigation,
  me,
  MFA_URL,
  mfaCodeFields,
  newPage,
  newSignedInPage,
  notificationWith,
  openInvitation,
  pageHeading,
  randomPassword,
  RUN_STAMP,
  signOut,
  submitInvitation,
  submitLogin,
  test,
  totp,
  totpStep,
  uniqueName,
} from './support';

// No trace and no failure screenshot: they would hold the password, the codes and the TOTP key.
test.use({ trace: 'off', screenshot: 'off' });

/** Firm B's admin (Horváth Legal) of the demo seed (`backend/verdictum/seed/data.py`) and the firm's domain. */
const ADMIN_B_EMAIL = 'admin@horvath-legal.example';
const FIRM_B_DOMAIN = 'horvath-legal.example';

// ---------------------------------------------------------------------------------------------
// 01 Sign-in with two-step verification
// ---------------------------------------------------------------------------------------------

test('01 sign-in with two-step verification', async ({ browser }) => {
  const email = `${uniqueName('e2e-mfa')}@${FIRM_B_DOMAIN}`;
  const fullName = `E2E Two-Step ${RUN_STAMP}`;
  const password = randomPassword();
  const admin = await newSignedInPage(browser, ADMIN_B_EMAIL);
  let invitee: Page | null = null;
  let invitationId: string | null = null;
  let deactivated = false;
  try {
    const adminAccount = await me(admin);
    expect(adminAccount.role, `${ADMIN_B_EMAIL} is not a firm admin`).toBe('admin');
    const firm = adminAccount.firm;

    const invitePath = await test.step('the firm B admin invites a lawyer on Admin > Users', async () => {
      await mainNavigation(admin).getByRole('link', { name: tr('nav.admin_users'), exact: true }).click();
      await expect(pageHeading(admin, tr('admin:users.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const form = admin.getByRole('form', { name: tr('admin:invitations.form_label'), exact: true });
      await form.getByLabel(tr('admin:invitations.email'), { exact: true }).fill(email);
      await form.getByLabel(tr('admin:invitations.role'), { exact: true }).selectOption('lawyer');
      const [created] = await Promise.all([
        apiResponse(admin, 'POST', '/api/admin/invitations'),
        form.getByRole('button', { name: tr('admin:invitations.submit'), exact: true }).click(),
      ]);
      failOnRateLimit('The invitation', 'invitation', created.status(), created.headers()['retry-after']);
      expect(created.status(), 'POST /api/admin/invitations').toBe(201);
      invitationId = ((await created.json()) as { id: string }).id;

      // The one-time link, shown once (the token is never printed).
      const result = admin.getByTestId('invite-link-result');
      await expect(result).toContainText(tr('admin:invitations.created_title', { email }));
      await expect(result).toContainText(tr('admin:invitations.link_once_warning'));
      const inviteUrl = await result.getByLabel(tr('admin:invitations.link_label'), { exact: true }).inputValue();
      const path = new URL(inviteUrl).pathname;
      expect(INVITE_PATH.test(path), 'the invitation link has the form <public URL>/invite/<token>').toBe(true);
      await expect(admin.getByTestId('invitation-row').filter({ hasText: email })).toContainText(tr('roles.lawyer'));
      await result.getByRole('button', { name: tr('admin:invitations.done'), exact: true }).click();
      await expect(result).toHaveCount(0);
      // The link's own origin is the deployment's public URL; the path is opened on the stack under test.
      return path;
    });

    const page = await newPage(browser);
    invitee = page;
    await test.step('the invitee sets name and password with the link, in a browser of their own', async () => {
      await openInvitation(page, invitePath);
      await expect(page.getByText(tr('auth:invite.subtitle', { firm: firm.name }), { exact: true })).toBeVisible();
      await expect(page.getByText(email, { exact: true })).toBeVisible();
      await fillInvitation(page, { fullName, password });
      // Every rule of the password policy is ticked.
      const policy = page.getByTestId('password-policy');
      await expect(policy.locator('[data-ok]')).toHaveCount(4);
      await expect(policy.locator('[data-ok="false"]')).toHaveCount(0);
      const accepted = await submitInvitation(page);
      expect(accepted.ok(), `accepting the invitation answered HTTP ${accepted.status()}`).toBe(true);
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('user-menu')).toContainText(fullName);
      const account = await me(page);
      expect(account.email).toBe(email);
      expect(account.role).toBe('lawyer');
      expect(account.firm.id).toBe(firm.id);
    });

    const enrolment = await test.step('the invitee enables two-step verification on Account security', async () => {
      // The status is off; the key of the setup step (QR code and manual entry) gives the code that
      // enables it; the ten recovery codes are shown once; the status turns on (see `enrolMfa`).
      const enrolled = await enrolMfa(page);
      return { secret: enrolled.secret, step: enrolled.step };
    });

    await test.step('signed out and in again, the password alone leads to the two-step page', async () => {
      await signOut(page);
      const [login] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/login'),
        submitLogin(page, email, password),
      ]);
      expect(login.status(), 'POST /api/auth/login').toBe(200);
      expect(((await login.json()) as { mfa_required?: boolean }).mfa_required).toBe(true);
      await expect(page).toHaveURL(MFA_URL, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('auth:mfa.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByText(tr('auth:mfa.subtitle'), { exact: true })).toBeVisible();
      await expect(page.getByTestId('user-menu')).toHaveCount(0);
      // The half-signed-in session opens no data.
      const cases = await api(page, '/api/cases');
      expect(cases.status, 'GET /api/cases before the second step').toBe(403);
      expect(cases.code).toBe('mfa_required');
    });

    // The six fields of the code (`PinInput`); typing a digit moves to the next, the sixth submits.
    const pins = mfaCodeFields(page);

    await test.step('a wrong code is refused with the translated error and the page stays', async () => {
      await expect(pins).toHaveCount(6);
      const refused = await enterMfaCode(page, invalidTotp(enrolment.secret));
      expect(refused.status(), 'POST /api/auth/mfa/verify with a wrong code').toBe(400);
      expect(await errorCodeOf(refused)).toBe('invalid_mfa_code');
      await expect(page.getByRole('alert').filter({ hasText: tr('auth:mfa.invalid_code') })).toBeVisible();
      await expect(page).toHaveURL(MFA_URL);
      await expect(pageHeading(page, tr('auth:mfa.title'))).toBeVisible();
      await expect(page.getByTestId('user-menu')).toHaveCount(0);
      await expect(pins.first()).toHaveValue('');
    });

    await test.step('the code that enabled two-step verification is refused once more (single use)', async () => {
      // The server accepts a code of the current time step and the one before or after it, and
      // each step once per user (`mfa_last_step`): inside that window only the replay guard refuses
      // the enrolment's code.
      const replayed = await enterMfaCode(page, totp(enrolment.secret, enrolment.step));
      expect(replayed.status(), 'POST /api/auth/mfa/verify with the code used for the enrolment').toBe(400);
      expect(await errorCodeOf(replayed)).toBe('invalid_mfa_code');
      await expect(page.getByRole('alert').filter({ hasText: tr('auth:mfa.invalid_code') })).toBeVisible();
      await expect(page).toHaveURL(MFA_URL);
      await expect(page.getByTestId('user-menu')).toHaveCount(0);
      await expect(pins.first()).toHaveValue('');
      // Whether the server still had the enrolment's step inside its window, by the response's
      // `Date` header (the server's clock; the browser's when there is none): outside it the code
      // would be refused anyway, and the refusal would not prove the replay guard.
      const serverStep = totpStep(Date.parse(replayed.headers()['date'] ?? '') || Date.now());
      const inWindow = serverStep <= enrolment.step + 1;
      test.info().annotations.push({
        type: 'replay-guard',
        description: inWindow
          ? "checked: the enrolment's code was refused inside the server's window, by the replay guard"
          : "not conclusive: the server's time step had already left the enrolment's window",
      });
    });

    await test.step('a code of a later time step opens the dashboard', async () => {
      // The enrolment used its time step; the server accepts each step once per user.
      const next = await freshTotp(enrolment.secret, enrolment.step);
      const verified = await enterMfaCode(page, next.code);
      expect(verified.status(), 'POST /api/auth/mfa/verify with a fresh code').toBe(200);
      await expect(page).toHaveURL(DASHBOARD_URL, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('user-menu')).toContainText(fullName);
      const account = await me(page);
      expect(account.email).toBe(email);
      expect(account.mfa_enabled).toBe(true);
      expect((await api(page, '/api/cases')).status, 'GET /api/cases after the second step').toBe(200);
    });

    await test.step('the admin sees two-step verification on and deactivates the account', async () => {
      await closePage(page);
      invitee = null;
      await admin.goto('/admin/users');
      const row = admin.getByTestId('user-row').filter({ hasText: email });
      await expect(row).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
      await expect(row).toHaveAttribute('data-active', 'true');
      await expect(row).toContainText(fullName);
      await expect(row).toContainText(tr('admin:users.mfa_on'));
      await row.getByRole('button', { name: tr('admin:users.actions_menu', { name: fullName }), exact: true }).click();
      await admin.getByRole('menuitem', { name: tr('admin:users.action.deactivate.menu'), exact: true }).click();
      const dialog = admin.getByTestId('user-action-modal');
      await expect(dialog).toHaveAttribute('data-action', 'deactivate');
      await expect(dialog).toContainText(tr('admin:users.action.deactivate.message', { name: fullName }));
      const [updated] = await Promise.all([
        apiResponse(admin, 'PATCH', /^\/api\/admin\/users\/[^/]+$/),
        dialog.getByRole('button', { name: tr('admin:users.action.deactivate.confirm'), exact: true }).click(),
      ]);
      expect(updated.status(), 'deactivating the account').toBe(200);
      deactivated = true;
      await expect(notificationWith(admin, tr('admin:users.action.deactivate.success', { name: fullName }))).toBeVisible();
      await expect(row).toHaveAttribute('data-active', 'false');
      await expect(row).toContainText(tr('admin:users.inactive'));
    });
  } finally {
    if (invitee) await closePage(invitee);
    // Housekeeping of a journey that stopped before its own deactivation step (best effort, through
    // the API): the account deactivated, or the invitation revoked if it was never accepted.
    if (invitationId && !deactivated) await deactivateUserByEmail(admin, email, invitationId);
    await closePage(admin);
  }
});

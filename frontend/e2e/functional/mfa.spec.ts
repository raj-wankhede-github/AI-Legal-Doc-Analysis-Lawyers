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
import { randomBytes } from 'node:crypto';
import { CONTENT_TIMEOUT } from '../support/app';
import { escapeRegExp, tr } from '../support/i18n';
import {
  api,
  apiJson,
  apiResponse,
  closePage,
  DASHBOARD_URL,
  errorCodeOf,
  expect,
  failOnRateLimit,
  freshTotp,
  invalidTotp,
  mainNavigation,
  me,
  newPage,
  newSignedInPage,
  notificationWith,
  openUserMenu,
  pageHeading,
  RUN_STAMP,
  signOut,
  submitLogin,
  test,
  totp,
  totpStep,
  uniqueName,
  type Me,
} from './support';

// No trace and no failure screenshot: they would hold the password, the codes and the TOTP key.
test.use({ trace: 'off', screenshot: 'off' });

/** Firm B's admin (Horváth Legal) of the demo seed (`backend/verdictum/seed/data.py`) and the firm's domain. */
const ADMIN_B_EMAIL = 'admin@horvath-legal.example';
const FIRM_B_DOMAIN = 'horvath-legal.example';

/** The one-time invitation link's path (`services/admin/invitations.py`: `<public URL>/invite/<token>`). */
const INVITE_PATH = /^\/invite\/[A-Za-z0-9_-]{16,512}$/;
/** The two-step verification page of the sign-in. */
const MFA_URL = /\/login\/mfa(?:[?#]|$)/;

// ---------------------------------------------------------------------------------------------
// Helpers of this file
// ---------------------------------------------------------------------------------------------

/**
 * The form field labelled `label` (exactly; a required field's label ends with Mantine's asterisk, which
 * is matched too).
 */
function field(page: Page, label: string) {
  return page.getByLabel(new RegExp(`^${escapeRegExp(label)}(?:\\s*\\*)?$`));
}

/** A strong, random password of the invitee (never printed): `Vd-` and 20 base64url characters, 23 in all. */
function randomPassword(): string {
  return `Vd-${randomBytes(15).toString('base64url')}`;
}

/** The fields of `GET /api/auth/me` journey 01 reads beyond {@link Me}. */
interface MeWithMfa extends Me {
  mfa_enabled: boolean;
}

/** A row of `GET /api/admin/users` (the fields the clean-up reads). */
interface AdminUserRow {
  id: string;
  email: string;
  is_active: boolean;
}

/**
 * Clean-up of a journey that stopped before its own deactivation step, through the API and best effort
 * (the admin page must still be signed in): deactivates the account `email` if the invitation was
 * accepted, else revokes the invitation `invitationId`.
 */
async function cleanUpInvitee(admin: Page, email: string, invitationId: string | null): Promise<void> {
  try {
    if (admin.isClosed()) return;
    const users = await api<AdminUserRow[]>(admin, '/api/admin/users');
    const user = (users.body ?? []).find((row) => row.email === email);
    if (user) {
      if (user.is_active) {
        await api(admin, `/api/admin/users/${encodeURIComponent(user.id)}`, {
          method: 'PATCH',
          json: { is_active: false },
        });
      }
    } else if (invitationId) {
      await api(admin, `/api/admin/invitations/${encodeURIComponent(invitationId)}`, { method: 'DELETE' });
    }
  } catch {
    // Housekeeping only: the account and the invitation belong to this run alone.
  }
}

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
      await page.goto(invitePath);
      await expect(pageHeading(page, tr('auth:invite.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByText(tr('auth:invite.subtitle', { firm: firm.name }), { exact: true })).toBeVisible();
      await expect(page.getByText(email, { exact: true })).toBeVisible();
      await field(page, tr('auth:invite.full_name')).fill(fullName);
      await field(page, tr('auth:invite.password')).fill(password);
      await field(page, tr('auth:invite.password_confirm')).fill(password);
      // Every rule of the password policy is ticked.
      const policy = page.getByTestId('password-policy');
      await expect(policy.locator('[data-ok]')).toHaveCount(4);
      await expect(policy.locator('[data-ok="false"]')).toHaveCount(0);
      const [accepted] = await Promise.all([
        apiResponse(page, 'POST', /^\/api\/invitations\/[^/]+\/accept$/),
        page.getByRole('button', { name: tr('auth:invite.submit'), exact: true }).click(),
      ]);
      failOnRateLimit('Accepting the invitation', 'invitation', accepted.status(), accepted.headers()['retry-after']);
      expect(accepted.ok(), `accepting the invitation answered HTTP ${accepted.status()}`).toBe(true);
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('user-menu')).toContainText(fullName);
      const account = await me(page);
      expect(account.email).toBe(email);
      expect(account.role).toBe('lawyer');
      expect(account.firm.id).toBe(firm.id);
    });

    const enrolment = await test.step('the invitee enables two-step verification on Account security', async () => {
      await openUserMenu(page);
      await page.getByRole('menuitem', { name: tr('nav.account_security'), exact: true }).click();
      await expect(pageHeading(page, tr('account:security.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const card = page.getByTestId('mfa-card');
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_off'));
      await card.getByRole('button', { name: tr('account:mfa.start'), exact: true }).click();

      // The setup step: QR code and the key for manual entry, from which the test computes the code.
      const setup = card.getByTestId('mfa-setup');
      await expect(setup.getByTestId('mfa-qr')).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const secret = ((await setup.getByTestId('mfa-secret').textContent()) ?? '').replace(/\s/g, '');
      expect(/^[A-Z2-7]{16,}$/.test(secret), 'the setup step shows a base32 key').toBe(true);
      const first = await freshTotp(secret);
      await setup.getByLabel(tr('account:mfa.code_label'), { exact: true }).fill(first.code);
      const [enabled] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/mfa/enable'),
        setup.getByRole('button', { name: tr('account:mfa.confirm'), exact: true }).click(),
      ]);
      expect(enabled.status(), 'POST /api/auth/mfa/enable with the computed code').toBe(200);
      await expect(notificationWith(page, tr('account:mfa.enabled_success'))).toBeVisible({ timeout: CONTENT_TIMEOUT });

      // The recovery codes, shown once: ten codes of the form xxxx-xxxx (checked in the page, never printed).
      const recovery = card.getByTestId('mfa-recovery-codes');
      await expect(recovery.getByRole('alert')).toContainText(tr('account:mfa.recovery_title'));
      await expect(recovery.getByRole('alert')).toContainText(tr('account:mfa.recovery_warning'));
      const codes = recovery.getByRole('list', { name: tr('account:mfa.recovery_list_label'), exact: true });
      await expect(codes.getByRole('listitem')).toHaveCount(10);
      const wellFormed = await codes
        .getByRole('listitem')
        .evaluateAll((items) => items.every((item) => /^[a-z0-9]{4}-[a-z0-9]{4}$/i.test((item.textContent ?? '').trim())));
      expect(wellFormed, 'every recovery code has the form xxxx-xxxx').toBe(true);
      await expect(card.getByTestId('mfa-status')).toHaveText(tr('account:mfa.status_on'));
      await recovery.getByRole('button', { name: tr('account:mfa.recovery_done'), exact: true }).click();
      await expect(recovery).toHaveCount(0);
      await expect(card).toContainText(tr('account:mfa.enabled_text'));
      expect((await apiJson<MeWithMfa>(page, '/api/auth/me')).mfa_enabled).toBe(true);
      return { secret, step: first.step };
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
    const pins = page.getByLabel(tr('auth:mfa.code_label'), { exact: true });

    await test.step('a wrong code is refused with the translated error and the page stays', async () => {
      await expect(pins).toHaveCount(6);
      await pins.first().click();
      const [refused] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/mfa/verify'),
        page.keyboard.type(invalidTotp(enrolment.secret)),
      ]);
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
      await pins.first().click();
      const [replayed] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/mfa/verify'),
        page.keyboard.type(totp(enrolment.secret, enrolment.step)),
      ]);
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
      await pins.first().click();
      const [verified] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/mfa/verify'),
        page.keyboard.type(next.code),
      ]);
      expect(verified.status(), 'POST /api/auth/mfa/verify with a fresh code').toBe(200);
      await expect(page).toHaveURL(DASHBOARD_URL, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('user-menu')).toContainText(fullName);
      const account = await apiJson<MeWithMfa>(page, '/api/auth/me');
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
    if (invitationId && !deactivated) await cleanUpInvitee(admin, email, invitationId);
    await closePage(admin);
  }
});

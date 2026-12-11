"""Authentication & account endpoints (``/api/auth/*``).

Security properties (spec §4):

* Login answers ``401 invalid_credentials`` for unknown e-mail, inactive account and wrong password alike, and
  always runs an Argon2 verification (dummy hash for unknown accounts) so timing does not reveal accounts.
* Per-account lockout: 5 consecutive failures lock the account for 15 min, doubling per further failure up to
  4 h (``429 too_many_attempts`` + ``Retry-After``). Unknown e-mails get an equivalent per-address limit so
  lockout behaviour is not an account-existence oracle. Failed attempts are also limited per IP (20 / 15 min).
* Sessions are rotated after MFA verification, MFA enrolment and password change; a password change or MFA
  enrolment revokes all other sessions. A password change also revokes the user's calendar subscription link
  (``services/hearing_feed.py``, FU-48).
* TOTP codes are single use (``mfa_last_step``); recovery codes are single use. MFA attempts are limited per
  session (10 / 15 min) and per user (20 / 15 min) so new logins cannot reset the budget.
* Wrong MFA codes / wrong current passwords return **400** (not 401) so the frontend does not treat them as an
  expired session.
* For an MFA user the correct password alone is not a sign-in: it is audited as ``auth.login.mfa_pending`` and
  leaves ``last_login_at`` alone. ``auth.login.success`` and ``last_login_at`` follow the second factor, so an
  admin can tell a stolen password without the code from a completed sign-in.
* ``too_many_attempts`` (shown as "the account has been temporarily locked") is used only on the sign-in path:
  login, MFA verification. Invitation acceptance (no account exists yet) and the limits of the signed-in
  account-security actions (password change, MFA setup, enable, disable and new recovery codes) count every
  request and lock nothing, so they answer the neutral ``rate_limited``.
* New recovery codes (``mfa/recovery-codes``) need the password and a second-factor code, like disabling MFA;
  the new set replaces every earlier code at once and is returned once. No code reaches the audit trail.
* ``GET /me`` re-issues the ``vd_csrf`` cookie when the browser's copy does not match the session (deleted or
  damaged cookie, master-key rotation), so reloading the app repairs ``403 csrf_failed``. The token is derived
  from the server-side session id, so this gives a caller nothing it could not already read.
* Switch account (the owner's decisions of 2026-11-04): one browser can be signed in to up to
  ``MAX_ACCOUNTS_PER_BROWSER`` accounts, also of different firms, with one active account for the whole
  browser (:mod:`verdictum.security.accounts`). ``login`` with ``add_account`` keeps the previous account in
  the background (``409 account_limit_reached`` at the limit, checked before the password);
  ``accounts/switch`` makes a background account active; ``logout`` ends the active account and promotes the
  next one; ``logout-all`` ends every account of the browser. Each account's audit rows go to its own firm,
  written with the tenant set to that firm.
"""

from __future__ import annotations

import hashlib
import math
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum import config
from verdictum.api.deps import (
    AuthContext,
    client_ip,
    enforce_rate_limit,
    get_auth,
    get_auth_allow_enrollment,
    get_auth_allow_pending,
    get_db,
    get_rate_limiter,
    get_settings,
    user_agent,
)
from verdictum.db import TENANT_KEY, set_tenant
from verdictum.errors import (
    AppError,
    bad_request,
    conflict,
    error_response,
    forbidden,
    not_found,
    too_many_requests,
    validation_failed,
)
from verdictum.languages import profile_spec
from verdictum.models import AuthSession, Firm, User
from verdictum.schemas.advocate_profile import AdvocateProfile, AdvocateProfileIn
from verdictum.schemas.auth import (
    AccountFirm,
    BrowserAccount,
    BrowserAccounts,
    FirmBrief,
    HearingReminderTimes,
    LoginRequest,
    LoginResponse,
    Me,
    MeEnvelope,
    MfaDisableRequest,
    MfaEnableRequest,
    MfaEnableResponse,
    MfaRecoveryCodesRequest,
    MfaRecoveryCodesResponse,
    MfaSetupResponse,
    MfaVerifyRequest,
    PasswordChangeRequest,
    SessionInfo,
    SwitchAccountRequest,
    UpdateMeRequest,
)
from verdictum.security import mfa
from verdictum.security.accounts import (
    ACCOUNTS_COOKIE,
    MAX_ACCOUNTS_PER_BROWSER,
    MAX_BACKGROUND_ACCOUNTS,
    BrowserSessions,
    SignedInAccount,
    clear_accounts_cookie,
    load_browser_sessions,
    parse_accounts_cookie,
    set_active_cookies,
    write_accounts_cookie,
)
from verdictum.security.crypto import DecryptionError
from verdictum.security.csrf import CSRF_COOKIE, CSRF_HEADER, csrf_token_for, verify_csrf
from verdictum.security.passwords import (
    dummy_verify,
    ensure_password_policy,
    hash_password,
    needs_rehash,
    verify_password,
)
from verdictum.security.sessions import (
    SESSION_COOKIE,
    SessionStatus,
    active_sessions,
    clear_session_cookies,
    create_session,
    resolve_session,
    revoke_session,
    revoke_user_sessions,
    rotate_session,
    set_csrf_cookie,
    set_session_cookies,
)
from verdictum.services import advocate_profile, audit, hearing_feed, hearing_reminders, usage
from verdictum.timeutils import utcnow

router = APIRouter(tags=["auth"])

LOGIN_IP_LIMIT = 20
LOGIN_WINDOW_S = 15 * 60
LOCKOUT_THRESHOLD = 5
LOCKOUT_BASE = timedelta(minutes=15)
LOCKOUT_MAX = timedelta(hours=4)
MFA_SESSION_LIMIT = 10
MFA_USER_LIMIT = 20
MFA_WINDOW_S = 15 * 60
PASSWORD_CHANGE_LIMIT = 5
PASSWORD_CHANGE_WINDOW_S = 15 * 60


def firm_brief(db: Session, firm: Firm) -> FirmBrief:
    """The firm part of ``Me``: its legal profile, the languages the profile allows, and ``ai_available``.

    ``ai_available`` adds up the month's AI usage, whose rows are under RLS, so ``db`` must be scoped to
    ``firm`` (the auth dependencies call ``set_tenant``; the sign-in endpoints call it once the user is
    known). Without that, PostgreSQL would show no usage and the flag would always say available.
    """
    if db.info.get(TENANT_KEY) != str(firm.id):
        raise RuntimeError(f"the session tenant is not firm {firm.id}; call verdictum.db.set_tenant first")
    spec = profile_spec(firm.legal_profile)
    return FirmBrief(
        id=firm.id,
        name=firm.name,
        mfa_required=firm.mfa_required,
        legal_profile=spec.code,
        default_content_language=firm.default_content_language,
        document_languages=list(spec.document_languages),
        output_languages=list(spec.output_languages),
        ocr_vision_fallback=bool(firm.ocr_vision_fallback),
        ai_available=not usage.budget_exceeded(db, firm),
        hearing_reminder_times=_reminder_times(firm) if spec.hearing_diary else None,
    )


def _reminder_times(firm: Firm) -> HearingReminderTimes:
    """When the firm's hearing reminders are sent (its own hours, else the deployment defaults; FU-51)."""
    settings = config.get_settings()
    return HearingReminderTimes(
        timezone=profile_spec(firm.legal_profile).timezone,
        evening_hour=hearing_reminders.evening_hour(firm, settings),
        morning_enabled=bool(firm.hearing_morning_reminders),
        morning_hour=hearing_reminders.morning_hour(firm, settings),
    )


def build_me(db: Session, user: User, firm: Firm, session: AuthSession) -> Me:
    """The ``Me`` payload for ``user`` in the context of ``session`` (``db`` scoped to ``firm``, see
    :func:`firm_brief`)."""
    return Me(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        locale=user.locale,
        mfa_enabled=user.mfa_enabled,
        mfa_verified=bool(session.mfa_verified),
        mfa_enrollment_required=bool(firm.mfa_required and not user.mfa_enabled),
        hearing_reminders=(
            bool(user.hearing_reminders) if profile_spec(firm.legal_profile).hearing_diary else None
        ),
        hearing_reminders_morning=(
            bool(user.hearing_reminders_morning) if profile_spec(firm.legal_profile).hearing_diary else None
        ),
        firm=firm_brief(db, firm),
    )


def _invalid_credentials() -> AppError:
    return AppError("invalid_credentials", 401, "Invalid e-mail or password")


def _too_many_attempts(retry_after: int) -> AppError:
    return too_many_requests(
        retry_after, code="too_many_attempts", message="Too many attempts, try again later"
    )


def _lock_duration(failed_count: int) -> timedelta:
    exponent = min(max(failed_count - LOCKOUT_THRESHOLD, 0), 8)
    return min(LOCKOUT_BASE * (1 << exponent), LOCKOUT_MAX)


def _email_key(email: str) -> str:
    return hashlib.sha256(email.encode("utf-8")).hexdigest()[:32]


def revoke_cookie_session(request: Request, db: Session) -> None:
    """Revoke the session the browser currently holds (fresh login / invitation acceptance)."""
    token = request.cookies.get(SESSION_COOKIE)
    session, status = resolve_session(db, token, get_settings(request))
    if session is not None and status in (SessionStatus.VALID, SessionStatus.EXPIRED):
        revoke_session(session)


def _account_limit_reached() -> AppError:
    return conflict(
        "account_limit_reached",
        f"This browser is already signed in to {MAX_ACCOUNTS_PER_BROWSER} accounts",
        {"max_accounts": MAX_ACCOUNTS_PER_BROWSER},
    )


def _background_after_login(
    request: Request, db: Session, browser: BrowserSessions, user: User, *, add_account: bool
) -> list[SignedInAccount]:
    """The background accounts once ``user`` has signed in (the caller writes ``vd_accounts``).

    With ``add_account`` the previous active account, if usable, MFA-complete and of another user, moves to
    the front; otherwise it is revoked as before. A background session of ``user`` itself is revoked (no
    duplicates), and so is one that would not fit (it would otherwise stay valid without a cookie).
    """
    previous = browser.active
    background = list(browser.background)
    if add_account and previous is not None and not previous.mfa_pending and previous.user.id != user.id:
        background.insert(0, previous)
    else:
        revoke_cookie_session(request, db)
    kept: list[SignedInAccount] = []
    for account in background:
        if account.user.id == user.id or len(kept) == MAX_BACKGROUND_ACCOUNTS:
            revoke_session(account.session)
        else:
            kept.append(account)
    return kept


def _activate_account(
    db: Session,
    request: Request,
    response: Response,
    browser: BrowserSessions,
    target: SignedInAccount,
    background: list[SignedInAccount],
    *,
    reason: str | None = None,
) -> None:
    """Make ``target`` the browser's active account, ``background`` the rest; audit and commit.

    The audit row goes to the target's firm with the tenant set to it (RLS), and names no other account: they
    may belong to another firm. The session's tenant stays the target's firm afterwards.
    """
    settings = get_settings(request)
    target.session.last_seen_at = utcnow()
    details: dict[str, int | str] = {"accounts": 1 + len(background)}
    if reason is not None:
        details["reason"] = reason
    set_tenant(db, target.firm.id)
    audit.record(
        db,
        action="auth.account.switched",
        actor=target.user,
        firm_id=target.firm.id,
        target_type="session",
        target_id=target.session.id,
        request=request,
        details=details,
    )
    db.commit()
    request.state.user_id = str(target.user.id)
    set_active_cookies(response, target, settings)
    write_accounts_cookie(response, [a.token for a in background], settings, current=browser.raw_accounts)


def _verify_second_factor(user: User, code: str, request: Request) -> str | None:
    """Check a TOTP or recovery code; on success consume it and return the method name."""
    settings = get_settings(request)
    if mfa.looks_like_totp(code):
        if user.mfa_secret_enc is None:
            return None
        try:
            secret = mfa.decrypt_secret(user.mfa_secret_enc, user_id=user.id, settings=settings)
        except DecryptionError:
            return None
        step = mfa.verify_totp(secret, code, now=utcnow(), last_step=user.mfa_last_step)
        if step is None:
            return None
        user.mfa_last_step = step
        return "totp"
    remaining = mfa.consume_recovery_code(user.mfa_recovery_hashes, code, settings)
    if remaining is None:
        return None
    user.mfa_recovery_hashes = remaining
    return "recovery_code"


# --------------------------------------------------------------------------- login / logout
@router.post("/login", response_model=LoginResponse)
def login(
    body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)
) -> LoginResponse:
    settings = get_settings(request)
    browser = load_browser_sessions(db, request, settings)
    if body.add_account and browser.count >= MAX_ACCOUNTS_PER_BROWSER:
        # Before the password: no Argon2, no audit, no rate-limit hit. It describes only this browser.
        raise _account_limit_reached()
    limiter = get_rate_limiter(request)
    ip_key = f"login:ip:{client_ip(request)}"
    ip_state = limiter.peek(ip_key, LOGIN_IP_LIMIT, LOGIN_WINDOW_S)
    if not ip_state.allowed:
        raise _too_many_attempts(ip_state.retry_after)

    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email)) if len(email) <= 254 else None
    now = utcnow()

    if user is None or not user.is_active:
        unknown_key = f"login:unknown:{_email_key(email)}"
        unknown_state = limiter.peek(unknown_key, LOCKOUT_THRESHOLD, LOGIN_WINDOW_S)
        if not unknown_state.allowed:
            limiter.hit(ip_key, LOGIN_IP_LIMIT, LOGIN_WINDOW_S)
            raise _too_many_attempts(unknown_state.retry_after)
        dummy_verify(body.password)
        limiter.hit(ip_key, LOGIN_IP_LIMIT, LOGIN_WINDOW_S)
        limiter.hit(unknown_key, LOCKOUT_THRESHOLD, LOGIN_WINDOW_S)
        audit.record(
            db,
            action="auth.login.failure",
            actor=user,
            firm_id=user.firm_id if user else None,
            target_type="user" if user else None,
            target_id=user.id if user else None,
            request=request,
            details={"reason": "inactive" if user else "unknown_account"},
        )
        db.commit()
        raise _invalid_credentials()

    if user.locked_until is not None and user.locked_until > now:
        limiter.hit(ip_key, LOGIN_IP_LIMIT, LOGIN_WINDOW_S)
        audit.record(
            db,
            action="auth.login.failure",
            actor=user,
            firm_id=user.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"reason": "locked"},
        )
        db.commit()
        raise _too_many_attempts(math.ceil((user.locked_until - now).total_seconds()))

    if not verify_password(user.password_hash, body.password):
        limiter.hit(ip_key, LOGIN_IP_LIMIT, LOGIN_WINDOW_S)
        user.failed_login_count = (user.failed_login_count or 0) + 1
        audit.record(
            db,
            action="auth.login.failure",
            actor=user,
            firm_id=user.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"reason": "bad_password", "failed_count": user.failed_login_count},
        )
        if user.failed_login_count >= LOCKOUT_THRESHOLD:
            duration = _lock_duration(user.failed_login_count)
            user.locked_until = now + duration
            audit.record(
                db,
                action="auth.login.locked",
                actor=user,
                firm_id=user.firm_id,
                target_type="user",
                target_id=user.id,
                request=request,
                details={
                    "lock_seconds": int(duration.total_seconds()),
                    "failed_count": user.failed_login_count,
                },
            )
        db.commit()
        raise _invalid_credentials()

    # ---- correct password
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.failed_login_count = 0
    user.locked_until = None
    mfa_pending = bool(user.mfa_enabled)
    if not mfa_pending:
        # An MFA user is signed in only after the second factor (``mfa_verify`` sets it then).
        user.last_login_at = now
    background = _background_after_login(request, db, browser, user, add_account=body.add_account)
    issued = create_session(
        db,
        user=user,
        settings=settings,
        mfa_verified=not mfa_pending,
        ip=client_ip(request),
        user_agent=user_agent(request),
    )
    details: dict[str, bool] = {"mfa_pending": mfa_pending}
    if body.add_account:
        details["add_account"] = True
    audit.record(
        db,
        action="auth.login.mfa_pending" if mfa_pending else "auth.login.success",
        actor=user,
        firm_id=user.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details=details,
    )
    db.commit()
    set_session_cookies(response, issued, settings)
    write_accounts_cookie(response, [a.token for a in background], settings, current=browser.raw_accounts)
    if user.mfa_enabled:
        return LoginResponse(mfa_required=True, user=None)
    set_tenant(db, user.firm_id)  # signed in: ``me`` reads the firm's own AI usage (RLS)
    return LoginResponse(mfa_required=False, user=build_me(db, user, user.firm, issued.session))


@router.post("/mfa/verify", response_model=MeEnvelope)
def mfa_verify(
    body: MfaVerifyRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_auth_allow_pending),
    db: Session = Depends(get_db),
) -> MeEnvelope:
    if not auth.mfa_pending:
        raise conflict("mfa_not_pending", "This session does not need MFA verification")
    enforce_rate_limit(
        request, f"mfa:session:{auth.session.id}", MFA_SESSION_LIMIT, MFA_WINDOW_S, code="too_many_attempts"
    )
    enforce_rate_limit(
        request, f"mfa:user:{auth.user.id}", MFA_USER_LIMIT, MFA_WINDOW_S, code="too_many_attempts"
    )
    user = auth.user
    method = _verify_second_factor(user, body.code, request)
    if method is None:
        audit.record(
            db,
            action="auth.mfa.failure",
            actor=user,
            firm_id=user.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"stage": "login"},
        )
        db.commit()
        raise bad_request("invalid_mfa_code", "The verification code is invalid")
    settings = get_settings(request)
    issued = rotate_session(
        db,
        auth.session,
        user=user,
        settings=settings,
        mfa_verified=True,
        ip=client_ip(request),
        user_agent=user_agent(request),
    )
    audit.record(
        db,
        action="auth.mfa.verified",
        actor=user,
        firm_id=user.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"method": method, "recovery_codes_remaining": len(user.mfa_recovery_hashes or [])},
    )
    # The sign-in is complete only now; the password step recorded ``auth.login.mfa_pending``.
    user.last_login_at = utcnow()
    audit.record(
        db,
        action="auth.login.success",
        actor=user,
        firm_id=user.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"mfa_pending": False, "mfa_method": method},
    )
    db.commit()
    set_session_cookies(response, issued, settings)
    return MeEnvelope(user=build_me(db, user, auth.firm, issued.session))


@router.post("/logout", status_code=204, response_class=Response)
def logout(
    request: Request, auth: AuthContext = Depends(get_auth_allow_pending), db: Session = Depends(get_db)
) -> Response:
    """Sign out of the active account only. The next background account, if one is still signed in, becomes
    active (the SPA re-probes ``GET /me`` to learn which); otherwise every session cookie is cleared."""
    settings = get_settings(request)
    revoke_session(auth.session)
    audit.record(
        db,
        action="auth.logout",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="session",
        target_id=auth.session.id,
        request=request,
    )
    db.commit()
    response = Response(status_code=204)
    browser = load_browser_sessions(db, request, settings)
    if browser.background:
        target, *rest = browser.background
        _activate_account(db, request, response, browser, target, rest, reason="sign_out")
        return response
    db.commit()  # expired background sessions the lookup revoked
    set_tenant(db, None)
    clear_session_cookies(response, settings)
    clear_accounts_cookie(response, settings)
    return response


@router.post("/logout-all", status_code=204, response_class=Response)
def logout_all(request: Request, db: Session = Depends(get_db)) -> Response:
    """Sign out of every account of this browser, the active and the background ones (idempotent).

    No auth dependency, as nothing may stand in the way of signing out; while the active session is valid the
    request still needs its CSRF token. One ``auth.logout`` per account, in that account's own firm.
    """
    settings = get_settings(request)
    active_token = request.cookies.get(SESSION_COOKIE)
    active, active_status = resolve_session(db, active_token, settings)
    if (
        active is not None
        and active_status is SessionStatus.VALID
        and not verify_csrf(request.headers.get(CSRF_HEADER), active.id, settings)
    ):
        raise forbidden("CSRF token missing or invalid", code="csrf_failed")
    held = [(active, active_status)] + [
        resolve_session(db, token, settings)
        for token in parse_accounts_cookie(request.cookies.get(ACCOUNTS_COOKIE), active_token=active_token)
    ]
    for session, status in held:
        if session is None:
            continue
        revoke_session(session)
        if status is not SessionStatus.VALID:
            continue  # expired: revoked without an audit row, as the auth dependency does
        set_tenant(db, session.firm_id)
        audit.record(
            db,
            action="auth.logout",
            actor=session.user_id,
            firm_id=session.firm_id,
            target_type="session",
            target_id=session.id,
            request=request,
            details={"all_accounts": True},
        )
        db.commit()
    db.commit()
    set_tenant(db, None)
    response = Response(status_code=204)
    clear_session_cookies(response, settings)
    clear_accounts_cookie(response, settings)
    return response


# --------------------------------------------------------------------------- switch account
def _browser_account(account: SignedInAccount, *, active: bool) -> BrowserAccount:
    return BrowserAccount(
        session_id=account.session.id,
        user_id=account.user.id,
        full_name=account.user.full_name,
        email=account.user.email,
        role=account.user.role,
        firm=AccountFirm(
            id=account.firm.id, name=account.firm.name, legal_profile=account.firm.legal_profile
        ),
        active=active,
        mfa_pending=account.mfa_pending,
    )


@router.get("/accounts", response_model=BrowserAccounts)
def list_accounts(request: Request, response: Response, db: Session = Depends(get_db)) -> BrowserAccounts:
    """The accounts signed in in this browser: the active one first (also while MFA-pending), then the
    background ones. Signed out: an empty list. Looking is not use, so no ``last_seen_at`` changes."""
    settings = get_settings(request)
    browser = load_browser_sessions(db, request, settings)
    db.commit()  # expired sessions the lookup revoked
    write_accounts_cookie(
        response, [a.token for a in browser.background], settings, current=browser.raw_accounts
    )
    accounts = [_browser_account(a, active=False) for a in browser.background]
    if browser.active is not None:
        accounts.insert(0, _browser_account(browser.active, active=True))
    return BrowserAccounts(accounts=accounts, max_accounts=MAX_ACCOUNTS_PER_BROWSER)


@router.post("/accounts/switch", response_model=MeEnvelope)
def switch_account(
    body: SwitchAccountRequest, request: Request, response: Response, db: Session = Depends(get_db)
) -> Response | MeEnvelope:
    """Make one of the browser's background accounts the active one (for every tab; no token rotation).

    While the active session is valid the request needs its CSRF token; without one (signed out of the active
    account, the others still signed in) the Origin check is the defence, as for login. Anything but a valid
    background account of this browser is ``404``; its own active account answers its ``Me`` unchanged.
    """
    settings = get_settings(request)
    browser = load_browser_sessions(db, request, settings)
    if (
        browser.active_session is not None
        and browser.active_status is SessionStatus.VALID
        and not verify_csrf(request.headers.get(CSRF_HEADER), browser.active_session.id, settings)
    ):
        raise forbidden("CSRF token missing or invalid", code="csrf_failed")
    background_tokens = [a.token for a in browser.background]
    if browser.active is not None and browser.active.session.id == body.session_id:
        db.commit()  # expired background sessions the lookup revoked
        write_accounts_cookie(response, background_tokens, settings, current=browser.raw_accounts)
        set_tenant(db, browser.active.firm.id)
        return MeEnvelope(user=build_me(db, browser.active.user, browser.active.firm, browser.active.session))
    target = browser.find_background(body.session_id)
    if target is None:
        db.commit()
        missing = error_response("not_found", 404, "Not found")
        write_accounts_cookie(missing, background_tokens, settings, current=browser.raw_accounts)
        return missing
    background = [a for a in browser.background if a is not target]
    previous = browser.active
    if previous is not None:
        if previous.mfa_pending:
            revoke_session(previous.session)  # a half-finished sign-in is not kept
        else:
            background.insert(0, previous)
    _activate_account(db, request, response, browser, target, background)
    return MeEnvelope(user=build_me(db, target.user, target.firm, target.session))


# --------------------------------------------------------------------------- profile
@router.get("/me", response_model=Me)
def get_me(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_auth_allow_pending),
    db: Session = Depends(get_db),
) -> Me:
    settings = get_settings(request)
    if not verify_csrf(request.cookies.get(CSRF_COOKIE), auth.session.id, settings):
        # Deleted, damaged or signed with a rotated key: hand the session's token out again.
        set_csrf_cookie(response, csrf_token_for(auth.session.id, settings), settings)
    return build_me(db, auth.user, auth.firm, auth.session)


@router.patch("/me", response_model=Me)
def update_me(
    body: UpdateMeRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Me:
    if not profile_spec(auth.firm.legal_profile).hearing_diary:
        unavailable = [
            name
            for name in ("hearing_reminders", "hearing_reminders_morning")
            if getattr(body, name) is not None
        ]
        if unavailable:  # no hearings to remind (Hungary)
            raise validation_failed({name: ["not_available"] for name in unavailable})
    changed: list[str] = []
    if body.full_name is not None and body.full_name != auth.user.full_name:
        auth.user.full_name = body.full_name
        changed.append("full_name")
    if body.locale is not None and body.locale != auth.user.locale:
        auth.user.locale = body.locale
        changed.append("locale")
    if body.hearing_reminders is not None and body.hearing_reminders != auth.user.hearing_reminders:
        auth.user.hearing_reminders = body.hearing_reminders
        changed.append("hearing_reminders")
    if (
        body.hearing_reminders_morning is not None
        and body.hearing_reminders_morning != auth.user.hearing_reminders_morning
    ):
        auth.user.hearing_reminders_morning = body.hearing_reminders_morning
        changed.append("hearing_reminders_morning")
    if changed:
        audit.record(
            db,
            action="user.updated",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="user",
            target_id=auth.user.id,
            request=request,
            details={"fields": changed, "self_service": True},
        )
        db.commit()
    return build_me(db, auth.user, auth.firm, auth.session)


@router.get("/me/advocate-profile", response_model=AdvocateProfile)
def get_advocate_profile(auth: AuthContext = Depends(get_auth)) -> AdvocateProfile:
    """The signed-in user's own advocate details for court papers (``{{advocate.…}}`` placeholders)."""
    return AdvocateProfile(**advocate_profile.profile_of(auth.user))


@router.put("/me/advocate-profile", response_model=AdvocateProfile)
def put_advocate_profile(
    body: AdvocateProfileIn,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> AdvocateProfile:
    """Replace the signed-in user's advocate details (audited ``user.updated`` with the changed field names,
    never their values)."""
    changed = advocate_profile.update_profile(auth.user, body.model_dump())
    if changed:
        audit.record(
            db,
            action="user.updated",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="user",
            target_id=auth.user.id,
            request=request,
            details={"fields": [f"advocate_profile.{name}" for name in changed], "self_service": True},
        )
        db.commit()
    return AdvocateProfile(**advocate_profile.profile_of(auth.user))


@router.post("/password", status_code=204, response_class=Response)
def change_password(
    body: PasswordChangeRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    enforce_rate_limit(
        request, f"password:user:{auth.user.id}", PASSWORD_CHANGE_LIMIT, PASSWORD_CHANGE_WINDOW_S
    )
    user = auth.user
    if not verify_password(user.password_hash, body.current_password):
        audit.record(
            db,
            action="auth.password.failure",
            actor=user,
            firm_id=user.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
        )
        db.commit()
        raise bad_request("invalid_current_password", "The current password is incorrect")
    ensure_password_policy(body.new_password, email=user.email, field="new_password")
    if verify_password(user.password_hash, body.new_password):
        raise AppError(
            "weak_password",
            422,
            "The new password must differ from the current one",
            {"field": "new_password", "reasons": ["password_unchanged"]},
        )
    settings = get_settings(request)
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = utcnow()
    revoked = revoke_user_sessions(db, user.id, except_session_id=auth.session.id)
    issued = rotate_session(
        db,
        auth.session,
        user=user,
        settings=settings,
        mfa_verified=auth.session.mfa_verified,
        ip=client_ip(request),
        user_agent=user_agent(request),
    )
    audit.record(
        db,
        action="auth.password.changed",
        actor=user,
        firm_id=user.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"other_sessions_revoked": revoked},
    )
    # Whoever held the old password may have made a subscription link: it stops working too.
    hearing_feed.revoke_feed(db, user=user, actor=user, reason="password_changed", request=request)
    db.commit()
    response = Response(status_code=204)
    set_session_cookies(response, issued, settings)
    return response


# --------------------------------------------------------------------------- MFA enrolment
@router.post("/mfa/setup", response_model=MfaSetupResponse)
def mfa_setup(
    request: Request, auth: AuthContext = Depends(get_auth_allow_enrollment), db: Session = Depends(get_db)
) -> MfaSetupResponse:
    user = auth.user
    if user.mfa_enabled:
        raise conflict("mfa_already_enabled", "Multi-factor authentication is already enabled")
    enforce_rate_limit(request, f"mfa-setup:user:{user.id}", 10, MFA_WINDOW_S)
    settings = get_settings(request)
    secret = mfa.generate_secret()
    user.mfa_pending_secret_enc = mfa.encrypt_secret(secret, user_id=user.id, settings=settings)
    db.commit()
    return MfaSetupResponse(secret=secret, otpauth_uri=mfa.provisioning_uri(secret, user.email))


@router.post("/mfa/enable", response_model=MfaEnableResponse)
def mfa_enable(
    body: MfaEnableRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_auth_allow_enrollment),
    db: Session = Depends(get_db),
) -> MfaEnableResponse:
    user = auth.user
    if user.mfa_enabled:
        raise conflict("mfa_already_enabled", "Multi-factor authentication is already enabled")
    enforce_rate_limit(request, f"mfa:user:{user.id}", MFA_USER_LIMIT, MFA_WINDOW_S)
    if user.mfa_pending_secret_enc is None:
        raise conflict("mfa_setup_required", "Start MFA setup first")
    settings = get_settings(request)
    try:
        secret = mfa.decrypt_secret(user.mfa_pending_secret_enc, user_id=user.id, settings=settings)
    except DecryptionError as exc:
        user.mfa_pending_secret_enc = None
        db.commit()
        raise conflict("mfa_setup_required", "Start MFA setup again") from exc
    step = mfa.verify_totp(secret, body.code, now=utcnow(), last_step=None)
    if step is None:
        audit.record(
            db,
            action="auth.mfa.failure",
            actor=user,
            firm_id=user.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"stage": "enrolment"},
        )
        db.commit()
        raise bad_request("invalid_mfa_code", "The verification code is invalid")
    codes = mfa.generate_recovery_codes()
    user.mfa_secret_enc = user.mfa_pending_secret_enc
    user.mfa_pending_secret_enc = None
    user.mfa_enabled = True
    user.mfa_last_step = step
    user.mfa_recovery_hashes = [mfa.hash_recovery_code(code, settings) for code in codes]
    revoked = revoke_user_sessions(db, user.id, except_session_id=auth.session.id)
    issued = rotate_session(
        db,
        auth.session,
        user=user,
        settings=settings,
        mfa_verified=True,
        ip=client_ip(request),
        user_agent=user_agent(request),
    )
    audit.record(
        db,
        action="auth.mfa.enabled",
        actor=user,
        firm_id=user.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"other_sessions_revoked": revoked},
    )
    db.commit()
    set_session_cookies(response, issued, settings)
    return MfaEnableResponse(recovery_codes=codes)


@router.post("/mfa/disable", status_code=204, response_class=Response)
def mfa_disable(
    body: MfaDisableRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    user = auth.user
    if auth.firm.mfa_required:
        raise bad_request("mfa_required_by_firm", "Your firm requires multi-factor authentication")
    if not user.mfa_enabled:
        raise conflict("mfa_not_enabled", "Multi-factor authentication is not enabled")
    enforce_rate_limit(request, f"mfa:user:{user.id}", MFA_USER_LIMIT, MFA_WINDOW_S)
    if not verify_password(user.password_hash, body.password):
        audit.record(
            db,
            action="auth.mfa.failure",
            actor=user,
            firm_id=user.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"stage": "disable", "reason": "bad_password"},
        )
        db.commit()
        raise bad_request("invalid_password", "The password is incorrect")
    if _verify_second_factor(user, body.code, request) is None:
        audit.record(
            db,
            action="auth.mfa.failure",
            actor=user,
            firm_id=user.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"stage": "disable", "reason": "bad_code"},
        )
        db.commit()
        raise bad_request("invalid_mfa_code", "The verification code is invalid")
    user.mfa_enabled = False
    user.mfa_secret_enc = None
    user.mfa_pending_secret_enc = None
    user.mfa_recovery_hashes = None
    user.mfa_last_step = None
    audit.record(
        db,
        action="auth.mfa.disabled",
        actor=user,
        firm_id=user.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"self_service": True},
    )
    db.commit()
    return Response(status_code=204)


@router.post("/mfa/recovery-codes", response_model=MfaRecoveryCodesResponse)
def mfa_recovery_codes(
    body: MfaRecoveryCodesRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> MfaRecoveryCodesResponse:
    """A new set of recovery codes, shown once; every earlier code stops working at the same moment.

    The same proof as ``mfa/disable`` (the password and a TOTP or recovery code), and allowed when the firm
    requires MFA, as MFA stays on. Other sessions are kept, as when MFA is disabled: the secret and the
    sessions' second factor are unchanged, and a user who fears a stolen session ends it on Account security.
    """
    user = auth.user
    if not user.mfa_enabled:
        raise conflict("mfa_not_enabled", "Multi-factor authentication is not enabled")
    enforce_rate_limit(request, f"mfa:user:{user.id}", MFA_USER_LIMIT, MFA_WINDOW_S)
    if not verify_password(user.password_hash, body.password):
        audit.record(
            db,
            action="auth.mfa.failure",
            actor=user,
            firm_id=user.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"stage": "recovery_codes", "reason": "bad_password"},
        )
        db.commit()
        raise bad_request("invalid_password", "The password is incorrect")
    method = _verify_second_factor(user, body.code, request)
    if method is None:
        audit.record(
            db,
            action="auth.mfa.failure",
            actor=user,
            firm_id=user.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"stage": "recovery_codes", "reason": "bad_code"},
        )
        db.commit()
        raise bad_request("invalid_mfa_code", "The verification code is invalid")
    settings = get_settings(request)
    replaced = len(user.mfa_recovery_hashes or [])  # unused codes left (after the one just used, if any)
    codes = mfa.generate_recovery_codes()
    user.mfa_recovery_hashes = [mfa.hash_recovery_code(code, settings) for code in codes]
    audit.record(
        db,
        action="auth.mfa.recovery_codes_regenerated",
        actor=user,
        firm_id=user.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"method": method, "new_codes": len(codes), "unused_codes_replaced": replaced},
    )
    db.commit()
    return MfaRecoveryCodesResponse(recovery_codes=codes)


# --------------------------------------------------------------------------- sessions
@router.get("/sessions", response_model=list[SessionInfo])
def list_sessions(
    request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[SessionInfo]:
    return [
        SessionInfo(
            id=s.id,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            ip=s.ip,
            user_agent=s.user_agent,
            current=s.id == auth.session.id,
        )
        for s in active_sessions(db, auth.user.id, get_settings(request))
    ]


@router.delete("/sessions/{session_id}", status_code=204, response_class=Response)
def revoke_my_session(
    session_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    target = db.scalar(
        select(AuthSession).where(
            AuthSession.id == session_id,
            AuthSession.user_id == auth.user.id,
            AuthSession.firm_id == auth.firm_id,
            AuthSession.revoked_at.is_(None),
        )
    )
    if target is None:
        raise not_found()
    revoke_session(target)
    audit.record(
        db,
        action="auth.session.revoked",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="session",
        target_id=target.id,
        request=request,
        details={"current": target.id == auth.session.id},
    )
    db.commit()
    response = Response(status_code=204)
    if target.id == auth.session.id:
        clear_session_cookies(response, get_settings(request))
    return response

"""Several accounts signed in in one browser ("Switch account").

The browser holds one **active** account (``vd_session`` and ``vd_csrf``, see
:mod:`verdictum.security.sessions`) and up to ``MAX_ACCOUNTS_PER_BROWSER - 1`` **background** accounts. The
raw session tokens of the background accounts travel in one more cookie, ``vd_accounts`` (HttpOnly,
SameSite=Strict, ``Path=/api``, browser-session), most recently active first, joined with ``.``. Nothing is
stored beyond the ordinary ``auth_sessions`` rows, so there is no schema change.

* The cookie is never trusted: an oversized value is ignored as a whole, malformed and repeated tokens and the
  active token are dropped, and a token counts only while its session is valid, its user active and of the
  session's firm, its second factor complete, and its user not signed in already. Expired sessions are revoked
  (as :func:`verdictum.api.deps.get_auth` does); anything dropped leaves the cookie the next time a response
  rewrites it.
* Whole browser (the owner's decision of 2026-11-04): one active account per browser; switching moves every
  tab to it. A tab that still shows the previous account names its user in ``X-Verdictum-User``; a request for
  another user than the active one fails with ``409 account_changed`` (``verdictum.api.deps``).
* Kept alive by use (the owner's decision of 2026-11-04): when the active session's ``last_seen_at`` is
  refreshed (at most once a minute), every background session that is still valid is refreshed with it.
  Nothing idle-expired or revoked is revived, and the absolute expiry never moves.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.responses import Response

from verdictum.config import Settings
from verdictum.models import AuthSession, Firm, User
from verdictum.security.csrf import csrf_token_for
from verdictum.security.sessions import (
    SESSION_COOKIE,
    IssuedSession,
    SessionStatus,
    hash_token,
    resolve_session,
    revoke_session,
    set_session_cookies,
)
from verdictum.timeutils import utcnow

ACCOUNTS_COOKIE = "vd_accounts"
ACCOUNTS_COOKIE_PATH = "/api"
MAX_ACCOUNTS_PER_BROWSER = 3
MAX_BACKGROUND_ACCOUNTS = MAX_ACCOUNTS_PER_BROWSER - 1
EXPECTED_USER_HEADER = "X-Verdictum-User"
_SEPARATOR = "."
_MAX_COOKIE_LENGTH = 1024
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{20,256}")


@dataclass(frozen=True)
class SignedInAccount:
    """One account the browser is signed in to: its raw token (from a cookie), session, user and firm."""

    token: str
    session: AuthSession
    user: User
    firm: Firm

    @property
    def mfa_pending(self) -> bool:
        """MFA is enabled but this session has not completed the second factor."""
        return bool(self.user.mfa_enabled and not self.session.mfa_verified)


@dataclass(frozen=True)
class BrowserSessions:
    """What the cookies of one request hold, resolved and checked by :func:`load_browser_sessions`.

    ``active_session`` and ``active_status`` are the plain lookup of ``vd_session`` (CSRF decisions need the
    session even when it is not a usable account); ``active`` is set only for a usable account (valid session,
    active user of the session's firm), MFA-pending or not. ``background`` holds the usable, MFA-complete
    background accounts in cookie order.
    """

    raw_accounts: str | None
    active_token: str | None
    active_session: AuthSession | None
    active_status: SessionStatus
    active: SignedInAccount | None
    background: tuple[SignedInAccount, ...]

    @property
    def count(self) -> int:
        """The number of accounts signed in in this browser (an MFA-pending active one included)."""
        return len(self.background) + (1 if self.active is not None else 0)

    def find_background(self, session_id: uuid.UUID) -> SignedInAccount | None:
        return next((a for a in self.background if a.session.id == session_id), None)


# --------------------------------------------------------------------------- parsing and resolving
def parse_accounts_cookie(raw: str | None, *, active_token: str | None = None) -> list[str]:
    """The background tokens of a ``vd_accounts`` value, syntactically checked only.

    A value longer than 1024 characters is ignored as a whole; tokens that do not look like session tokens,
    repeated tokens and the active token are dropped; at most ``MAX_BACKGROUND_ACCOUNTS`` are kept.
    """
    if not raw or len(raw) > _MAX_COOKIE_LENGTH:
        return []
    tokens: list[str] = []
    for part in raw.split(_SEPARATOR):
        if not _TOKEN_RE.fullmatch(part) or part == active_token or part in tokens:
            continue
        tokens.append(part)
        if len(tokens) == MAX_BACKGROUND_ACCOUNTS:
            break
    return tokens


def _resolve_account(
    db: Session, token: str | None, settings: Settings, *, now: datetime
) -> tuple[AuthSession | None, SessionStatus, SignedInAccount | None]:
    """Resolve one token like the auth dependency does: expired sessions and sessions of an inactive (or
    moved) user are revoked (the caller commits)."""
    session, status = resolve_session(db, token, settings, now=now)
    if session is None or token is None:
        return None, status, None
    if status is SessionStatus.EXPIRED:
        revoke_session(session, now=now)
        return session, status, None
    user = db.get(User, session.user_id)
    if user is None or not user.is_active or user.firm_id != session.firm_id:
        revoke_session(session, now=now)
        return session, status, None
    firm = db.get(Firm, user.firm_id)
    if firm is None:
        return session, status, None
    return session, status, SignedInAccount(token=token, session=session, user=user, firm=firm)


def load_browser_sessions(
    db: Session, request: Request, settings: Settings, *, now: datetime | None = None
) -> BrowserSessions:
    """Resolve ``vd_session`` and ``vd_accounts`` of ``request``. Revokes what has expired (not committed);
    touches no ``last_seen_at`` (looking is not use)."""
    current = now or utcnow()
    active_token = request.cookies.get(SESSION_COOKIE)
    raw_accounts = request.cookies.get(ACCOUNTS_COOKIE)
    active_session, active_status, active = _resolve_account(db, active_token, settings, now=current)
    seen_users = {active.user.id} if active is not None else set()
    background: list[SignedInAccount] = []
    for token in parse_accounts_cookie(raw_accounts, active_token=active_token):
        _, _, account = _resolve_account(db, token, settings, now=current)
        if account is None or account.mfa_pending or account.user.id in seen_users:
            continue
        seen_users.add(account.user.id)
        background.append(account)
    return BrowserSessions(
        raw_accounts=raw_accounts,
        active_token=active_token,
        active_session=active_session,
        active_status=active_status,
        active=active,
        background=tuple(background),
    )


def keep_background_alive(
    db: Session, raw: str | None, settings: Settings, *, active_token: str | None, now: datetime
) -> int:
    """Set ``last_seen_at = now`` on every background session of ``raw`` that is still valid at ``now`` (not
    revoked, not past ``expires_at``, not idle-expired). Returns how many rows changed (not committed)."""
    tokens = parse_accounts_cookie(raw, active_token=active_token)
    if not tokens:
        return 0
    idle = timedelta(minutes=settings.session_idle_minutes)
    rows = db.scalars(select(AuthSession).where(AuthSession.token_hash.in_([hash_token(t) for t in tokens])))
    touched = 0
    for session in rows:
        if session.revoked_at is not None or now >= session.expires_at or now - session.last_seen_at > idle:
            continue
        if session.last_seen_at < now:
            session.last_seen_at = now
            touched += 1
    return touched


def names_another_user(header_value: str | None, user_id: uuid.UUID) -> bool:
    """True when ``X-Verdictum-User`` is present and does not name ``user_id`` (a malformed value counts as
    another user). Without the header there is nothing to compare."""
    if header_value is None:
        return False
    try:
        return uuid.UUID(header_value.strip()) != user_id
    except ValueError:
        return True


# --------------------------------------------------------------------------- cookies
def set_active_cookies(response: Response, account: SignedInAccount, settings: Settings) -> None:
    """Make ``account`` the browser's active account: ``vd_session`` and ``vd_csrf`` (no token rotation)."""
    issued = IssuedSession(
        session=account.session, token=account.token, csrf_token=csrf_token_for(account.session.id, settings)
    )
    set_session_cookies(response, issued, settings)


def write_accounts_cookie(
    response: Response, tokens: list[str], settings: Settings, *, current: str | None
) -> None:
    """Set ``vd_accounts`` to ``tokens`` (deleted when empty), unless the browser already holds that value."""
    value = _SEPARATOR.join(tokens[:MAX_BACKGROUND_ACCOUNTS])
    if value == (current or ""):
        return
    if not value:
        clear_accounts_cookie(response, settings)
        return
    response.set_cookie(
        ACCOUNTS_COOKIE,
        value,
        path=ACCOUNTS_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )


def clear_accounts_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        ACCOUNTS_COOKIE,
        path=ACCOUNTS_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )


__all__ = [
    "ACCOUNTS_COOKIE",
    "ACCOUNTS_COOKIE_PATH",
    "EXPECTED_USER_HEADER",
    "MAX_ACCOUNTS_PER_BROWSER",
    "MAX_BACKGROUND_ACCOUNTS",
    "BrowserSessions",
    "SignedInAccount",
    "clear_accounts_cookie",
    "keep_background_alive",
    "load_browser_sessions",
    "names_another_user",
    "parse_accounts_cookie",
    "set_active_cookies",
    "write_accounts_cookie",
]

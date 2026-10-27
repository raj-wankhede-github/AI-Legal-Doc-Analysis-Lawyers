"""Server-side sessions with opaque tokens.

* Token: ``secrets.token_urlsafe(32)`` (256 bits) in the ``vd_session`` cookie; the DB stores only its
  SHA-256.
* Expiry: idle timeout (``last_seen_at`` refreshed at most once a minute) and an absolute lifetime that
  survives rotation (rotating never extends the absolute expiry).
* Rotation: after MFA verification, password change and MFA enrolment (prevents session fixation).
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.responses import Response

from verdictum.config import Settings
from verdictum.models import AuthSession, User
from verdictum.security.csrf import CSRF_COOKIE, csrf_token_for
from verdictum.timeutils import utcnow

SESSION_COOKIE = "vd_session"
TOUCH_INTERVAL = timedelta(minutes=1)
_MAX_TOKEN_LENGTH = 256
USER_AGENT_MAX = 300


class SessionStatus(StrEnum):
    VALID = "valid"
    MISSING = "missing"
    INVALID = "invalid"
    EXPIRED = "expired"


@dataclass(frozen=True)
class IssuedSession:
    """A freshly created session together with the secrets that go into cookies (never persisted)."""

    session: AuthSession
    token: str
    csrf_token: str


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(
    db: Session,
    *,
    user: User,
    settings: Settings,
    mfa_verified: bool,
    ip: str | None = None,
    user_agent: str | None = None,
    expires_at: datetime | None = None,
) -> IssuedSession:
    """Create and add (not commit) a session row for ``user``."""
    now = utcnow()
    token = generate_token()
    session = AuthSession(
        id=uuid.uuid4(),
        user_id=user.id,
        firm_id=user.firm_id,
        token_hash=hash_token(token),
        created_at=now,
        last_seen_at=now,
        expires_at=expires_at or now + timedelta(hours=settings.session_absolute_hours),
        mfa_verified=mfa_verified,
        ip=ip,
        user_agent=(user_agent or None) and user_agent[:USER_AGENT_MAX],
    )
    db.add(session)
    return IssuedSession(session=session, token=token, csrf_token=csrf_token_for(session.id, settings))


def resolve_session(
    db: Session, token: str | None, settings: Settings, *, now: datetime | None = None
) -> tuple[AuthSession | None, SessionStatus]:
    """Look up a session by raw token and classify it. Expired sessions are returned with ``EXPIRED``."""
    if not token:
        return None, SessionStatus.MISSING
    if len(token) > _MAX_TOKEN_LENGTH:
        return None, SessionStatus.INVALID
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    if session is None or session.revoked_at is not None:
        return None, SessionStatus.INVALID
    current = now or utcnow()
    if current >= session.expires_at:
        return session, SessionStatus.EXPIRED
    if current - session.last_seen_at > timedelta(minutes=settings.session_idle_minutes):
        return session, SessionStatus.EXPIRED
    return session, SessionStatus.VALID


def touch_session(session: AuthSession, *, now: datetime | None = None) -> bool:
    """Refresh ``last_seen_at`` (at most once per minute). Returns True when the row changed."""
    current = now or utcnow()
    if current - session.last_seen_at >= TOUCH_INTERVAL:
        session.last_seen_at = current
        return True
    return False


def revoke_session(session: AuthSession, *, now: datetime | None = None) -> None:
    if session.revoked_at is None:
        session.revoked_at = now or utcnow()


def rotate_session(
    db: Session,
    old: AuthSession,
    *,
    user: User,
    settings: Settings,
    mfa_verified: bool,
    ip: str | None = None,
    user_agent: str | None = None,
) -> IssuedSession:
    """Replace ``old`` with a new token. The absolute expiry of the original login is preserved."""
    revoke_session(old)
    return create_session(
        db,
        user=user,
        settings=settings,
        mfa_verified=mfa_verified,
        ip=ip,
        user_agent=user_agent,
        expires_at=old.expires_at,
    )


def revoke_user_sessions(
    db: Session,
    user_id: uuid.UUID,
    *,
    except_session_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> int:
    """Revoke every active session of ``user_id`` (optionally keeping one). Returns the number revoked."""
    stmt = (
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now or utcnow())
        .execution_options(synchronize_session="fetch")
    )
    if except_session_id is not None:
        stmt = stmt.where(AuthSession.id != except_session_id)
    result = db.execute(stmt)
    return int(getattr(result, "rowcount", 0) or 0)


def active_sessions(db: Session, user_id: uuid.UUID, settings: Settings) -> list[AuthSession]:
    """Non-revoked, non-expired sessions of a user, newest first."""
    now = utcnow()
    idle_cutoff = now - timedelta(minutes=settings.session_idle_minutes)
    rows = db.scalars(
        select(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
            AuthSession.last_seen_at >= idle_cutoff,
        )
        .order_by(AuthSession.created_at.desc())
    )
    return list(rows)


# --------------------------------------------------------------------------- cookies
def set_session_cookies(response: Response, issued: IssuedSession, settings: Settings) -> None:
    """``vd_session`` (HttpOnly) + ``vd_csrf`` (readable by JS). Both SameSite=Strict, Path=/,
    browser-session."""
    response.set_cookie(
        SESSION_COOKIE,
        issued.token,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )
    set_csrf_cookie(response, issued.csrf_token, settings)


def set_csrf_cookie(response: Response, csrf_token: str, settings: Settings) -> None:
    """``vd_csrf`` alone, with the attributes :func:`set_session_cookies` gives it. ``GET /api/auth/me``
    re-issues it this way when the browser's copy no longer matches the session."""
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite="strict",
    )


def clear_session_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE, path="/", secure=settings.cookie_secure, httponly=True, samesite="strict"
    )
    response.delete_cookie(
        CSRF_COOKIE, path="/", secure=settings.cookie_secure, httponly=False, samesite="strict"
    )

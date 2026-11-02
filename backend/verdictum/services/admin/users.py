"""User administration: list, change role or active state, reset MFA, revoke sessions, unlock.

A firm always keeps at least one active administrator (409 ``last_admin``); concurrent admin changes
are serialized with a row lock on the firm (:func:`verdictum.services.firm_lock.lock_firm`).
Administrators cannot deactivate themselves or reset their own MFA (409 ``cannot_modify_self``).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.api.deps import AuthContext
from verdictum.config import Settings
from verdictum.errors import conflict, not_found
from verdictum.models import AuthSession, User
from verdictum.schemas.admin import AdminUser
from verdictum.security.sessions import revoke_user_sessions
from verdictum.services import audit
from verdictum.services.firm_lock import lock_firm
from verdictum.timeutils import utcnow


# =========================================================================== users
def active_session_counts(db: Session, firm_id: uuid.UUID, settings: Settings) -> dict[uuid.UUID, int]:
    now = utcnow()
    idle_cutoff = now - timedelta(minutes=settings.session_idle_minutes)
    rows = db.execute(
        select(AuthSession.user_id, func.count(AuthSession.id))
        .where(
            AuthSession.firm_id == firm_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
            AuthSession.last_seen_at >= idle_cutoff,
        )
        .group_by(AuthSession.user_id)
    )
    return {user_id: int(count) for user_id, count in rows}


def admin_user_view(user: User, *, active_sessions: int, now: datetime | None = None) -> AdminUser:
    current = now or utcnow()
    locked = user.locked_until if user.locked_until is not None and user.locked_until > current else None
    return AdminUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        locale=user.locale,
        is_active=user.is_active,
        mfa_enabled=user.mfa_enabled,
        locked_until=locked,
        failed_login_count=user.failed_login_count or 0,
        active_sessions=active_sessions,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


def list_users(db: Session, firm_id: uuid.UUID, settings: Settings) -> list[AdminUser]:
    """All users of the firm (active and inactive), sorted by name."""
    counts = active_session_counts(db, firm_id, settings)
    users = db.scalars(select(User).where(User.firm_id == firm_id).order_by(User.full_name, User.email))
    now = utcnow()
    return [admin_user_view(u, active_sessions=counts.get(u.id, 0), now=now) for u in users]


def user_view(db: Session, user: User, settings: Settings) -> AdminUser:
    counts = active_session_counts(db, user.firm_id, settings)
    return admin_user_view(user, active_sessions=counts.get(user.id, 0))


def get_firm_user(db: Session, firm_id: uuid.UUID, user_id: uuid.UUID, *, fresh: bool = False) -> User:
    """A user of ``firm_id`` or 404. ``fresh`` re-reads the row even if the session already holds it."""
    stmt = select(User).where(User.id == user_id, User.firm_id == firm_id)
    if fresh:
        stmt = stmt.execution_options(populate_existing=True)
    user = db.scalar(stmt)
    if user is None:
        raise not_found()
    return user


def _other_active_admins(db: Session, firm_id: uuid.UUID, user_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count(User.id)).where(
                User.firm_id == firm_id,
                User.role == "admin",
                User.is_active.is_(True),
                User.id != user_id,
            )
        )
        or 0
    )


def update_user(
    db: Session,
    auth: AuthContext,
    user_id: uuid.UUID,
    *,
    role: str | None,
    is_active: bool | None,
    request: Request | None = None,
) -> User:
    """Change a user's firm role and/or active flag (deactivation revokes every session). Commits."""
    lock_firm(db, auth.firm_id)
    user = get_firm_user(db, auth.firm_id, user_id, fresh=True)
    if is_active is False and user.id == auth.user_id:
        raise conflict("cannot_modify_self", "You cannot deactivate your own account")
    new_role = role if role is not None else user.role
    new_active = is_active if is_active is not None else user.is_active
    loses_admin = user.role == "admin" and user.is_active and (new_role != "admin" or not new_active)
    if loses_admin and _other_active_admins(db, auth.firm_id, user.id) == 0:
        raise conflict("last_admin", "The firm must keep at least one active administrator")

    if role is not None and role != user.role:
        previous = user.role
        user.role = role
        audit.record(
            db,
            action="user.updated",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"field": "role", "from": previous, "to": role},
        )
    if is_active is not None and is_active != user.is_active:
        user.is_active = is_active
        if is_active:
            audit.record(
                db,
                action="user.reactivated",
                actor=auth.user,
                firm_id=auth.firm_id,
                target_type="user",
                target_id=user.id,
                request=request,
            )
        else:
            revoked = revoke_user_sessions(db, user.id)
            audit.record(
                db,
                action="user.deactivated",
                actor=auth.user,
                firm_id=auth.firm_id,
                target_type="user",
                target_id=user.id,
                request=request,
                details={"revoked_sessions": revoked},
            )
    db.commit()
    return user


def reset_mfa(db: Session, auth: AuthContext, user_id: uuid.UUID, *, request: Request | None = None) -> User:
    """Remove a user's MFA enrolment (secret, pending secret, recovery codes) and revoke their sessions."""
    user = get_firm_user(db, auth.firm_id, user_id)
    if user.id == auth.user_id:
        raise conflict(
            "cannot_modify_self", "Use your account security settings to change your own multi-factor setup"
        )
    was_enabled = bool(user.mfa_enabled)
    user.mfa_enabled = False
    user.mfa_secret_enc = None
    user.mfa_pending_secret_enc = None
    user.mfa_recovery_hashes = None
    user.mfa_last_step = None
    revoked = revoke_user_sessions(db, user.id)
    audit.record(
        db,
        action="user.mfa_reset",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"mfa_was_enabled": was_enabled, "revoked_sessions": revoked},
    )
    db.commit()
    return user


def revoke_sessions(
    db: Session, auth: AuthContext, user_id: uuid.UUID, *, request: Request | None = None
) -> User:
    """Revoke every session of a user. For the caller's own account the current session is kept."""
    user = get_firm_user(db, auth.firm_id, user_id)
    keep = auth.session.id if user.id == auth.user_id else None
    revoked = revoke_user_sessions(db, user.id, except_session_id=keep)
    audit.record(
        db,
        action="auth.session.revoked",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"scope": "all", "revoked": revoked, "kept_current": keep is not None, "by_admin": True},
    )
    db.commit()
    return user


def unlock_user(
    db: Session, auth: AuthContext, user_id: uuid.UUID, *, request: Request | None = None
) -> User:
    """Clear a login lockout (``locked_until``) and the consecutive-failure counter."""
    user = get_firm_user(db, auth.firm_id, user_id)
    was_locked = user.locked_until is not None and user.locked_until > utcnow()
    user.locked_until = None
    user.failed_login_count = 0
    audit.record(
        db,
        action="user.unlocked",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"was_locked": was_locked},
    )
    db.commit()
    return user

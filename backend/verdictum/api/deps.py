"""Shared FastAPI dependencies: database, authentication, authorization, tenant scoping and rate limiting.

Authorization model (spec §4):

* Firm role: ``admin`` > ``lawyer`` > ``assistant`` (:func:`require_firm_role`).
* Case role: ``viewer`` < ``editor`` < ``owner`` (:data:`CASE_ROLE_RANK`, :func:`get_case_for_user`).
* Objects of another firm, missing objects and cases without membership all produce **404 not_found** (no
  existence oracle); an accessible case with an insufficient role produces **403 forbidden**.
* Every tenant query MUST filter on ``firm_id == auth.firm_id``; :func:`load_case_scoped` does it for you.

Typical use in a router::

    @router.get("/documents/{document_id}")
    def get_document(
        document_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
    ):
        doc = load_case_scoped(db, auth, Document, document_id, min_role="viewer")
        ...

    @router.post("/cases/{case_id}/qa", dependencies=[Depends(rate_limit("ai", 30, 3600))])
    def ask(...): ...
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal, cast

from fastapi import Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from verdictum.config import Settings
from verdictum.db import get_db, set_tenant
from verdictum.errors import AppError, conflict, forbidden, not_authenticated, not_found, too_many_requests
from verdictum.models import AuthSession, Case, CaseMember, Firm, User
from verdictum.security.accounts import (
    ACCOUNTS_COOKIE,
    EXPECTED_USER_HEADER,
    keep_background_alive,
    names_another_user,
)
from verdictum.security.csrf import CSRF_HEADER, UNSAFE_METHODS, verify_csrf
from verdictum.security.rate_limit import RateLimiter, RateLimitResult
from verdictum.security.request_info import client_ip as _client_ip
from verdictum.security.request_info import user_agent as _user_agent
from verdictum.security.sessions import (
    SESSION_COOKIE,
    SessionStatus,
    resolve_session,
    revoke_session,
    touch_session,
)

__all__ = [
    "CASE_ROLE_RANK",
    "FIRM_ROLE_RANK",
    "AuthContext",
    "Pagination",
    "client_ip",
    "enforce_rate_limit",
    "ensure",
    "get_auth",
    "get_auth_allow_enrollment",
    "get_auth_allow_pending",
    "get_case_for_user",
    "get_db",
    "get_rate_limiter",
    "get_session_factory",
    "get_settings",
    "load_case_scoped",
    "pagination",
    "rate_limit",
    "require_firm_role",
    "user_agent",
]

CASE_ROLE_RANK: dict[str, int] = {"viewer": 1, "editor": 2, "owner": 3}
FIRM_ROLE_RANK: dict[str, int] = {"assistant": 1, "lawyer": 2, "admin": 3}
CaseRole = Literal["viewer", "editor", "owner"]


# --------------------------------------------------------------------------- app-level dependencies
def get_settings(request: Request) -> Settings:
    """The settings of the running app (tests get their isolated instance)."""
    return cast(Settings, request.app.state.settings)


def get_session_factory(request: Request) -> sessionmaker[Session]:
    return cast(sessionmaker[Session], request.app.state.session_factory)


def get_rate_limiter(request: Request) -> RateLimiter:
    return RateLimiter(get_session_factory(request), get_settings(request))


def client_ip(request: Request) -> str:
    """Client IP; honours ``X-Forwarded-For`` only when ``settings.trust_proxy_headers`` is true."""
    return _client_ip(request, get_settings(request))


def user_agent(request: Request) -> str | None:
    """Sanitised ``User-Agent`` (control characters stripped, max 300 chars)."""
    return _user_agent(request)


# --------------------------------------------------------------------------- authentication
@dataclass
class AuthContext:
    """The authenticated principal of a request."""

    user: User
    session: AuthSession
    firm: Firm

    @property
    def firm_id(self) -> uuid.UUID:
        return self.user.firm_id

    @property
    def user_id(self) -> uuid.UUID:
        return self.user.id

    @property
    def role(self) -> str:
        return self.user.role

    @property
    def is_admin(self) -> bool:
        return self.user.role == "admin"

    @property
    def mfa_pending(self) -> bool:
        """MFA is enabled but this session has not completed the second factor."""
        return bool(self.user.mfa_enabled and not self.session.mfa_verified)

    @property
    def mfa_enrollment_required(self) -> bool:
        """The firm enforces MFA but the user has not enrolled yet."""
        return bool(self.firm.mfa_required and not self.user.mfa_enabled)


class _AuthMode(StrEnum):
    FULL = "full"
    ALLOW_PENDING = "allow_pending"  # pending MFA and pending enrolment allowed (me, logout, mfa/verify)
    ALLOW_ENROLLMENT = (
        "allow_enrollment"  # enrolment pending allowed, pending MFA not (mfa/setup, mfa/enable)
    )


def _resolve_auth(request: Request, db: Session, settings: Settings, mode: _AuthMode) -> AuthContext:
    """Resolve the browser's active account (``vd_session``) and check it for ``mode``.

    A request that names another user in ``X-Verdictum-User`` (a tab still showing the account the browser
    has switched away from) gets ``409 account_changed`` before the CSRF check, so the tab learns why. When
    the active session's ``last_seen_at`` is refreshed, the background accounts of ``vd_accounts`` are kept
    alive with it (:mod:`verdictum.security.accounts`).
    """
    token = request.cookies.get(SESSION_COOKIE)
    session, status = resolve_session(db, token, settings)
    if status is SessionStatus.EXPIRED and session is not None:
        revoke_session(session)
        db.commit()
        raise not_authenticated("session_expired", "Your session has expired")
    if session is None or status is not SessionStatus.VALID:
        raise not_authenticated()

    user = db.get(User, session.user_id)
    if user is None or not user.is_active or user.firm_id != session.firm_id:
        revoke_session(session)
        db.commit()
        raise not_authenticated()
    firm = db.get(Firm, user.firm_id)
    if firm is None:
        raise not_authenticated()

    set_tenant(db, user.firm_id)
    request.state.user_id = str(user.id)

    if names_another_user(request.headers.get(EXPECTED_USER_HEADER), user.id):
        raise conflict("account_changed", "This browser has switched to another account")

    if request.method in UNSAFE_METHODS and not verify_csrf(
        request.headers.get(CSRF_HEADER), session.id, settings
    ):
        raise forbidden("CSRF token missing or invalid", code="csrf_failed")

    ctx = AuthContext(user=user, session=session, firm=firm)
    if mode is not _AuthMode.ALLOW_PENDING:
        if ctx.mfa_pending:
            raise forbidden("Multi-factor verification required", code="mfa_required")
        if mode is _AuthMode.FULL and ctx.mfa_enrollment_required:
            raise forbidden("Your firm requires multi-factor authentication", code="mfa_enrollment_required")

    if touch_session(session):
        # Kept alive by use: the other accounts signed in in this browser stay alive with this one.
        keep_background_alive(
            db,
            request.cookies.get(ACCOUNTS_COOKIE),
            settings,
            active_token=token,
            now=session.last_seen_at,
        )
        db.commit()
    return ctx


def get_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    """Fully authenticated user (MFA completed, enrolment satisfied, CSRF checked on unsafe methods).

    Also scopes ``db`` to the user's firm (``db.info["firm_id"]`` → PostgreSQL RLS).
    """
    return _resolve_auth(request, db, get_settings(request), _AuthMode.FULL)


def get_auth_allow_pending(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    """Valid session even if MFA verification or enrolment is still pending (``/auth/me``, logout,
    mfa/verify)."""
    return _resolve_auth(request, db, get_settings(request), _AuthMode.ALLOW_PENDING)


def get_auth_allow_enrollment(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    """Like :func:`get_auth` but allowed while firm-mandated MFA enrolment is pending (mfa/setup,
    mfa/enable)."""
    return _resolve_auth(request, db, get_settings(request), _AuthMode.ALLOW_ENROLLMENT)


# --------------------------------------------------------------------------- authorization
def require_firm_role(*roles: str) -> Callable[..., AuthContext]:
    """Dependency factory: ``auth: AuthContext = Depends(require_firm_role("admin"))`` → 403 ``forbidden``."""
    allowed = frozenset(roles)
    unknown = allowed - FIRM_ROLE_RANK.keys()
    if not allowed or unknown:
        raise ValueError(f"invalid firm roles: {sorted(unknown) or 'none given'}")

    def dependency(auth: AuthContext = Depends(get_auth)) -> AuthContext:
        if auth.user.role not in allowed:
            raise forbidden()
        return auth

    return dependency


def get_case_for_user(
    db: Session,
    auth: AuthContext,
    case_id: uuid.UUID,
    min_role: CaseRole = "viewer",
    allow_admin_metadata: bool = False,
) -> tuple[Case, CaseMember | None]:
    """Load a case of the caller's firm and the caller's membership.

    * Missing case, other firm, or no membership → 404 ``not_found``.
    * Membership with a role below ``min_role`` → 403 ``forbidden``.
    * ``allow_admin_metadata=True``: a firm **admin** gets the case even without (sufficient) membership and
      ``min_role`` is not enforced for them — use ONLY for metadata/member-management endpoints, never for
      case content. The returned member may then be ``None`` (or a low-role membership): callers decide.
    """
    if min_role not in CASE_ROLE_RANK:
        raise ValueError(f"invalid case role {min_role!r}")
    case = db.scalar(select(Case).where(Case.id == case_id, Case.firm_id == auth.firm_id))
    if case is None:
        raise not_found()
    member = db.scalar(
        select(CaseMember).where(
            CaseMember.case_id == case.id,
            CaseMember.user_id == auth.user.id,
            CaseMember.firm_id == auth.firm_id,
        )
    )
    if allow_admin_metadata and auth.is_admin:
        return case, member
    if member is None:
        raise not_found()
    if CASE_ROLE_RANK.get(member.role, 0) < CASE_ROLE_RANK[min_role]:
        raise forbidden()
    return case, member


def load_case_scoped[M](
    db: Session, auth: AuthContext, model: type[M], obj_id: uuid.UUID, min_role: CaseRole = "viewer"
) -> M:
    """Load ``model`` row ``obj_id`` (must have ``firm_id`` and ``case_id`` columns) with full access checks.

    404 ``not_found`` if missing, in another firm, or the caller is not a member of its case; 403
    ``forbidden`` if the caller's case role is below ``min_role``.
    """
    entity = cast(Any, model)
    if not all(hasattr(entity, attr) for attr in ("id", "firm_id", "case_id")):
        raise TypeError(
            f"{getattr(model, '__name__', model)} is not case-scoped (needs id, firm_id, case_id)"
        )
    obj = db.scalar(select(entity).where(entity.id == obj_id, entity.firm_id == auth.firm_id))
    if obj is None:
        raise not_found()
    get_case_for_user(db, auth, obj.case_id, min_role=min_role)
    return cast(M, obj)


# --------------------------------------------------------------------------- rate limiting
def enforce_rate_limit(
    request: Request, key: str, limit: int, window_s: int, *, code: str = "rate_limited"
) -> RateLimitResult:
    """Count a hit on ``key``; raise 429 (``code``, ``Retry-After``) when over the limit."""
    result = get_rate_limiter(request).hit(key, limit, window_s)
    if not result.allowed:
        raise too_many_requests(result.retry_after, code=code)
    return result


def rate_limit(
    key_prefix: str,
    limit: int,
    window_s: int,
    per: Literal["user", "ip"] = "user",
    *,
    code: str = "rate_limited",
) -> Callable[..., None]:
    """Dependency factory for fixed-window limits, e.g. ``Depends(rate_limit("upload", 100, 3600))``.

    ``per="user"`` keys on the authenticated user (implies :func:`get_auth`); ``per="ip"`` on
    :func:`client_ip`.
    """
    if limit < 1 or window_s < 1:
        raise ValueError("limit and window must be positive")

    if per == "user":

        def per_user(request: Request, auth: AuthContext = Depends(get_auth)) -> None:
            enforce_rate_limit(request, f"{key_prefix}:user:{auth.user.id}", limit, window_s, code=code)

        return per_user

    if per == "ip":

        def per_ip(request: Request) -> None:
            enforce_rate_limit(request, f"{key_prefix}:ip:{client_ip(request)}", limit, window_s, code=code)

        return per_ip

    raise ValueError(f"invalid rate limit scope {per!r}")


# --------------------------------------------------------------------------- pagination
@dataclass(frozen=True)
class Pagination:
    limit: int
    offset: int


def pagination(
    limit: int = Query(50, ge=1, le=200, description="Page size (max 200)"),
    offset: int = Query(0, ge=0, le=1_000_000),
) -> Pagination:
    """``?limit=50&offset=0`` → :class:`Pagination` (use with ``Paginated[T]`` responses)."""
    return Pagination(limit=limit, offset=offset)


def ensure(condition: bool, error: AppError) -> None:
    """Small helper: ``ensure(x is not None, not_found())``."""
    if not condition:
        raise error

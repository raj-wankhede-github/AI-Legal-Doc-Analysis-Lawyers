"""Public invitation endpoints (``/api/invitations/{token}``).

Tokens are 256-bit random values; only ``sha256(token)`` is stored. Missing, expired, revoked and already used
invitations all answer ``404 not_found`` (no oracle). Both endpoints are rate limited per IP, acceptance
claims the invitation with a conditional UPDATE so a token can be used exactly once even under concurrency,
and the access log redacts the token from the path.
"""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from verdictum.api.auth import build_me, revoke_cookie_session
from verdictum.api.deps import client_ip, enforce_rate_limit, get_db, get_settings, user_agent
from verdictum.db import set_tenant
from verdictum.errors import conflict, not_found
from verdictum.models import DEFAULT_LOCALE, Firm, Invitation, User
from verdictum.schemas.auth import InvitationAcceptRequest, InvitationInfo, MeEnvelope
from verdictum.security.passwords import ensure_password_policy, hash_password
from verdictum.security.sessions import create_session, hash_token, set_session_cookies
from verdictum.services import audit
from verdictum.timeutils import utcnow

router = APIRouter(tags=["invitations"])

_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,128}$")
VIEW_LIMIT = 30
ACCEPT_LIMIT = 10
WINDOW_S = 15 * 60


def load_valid_invitation(db: Session, token: str) -> Invitation:
    """Return the pending invitation for ``token`` or raise 404."""
    if not _TOKEN_RE.fullmatch(token):
        raise not_found()
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= utcnow()
    ):
        raise not_found()
    return invitation


@router.get("/{token}", response_model=InvitationInfo)
def get_invitation(token: str, request: Request, db: Session = Depends(get_db)) -> InvitationInfo:
    enforce_rate_limit(request, f"invite-view:ip:{client_ip(request)}", VIEW_LIMIT, WINDOW_S)
    invitation = load_valid_invitation(db, token)
    firm = db.get(Firm, invitation.firm_id)
    if firm is None:
        raise not_found()
    return InvitationInfo(
        email=invitation.email,
        firm_name=firm.name,
        role=invitation.role,
        expires_at=invitation.expires_at,
    )


@router.post("/{token}/accept", response_model=MeEnvelope)
def accept_invitation(
    token: str,
    body: InvitationAcceptRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> MeEnvelope:
    # No account exists yet, so the neutral ``rate_limited`` (not the "account locked" wording).
    enforce_rate_limit(request, f"invite-accept:ip:{client_ip(request)}", ACCEPT_LIMIT, WINDOW_S)
    settings = get_settings(request)
    invitation = load_valid_invitation(db, token)
    email = invitation.email.strip().lower()
    firm = db.get(Firm, invitation.firm_id)
    if firm is None:
        raise not_found()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise conflict("email_taken", "An account with this e-mail address already exists")
    ensure_password_policy(body.password, email=email)

    now = utcnow()
    claimed = db.execute(
        update(Invitation)
        .where(
            Invitation.id == invitation.id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > now,
        )
        .values(accepted_at=now)
        .execution_options(synchronize_session=False)
    )
    if getattr(claimed, "rowcount", 0) != 1:
        db.rollback()
        raise not_found()

    user = User(
        id=uuid.uuid4(),
        firm_id=invitation.firm_id,
        email=email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=invitation.role,
        locale=body.locale or DEFAULT_LOCALE,
        is_active=True,
        mfa_enabled=False,
        failed_login_count=0,
        password_changed_at=now,
        last_login_at=now,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("email_taken", "An account with this e-mail address already exists") from exc
    revoke_cookie_session(request, db)
    issued = create_session(
        db,
        user=user,
        settings=settings,
        mfa_verified=True,
        ip=client_ip(request),
        user_agent=user_agent(request),
    )
    audit.record(
        db,
        action="invitation.accepted",
        actor=user,
        firm_id=invitation.firm_id,
        target_type="invitation",
        target_id=invitation.id,
        request=request,
        details={"role": invitation.role},
    )
    db.commit()
    set_session_cookies(response, issued, settings)
    set_tenant(db, firm.id)  # signed in: ``me`` reads the firm's own AI usage (RLS)
    return MeEnvelope(user=build_me(db, user, firm, issued.session))

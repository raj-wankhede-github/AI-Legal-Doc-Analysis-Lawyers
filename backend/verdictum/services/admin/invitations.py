"""Invitations: create (a 256-bit random token, only its SHA-256 is stored and the link is returned
once), list the pending ones, revoke.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.api.deps import AuthContext
from verdictum.errors import conflict, not_found
from verdictum.models import Invitation, User
from verdictum.schemas.admin import AdminInvitation
from verdictum.security.sessions import generate_token, hash_token
from verdictum.services import audit
from verdictum.services.admin.common import rowcount, user_ref, users_by_id
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.admin")

INVITATION_TTL = timedelta(hours=72)
INVITE_CREATE_LIMIT = 30
INVITE_CREATE_WINDOW_S = 3600


# =========================================================================== invitations
def create_invitation(
    db: Session,
    auth: AuthContext,
    *,
    email: str,
    role: str,
    public_url: str,
    request: Request | None = None,
) -> tuple[Invitation, str]:
    """Create an invitation; returns ``(invitation, invite_url)``. The URL (with the token) exists only here.

    ``email`` must already be normalized (``schemas.auth.Email``). An address that belongs to an account in
    ANY firm is refused with 409 ``email_in_use`` (without saying which firm). Earlier pending invitations of
    the same firm for the same address are revoked.
    """
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise conflict("email_in_use", "This e-mail address cannot be invited")
    now = utcnow()
    replaced = rowcount(
        db.execute(
            update(Invitation)
            .where(
                Invitation.firm_id == auth.firm_id,
                Invitation.email == email,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
            )
            .values(revoked_at=now)
            .execution_options(synchronize_session=False)
        )
    )
    token = generate_token()
    invitation = Invitation(
        id=uuid.uuid4(),
        firm_id=auth.firm_id,
        email=email,
        role=role,
        token_hash=hash_token(token),
        invited_by_id=auth.user_id,
        expires_at=now + INVITATION_TTL,
        created_at=now,
    )
    db.add(invitation)
    audit.record(
        db,
        action="user.invited",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="invitation",
        target_id=invitation.id,
        request=request,
        details={"email": email, "role": role, "replaced_invitations": replaced},
    )
    db.commit()
    logger.info(
        "invitation created", extra={"invitation_id": str(invitation.id), "firm_id": str(auth.firm_id)}
    )
    return invitation, f"{public_url.rstrip('/')}/invite/{token}"


def list_pending_invitations(db: Session, firm_id: uuid.UUID) -> list[AdminInvitation]:
    """Invitations that can still be accepted (not accepted, revoked or expired), newest first."""
    rows = list(
        db.scalars(
            select(Invitation)
            .where(
                Invitation.firm_id == firm_id,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
                Invitation.expires_at > utcnow(),
            )
            .order_by(Invitation.created_at.desc(), Invitation.id.desc())
        )
    )
    inviters = users_by_id(db, firm_id, (r.invited_by_id for r in rows))
    return [
        AdminInvitation(
            id=r.id,
            email=r.email,
            role=r.role,
            expires_at=r.expires_at,
            created_at=r.created_at,
            invited_by=user_ref(inviters.get(r.invited_by_id)) if r.invited_by_id else None,
        )
        for r in rows
    ]


def revoke_invitation(
    db: Session, auth: AuthContext, invitation_id: uuid.UUID, *, request: Request | None = None
) -> None:
    """Revoke an invitation (idempotent for revoked/expired ones; 409 ``invitation_invalid`` if accepted)."""
    invitation = db.scalar(
        select(Invitation).where(Invitation.id == invitation_id, Invitation.firm_id == auth.firm_id)
    )
    if invitation is None:
        raise not_found()
    if invitation.accepted_at is not None:
        raise conflict("invitation_invalid", "This invitation has already been accepted")
    if invitation.revoked_at is not None:
        return
    invitation.revoked_at = utcnow()
    audit.record(
        db,
        action="invitation.revoked",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="invitation",
        target_id=invitation.id,
        request=request,
        details={"email": invitation.email, "role": invitation.role},
    )
    db.commit()

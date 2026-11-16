"""The private calendar subscription link of a user (India profile; follow-up FU-48).

A user of a firm with a hearing diary can make one secret link, ``<public URL>/api/calendar/<token>.ics``,
and subscribe to it in Google Calendar, Outlook or a phone's calendar. The calendar app fetches it every few
hours without a session cookie and so follows every hearing added, moved or deleted in Verdictum. It holds
the same events as the download of upcoming hearings (``GET /api/hearings/upcoming.ics``): the user's
hearings from today on, in the cases of their own calendar (the cases they added, FU-50), in their interface
language.

* **The token** is ``secrets.token_urlsafe(32)`` (256 bits). Only its SHA-256 is stored
  (``users.calendar_feed_token_hash``, unique); the link is shown once, when it is made. Making a new link
  replaces the old one, which stops working at once.
* **Finding the user** before the tenant is known is possible because ``users`` has no row-level security (as
  for sign-in); :func:`feed_owner` looks the hash up and compares it in constant time. The API then scopes
  the session to the user's firm (``db.set_tenant``) before it reads a hearing.
* **Who holds the link sees** the case titles, courts, purposes and judges of the user's upcoming hearings,
  without signing in: that is the residual risk of a subscription (``docs/security.md``). The link works only
  while the user is active and the firm keeps a hearing diary; it is revoked (``hearing.feed_revoked``) by the
  user, by a password change, by an administrator's *Sign out everywhere* and by deactivation.
* **Audit:** ``hearing.feed_created`` (``replaced``: whether an earlier link was replaced) and
  ``hearing.feed_revoked`` (``reason``); never the token or its hash. Fetches are not audited (a calendar
  fetches every few hours); ``calendar_feed_used_at`` records the last one.
"""

from __future__ import annotations

import hmac
import re
from datetime import datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.config import Settings
from verdictum.models import User
from verdictum.security.sessions import generate_token, hash_token
from verdictum.services import audit
from verdictum.timeutils import utcnow

# The tokens this module makes are 43 characters of the URL-safe alphabet; anything else is not looked up.
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,128}$")
FEED_PATH_PREFIX = "/api/calendar/"
FEED_SUFFIX = ".ics"

RevokeReason = Literal["user", "password_changed", "signed_out_everywhere", "deactivated"]


def feed_url(settings: Settings, token: str) -> str:
    """The subscription link of ``token`` (``VERDICTUM_PUBLIC_URL`` + ``/api/calendar/<token>.ics``)."""
    return f"{settings.public_url.rstrip('/')}{FEED_PATH_PREFIX}{token}{FEED_SUFFIX}"


def has_feed(user: User) -> bool:
    return user.calendar_feed_token_hash is not None


def create_feed(db: Session, *, user: User, request: Request | None = None) -> tuple[str, datetime]:
    """Make a new link for ``user``, replacing any earlier one (not committed); returns the token, which is
    stored nowhere, and the link's creation time."""
    replaced = has_feed(user)
    token = generate_token()
    created_at = utcnow()
    user.calendar_feed_token_hash = hash_token(token)
    user.calendar_feed_created_at = created_at
    user.calendar_feed_used_at = None
    audit.record(
        db,
        action="hearing.feed_created",
        actor=user,
        firm_id=user.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"replaced": replaced},
    )
    return token, created_at


def revoke_feed(
    db: Session,
    *,
    user: User,
    actor: User | None,
    reason: RevokeReason,
    request: Request | None = None,
) -> bool:
    """Clear the link of ``user`` (not committed). Returns whether there was one; without one nothing is
    audited, so a user who never made a link (every Hungarian user) leaves no trace."""
    if not has_feed(user):
        return False
    user.calendar_feed_token_hash = None
    user.calendar_feed_created_at = None
    user.calendar_feed_used_at = None
    audit.record(
        db,
        action="hearing.feed_revoked",
        actor=actor,
        firm_id=user.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"reason": reason},
    )
    return True


def feed_owner(db: Session, token: str) -> User | None:
    """The user whose link carries ``token``, or ``None`` (malformed, unknown or revoked token)."""
    if not TOKEN_RE.fullmatch(token):
        return None
    digest = hash_token(token)
    user = db.scalar(select(User).where(User.calendar_feed_token_hash == digest))
    if user is None or user.calendar_feed_token_hash is None:
        return None
    if not hmac.compare_digest(user.calendar_feed_token_hash.encode("ascii"), digest.encode("ascii")):
        return None  # pragma: no cover - the query matched the same digest
    return user


__all__ = [
    "FEED_PATH_PREFIX",
    "FEED_SUFFIX",
    "TOKEN_RE",
    "RevokeReason",
    "create_feed",
    "feed_owner",
    "feed_url",
    "has_feed",
    "revoke_feed",
]

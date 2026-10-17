"""Session-bound CSRF tokens (signed double-submit).

``vd_csrf`` cookie = ``base64url(HMAC-SHA256(csrf_key, session_id))``. The frontend copies it into the
``X-CSRF-Token`` header on unsafe methods; the server recomputes the expected value from the *server-side*
session id, so a token planted by an attacker (cookie tossing) or from another session never validates.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid

from verdictum.config import Settings

CSRF_COOKIE = "vd_csrf"
CSRF_HEADER = "X-CSRF-Token"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def csrf_token_for(session_id: uuid.UUID, settings: Settings) -> str:
    mac = hmac.new(settings.derived_key("csrf"), session_id.bytes, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def verify_csrf(supplied: str | None, session_id: uuid.UUID, settings: Settings) -> bool:
    if not supplied or len(supplied) > 128:
        return False
    expected = csrf_token_for(session_id, settings)
    return hmac.compare_digest(supplied.encode("utf-8", "replace"), expected.encode("ascii"))

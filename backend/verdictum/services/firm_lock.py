"""The firm row lock that serializes administrative changes of one firm.

Used by the user administration (:mod:`verdictum.services.admin.users`) and by the installation of a legal
profile's defaults (:mod:`verdictum.services.legal_profiles`), which the profile switch of the firm settings
runs as well.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum.models import Firm


def lock_firm(db: Session, firm_id: uuid.UUID) -> None:
    """Serialize administrative changes of one firm (``SELECT … FOR UPDATE``; a no-op on SQLite)."""
    db.execute(select(Firm.id).where(Firm.id == firm_id).with_for_update())

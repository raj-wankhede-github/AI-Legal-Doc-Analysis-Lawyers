"""The firm's categories (case types, procedural stages, drafting objectives).

Hungarian-profile firms need ``label_hu`` and ``label_en``; other profiles need ``label_en``, and
``label_hu`` mirrors it. ``label_hi``/``label_mr`` are optional everywhere.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.api.deps import AuthContext
from verdictum.errors import validation_failed
from verdictum.languages import profile_spec
from verdictum.models import Firm, TaxonomyItem
from verdictum.schemas.admin import TaxonomyCreate, TaxonomyUpdate
from verdictum.schemas.common import clean_text
from verdictum.services import audit, taxonomy

TAXONOMY_KEY_RE = re.compile(r"^[a-z0-9_]{2,40}$")
TAXONOMY_LABEL_MAX = 100


# =========================================================================== taxonomy
def _taxonomy_label(field: str, value: str) -> str:
    cleaned = clean_text(value)
    if not cleaned or len(cleaned) > TAXONOMY_LABEL_MAX:
        raise validation_failed({field: ["invalid_label"]})
    return cleaned


def _optional_taxonomy_label(field: str, value: str | None) -> str | None:
    """``label_hi``/``label_mr``: ``None`` or blank means no label, otherwise 1-100 characters."""
    cleaned = clean_text(value) if value is not None else ""
    if not cleaned:
        return None
    if len(cleaned) > TAXONOMY_LABEL_MAX:
        raise validation_failed({field: ["invalid_label"]})
    return cleaned


def _mirrors_label_hu(firm: Firm) -> bool:
    """Firms of non-Hungarian profiles do not maintain ``label_hu``: it mirrors ``label_en``."""
    return profile_spec(firm.legal_profile).code != "hu"


_TAXONOMY_AUDIT_FIELDS = ("label_hu", "label_en", "label_hi", "label_mr", "sort_order", "is_active")


def list_taxonomy(db: Session, firm_id: uuid.UUID, *, kind: str | None = None) -> list[TaxonomyItem]:
    """Every taxonomy item of the firm, including inactive ones."""
    return taxonomy.list_items(db, firm_id, kind=kind, include_inactive=True)


def create_taxonomy_item(
    db: Session, auth: AuthContext, body: TaxonomyCreate, *, request: Request | None = None
) -> TaxonomyItem:
    """Create a taxonomy item: key ``^[a-z0-9_]{2,40}$`` starting with a letter or digit; labels 1-100 chars.

    The key rule is checked here and again (more loosely) by :mod:`verdictum.services.taxonomy`. Hungarian
    firms need ``label_hu`` and ``label_en``; other profiles need ``label_en`` (``label_hu`` is ignored and
    mirrors it). ``label_hi`` and ``label_mr`` are optional.
    """
    if not TAXONOMY_KEY_RE.fullmatch(body.key):
        raise validation_failed({"key": ["invalid_key"]})
    if _mirrors_label_hu(auth.firm):
        label_en = _taxonomy_label("label_en", body.label_en)
        label_hu = label_en
    else:
        label_hu = _taxonomy_label("label_hu", body.label_hu or "")
        label_en = _taxonomy_label("label_en", body.label_en)
    label_hi = _optional_taxonomy_label("label_hi", body.label_hi)
    label_mr = _optional_taxonomy_label("label_mr", body.label_mr)
    item = taxonomy.create_item(
        db,
        auth.firm_id,
        kind=body.kind,
        key=body.key,
        label_hu=label_hu,
        label_en=label_en,
        label_hi=label_hi,
        label_mr=label_mr,
        sort_order=body.sort_order,
    )
    audit.record(
        db,
        action="taxonomy.created",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="taxonomy_item",
        target_id=item.id,
        request=request,
        details={
            "kind": item.kind,
            "key": item.key,
            **({"label_hi": item.label_hi} if item.label_hi else {}),
            **({"label_mr": item.label_mr} if item.label_mr else {}),
        },
    )
    db.commit()
    return item


def update_taxonomy_item(
    db: Session,
    auth: AuthContext,
    item_id: uuid.UUID,
    body: TaxonomyUpdate,
    *,
    request: Request | None = None,
) -> TaxonomyItem:
    """Partial update of labels, order and the active flag (kind and key are immutable).

    ``label_hi``/``label_mr`` set to ``null`` or blank remove the label. In firms of non-Hungarian profiles
    ``label_hu`` is ignored. There it follows ``label_en`` for items whose ``label_hu`` already mirrors it; a
    Hungarian item kept from an earlier ``hu`` profile keeps its Hungarian label (for a switch back).
    """
    item = taxonomy.get_item(db, auth.firm_id, item_id)
    before = {name: getattr(item, name) for name in _TAXONOMY_AUDIT_FIELDS}
    label_en = _taxonomy_label("label_en", body.label_en) if body.label_en is not None else None
    if _mirrors_label_hu(auth.firm):
        label_hu = label_en if item.label_hu == item.label_en else None
    else:
        label_hu = _taxonomy_label("label_hu", body.label_hu) if body.label_hu is not None else None
    optional: dict[str, str | None] = {}
    for name in ("label_hi", "label_mr"):
        if name in body.model_fields_set:
            # "" tells the taxonomy service to remove the label
            optional[name] = _optional_taxonomy_label(name, getattr(body, name)) or ""
    taxonomy.update_item(
        db,
        auth.firm_id,
        item_id,
        label_hu=label_hu,
        label_en=label_en,
        label_hi=optional.get("label_hi"),
        label_mr=optional.get("label_mr"),
        sort_order=body.sort_order,
        is_active=body.is_active,
    )
    after = {name: getattr(item, name) for name in _TAXONOMY_AUDIT_FIELDS}
    changes = {k: {"from": before[k], "to": after[k]} for k in before if before[k] != after[k]}
    if changes:
        audit.record(
            db,
            action="taxonomy.updated",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="taxonomy_item",
            target_id=item.id,
            request=request,
            details={"kind": item.kind, "key": item.key, "changes": changes},
        )
    db.commit()
    return item

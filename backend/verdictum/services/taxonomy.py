"""Per-firm taxonomy (case types, procedural stages, drafting objectives).

Keys are immutable slugs referenced by cases and templates; labels, order and the active flag can change.
All functions are firm-scoped: an item of another firm behaves exactly like a missing one.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from verdictum.errors import AppError, conflict, not_found
from verdictum.models import TAXONOMY_KINDS, TaxonomyItem

KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}$")
GROUP_NAMES = {"case_type": "case_types", "procedural_stage": "procedural_stages", "objective": "objectives"}


def _check_kind(kind: str) -> None:
    if kind not in TAXONOMY_KINDS:
        raise AppError(
            "validation_error", 422, "Invalid taxonomy kind", {"fields": {"kind": ["invalid_kind"]}}
        )


def _check_label(field: str, value: str) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 200:
        raise AppError("validation_error", 422, "Invalid label", {"fields": {field: ["invalid_label"]}})
    return cleaned


def list_items(
    db: Session, firm_id: uuid.UUID, *, kind: str | None = None, include_inactive: bool = False
) -> list[TaxonomyItem]:
    stmt = select(TaxonomyItem).where(TaxonomyItem.firm_id == firm_id)
    if kind is not None:
        _check_kind(kind)
        stmt = stmt.where(TaxonomyItem.kind == kind)
    if not include_inactive:
        stmt = stmt.where(TaxonomyItem.is_active.is_(True))
    stmt = stmt.order_by(TaxonomyItem.kind, TaxonomyItem.sort_order, TaxonomyItem.key)
    return list(db.scalars(stmt))


def grouped(db: Session, firm_id: uuid.UUID) -> dict[str, list[TaxonomyItem]]:
    """Active items grouped as ``{"case_types": [...], "procedural_stages": [...], "objectives": [...]}``."""
    groups: dict[str, list[TaxonomyItem]] = {name: [] for name in GROUP_NAMES.values()}
    for item in list_items(db, firm_id):
        groups[GROUP_NAMES[item.kind]].append(item)
    return groups


def is_valid_key(db: Session, firm_id: uuid.UUID, kind: str, key: str, *, active_only: bool = True) -> bool:
    _check_kind(kind)
    stmt = select(TaxonomyItem.id).where(
        TaxonomyItem.firm_id == firm_id, TaxonomyItem.kind == kind, TaxonomyItem.key == key
    )
    if active_only:
        stmt = stmt.where(TaxonomyItem.is_active.is_(True))
    return db.scalar(stmt) is not None


def get_item(db: Session, firm_id: uuid.UUID, item_id: uuid.UUID) -> TaxonomyItem:
    item = db.scalar(select(TaxonomyItem).where(TaxonomyItem.id == item_id, TaxonomyItem.firm_id == firm_id))
    if item is None:
        raise not_found()
    return item


def create_item(
    db: Session,
    firm_id: uuid.UUID,
    *,
    kind: str,
    key: str,
    label_hu: str,
    label_en: str,
    sort_order: int = 0,
) -> TaxonomyItem:
    """Create an item (flushes; caller commits). 409 ``taxonomy_key_exists`` on duplicates.

    If a concurrent request inserts the same key between the existence check and the flush, the session is
    rolled back before the 409 is raised (no SAVEPOINT: pysqlite's legacy transaction mode does not support
    them well).
    """
    _check_kind(kind)
    if not KEY_RE.fullmatch(key):
        raise AppError("validation_error", 422, "Invalid key", {"fields": {"key": ["invalid_key"]}})
    item = TaxonomyItem(
        id=uuid.uuid4(),
        firm_id=firm_id,
        kind=kind,
        key=key,
        label_hu=_check_label("label_hu", label_hu),
        label_en=_check_label("label_en", label_en),
        sort_order=sort_order,
        is_active=True,
    )
    if db.scalar(
        select(TaxonomyItem.id).where(
            TaxonomyItem.firm_id == firm_id, TaxonomyItem.kind == kind, TaxonomyItem.key == key
        )
    ):
        raise conflict("taxonomy_key_exists", "A taxonomy item with this key already exists")
    db.add(item)
    try:
        db.flush()
    except IntegrityError as exc:  # concurrent insert of the same key
        db.rollback()
        raise conflict("taxonomy_key_exists", "A taxonomy item with this key already exists") from exc
    return item


def update_item(
    db: Session,
    firm_id: uuid.UUID,
    item_id: uuid.UUID,
    *,
    label_hu: str | None = None,
    label_en: str | None = None,
    sort_order: int | None = None,
    is_active: bool | None = None,
) -> TaxonomyItem:
    """Partial update (key and kind are immutable). Caller commits."""
    item = get_item(db, firm_id, item_id)
    if label_hu is not None:
        item.label_hu = _check_label("label_hu", label_hu)
    if label_en is not None:
        item.label_en = _check_label("label_en", label_en)
    if sort_order is not None:
        item.sort_order = sort_order
    if is_active is not None:
        item.is_active = is_active
    return item


def seed_items(
    db: Session, firm_id: uuid.UUID, items: Sequence[tuple[str, str, str, str]]
) -> list[TaxonomyItem]:
    """Idempotently create ``(kind, key, label_hu, label_en)`` items in order (used by seed/CLI)."""
    created: list[TaxonomyItem] = []
    for order, (kind, key, label_hu, label_en) in enumerate(items):
        if not is_valid_key(db, firm_id, kind, key, active_only=False):
            created.append(
                create_item(
                    db, firm_id, kind=kind, key=key, label_hu=label_hu, label_en=label_en, sort_order=order
                )
            )
    return created

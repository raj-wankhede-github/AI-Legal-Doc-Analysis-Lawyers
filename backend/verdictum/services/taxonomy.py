"""Per-firm taxonomy (case types, procedural stages, drafting objectives).

Keys are immutable slugs referenced by cases and templates; labels, order and the active flag can change.
All functions are firm-scoped: an item of another firm behaves exactly like a missing one.

Labels: ``label_hu`` and ``label_en`` are required, ``label_hi`` and ``label_mr`` are optional. For items of
non-Hungarian legal profiles ``label_hu`` doubles as the fallback label and mirrors ``label_en``. Displays
pick a label with :func:`verdictum.languages.pick_label` (requested language, then ``en``, then ``hu``).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from verdictum.errors import AppError, conflict, not_found
from verdictum.legal_content import TaxonomySeed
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


def _optional_label(field: str, value: str | None) -> str | None:
    """An optional label (``label_hi``, ``label_mr``): ``None`` or a blank string means "no label"."""
    if value is None or not value.strip():
        return None
    return _check_label(field, value)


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


def grouped(db: Session, firm_id: uuid.UUID, *, inactive: bool = False) -> dict[str, list[TaxonomyItem]]:
    """Active items grouped as ``{"case_types": [...], "procedural_stages": [...], "objectives": [...]}``.

    With ``inactive=True`` the deactivated items instead, grouped the same way: existing cases and
    templates keep their key, and the client needs the label to show it.
    """
    groups: dict[str, list[TaxonomyItem]] = {name: [] for name in GROUP_NAMES.values()}
    for item in list_items(db, firm_id, include_inactive=inactive):
        if inactive and item.is_active:
            continue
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
    label_hi: str | None = None,
    label_mr: str | None = None,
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
        label_hi=_optional_label("label_hi", label_hi),
        label_mr=_optional_label("label_mr", label_mr),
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
    label_hi: str | None = None,
    label_mr: str | None = None,
    sort_order: int | None = None,
    is_active: bool | None = None,
) -> TaxonomyItem:
    """Partial update (key and kind are immutable). Caller commits.

    ``None`` leaves a field unchanged. For the optional ``label_hi`` and ``label_mr`` a blank string removes
    the label.
    """
    item = get_item(db, firm_id, item_id)
    if label_hu is not None:
        item.label_hu = _check_label("label_hu", label_hu)
    if label_en is not None:
        item.label_en = _check_label("label_en", label_en)
    if label_hi is not None:
        item.label_hi = _optional_label("label_hi", label_hi)
    if label_mr is not None:
        item.label_mr = _optional_label("label_mr", label_mr)
    if sort_order is not None:
        item.sort_order = sort_order
    if is_active is not None:
        item.is_active = is_active
    return item


def seed_labels(item: TaxonomySeed | tuple[str, str, str, str]) -> dict[str, str | None]:
    """The label columns of a seed item: ``label_hu``, ``label_en``, ``label_hi`` and ``label_mr``.

    A :class:`~verdictum.legal_content.TaxonomySeed` without a Hungarian label (India profile) gets
    ``label_hu`` mirrored from ``label_en``. A legacy ``(kind, key, label_hu, label_en)`` tuple has no Hindi
    or Marathi label.
    """
    if isinstance(item, TaxonomySeed):
        label_en = item.labels["en"]
        return {
            "label_hu": item.labels.get("hu") or label_en,
            "label_en": label_en,
            "label_hi": item.labels.get("hi"),
            "label_mr": item.labels.get("mr"),
        }
    _, _, label_hu, label_en = item
    return {"label_hu": label_hu, "label_en": label_en, "label_hi": None, "label_mr": None}


def seed_items(
    db: Session, firm_id: uuid.UUID, items: Sequence[TaxonomySeed | tuple[str, str, str, str]]
) -> list[TaxonomyItem]:
    """Idempotently create items in order (used by the seed, the CLI and ``services.legal_profiles``).

    ``items`` are :class:`~verdictum.legal_content.TaxonomySeed` rows or legacy ``(kind, key, label_hu,
    label_en)`` tuples. An existing ``(kind, key)``, active or not, is left exactly as it is. A new item's
    ``sort_order`` is its position in ``items``, shifted behind the firm's existing items of its kind (for
    example after a legal-profile switch); a firm without items of that kind gets the positions as before.
    """
    created: list[TaxonomyItem] = []
    offsets: dict[str, int] = {}
    for order, item in enumerate(items):
        kind, key = (item.kind, item.key) if isinstance(item, TaxonomySeed) else (item[0], item[1])
        if not is_valid_key(db, firm_id, kind, key, active_only=False):
            if kind not in offsets:
                offsets[kind] = _next_sort_order(db, firm_id, kind)
            labels = seed_labels(item)
            created.append(
                create_item(
                    db,
                    firm_id,
                    kind=kind,
                    key=key,
                    label_hu=labels["label_hu"] or "",
                    label_en=labels["label_en"] or "",
                    label_hi=labels["label_hi"],
                    label_mr=labels["label_mr"],
                    sort_order=offsets[kind] + order,
                )
            )
    return created


def _next_sort_order(db: Session, firm_id: uuid.UUID, kind: str) -> int:
    """One more than the highest ``sort_order`` of the firm's items of ``kind`` (0 when it has none)."""
    highest = db.scalar(
        select(func.max(TaxonomyItem.sort_order)).where(
            TaxonomyItem.firm_id == firm_id, TaxonomyItem.kind == kind
        )
    )
    return 0 if highest is None else int(highest) + 1

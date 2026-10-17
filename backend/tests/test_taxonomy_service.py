"""Taxonomy service: validation, uniqueness, firm scoping."""

from __future__ import annotations

import uuid

import pytest

from tests.factories import make_firm
from verdictum.errors import AppError
from verdictum.services import taxonomy


def test_create_list_update_and_validate(db):
    firm = make_firm(db, with_taxonomy=False)
    item = taxonomy.create_item(
        db, firm.id, kind="case_type", key="gazdasagi", label_hu=" Gazdasági jog ", label_en="Commercial law"
    )
    db.commit()
    assert item.label_hu == "Gazdasági jog"
    assert taxonomy.is_valid_key(db, firm.id, "case_type", "gazdasagi")
    assert not taxonomy.is_valid_key(db, firm.id, "objective", "gazdasagi")

    updated = taxonomy.update_item(
        db, firm.id, item.id, label_en="Business law", sort_order=5, is_active=False
    )
    db.commit()
    assert updated.label_en == "Business law" and updated.sort_order == 5
    assert taxonomy.list_items(db, firm.id) == []
    assert [i.key for i in taxonomy.list_items(db, firm.id, include_inactive=True)] == ["gazdasagi"]
    assert not taxonomy.is_valid_key(db, firm.id, "case_type", "gazdasagi")
    assert taxonomy.is_valid_key(db, firm.id, "case_type", "gazdasagi", active_only=False)


def test_duplicate_key_conflicts(db):
    firm = make_firm(db)
    with pytest.raises(AppError) as excinfo:
        taxonomy.create_item(db, firm.id, kind="case_type", key="polgari", label_hu="X", label_en="X")
    assert excinfo.value.status_code == 409
    assert excinfo.value.code == "taxonomy_key_exists"
    # the same key under another kind or another firm is fine
    taxonomy.create_item(db, firm.id, kind="objective", key="polgari", label_hu="X", label_en="X")
    other = make_firm(db, with_taxonomy=False)
    taxonomy.create_item(db, other.id, kind="case_type", key="polgari", label_hu="X", label_en="X")
    db.commit()


@pytest.mark.parametrize(
    ("kind", "key", "label"),
    [
        ("planet", "x", "X"),
        ("case_type", "Bad Key", "X"),
        ("case_type", "../etc", "X"),
        ("case_type", "_leading", "X"),
        ("case_type", "k" * 65, "X"),
        ("case_type", "ok_key", "   "),
        ("case_type", "ok_key", "L" * 201),
    ],
)
def test_invalid_input(db, kind, key, label):
    firm = make_firm(db, with_taxonomy=False)
    with pytest.raises(AppError) as excinfo:
        taxonomy.create_item(db, firm.id, kind=kind, key=key, label_hu=label, label_en="ok")
    assert excinfo.value.status_code == 422


def test_other_firms_items_are_not_found(db):
    firm, other = make_firm(db), make_firm(db)
    foreign = taxonomy.list_items(db, other.id)[0]
    with pytest.raises(AppError) as excinfo:
        taxonomy.update_item(db, firm.id, foreign.id, label_hu="hijack")
    assert excinfo.value.status_code == 404
    with pytest.raises(AppError):
        taxonomy.get_item(db, firm.id, uuid.uuid4())


def test_grouped_and_seed_items(db):
    firm = make_firm(db, with_taxonomy=False)
    items = [
        ("case_type", "polgari", "Polgári jog", "Civil"),
        ("objective", "keresetlevel", "Keresetlevél", "Claim"),
    ]
    assert len(taxonomy.seed_items(db, firm.id, items)) == 2
    assert taxonomy.seed_items(db, firm.id, items) == []  # idempotent
    db.commit()
    groups = taxonomy.grouped(db, firm.id)
    assert [i.key for i in groups["case_types"]] == ["polgari"]
    assert [i.key for i in groups["objectives"]] == ["keresetlevel"]
    assert groups["procedural_stages"] == []

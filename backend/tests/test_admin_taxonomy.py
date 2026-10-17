"""Admin taxonomy: list (incl. inactive), create, update, validation, uniqueness and firm scoping."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from tests.test_admin_support import World, audit_events, error_code, make_world
from verdictum.models import TaxonomyItem

ITEM_FIELDS = {"id", "kind", "key", "label_hu", "label_en", "sort_order", "is_active"}


@pytest.fixture
def world(db, make_client) -> World:
    return make_world(db, make_client)


def _create(world: World, **overrides):
    body = {
        "kind": "case_type",
        "key": "gazdasagi",
        "label_hu": "Gazdasági jog",
        "label_en": "Commercial law",
    }
    body.update(overrides)
    return world.admin_client.post("/api/admin/taxonomy", json=body)


def _items(world: World) -> list[TaxonomyItem]:
    world.db.expire_all()
    return list(world.db.scalars(select(TaxonomyItem).where(TaxonomyItem.firm_id == world.firm.id)))


def test_list_includes_inactive_items_and_is_ordered(world):
    inactive = next(i for i in _items(world) if i.key == "munkajog")
    inactive.is_active = False
    world.db.commit()
    response = world.admin_client.get("/api/admin/taxonomy")
    assert response.status_code == 200
    items = response.json()
    assert all(set(i) == ITEM_FIELDS for i in items)
    assert [(i["kind"], i["key"]) for i in items] == [
        ("case_type", "polgari"),
        ("case_type", "munkajog"),
        ("objective", "fizetesi_felszolitas"),
        ("objective", "keresetlevel"),
        ("procedural_stage", "peren_kivuli"),
        ("procedural_stage", "elsofoku"),
    ]
    assert next(i for i in items if i["key"] == "munkajog")["is_active"] is False
    # the public taxonomy only shows active items
    public = world.admin_client.get("/api/taxonomy").json()
    assert [t["key"] for t in public["case_types"]] == ["polgari"]

    only_stages = world.admin_client.get("/api/admin/taxonomy?kind=procedural_stage").json()
    assert {i["kind"] for i in only_stages} == {"procedural_stage"} and len(only_stages) == 2
    assert world.admin_client.get("/api/admin/taxonomy?kind=nope").status_code == 422


def test_create_item_and_audit(world):
    response = _create(world, label_hu="  Gazdasági jog ", sort_order=7)
    assert response.status_code == 201, response.text
    item = response.json()
    assert set(item) == ITEM_FIELDS
    assert item["label_hu"] == "Gazdasági jog" and item["sort_order"] == 7 and item["is_active"] is True
    (event,) = audit_events(world.db, "taxonomy.created")
    assert event.target_type == "taxonomy_item" and event.target_id == item["id"]
    assert event.details == {"kind": "case_type", "key": "gazdasagi"}
    # usable immediately in the public taxonomy
    keys = [t["key"] for t in world.admin_client.get("/api/taxonomy").json()["case_types"]]
    assert "gazdasagi" in keys


def test_duplicate_key_conflicts_per_firm_and_kind(world):
    assert _create(world, key="polgari").status_code == 409
    assert error_code(_create(world, key="polgari")) == "taxonomy_key_exists"
    # the same key under another kind, or in another firm, is fine
    assert _create(world, kind="objective", key="polgari").status_code == 201
    other = world.client(world.other_admin).post(
        "/api/admin/taxonomy",
        json={"kind": "case_type", "key": "gazdasagi", "label_hu": "G", "label_en": "G"},
    )
    assert other.status_code == 201
    assert _create(world).status_code == 201


@pytest.mark.parametrize(
    ("overrides", "field", "reason"),
    [
        ({"key": "a"}, "key", "invalid_key"),
        ({"key": "x" * 41}, "key", "invalid_key"),
        ({"key": "Nagybetu"}, "key", "invalid_key"),
        ({"key": "kötőjel-es"}, "key", "invalid_key"),
        ({"key": "with space"}, "key", "invalid_key"),
        ({"key": "_lead"}, "key", "invalid_key"),
        ({"label_hu": ""}, "label_hu", "invalid_label"),
        ({"label_hu": "   "}, "label_hu", "invalid_label"),
        ({"label_en": "x" * 101}, "label_en", "invalid_label"),
    ],
)
def test_create_validation_codes(world, overrides, field, reason):
    response = _create(world, **overrides)
    assert response.status_code == 422, response.text
    assert error_code(response) == "validation_error"
    assert response.json()["error"]["details"]["fields"] == {field: [reason]}
    assert audit_events(world.db, "taxonomy.created") == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"kind": "court"},
        {"sort_order": -1},
        {"sort_order": 100_001},
        {"key": "k" * 201},
        {"label_hu": "x" * 1001},
        {"is_active": False},
        {"firm_id": "00000000-0000-0000-0000-000000000000"},
    ],
)
def test_create_schema_validation(world, overrides):
    response = _create(world, **overrides)
    assert response.status_code == 422
    assert error_code(response) == "validation_error"


def test_valid_key_edge_cases(world):
    assert _create(world, key="ab").status_code == 201
    assert _create(world, key="a" * 40).status_code == 201
    assert _create(world, key="v2_kulonleges_ugy").status_code == 201
    assert _create(world, key="9es").status_code == 201
    assert _create(world, label_hu="Á" * 100, label_en="B" * 100, key="hosszu_cimke").status_code == 201


def test_update_item(world):
    item = next(i for i in _items(world) if i.key == "polgari")
    response = world.admin_client.patch(
        f"/api/admin/taxonomy/{item.id}",
        json={"label_en": " Civil law (general) ", "sort_order": 3, "is_active": False},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["key"] == "polgari" and body["kind"] == "case_type"
    assert (
        body["label_en"] == "Civil law (general)" and body["sort_order"] == 3 and body["is_active"] is False
    )
    (event,) = audit_events(world.db, "taxonomy.updated")
    assert event.details == {
        "kind": "case_type",
        "key": "polgari",
        "changes": {
            "label_en": {"from": "Civil law", "to": "Civil law (general)"},
            "sort_order": {"from": 0, "to": 3},
            "is_active": {"from": True, "to": False},
        },
    }
    # an unchanged value writes no audit event
    world.admin_client.patch(f"/api/admin/taxonomy/{item.id}", json={"is_active": False})
    assert len(audit_events(world.db, "taxonomy.updated")) == 1


@pytest.mark.parametrize(
    ("body", "fields"),
    [
        ({"label_hu": ""}, {"label_hu": ["invalid_label"]}),
        ({"label_en": "y" * 101}, {"label_en": ["invalid_label"]}),
    ],
)
def test_update_validation_codes(world, body, fields):
    item = next(i for i in _items(world) if i.key == "polgari")
    response = world.admin_client.patch(f"/api/admin/taxonomy/{item.id}", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == fields


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"key": "uj_kulcs"},
        {"kind": "objective"},
        {"label_hu": None},
        {"is_active": None},
        {"sort_order": -5},
    ],
)
def test_update_schema_validation_and_immutable_fields(world, body):
    item = next(i for i in _items(world) if i.key == "polgari")
    response = world.admin_client.patch(f"/api/admin/taxonomy/{item.id}", json=body)
    assert response.status_code == 422, response.text
    assert error_code(response) == "validation_error"
    fresh = next(i for i in _items(world) if i.id == item.id)
    assert (fresh.key, fresh.kind, fresh.label_hu, fresh.is_active) == (
        "polgari",
        "case_type",
        "Polgári jog",
        True,
    )


def test_other_firms_items_are_not_found(world):
    foreign = world.client(world.other_admin)
    item = next(i for i in _items(world) if i.key == "polgari")
    response = foreign.patch(f"/api/admin/taxonomy/{item.id}", json={"label_en": "Hijacked"})
    assert response.status_code == 404
    assert error_code(response) == "not_found"
    listed = {i["id"] for i in foreign.get("/api/admin/taxonomy").json()}
    assert str(item.id) not in listed

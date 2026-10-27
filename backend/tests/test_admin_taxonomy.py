"""Admin taxonomy: list (incl. inactive), create, update, validation, uniqueness, firm scoping and the
labels per legal profile (HU: Hungarian and English; IN: English, optional Hindi and Marathi, label_hu
mirrored)."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from tests.factories import login, make_firm, make_user
from tests.test_admin_support import World, audit_events, error_code, make_world
from verdictum.models import Firm, TaxonomyItem

ITEM_FIELDS = {"id", "kind", "key", "label_hu", "label_en", "label_hi", "label_mr", "sort_order", "is_active"}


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
    # the public taxonomy offers only active items; deactivated ones come apart, for labels only
    public = world.admin_client.get("/api/taxonomy").json()
    assert [t["key"] for t in public["case_types"]] == ["polgari"]
    assert [t["key"] for t in public["inactive"]["case_types"]] == ["munkajog"]
    assert public["inactive"]["procedural_stages"] == public["inactive"]["objectives"] == []

    only_stages = world.admin_client.get("/api/admin/taxonomy?kind=procedural_stage").json()
    assert {i["kind"] for i in only_stages} == {"procedural_stage"} and len(only_stages) == 2
    assert world.admin_client.get("/api/admin/taxonomy?kind=nope").status_code == 422


def test_create_item_and_audit(world):
    response = _create(world, label_hu="  Gazdasági jog ", sort_order=7)
    assert response.status_code == 201, response.text
    item = response.json()
    assert set(item) == ITEM_FIELDS
    assert item["label_hu"] == "Gazdasági jog" and item["sort_order"] == 7 and item["is_active"] is True
    assert (item["label_hi"], item["label_mr"]) == (None, None)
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
        ({"label_hu": None}, "label_hu", "invalid_label"),  # HU firms need the Hungarian label
        ({"label_en": "x" * 101}, "label_en", "invalid_label"),
        ({"label_hi": "क" * 101}, "label_hi", "invalid_label"),
        ({"label_mr": "म" * 101}, "label_mr", "invalid_label"),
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
        {"label_en": None},
        {"label_hi": "x" * 1001},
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
    # deactivated: no longer offered, but its (edited) label stays available for existing cases
    public = world.admin_client.get("/api/taxonomy").json()
    assert "polgari" not in [t["key"] for t in public["case_types"]]
    assert [(t["key"], t["label_en"]) for t in public["inactive"]["case_types"]] == [
        ("polgari", "Civil law (general)")
    ]
    # reactivated: offered again and no longer listed as inactive
    world.admin_client.patch(f"/api/admin/taxonomy/{item.id}", json={"is_active": True})
    public = world.admin_client.get("/api/taxonomy").json()
    assert "polgari" in [t["key"] for t in public["case_types"]]
    assert public["inactive"]["case_types"] == []


@pytest.mark.parametrize(
    ("body", "fields"),
    [
        ({"label_hu": ""}, {"label_hu": ["invalid_label"]}),
        ({"label_en": "y" * 101}, {"label_en": ["invalid_label"]}),
        ({"label_mr": "म" * 101}, {"label_mr": ["invalid_label"]}),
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


# --------------------------------------------------------------------------- Hindi / Marathi labels
def test_hungarian_firm_may_add_hindi_and_marathi_labels(world):
    response = _create(world, key="csaladjog", label_hi="पारिवारिक कानून", label_mr="  कौटुंबिक कायदा ")
    assert response.status_code == 201, response.text
    item = response.json()
    assert (item["label_hu"], item["label_hi"], item["label_mr"]) == (
        "Gazdasági jog",
        "पारिवारिक कानून",
        "कौटुंबिक कायदा",
    )
    (event,) = audit_events(world.db, "taxonomy.created")
    assert event.details == {
        "kind": "case_type",
        "key": "csaladjog",
        "label_hi": "पारिवारिक कानून",
        "label_mr": "कौटुंबिक कायदा",
    }
    # blank optional labels are stored as "no label"
    blank = _create(world, key="ures", label_hi="   ", label_mr="")
    assert (blank.json()["label_hi"], blank.json()["label_mr"]) == (None, None)


def test_update_sets_and_removes_hindi_and_marathi_labels(world):
    item = next(i for i in _items(world) if i.key == "polgari")
    url = f"/api/admin/taxonomy/{item.id}"
    response = world.admin_client.patch(url, json={"label_hi": "दीवानी कानून", "label_mr": "दिवाणी कायदा"})
    assert response.status_code == 200, response.text
    assert (response.json()["label_hi"], response.json()["label_mr"]) == ("दीवानी कानून", "दिवाणी कायदा")
    (event,) = audit_events(world.db, "taxonomy.updated")
    assert event.details == {
        "kind": "case_type",
        "key": "polgari",
        "changes": {
            "label_hi": {"from": None, "to": "दीवानी कानून"},
            "label_mr": {"from": None, "to": "दिवाणी कायदा"},
        },
    }
    # null and "" both remove an optional label; label_hu and label_en stay
    cleared = world.admin_client.patch(url, json={"label_hi": None, "label_mr": ""})
    assert cleared.status_code == 200, cleared.text
    body = cleared.json()
    assert (body["label_hu"], body["label_en"], body["label_hi"], body["label_mr"]) == (
        "Polgári jog",
        "Civil law",
        None,
        None,
    )
    public = world.admin_client.get("/api/taxonomy").json()
    assert next(t for t in public["case_types"] if t["key"] == "polgari") == {
        "key": "polgari",
        "label_hu": "Polgári jog",
        "label_en": "Civil law",
        "label_hi": None,
        "label_mr": None,
    }


def _india(world: World) -> tuple[Firm, object]:
    firm = make_firm(world.db, name="Deshmukh & Associates", legal_profile="in")
    admin = make_user(world.db, firm, role="admin", full_name="Adv. Priya Deshmukh")
    client = world.make_client()
    login(client, admin)
    return firm, client


def test_india_firm_creates_items_with_english_and_devanagari_labels(world):
    firm, client = _india(world)
    response = client.post(
        "/api/admin/taxonomy",
        json={
            "kind": "case_type",
            "key": "motor_accident",
            "label_en": "Motor accident claim",
            "label_hi": "मोटर दुर्घटना दावा",
            "label_mr": "मोटार अपघात दावा",
        },
    )
    assert response.status_code == 201, response.text
    item = response.json()
    assert (item["label_hu"], item["label_en"], item["label_hi"], item["label_mr"]) == (
        "Motor accident claim",  # mirrored: label_hu is the fallback label outside the HU profile
        "Motor accident claim",
        "मोटर दुर्घटना दावा",
        "मोटार अपघात दावा",
    )
    # a label_hu sent by an India firm is ignored (mirrored from label_en)
    ignored = client.post(
        "/api/admin/taxonomy",
        json={
            "kind": "objective",
            "key": "reply_notice",
            "label_hu": "Válasz",
            "label_en": "Reply to notice",
        },
    )
    assert ignored.status_code == 201, ignored.text
    assert ignored.json()["label_hu"] == "Reply to notice"
    # label_en is the required label
    missing = client.post("/api/admin/taxonomy", json={"kind": "objective", "key": "x_y", "label_hu": "X"})
    assert missing.status_code == 422
    blank = client.post("/api/admin/taxonomy", json={"kind": "objective", "key": "x_y", "label_en": "  "})
    assert blank.json()["error"]["details"]["fields"] == {"label_en": ["invalid_label"]}

    events = audit_events(world.db, "taxonomy.created", firm=firm)
    assert [e.details for e in events] == [
        {
            "kind": "case_type",
            "key": "motor_accident",
            "label_hi": "मोटर दुर्घटना दावा",
            "label_mr": "मोटार अपघात दावा",
        },
        {"kind": "objective", "key": "reply_notice"},
    ]


def test_india_firm_update_keeps_label_hu_mirrored(world):
    firm, client = _india(world)
    item = world.db.scalar(
        select(TaxonomyItem).where(TaxonomyItem.firm_id == firm.id, TaxonomyItem.key == "legal_notice")
    )
    assert item is not None
    response = client.patch(
        f"/api/admin/taxonomy/{item.id}",
        json={"label_en": "Legal notice (demand)", "label_hu": "Ignored", "label_mr": "कायदेशीर मागणी नोटीस"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["label_hu"], body["label_en"], body["label_hi"], body["label_mr"]) == (
        "Legal notice (demand)",
        "Legal notice (demand)",
        "कानूनी नोटिस",
        "कायदेशीर मागणी नोटीस",
    )
    (event,) = audit_events(world.db, "taxonomy.updated", firm=firm)
    assert event.details is not None
    assert event.details["changes"] == {
        "label_hu": {"from": "Legal notice", "to": "Legal notice (demand)"},
        "label_en": {"from": "Legal notice", "to": "Legal notice (demand)"},
        "label_mr": {"from": "कायदेशीर नोटीस", "to": "कायदेशीर मागणी नोटीस"},
    }
    # a label_hu-only update changes nothing in an India firm
    assert client.patch(f"/api/admin/taxonomy/{item.id}", json={"label_hu": "Más"}).status_code == 200
    assert len(audit_events(world.db, "taxonomy.updated", firm=firm)) == 1

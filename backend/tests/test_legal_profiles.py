"""Legal-profile defaults: what each profile installs, idempotence, non-destructiveness and the tenant guard.

The India pack is checked with its real data (``legal_content.in_taxonomy``/``in_templates``): Devanagari
labels, Hindi and Marathi starter templates.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from tests.factories import DEFAULT_TAXONOMY, make_firm, make_template, make_user
from verdictum.db import set_tenant
from verdictum.legal_content import TaxonomySeed
from verdictum.legal_content.hu_taxonomy import HU_TAXONOMY
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.legal_content.in_templates import IN_TEMPLATES, S138_NOTICE_HI, S138_NOTICE_MR
from verdictum.models import AuditEvent, Firm, TaxonomyItem, Template
from verdictum.services import legal_profiles
from verdictum.services.legal_profiles import (
    IN_PROFILE_TEMPLATES,
    InstalledDefaults,
    TenantNotSetError,
    install_profile_defaults,
    taxonomy_for,
    templates_for,
)
from verdictum.services.template_library import DEFAULT_TEMPLATES

DEVANAGARI = range(0x0900, 0x0980)


def _has_devanagari(text: str) -> bool:
    return any(ord(ch) in DEVANAGARI for ch in text)


def _items(db, firm: Firm) -> list[TaxonomyItem]:
    db.expire_all()
    return list(db.scalars(select(TaxonomyItem).where(TaxonomyItem.firm_id == firm.id)))


def _templates(db, firm: Firm) -> list[Template]:
    db.expire_all()
    return list(db.scalars(select(Template).where(Template.firm_id == firm.id).order_by(Template.created_at)))


def _events(db, action: str) -> list[AuditEvent]:
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


# --------------------------------------------------------------------------- registry
def test_profiles_select_their_taxonomy_and_templates():
    assert taxonomy_for("hu") is HU_TAXONOMY and templates_for("hu") is DEFAULT_TEMPLATES
    assert taxonomy_for("in") is IN_TAXONOMY and templates_for("in") is IN_PROFILE_TEMPLATES
    # an unknown code behaves like profile_spec: the Hungarian profile
    assert taxonomy_for("xx") is HU_TAXONOMY and templates_for("xx") is DEFAULT_TEMPLATES
    assert (len(HU_TAXONOMY), len(DEFAULT_TEMPLATES)) == (14, 4)
    # nine general starters and sixteen for the Debts Recovery Tribunal (2026-12-11)
    assert (len(IN_TAXONOMY), len(IN_TEMPLATES), len(IN_PROFILE_TEMPLATES)) == (37, 9, 25)


def test_hu_taxonomy_is_the_seed_taxonomy():
    from verdictum.seed import TAXONOMY

    assert [(s.kind, s.key, s.labels["hu"], s.labels["en"]) for s in HU_TAXONOMY] == list(TAXONOMY)
    assert all(set(s.labels) == {"hu", "en"} for s in HU_TAXONOMY)


@pytest.mark.parametrize("profile", ["hu", "in"])
def test_every_template_refers_to_taxonomy_of_its_own_profile(profile):
    keys = {(s.kind, s.key) for s in taxonomy_for(profile)}
    assert len(keys) == len(taxonomy_for(profile))  # (kind, key) is unique
    for spec in templates_for(profile):
        for kind, key in (
            ("case_type", spec["case_type"]),
            ("procedural_stage", spec["procedural_stage"]),
            ("objective", spec["objective"]),
        ):
            assert key is None or (kind, key) in keys, (spec["name"], kind, key)


def test_in_taxonomy_has_english_hindi_and_marathi_labels():
    for seed in IN_TAXONOMY:
        assert set(seed.labels) == {"en", "hi", "mr"}
        assert not _has_devanagari(seed.labels["en"])
        assert _has_devanagari(seed.labels["hi"]) and _has_devanagari(seed.labels["mr"])


# --------------------------------------------------------------------------- installation
def test_install_india_defaults_into_an_empty_firm(db):
    firm = make_firm(db, legal_profile="in", with_taxonomy=False)
    admin = make_user(db, firm, role="admin")
    set_tenant(db, firm.id)

    installed = install_profile_defaults(db, firm, actor=admin)
    db.commit()

    assert installed.taxonomy_keys == [f"{s.kind}:{s.key}" for s in IN_TAXONOMY]
    assert installed.template_names == [t["name"] for t in IN_PROFILE_TEMPLATES]
    items = {(i.kind, i.key): i for i in _items(db, firm)}
    assert len(items) == 37
    cheque = items[("case_type", "cheque_dishonour")]
    assert cheque.label_en == "Cheque dishonour (NI Act s.138)"
    assert cheque.label_hu == cheque.label_en  # label_hu mirrors label_en outside the HU profile
    assert cheque.label_hi == "चेक अनादरण (एनआई अधिनियम धारा 138)"
    assert cheque.label_mr == "धनादेश अनादर (एनआय कायदा कलम 138)"
    assert [i.sort_order for i in sorted(items.values(), key=lambda i: i.sort_order)] == list(range(37))

    templates = {t.name: t for t in _templates(db, firm)}
    assert set(templates) == {t["name"] for t in IN_PROFILE_TEMPLATES}
    assert {t.language for t in templates.values()} == {"en", "hi", "mr"}
    assert all(t.is_starter and t.is_active and t.version == 1 for t in templates.values())
    assert all(t.created_by_id == admin.id for t in templates.values())
    hindi = templates[S138_NOTICE_HI["name"]]
    marathi = templates[S138_NOTICE_MR["name"]]
    assert (hindi.language, marathi.language) == ("hi", "mr")
    assert hindi.sections == S138_NOTICE_HI["sections"]  # stored exactly as shipped (Devanagari kept)
    assert _has_devanagari(marathi.name) and _has_devanagari(marathi.description or "")

    (event,) = _events(db, "firm.defaults_installed")
    assert (event.actor_user_id, event.firm_id, event.target_type, event.target_id) == (
        admin.id,
        firm.id,
        "firm",
        str(firm.id),
    )
    assert event.details == {
        "legal_profile": "in",
        "taxonomy_keys": installed.taxonomy_keys,
        "template_names": installed.template_names,
    }


def test_install_hungarian_defaults(db):
    firm = make_firm(db)  # the factory's 6 HU items
    set_tenant(db, firm.id)
    installed = install_profile_defaults(db, firm, actor=None, via="cli")
    db.commit()
    already = {(kind, key) for kind, key, _, _ in DEFAULT_TAXONOMY}
    assert installed.taxonomy_keys == [
        f"{s.kind}:{s.key}" for s in HU_TAXONOMY if (s.kind, s.key) not in already
    ]
    assert len(installed.taxonomy_keys) == 8 and len(_items(db, firm)) == 14
    templates = _templates(db, firm)
    assert sorted(t.name for t in templates) == sorted(t["name"] for t in DEFAULT_TEMPLATES)
    assert all(t.language == "hu" and not t.is_starter and t.created_by_id is None for t in templates)
    (event,) = _events(db, "firm.defaults_installed")
    assert event.actor_user_id is None
    assert event.details is not None and event.details["via"] == "cli"
    assert event.details["legal_profile"] == "hu"


def test_install_is_idempotent_and_non_destructive(db):
    firm = make_firm(db, legal_profile="in")  # the factory's 6 IN items
    set_tenant(db, firm.id)
    # A firm-edited item and a firm template that happens to carry a starter template's name.
    edited = db.scalar(
        select(TaxonomyItem).where(TaxonomyItem.firm_id == firm.id, TaxonomyItem.key == "legal_notice")
    )
    assert edited is not None
    edited.label_mr = "आमची नोटीस"
    own = make_template(db, firm, name=S138_NOTICE_MR["name"], language="mr", is_starter=False)
    db.commit()

    first = install_profile_defaults(db, firm, actor=None)
    db.commit()
    assert len(first.taxonomy_keys) == 37 - 6
    assert "objective:legal_notice" not in first.taxonomy_keys
    assert S138_NOTICE_MR["name"] not in first.template_names and len(first.template_names) == 25 - 1

    second = install_profile_defaults(db, firm, actor=None)
    db.commit()
    assert second == InstalledDefaults(taxonomy_keys=[], template_names=[]) and second.empty
    assert len(_events(db, "firm.defaults_installed")) == 1  # nothing installed -> no event

    db.expire_all()
    kept_item = db.get(TaxonomyItem, edited.id)
    assert kept_item is not None and kept_item.label_mr == "आमची नोटीस"
    kept = db.get(Template, own.id)
    assert kept is not None and kept.is_starter is False and kept.version == 1
    names = [t.name for t in _templates(db, firm)]
    assert len(names) == len(set(names)) == 25


def test_install_requires_the_firms_tenant(db):
    firm = make_firm(db, legal_profile="in", with_taxonomy=False)
    other = make_firm(db)
    with pytest.raises(TenantNotSetError):
        install_profile_defaults(db, firm, actor=None)
    set_tenant(db, other.id)
    with pytest.raises(TenantNotSetError):
        install_profile_defaults(db, firm, actor=None)
    assert issubclass(TenantNotSetError, RuntimeError)
    assert _items(db, firm) == [] and _templates(db, firm) == []


def test_install_follows_the_firms_current_profile(db):
    firm = make_firm(db, with_taxonomy=False)
    set_tenant(db, firm.id)
    firm.legal_profile = "in"  # pending change: flushed and re-read under the lock
    installed = legal_profiles.install_missing_defaults(db, firm)
    db.commit()
    assert len(installed.taxonomy_keys) == 37 and len(installed.template_names) == 25
    assert _events(db, "firm.defaults_installed") == []  # the variant without an audit event


def test_seed_rows_and_legacy_tuples_install_side_by_side(db):
    firm = make_firm(db, with_taxonomy=False)
    set_tenant(db, firm.id)
    from verdictum.services import taxonomy

    created = taxonomy.seed_items(
        db,
        firm.id,
        [
            ("case_type", "polgari", "Polgári jog", "Civil law"),
            TaxonomySeed(
                "objective", "legal_notice", {"en": "Legal notice", "hi": "कानूनी नोटिस", "mr": "नोटीस"}
            ),
        ],
    )
    db.commit()
    assert [(i.key, i.label_hu, i.label_hi, i.label_mr, i.sort_order) for i in created] == [
        ("polgari", "Polgári jog", None, None, 0),
        ("legal_notice", "Legal notice", "कानूनी नोटिस", "नोटीस", 1),
    ]


# --------------------------------------------------------------------------- new firms (ORM defaults)
def test_new_firms_get_their_profiles_defaults(db):
    india = Firm(id=uuid.uuid4(), name="Deshmukh & Associates", slug="deshmukh-adv", legal_profile="in")
    hungary = Firm(id=uuid.uuid4(), name="Kovács Iroda", slug="kovacs-iroda")
    db.add_all([india, hungary])
    db.commit()
    db.expire_all()
    assert (india.legal_profile, india.default_content_language, india.ocr_vision_fallback) == (
        "in",
        "en",
        False,
    )
    assert (hungary.legal_profile, hungary.default_content_language, hungary.ocr_vision_fallback) == (
        "hu",
        "hu",
        True,
    )

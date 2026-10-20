"""The language parameters of the shared test factories and the new language columns of the models."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import CheckConstraint, select
from sqlalchemy.exc import IntegrityError

from tests.factories import (
    DEFAULT_TAXONOMY,
    IN_TAXONOMY_SUBSET,
    make_case,
    make_document,
    make_firm,
    make_template,
    make_user,
)
from verdictum.db import Base
from verdictum.languages import CONTENT_LANGUAGES, profile_spec
from verdictum.models import Chunk, DocumentPage, Firm, TaxonomyItem, Template, User
from verdictum.text.scripts import estimate_tokens

MARATHI_PAGES = [
    "तक्रारदार कंपनीने आरोपीला माल पुरवला होता.\n\nहा धनादेश बँकेत सादर केल्यावर न वटता परत आला.",
    "नोटीस मिळाल्यानंतरही आरोपीने रक्कम दिली नाही.",
]
HINDI_PAGES = ["अभियुक्त ने नोटिस प्राप्त होने के बाद भी भुगतान नहीं किया।"]
ENGLISH_PAGES = ["The cheque was returned unpaid.\n\nA legal notice was served on the accused."]


def _taxonomy(db, firm: Firm) -> list[TaxonomyItem]:
    return list(
        db.scalars(
            select(TaxonomyItem).where(TaxonomyItem.firm_id == firm.id).order_by(TaxonomyItem.sort_order)
        )
    )


# --------------------------------------------------------------------------- firms
def test_default_firm_is_hungarian(db) -> None:
    firm = make_firm(db)
    db.expire_all()
    assert (firm.legal_profile, firm.default_content_language, firm.ocr_vision_fallback) == ("hu", "hu", True)
    assert [(i.kind, i.key, i.label_hu, i.label_en) for i in _taxonomy(db, firm)] == list(DEFAULT_TAXONOMY)
    assert all(i.label_hi is None and i.label_mr is None for i in _taxonomy(db, firm))


def test_indian_firm_gets_its_profile_defaults(db) -> None:
    firm = make_firm(db, legal_profile="in")
    db.expire_all()
    assert (firm.legal_profile, firm.default_content_language, firm.ocr_vision_fallback) == (
        "in",
        "en",
        False,
    )
    items = _taxonomy(db, firm)
    assert [(i.kind, i.key, i.label_en, i.label_hi, i.label_mr) for i in items] == list(IN_TAXONOMY_SUBSET)
    assert all(i.label_hu == i.label_en for i in items)  # label_hu mirrors label_en outside HU
    assert items[0].as_dict() == {
        "key": "cheque_dishonour",
        "label_hu": "Cheque dishonour (NI Act s.138)",
        "label_en": "Cheque dishonour (NI Act s.138)",
        "label_hi": "चेक अनादरण",
        "label_mr": "धनादेश अनादर",
    }


def test_firm_parameters_override_the_profile(db) -> None:
    firm = make_firm(db, legal_profile="in", default_content_language="mr", ocr_vision_fallback=True)
    hu_off = make_firm(db, ocr_vision_fallback=False, with_taxonomy=False)
    bare = make_firm(db, legal_profile="in", with_taxonomy=False)
    db.expire_all()
    assert (firm.default_content_language, firm.ocr_vision_fallback) == ("mr", True)
    assert hu_off.ocr_vision_fallback is False
    assert _taxonomy(db, hu_off) == [] and _taxonomy(db, bare) == []


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({}, True),  # neither profile nor flag: the HU default (today's behaviour)
        ({"legal_profile": "hu"}, True),
        ({"legal_profile": "in"}, False),  # a creation path that forgets the flag fails closed
        ({"legal_profile": "in", "ocr_vision_fallback": True}, True),
        ({"legal_profile": "hu", "ocr_vision_fallback": False}, False),
    ],
)
def test_orm_vision_default_follows_the_profile(db, values, expected) -> None:
    firm = Firm(
        id=uuid.uuid4(), name="Udaharan Advocates (fictional)", slug=f"f-{uuid.uuid4().hex[:8]}", **values
    )
    db.add(firm)
    db.commit()
    db.expire_all()
    assert db.get(Firm, firm.id).ocr_vision_fallback is expected


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({}, "hu"),  # neither profile nor language: the HU default (today's behaviour)
        ({"legal_profile": "hu"}, "hu"),
        ({"legal_profile": "in"}, "en"),  # a creation path that forgets the language gets an allowed one
        ({"legal_profile": "in", "default_content_language": "mr"}, "mr"),
        ({"legal_profile": "in", "default_content_language": "hi"}, "hi"),
    ],
)
def test_orm_content_language_default_follows_the_profile(db, values, expected) -> None:
    firm = Firm(
        id=uuid.uuid4(), name="Udaharan Advocates (fictional)", slug=f"f-{uuid.uuid4().hex[:8]}", **values
    )
    db.add(firm)
    db.commit()
    db.expire_all()
    stored = db.get(Firm, firm.id)
    assert stored.default_content_language == expected
    assert stored.default_content_language in profile_spec(stored.legal_profile).output_languages


# --------------------------------------------------------------------------- cases
def test_case_language_defaults_to_the_firm(db) -> None:
    hu_firm = make_firm(db)
    in_firm = make_firm(db, legal_profile="in")
    mr_firm = make_firm(db, legal_profile="in", default_content_language="mr")
    odd_hu = make_firm(db, default_content_language="en")  # en is no HU output language
    cases = {
        "hu": make_case(db, hu_firm, make_user(db, hu_firm)),
        "in": make_case(db, in_firm, make_user(db, in_firm)),
        "mr": make_case(db, mr_firm, make_user(db, mr_firm)),
        "odd": make_case(db, odd_hu, make_user(db, odd_hu)),
        "hi": make_case(db, in_firm, make_user(db, in_firm), content_language="hi"),
    }
    assert {key: case.content_language for key, case in cases.items()} == {
        "hu": "hu",
        "in": "en",
        "mr": "mr",
        "odd": "hu",
        "hi": "hi",
    }
    assert (cases["hu"].case_type, cases["hu"].procedural_stage) == ("polgari", "elsofoku")
    assert (cases["in"].case_type, cases["in"].procedural_stage) == ("cheque_dishonour", "filing")
    explicit = make_case(
        db, in_firm, make_user(db, in_firm), case_type="civil_recovery", procedural_stage="filing"
    )
    assert explicit.case_type == "civil_recovery"


# --------------------------------------------------------------------------- documents
@pytest.mark.parametrize(
    ("language", "pages", "first_label"),
    [
        ("hu", None, "1. oldal"),
        ("en", ENGLISH_PAGES, "Page 1"),
        ("hi", HINDI_PAGES, "पृष्ठ 1"),
        ("mr", MARATHI_PAGES, "पृष्ठ 1"),
    ],
)
def test_document_language_sets_labels_and_chunks(db, language, pages, first_label) -> None:
    firm = make_firm(db, legal_profile="hu" if language in ("hu", "en") else "in")
    owner = make_user(db, firm)
    case = make_case(db, firm, owner)
    doc = make_document(db, case, owner, pages=pages, content_language=language)
    db.expire_all()
    assert (doc.content_language, doc.language) == (language, language)
    page_rows = db.scalars(
        select(DocumentPage).where(DocumentPage.document_id == doc.id).order_by(DocumentPage.page_no)
    ).all()
    assert page_rows[0].label == first_label
    chunks = db.scalars(select(Chunk).where(Chunk.document_id == doc.id).order_by(Chunk.chunk_index)).all()
    assert chunks and {chunk.language for chunk in chunks} == {language}
    for chunk in chunks:
        assert chunk.token_estimate == estimate_tokens(chunk.text)
        page = next(p for p in page_rows if p.id == chunk.page_id)
        assert page.text[chunk.char_start : chunk.char_end] == chunk.text


def test_marathi_document_has_one_chunk_per_paragraph(db) -> None:
    firm = make_firm(db, legal_profile="in")
    owner = make_user(db, firm)
    doc = make_document(db, make_case(db, firm, owner), owner, pages=MARATHI_PAGES, content_language="mr")
    texts = db.scalars(
        select(Chunk.text).where(Chunk.document_id == doc.id).order_by(Chunk.chunk_index)
    ).all()
    assert texts == [
        "तक्रारदार कंपनीने आरोपीला माल पुरवला होता.",
        "हा धनादेश बँकेत सादर केल्यावर न वटता परत आला.",
        "नोटीस मिळाल्यानंतरही आरोपीने रक्कम दिली नाही.",
    ]
    labels = db.scalars(select(DocumentPage.label).where(DocumentPage.document_id == doc.id)).all()
    assert sorted(labels) == ["पृष्ठ 1", "पृष्ठ 2"]


# --------------------------------------------------------------------------- templates
def test_template_defaults(db) -> None:
    firm = make_firm(db)
    template = make_template(db, firm)
    db.expire_all()
    stored = db.get(Template, template.id)
    assert (stored.language, stored.is_starter, stored.version, stored.is_active) == ("hu", False, 1, True)
    assert [(s["key"], s["kind"], s["title"]) for s in stored.sections] == [
        ("heading", "fixed", "Fejléc"),
        ("facts", "ai", "Tényállás"),
    ]


def test_marathi_starter_template(db) -> None:
    firm = make_firm(db, legal_profile="in")
    author = make_user(db, firm)
    template = make_template(
        db,
        firm,
        name="कायदेशीर नोटीस – धनादेश अनादर",
        language="mr",
        is_starter=True,
        case_type="cheque_dishonour",
        objective="legal_notice",
        created_by=author,
    )
    db.expire_all()
    stored = db.get(Template, template.id)
    assert (stored.language, stored.is_starter, stored.created_by_id) == ("mr", True, author.id)
    assert [s["title"] for s in stored.sections] == ["शीर्षक", "तथ्ये"]
    assert (stored.case_type, stored.objective) == ("cheque_dishonour", "legal_notice")


def test_template_custom_sections(db) -> None:
    firm = make_firm(db, legal_profile="in")
    sections = [
        {
            "key": "demand",
            "title": "Demand",
            "kind": "ai",
            "instructions": "x",
            "fixed_text": "",
            "required": True,
        }
    ]
    template = make_template(db, firm, language="en", sections=sections, description="Starter template")
    assert template.sections == sections and template.description == "Starter template"


# --------------------------------------------------------------------------- constraints
def test_language_check_constraints_cover_every_content_language() -> None:
    expected = "IN (" + ", ".join(f"'{code}'" for code in CONTENT_LANGUAGES) + ")"
    checks = {
        constraint.name: str(constraint.sqltext)
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    for name, column in (
        ("ck_firms_default_content_language", "default_content_language"),
        ("ck_users_locale", "locale"),
        ("ck_cases_content_language", "content_language"),
        ("ck_documents_content_language", "content_language"),
        ("ck_chunks_language", "language"),
        ("ck_templates_language", "language"),
    ):
        assert checks[name] == f"{column} {expected}"
    assert checks["ck_firms_legal_profile"] == "legal_profile IN ('hu', 'in')"


@pytest.mark.parametrize(
    ("model", "column"),
    [(Chunk, "language"), (Template, "language"), (User, "locale"), (Firm, "legal_profile")],
)
def test_database_rejects_unknown_codes(db, model, column) -> None:
    firm = make_firm(db, legal_profile="in")
    owner = make_user(db, firm)
    doc = make_document(db, make_case(db, firm, owner), owner, pages=HINDI_PAGES, content_language="hi")
    template = make_template(db, firm, language="en")
    row = {
        Chunk: lambda: db.scalars(select(Chunk).where(Chunk.document_id == doc.id)).first(),
        Template: lambda: template,
        User: lambda: owner,
        Firm: lambda: firm,
    }[model]()
    setattr(row, column, "de")
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

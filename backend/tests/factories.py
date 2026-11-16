"""Test data factories. Every factory takes the test ``db`` session first and COMMITS what it creates.

firm = make_firm(db)
owner = make_user(db, firm, role="lawyer")
case = make_case(db, firm, owner, members={viewer: "viewer"})
doc = make_document(db, case, owner, pages=["Első bekezdés.\\n\\nMásodik bekezdés.", "2. oldal"])
template = make_template(db, firm)        # one fixed and one AI section
login(client, owner)                      # asserts 200, returns the JSON body
run_jobs(app)                             # runs due background jobs synchronously

Every factory defaults to today's Hungarian data. Legal profiles and content languages
(``verdictum.languages``)::

    firm = make_firm(db, legal_profile="in")            # IN taxonomy subset, default language en, vision off
    case = make_case(db, firm, owner, content_language="mr")    # None -> the firm default
    doc = make_document(db, case, owner, pages=[...], content_language="mr")   # labels "पृष्ठ N"
    template = make_template(db, firm, language="mr", is_starter=True)

This module and ``conftest.py`` are shared by every test module: put further helpers into your own module.
"""

from __future__ import annotations

import itertools
import re
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pyotp
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from starlette.testclient import TestClient

from verdictum import jobs, timeutils
from verdictum.config import Settings
from verdictum.db import make_engine, make_session_factory
from verdictum.languages import page_label, profile_spec
from verdictum.models import (
    DEFAULT_LOCALE,
    Case,
    CaseMember,
    Chunk,
    Document,
    DocumentPage,
    Firm,
    Invitation,
    TaxonomyItem,
    Template,
    User,
)
from verdictum.security import mfa
from verdictum.security.passwords import hash_password
from verdictum.security.sessions import generate_token, hash_token
from verdictum.text.scripts import estimate_tokens

DEFAULT_PASSWORD = "Correct-Horse-Battery-42"
_seq = itertools.count(1)
_hash_cache: dict[str, str] = {}

DEFAULT_TAXONOMY: tuple[tuple[str, str, str, str], ...] = (
    ("case_type", "polgari", "Polgári jog", "Civil law"),
    ("case_type", "munkajog", "Munkajog", "Employment law"),
    ("procedural_stage", "peren_kivuli", "Peren kívüli szakasz", "Pre-litigation"),
    ("procedural_stage", "elsofoku", "Elsőfokú eljárás", "First instance"),
    ("objective", "fizetesi_felszolitas", "Fizetési felszólítás", "Payment demand"),
    ("objective", "keresetlevel", "Keresetlevél", "Statement of claim"),
)
# A small subset of the India taxonomy (keys as in legal_content/in_taxonomy.py): (kind, key, en, hi, mr).
# label_hu mirrors label_en for items of non-HU profiles.
IN_TAXONOMY_SUBSET: tuple[tuple[str, str, str, str, str], ...] = (
    ("case_type", "cheque_dishonour", "Cheque dishonour (NI Act s.138)", "चेक अनादरण", "धनादेश अनादर"),
    ("case_type", "civil_recovery", "Civil – recovery of money", "दीवानी – धन वसूली", "दिवाणी – रक्कम वसुली"),
    ("procedural_stage", "pre_litigation", "Pre-litigation / legal notice", "मुकदमा-पूर्व", "दावापूर्व"),
    ("procedural_stage", "filing", "Filing / institution", "दाखिल करना", "दाखल करणे"),
    ("objective", "legal_notice", "Legal notice", "कानूनी नोटिस", "कायदेशीर नोटीस"),
    (
        "objective",
        "cheque_complaint",
        "Complaint under s.138 NI Act",
        "धारा 138 के अंतर्गत परिवाद",
        "कलम 138 फिर्याद",
    ),
)
# make_case defaults per legal profile: (case_type, procedural_stage) from the factory taxonomy.
_CASE_DEFAULTS: dict[str, tuple[str, str]] = {
    "hu": ("polgari", "elsofoku"),
    "in": ("cheque_dishonour", "filing"),
}
# make_template default section titles per language: (fixed section, AI section).
_SECTION_TITLES: dict[str, tuple[str, str]] = {
    "hu": ("Fejléc", "Tényállás"),
    "en": ("Heading", "Facts"),
    "hi": ("शीर्षक", "तथ्य"),
    "mr": ("शीर्षक", "तथ्ये"),
}


def _n() -> int:
    return next(_seq)


def password_hash(password: str) -> str:
    """Argon2 hash, cached per password to keep the suite fast."""
    if password not in _hash_cache:
        _hash_cache[password] = hash_password(password)
    return _hash_cache[password]


def make_firm(
    db: Session,
    *,
    name: str | None = None,
    slug: str | None = None,
    mfa_required: bool = False,
    monthly_ai_budget_usd: Decimal | None = None,
    with_taxonomy: bool = True,
    legal_profile: str = "hu",
    default_content_language: str | None = None,
    ocr_vision_fallback: bool | None = None,
) -> Firm:
    """A firm of ``legal_profile`` with a small taxonomy of that profile (``with_taxonomy``).

    ``default_content_language`` None -> the profile default (hu: ``hu``, in: ``en``). ``ocr_vision_fallback``
    None -> the ORM default, which is the profile default (hu: on, in: off).
    """
    n = _n()
    firm = Firm(
        id=uuid.uuid4(),
        name=name or f"Teszt Ügyvédi Iroda {n}",
        slug=slug or f"teszt-iroda-{n}",
        mfa_required=mfa_required,
        monthly_ai_budget_usd=monthly_ai_budget_usd,
        legal_profile=legal_profile,
        default_content_language=default_content_language
        or profile_spec(legal_profile).default_content_language,
    )
    if ocr_vision_fallback is not None:
        firm.ocr_vision_fallback = ocr_vision_fallback
    db.add(firm)
    db.flush()
    if with_taxonomy and legal_profile == "in":
        for order, (kind, key, label_en, label_hi, label_mr) in enumerate(IN_TAXONOMY_SUBSET):
            db.add(
                TaxonomyItem(
                    id=uuid.uuid4(),
                    firm_id=firm.id,
                    kind=kind,
                    key=key,
                    label_hu=label_en,
                    label_en=label_en,
                    label_hi=label_hi,
                    label_mr=label_mr,
                    sort_order=order,
                    is_active=True,
                )
            )
    elif with_taxonomy:
        for order, (kind, key, label_hu, label_en) in enumerate(DEFAULT_TAXONOMY):
            db.add(
                TaxonomyItem(
                    id=uuid.uuid4(),
                    firm_id=firm.id,
                    kind=kind,
                    key=key,
                    label_hu=label_hu,
                    label_en=label_en,
                    sort_order=order,
                    is_active=True,
                )
            )
    db.commit()
    return firm


def make_user(
    db: Session,
    firm: Firm,
    *,
    role: str = "lawyer",
    password: str = DEFAULT_PASSWORD,
    email: str | None = None,
    full_name: str | None = None,
    is_active: bool = True,
    locale: str = DEFAULT_LOCALE,
) -> User:
    n = _n()
    user = User(
        id=uuid.uuid4(),
        firm_id=firm.id,
        email=(email or f"user{n}@{firm.slug}.example.hu").lower(),
        full_name=full_name or f"Dr. Teszt Felhasználó {n}",
        password_hash=password_hash(password),
        role=role,
        locale=locale,
        is_active=is_active,
        mfa_enabled=False,
        failed_login_count=0,
    )
    db.add(user)
    db.commit()
    return user


@dataclass(frozen=True)
class MfaEnrollment:
    secret: str
    recovery_codes: list[str]


def enable_mfa(db: Session, user: User, settings: Settings) -> MfaEnrollment:
    """Enrol ``user`` in TOTP directly in the database (bypassing the API)."""
    secret = mfa.generate_secret()
    codes = mfa.generate_recovery_codes()
    user.mfa_enabled = True
    user.mfa_secret_enc = mfa.encrypt_secret(secret, user_id=user.id, settings=settings)
    user.mfa_recovery_hashes = [mfa.hash_recovery_code(c, settings) for c in codes]
    user.mfa_last_step = None
    db.commit()
    return MfaEnrollment(secret=secret, recovery_codes=codes)


def totp_code(secret: str, at: datetime | None = None) -> str:
    """Current TOTP code according to the application clock (honours ``frozen_time``)."""
    return pyotp.TOTP(secret).at(at or timeutils.utcnow())


def make_case(
    db: Session,
    firm: Firm,
    owner: User,
    *,
    members: Mapping[User, str] | None = None,
    title: str | None = None,
    case_type: str | None = None,
    procedural_stage: str | None = None,
    status: str = "open",
    content_language: str | None = None,
    **fields: Any,
) -> Case:
    """Create a case with ``owner`` as owner plus optional ``{user: role}`` members.

    ``case_type``/``procedural_stage`` None -> keys of the factory taxonomy of the firm's profile (hu:
    ``polgari``/``elsofoku``). ``content_language`` None -> the firm default when the profile allows it as an
    output language, else the profile's first output language.
    """
    spec = profile_spec(firm.legal_profile)
    default_type, default_stage = _CASE_DEFAULTS[spec.code]
    if content_language is None:
        content_language = (
            firm.default_content_language
            if firm.default_content_language in spec.output_languages
            else spec.output_languages[0]
        )
    case = Case(
        id=uuid.uuid4(),
        firm_id=firm.id,
        title=title or f"Teszt ügy {_n()}",
        case_type=case_type or default_type,
        procedural_stage=procedural_stage or default_stage,
        status=status,
        content_language=content_language,
        created_by_id=owner.id,
        **fields,
    )
    db.add(case)
    db.flush()
    db.add(CaseMember(id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, user_id=owner.id, role="owner"))
    for user, role in (members or {}).items():
        db.add(
            CaseMember(
                id=uuid.uuid4(),
                firm_id=firm.id,
                case_id=case.id,
                user_id=user.id,
                role=role,
                added_by_id=owner.id,
            )
        )
    db.commit()
    return case


def put_in_calendar(db: Session, case: Case, *users: User, value: bool = True) -> None:
    """Set (or with ``value=False`` clear) ``case_members.in_calendar`` of these members of ``case``: the
    case is in their own calendar (FU-50), as ``PUT /cases/{id}/calendar`` does, without an audit event."""
    ids = {user.id for user in users}
    for member in db.scalars(
        select(CaseMember).where(CaseMember.case_id == case.id, CaseMember.user_id.in_(ids))
    ):
        member.in_calendar = value
    db.commit()


def _paragraphs(text: str) -> Iterable[tuple[int, int, str]]:
    """Yield ``(start, end, paragraph)`` for blank-line separated paragraphs (offsets into ``text``)."""
    for match in re.finditer(r"\S(?:.*?\S)?(?=\s*\n\s*\n|\s*\Z)", text, flags=re.S):
        yield match.start(), match.end(), match.group(0)


def make_document(
    db: Session,
    case: Case,
    uploaded_by: User,
    *,
    pages: list[str] | None = None,
    filename: str = "szerzodes.pdf",
    mime_type: str = "application/pdf",
    status: str = "ready",
    method: str = "text",
    created_at: datetime | None = None,
    content_language: str = "hu",
) -> Document:
    """A processed document without a file.

    Creates ``Document`` (status ``ready``) + one ``DocumentPage`` per entry of ``pages`` + one ``Chunk`` per
    blank-line separated paragraph (``char_start``/``char_end`` are offsets into the page text).
    ``content_language`` sets the document's language, its detected language, the page labels
    (``languages.page_label``: ``N. oldal``, ``Page N``, ``पृष्ठ N``) and the chunks' ``language``.
    """
    page_texts = pages if pages is not None else ["Ez a dokumentum első oldalának szövege."]
    doc = Document(
        id=uuid.uuid4(),
        firm_id=case.firm_id,
        case_id=case.id,
        filename=filename,
        mime_type=mime_type,
        size_bytes=sum(len(p.encode("utf-8")) for p in page_texts),
        sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        storage_key=uuid.uuid4().hex,
        status=status,
        warnings=[],
        page_count=len(page_texts),
        ocr_used=method in {"ocr", "vision"},
        content_language=content_language,
        language=content_language,
        uploaded_by_id=uploaded_by.id,
        created_at=created_at or timeutils.utcnow(),
        processed_at=timeutils.utcnow() if status == "ready" else None,
    )
    db.add(doc)
    db.flush()
    chunk_index = 0
    for page_no, text in enumerate(page_texts, start=1):
        page = DocumentPage(
            id=uuid.uuid4(),
            firm_id=case.firm_id,
            document_id=doc.id,
            page_no=page_no,
            label=page_label(content_language, page_no),
            text=text,
            method=method,
        )
        db.add(page)
        db.flush()
        for start, end, paragraph in _paragraphs(text):
            db.add(
                Chunk(
                    id=uuid.uuid4(),
                    firm_id=case.firm_id,
                    case_id=case.id,
                    document_id=doc.id,
                    page_id=page.id,
                    page_no=page_no,
                    chunk_index=chunk_index,
                    text=paragraph,
                    char_start=start,
                    char_end=end,
                    token_estimate=estimate_tokens(paragraph),
                    language=content_language,
                )
            )
            chunk_index += 1
    db.commit()
    return doc


def make_template(
    db: Session,
    firm: Firm,
    *,
    name: str | None = None,
    language: str = "hu",
    is_starter: bool = False,
    sections: list[dict[str, Any]] | None = None,
    description: str | None = None,
    case_type: str | None = None,
    procedural_stage: str | None = None,
    objective: str | None = None,
    is_active: bool = True,
    created_by: User | None = None,
) -> Template:
    """A drafting template, written directly (no service validation).

    ``sections`` None -> one fixed section (firm name, case title, reference number) and one AI section,
    titled in ``language``. Section dicts have the stored shape: ``key``, ``title``, ``kind``,
    ``instructions``, ``fixed_text``, ``required``.
    """
    if sections is None:
        fixed_title, ai_title = _SECTION_TITLES.get(language, _SECTION_TITLES["hu"])
        sections = [
            {
                "key": "heading",
                "title": fixed_title,
                "kind": "fixed",
                "instructions": "",
                "fixed_text": "{{firm.name}}\n{{case.title}}\n{{case.reference_no}}",
                "required": True,
            },
            {
                "key": "facts",
                "title": ai_title,
                "kind": "ai",
                "instructions": "Summarise the facts of the case; cite verbatim sources for every fact.",
                "fixed_text": "",
                "required": True,
            },
        ]
    now = timeutils.utcnow()
    template = Template(
        id=uuid.uuid4(),
        firm_id=firm.id,
        name=name or f"Teszt sablon {_n()}",
        description=description,
        case_type=case_type,
        procedural_stage=procedural_stage,
        objective=objective,
        language=language,
        sections=sections,
        is_active=is_active,
        is_starter=is_starter,
        version=1,
        created_by_id=created_by.id if created_by else None,
        created_at=now,
        updated_at=now,
    )
    db.add(template)
    db.commit()
    return template


def make_invitation(
    db: Session,
    firm: Firm,
    *,
    email: str | None = None,
    role: str = "lawyer",
    invited_by: User | None = None,
    expires_in: timedelta = timedelta(hours=72),
) -> tuple[Invitation, str]:
    """Create a pending invitation; returns ``(invitation, raw_token)``."""
    token = generate_token()
    invitation = Invitation(
        id=uuid.uuid4(),
        firm_id=firm.id,
        email=(email or f"invitee{_n()}@{firm.slug}.example.hu").lower(),
        role=role,
        token_hash=hash_token(token),
        invited_by_id=invited_by.id if invited_by else None,
        expires_at=timeutils.utcnow() + expires_in,
    )
    db.add(invitation)
    db.commit()
    return invitation, token


def login(
    client: TestClient,
    user_or_email: User | str,
    password: str = DEFAULT_PASSWORD,
    *,
    expect_status: int = 200,
) -> dict[str, Any]:
    """POST /api/auth/login and assert the status; returns the JSON body."""
    email = user_or_email.email if isinstance(user_or_email, User) else user_or_email
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == expect_status, response.text
    body: dict[str, Any] = response.json()
    return body


def login_with_mfa(
    client: TestClient, user: User, secret: str, password: str = DEFAULT_PASSWORD
) -> dict[str, Any]:
    """Password login followed by TOTP verification; returns the verify response body."""
    body = login(client, user, password)
    assert body["mfa_required"] is True
    response = client.post("/api/auth/mfa/verify", json={"code": totp_code(secret)})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def run_jobs(app_or_settings: FastAPI | Settings, max_jobs: int = 100) -> int:
    """Run all due background jobs synchronously; returns how many were processed.

    Pass the ``app`` fixture (uses its session factory) or a ``Settings`` (a temporary engine is created).
    """
    if isinstance(app_or_settings, FastAPI):
        factory: sessionmaker[Session] = app_or_settings.state.session_factory
        return jobs.run_pending_jobs(factory, max_jobs=max_jobs)
    engine = make_engine(app_or_settings)
    try:
        return jobs.run_pending_jobs(make_session_factory(engine), max_jobs=max_jobs)
    finally:
        engine.dispose()

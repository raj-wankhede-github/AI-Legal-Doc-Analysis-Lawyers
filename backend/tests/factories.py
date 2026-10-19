"""Test data factories. Every factory takes the test ``db`` session first and COMMITS what it creates.

firm = make_firm(db)
owner = make_user(db, firm, role="lawyer")
case = make_case(db, firm, owner, members={viewer: "viewer"})
doc = make_document(db, case, owner, pages=["Első bekezdés.\\n\\nMásodik bekezdés.", "2. oldal"])
login(client, owner)                      # asserts 200, returns the JSON body
run_jobs(app)                             # runs due background jobs synchronously
"""

from __future__ import annotations

import itertools
import math
import re
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pyotp
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker
from starlette.testclient import TestClient

from verdictum import jobs, timeutils
from verdictum.config import Settings
from verdictum.db import make_engine, make_session_factory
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
    User,
)
from verdictum.security import mfa
from verdictum.security.passwords import hash_password
from verdictum.security.sessions import generate_token, hash_token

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
) -> Firm:
    n = _n()
    firm = Firm(
        id=uuid.uuid4(),
        name=name or f"Teszt Ügyvédi Iroda {n}",
        slug=slug or f"teszt-iroda-{n}",
        mfa_required=mfa_required,
        monthly_ai_budget_usd=monthly_ai_budget_usd,
    )
    db.add(firm)
    db.flush()
    if with_taxonomy:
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
    case_type: str = "polgari",
    procedural_stage: str = "elsofoku",
    status: str = "open",
    **fields: Any,
) -> Case:
    """Create a case with ``owner`` as owner plus optional ``{user: role}`` members."""
    case = Case(
        id=uuid.uuid4(),
        firm_id=firm.id,
        title=title or f"Teszt ügy {_n()}",
        case_type=case_type,
        procedural_stage=procedural_stage,
        status=status,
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
) -> Document:
    """A processed document without a file.

    Creates ``Document`` (status ``ready``) + one ``DocumentPage`` per entry of ``pages`` + one ``Chunk`` per
    blank-line separated paragraph (``char_start``/``char_end`` are offsets into the page text).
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
        language="hu",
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
            label=f"{page_no}. oldal",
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
                    token_estimate=math.ceil(len(paragraph) / 3),
                )
            )
            chunk_index += 1
    db.commit()
    return doc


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

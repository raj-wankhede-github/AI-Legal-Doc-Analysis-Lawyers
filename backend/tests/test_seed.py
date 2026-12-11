"""Demo seed (``python -m verdictum.seed``): the demo data contract, the illustrative history, idempotency
and interrupted runs, production refusal, the password rules, tenant isolation of the seeded firms through
the API, ``--skip-ai`` and the preflight checks; the Indian demo firm (legal profile ``in``), its sample case
in English, Hindi and Marathi, add-on mode (an older Hungarian demo database gets only the Indian firm),
``--only`` and the per-set completion markers.

Runs on SQLite with the offline demo provider and OCR off (the scanned invoice and the scanned cheque return
memo are stored with ``ocr_unavailable``); nothing touches the network.
"""

from __future__ import annotations

import importlib.util
import io
import json
import re
import shutil
import sys
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.conftest import ApiClient
from tests.factories import login, make_firm, make_user
from verdictum import jobs, seed
from verdictum.ai.demo import analysis as demo_analysis
from verdictum.ai.schemas.drafting import has_missing_marker
from verdictum.config import Settings, override_settings
from verdictum.legal_content.hu_taxonomy import HU_TAXONOMY
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.models import (
    AIUsage,
    AnalysisRun,
    AuditEvent,
    Base,
    Case,
    CaseMember,
    Chunk,
    Document,
    Draft,
    DraftVersion,
    Firm,
    Hearing,
    Invitation,
    Job,
    QAExchange,
    TaxonomyItem,
    Template,
    User,
)
from verdictum.schemas.drafts import DraftVersionCreate
from verdictum.seed import cli as seed_cli
from verdictum.seed import seeder as seed_seeder
from verdictum.services.legal_profiles import IN_PROFILE_TEMPLATES
from verdictum.services.template_library import DEFAULT_TEMPLATES, REQUIRED_TAXONOMY
from verdictum.timeutils import utcnow

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
IN_SAMPLES = SAMPLES / "in"
CASE_FACTS_IN = SAMPLES / "source" / "in" / "case_facts_in.py"
pytestmark = pytest.mark.skipif(not (SAMPLES / "manifest.json").exists(), reason="samples/ is not available")
needs_in_samples = pytest.mark.skipif(
    not (IN_SAMPLES / "manifest.json").exists(), reason="samples/in is not available"
)

CUSTOM_PASSWORD = "Sajat-Demo-Jelszo-2026"
HU_SLUGS = ("kovacs-tarsai", "horvath-legal")
IN_SLUG = "deshpande-advocates"


@cache
def case_facts_in() -> ModuleType:
    """``samples/source/in/case_facts_in.py``, the single source of the Indian demo names (never re-typed)."""
    name = "_verdictum_seed_test_case_facts_in"
    spec = importlib.util.spec_from_file_location(name, CASE_FACTS_IN)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses resolve their module while the file executes
    spec.loader.exec_module(module)
    return module


def firm_ids(db: Session, slugs: Sequence[str]) -> list[uuid.UUID]:
    return list(db.scalars(select(Firm.id).where(Firm.slug.in_(slugs))))


def audit_actions(db: Session, slugs: Sequence[str]) -> dict[str, int]:
    """Audit actions of the firms ``slugs``, counted."""
    actions: dict[str, int] = {}
    for action in db.scalars(select(AuditEvent.action).where(AuditEvent.firm_id.in_(firm_ids(db, slugs)))):
        actions[action] = actions.get(action, 0) + 1
    return actions


def firm_counts(db: Session, slugs: Sequence[str]) -> dict[str, int]:
    """Rows per firm-owned table for the firms ``slugs`` (add-on mode must leave them alone)."""
    db.expire_all()
    ids = firm_ids(db, slugs)
    counts: dict[str, int] = {}
    for table in Base.metadata.sorted_tables:
        if "firm_id" in table.c:
            counts[table.name] = int(
                db.scalar(select(func.count()).select_from(table).where(table.c.firm_id.in_(ids))) or 0
            )
    return counts


def run_seed(
    settings: Settings | None,
    *args: str,
    environ: Mapping[str, str] | None = None,
    samples: Path = SAMPLES,
    stdin: str | None = None,
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = seed.main(
        ["--samples-dir", str(samples), *args],
        settings=settings,
        environ=dict(environ or {}),
        stdin=io.StringIO(stdin) if stdin is not None else None,
        stdout=out,
        stderr=err,
    )
    return code, out.getvalue(), err.getvalue()


def table_counts(db: Session) -> dict[str, int]:
    db.expire_all()
    return {
        table.name: int(db.scalar(select(func.count()).select_from(table)) or 0)
        for table in Base.metadata.sorted_tables
    }


def firm_by_slug(db: Session, slug: str) -> Firm:
    return db.scalars(select(Firm).where(Firm.slug == slug)).one()


def users_of(db: Session, firm: Firm) -> dict[str, User]:
    return {u.email: u for u in db.scalars(select(User).where(User.firm_id == firm.id))}


def sample_case(db: Session, firm: Firm) -> Case:
    return db.scalars(select(Case).where(Case.firm_id == firm.id, Case.reference_no == "KT/2026/0412")).one()


def section_texts(version: DraftVersion, key: str) -> list[str]:
    section = next(s for s in version.content["sections"] if s["key"] == key)
    return [str(p["text"]) for p in section["paragraphs"]]


# --------------------------------------------------------------------------- full seed
def test_full_seed_builds_the_demo_contract(app: FastAPI, db: Session, settings: Settings) -> None:
    """The default run seeds all three firms; the Hungarian firms are exactly what they were before the
    Indian set existed (every count below is restricted to them)."""
    code, out, err = run_seed(settings)
    assert code == 0, err
    assert seed.DEFAULT_PASSWORD in out  # printed outside production only
    db.expire_all()
    expected_slugs = {*HU_SLUGS, IN_SLUG} if (IN_SAMPLES / "manifest.json").exists() else set(HU_SLUGS)
    assert set(db.scalars(select(Firm.slug))) == expected_slugs

    # firms, users, invitation
    firm_a, firm_b = firm_by_slug(db, "kovacs-tarsai"), firm_by_slug(db, "horvath-legal")
    assert (firm_a.legal_profile, firm_a.default_content_language, firm_a.ocr_vision_fallback) == (
        "hu",
        "hu",
        True,
    )
    assert firm_a.name == "Kovács & Társai Ügyvédi Iroda" and firm_a.mfa_required is False
    assert Decimal(firm_a.monthly_ai_budget_usd or 0) == Decimal("50.00")
    assert firm_b.name == "Horváth Legal Kft."
    users = users_of(db, firm_a)
    assert {(u.email, u.full_name, u.role, u.mfa_enabled) for u in users.values()} == {
        ("admin@kovacs-tarsai.example", "Dr. Kovács Anna", "admin", False),
        ("lawyer@kovacs-tarsai.example", "Dr. Szabó Péter", "lawyer", False),
        ("assistant@kovacs-tarsai.example", "Nagy Eszter", "assistant", False),
        ("toth.marton@kovacs-tarsai.example", "Dr. Tóth Márton", "lawyer", True),
    }
    assert {(u.email, u.full_name, u.role) for u in users_of(db, firm_b).values()} == {
        ("admin@horvath-legal.example", "Dr. Horváth Gábor", "admin")
    }
    assert all(u.password_hash.startswith("$argon2id$") and u.is_active for u in users.values())
    # every Hungarian demo account opens the English UI (Magyar stays one click away in the language menu)
    assert {u.locale for u in db.scalars(select(User).where(User.firm_id.in_([firm_a.id, firm_b.id])))} == {
        "en"
    }
    admin, lawyer, assistant, colleague = (
        users["admin@kovacs-tarsai.example"],
        users["lawyer@kovacs-tarsai.example"],
        users["assistant@kovacs-tarsai.example"],
        users["toth.marton@kovacs-tarsai.example"],
    )
    # MFA account: secret stored encrypted only, recovery codes hashed, nothing printed
    assert colleague.mfa_secret_enc and len(colleague.mfa_recovery_hashes or []) == 10
    assert "toth.marton@kovacs-tarsai.example" in out and "display only" in out
    assert all(u.mfa_secret_enc is None for u in (admin, lawyer, assistant))
    invitation = db.scalars(select(Invitation).where(Invitation.firm_id == firm_a.id)).one()
    assert (invitation.email, invitation.role, invitation.invited_by_id) == (
        "gyakornok@kovacs-tarsai.example",
        "lawyer",
        admin.id,
    )
    assert invitation.accepted_at is None and invitation.revoked_at is None
    assert invitation.expires_at > utcnow()  # the history leaves the invitation's real expiry alone

    # taxonomy and templates in both firms
    expected_taxonomy = {(kind, key, hu, en) for kind, key, hu, en in seed.TAXONOMY}
    for firm in (firm_a, firm_b):
        items = db.scalars(select(TaxonomyItem).where(TaxonomyItem.firm_id == firm.id)).all()
        assert {(i.kind, i.key, i.label_hu, i.label_en) for i in items} == expected_taxonomy
        names = set(db.scalars(select(Template.name).where(Template.firm_id == firm.id)))
        assert names == {spec["name"] for spec in DEFAULT_TEMPLATES}
    assert set(REQUIRED_TAXONOMY) <= {(kind, key) for kind, key, _, _ in seed.TAXONOMY}

    # cases
    cases_a = db.scalars(select(Case).where(Case.firm_id == firm_a.id)).all()
    assert len(cases_a) == 5
    assert {c.case_type for c in cases_a} >= {"gazdasagi", "munkajog", "polgari", "kozigazgatasi"}
    assert {c.status for c in cases_a} == {"open", "closed"}
    case = sample_case(db, firm_a)
    manifest_case = seed.load_samples(SAMPLES, max_file_bytes=settings.max_upload_bytes).case
    assert case.title == manifest_case.title
    assert case.title.startswith("Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — vállalkozási díj")
    assert (case.case_type, case.procedural_stage, case.client_name, case.opposing_party) == (
        "gazdasagi",
        "peren_kivuli",
        "Építő-Mester Kft.",
        "Lakóház Beruházó Zrt.",
    )
    members = {m.user_id: m.role for m in db.scalars(select(CaseMember).where(CaseMember.case_id == case.id))}
    assert members == {lawyer.id: "owner", admin.id: "owner", assistant.id: "viewer"}
    case_b = db.scalars(select(Case).where(Case.firm_id == firm_b.id)).one()
    assert db.scalar(select(func.count()).select_from(Document).where(Document.case_id == case_b.id)) == 0

    # documents
    documents = {
        d.filename: d
        for d in db.scalars(
            select(Document).where(Document.case_id == case.id).order_by(Document.created_at, Document.id)
        )
    }
    assert list(documents) == [
        "01_vallalkozasi_szerzodes.pdf",
        "02_atadas_atveteli_jegyzokonyv.docx",
        "03_vegszamla_szkennelt.pdf",
        "04_levelezes.docx",
        "05_fizetesi_felszolitas.pdf",
    ]  # manifest upload_order
    assert all(d.status == "ready" for d in documents.values()), {
        n: d.error_code for n, d in documents.items()
    }
    assert "ocr_unavailable" in documents["03_vegszamla_szkennelt.pdf"].warnings  # OCR is off in tests
    for name in ("01_vallalkozasi_szerzodes.pdf", "04_levelezes.docx"):
        assert db.scalar(select(Chunk.id).where(Chunk.document_id == documents[name].id).limit(1)) is not None

    # analyses: facts -> issues -> evidence, sequential, all succeeded; the guidance moved its issues first
    runs = db.scalars(
        select(AnalysisRun).where(AnalysisRun.case_id == case.id).order_by(AnalysisRun.created_at)
    ).all()
    assert [(r.step, r.status) for r in runs] == [
        ("facts", "succeeded"),
        ("issues", "succeeded"),
        ("evidence", "succeeded"),
    ]
    assert runs[1].instructions == "Különösen a kötbért és a beszámítást vizsgáld."
    assert runs[0].completed_at is not None and runs[0].completed_at <= runs[1].created_at
    assert runs[1].completed_at is not None and runs[1].completed_at <= runs[2].created_at
    assert all(r.result and r.result["review"]["unverified"] == 0 for r in runs)
    issues = runs[1].result or {}
    assert "kötbér" in issues["issues"][0]["title"] and "beszámítás" in issues["issues"][0]["title"]
    assert "„kötbért”, „beszámítást”" in issues["overall_assessment"]

    # questions: every quote keeps its own citation; paragraph breaks are separate, uncited blocks
    exchanges = db.scalars(select(QAExchange).where(QAExchange.case_id == case.id)).all()
    assert {e.question for e in exchanges} == {question for _, question, _ in seed.QUESTIONS}
    for exchange in exchanges:
        blocks = exchange.answer["blocks"]
        assert any(block["citations"] for block in blocks)
        assert all(not block["text"].endswith("\n") for block in blocks if block["citations"])
        assert all("Fiktív mintadokumentum" not in block["text"] for block in blocks)

    # drafts and versions
    drafts = {d.title: d for d in db.scalars(select(Draft).where(Draft.case_id == case.id))}
    assert set(drafts) == {seed.PAYMENT_DEMAND_TITLE, seed.CLAIM_TITLE}
    assert all(d.generation_state == "idle" and d.status == "draft" for d in drafts.values())
    demand_versions = db.scalars(
        select(DraftVersion).where(DraftVersion.draft_id == drafts[seed.PAYMENT_DEMAND_TITLE].id)
    ).all()
    assert [(v.version_no, v.source) for v in demand_versions] == [(1, "ai_generate")]
    claim = drafts[seed.CLAIM_TITLE]
    claim_versions = db.scalars(
        select(DraftVersion).where(DraftVersion.draft_id == claim.id).order_by(DraftVersion.version_no)
    ).all()
    assert claim.current_version_no == 3
    assert [(v.version_no, v.source) for v in claim_versions] == [
        (1, "ai_generate"),
        (2, "ai_revise"),
        (3, "manual_edit"),
    ]
    assert claim_versions[1].feedback == seed.REVISION_FEEDBACK
    revised = section_texts(claim_versions[1], "tenyek")[-1]
    assert "7.3." in revised and "csekély jelentőségű" in revised
    assert "Vállalkozási szerződés (LB-VSZ-2026/004; A/2. melléklet" in revised and ".pdf" not in revised
    assert claim_versions[2].created_by_id == admin.id
    exhibits = section_texts(claim_versions[2], "mellekletek")
    assert any(seed.MANUAL_EDIT_TEXT in text and not has_missing_marker(text) for text in exhibits)
    edited = [
        p
        for s in claim_versions[2].content["sections"]
        if s["key"] == "mellekletek"
        for p in s["paragraphs"]
        if p.get("edited")
    ]
    assert len(edited) == 1 and edited[0]["needs_review"] is False
    # the court is still open, so the current version keeps a flagged paragraph at the top
    assert has_missing_marker(section_texts(claim_versions[2], "birosag")[0])

    # jobs, AI usage, audit trail
    assert set(db.scalars(select(Job.status))) == {"succeeded"}
    assert (db.scalar(select(func.count()).select_from(AIUsage).where(AIUsage.firm_id == firm_a.id)) or 0) > 0
    assert audit_actions(db, HU_SLUGS) == {
        "user.created": 5,
        "settings.updated": 1,
        "user.invited": 1,
        "taxonomy.created": 2 * len(seed.TAXONOMY),
        "template.created": 2 * len(DEFAULT_TEMPLATES),
        "case.created": 6,
        "case.member.added": 6,
        "case.updated": 1,
        "document.uploaded": 5,
        "analysis.requested": 3,
        "qa.asked": 3,
        "draft.created": 2,
        "draft.revised": 1,
        "draft.edited": 1,
        "seed.completed": 1,
    }
    vias = {
        (e.details or {}).get("via")
        for e in db.scalars(select(AuditEvent).where(AuditEvent.action == "user.created"))
    }
    assert vias == {"seed"}
    # one completion marker per set, each on its marker firm
    markers = db.scalars(select(AuditEvent).where(AuditEvent.action == seed.COMPLETED_ACTION)).all()
    assert {m.firm_id for m in markers} == set(firm_ids(db, ("kovacs-tarsai", IN_SLUG)))


def test_the_illustrative_history_dates_the_demo_on_past_working_days(
    app: FastAPI, db: Session, settings: Settings
) -> None:
    started = utcnow()
    code, out, err = run_seed(settings, "--only", "hu")
    assert code == 0, err
    assert "Illustrative AI usage" in out and "no API call" in out
    db.expire_all()
    assert set(db.scalars(select(Firm.slug))) == set(HU_SLUGS)  # --only hu
    firm = firm_by_slug(db, "kovacs-tarsai")
    seeded = [
        *db.scalars(select(Case.created_at).where(Case.firm_id == firm.id)),
        *db.scalars(select(Document.created_at).where(Document.firm_id == firm.id)),
        *db.scalars(select(AnalysisRun.created_at).where(AnalysisRun.firm_id == firm.id)),
        *db.scalars(select(QAExchange.created_at).where(QAExchange.firm_id == firm.id)),
        *db.scalars(select(DraftVersion.created_at).where(DraftVersion.firm_id == firm.id)),
    ]
    assert seeded and all(value < started - timedelta(hours=12) for value in seeded)
    assert all(value.weekday() < 5 for value in seeded)  # working days only
    # the audit trail keeps the real times
    audit_times = list(db.scalars(select(AuditEvent.created_at).where(AuditEvent.firm_id == firm.id)))
    assert audit_times and all(value >= started - timedelta(minutes=1) for value in audit_times)
    # last changes and last sign-ins
    cases = {c.reference_no: c for c in db.scalars(select(Case).where(Case.firm_id == firm.id))}
    assert all(c.updated_at >= c.created_at for c in cases.values())
    assert cases["KT/2026/0425"].updated_at > cases["KT/2026/0388"].updated_at
    users = users_of(db, firm)
    assert users["admin@kovacs-tarsai.example"].last_login_at is None
    assert all(users[email].last_login_at is not None for email in (seed.LAWYER_A, seed.ASSISTANT_A))
    # illustrative usage: labelled, priced like Claude, within the monthly budget scale
    rows = db.scalars(
        select(AIUsage).where(AIUsage.firm_id == firm.id, AIUsage.model == seed.ILLUSTRATIVE_MODEL_LABEL)
    ).all()
    assert len(rows) > 50
    total = sum((row.cost_usd for row in rows), Decimal(0))
    assert Decimal(10) < total < Decimal(40)
    assert {row.status for row in rows} == {"ok"} and {row.provider for row in rows} == {"anthropic"}
    assert all(row.created_at.weekday() < 5 and row.created_at < started for row in rows)
    demo_rows = db.scalars(
        select(AIUsage).where(AIUsage.firm_id == firm.id, AIUsage.model != seed.ILLUSTRATIVE_MODEL_LABEL)
    ).all()
    assert demo_rows and all(row.cost_usd == 0 for row in demo_rows)
    # the usage report's model column: no Hungarian label is seeded (the UI shows the suffix in its language)
    models = set(db.scalars(select(AIUsage.model).where(AIUsage.firm_id == firm.id)))
    assert seed.ILLUSTRATIVE_MODEL_LABEL in models
    assert [model for model in models if re.search("[áéíóöőúüűÁÉÍÓÖŐÚÜŰ]", model)] == []


def test_illustrative_usage_label_is_english() -> None:
    # The frontend recognises this suffix (`illustrativeModel` in features/admin/adminUtils.ts) and shows it
    # in the UI language; databases seeded before 2026-10-21 store the Hungarian "(illusztratív)", which it
    # also recognises.
    assert seed.ILLUSTRATIVE_MODEL_LABEL == "claude-opus-5-5 (illustrative)"


def test_timeline_counts_working_days_and_keeps_order() -> None:
    timeline = seed.Timeline(today=date(2026, 10, 19))  # a Monday
    assert timeline.at((1, 9, 0)) == datetime(2026, 10, 16, 9, 0, tzinfo=UTC)  # the Friday before
    assert timeline.at((5, 7, 30)) == datetime(2026, 10, 12, 7, 30, tzinfo=UTC)
    assert timeline.at((0, 8, 0)) == datetime(2026, 10, 19, 8, 0, tzinfo=UTC)
    real = datetime(2026, 10, 19, 6, 0, tzinfo=UTC)
    timeline.anchors = [
        (real, timeline.at((10, 9, 0))),
        (real + timedelta(seconds=5), timeline.at((2, 9, 0))),
    ]
    assert timeline.shift(real + timedelta(seconds=2)) == timeline.at((10, 9, 0)) + timedelta(seconds=2)
    assert timeline.shift(real + timedelta(seconds=7)) == timeline.at((2, 9, 0)) + timedelta(seconds=2)
    assert timeline.shift(real - timedelta(seconds=1)) == timeline.at((10, 9, 0)) - timedelta(seconds=1)


def test_timeline_days_of_hearings_skip_weekends_both_ways() -> None:
    friday = seed_seeder.Timeline(today=date(2026, 10, 16))
    assert friday.day(0) == date(2026, 10, 16)
    assert friday.day(1) == date(2026, 10, 19)  # Monday
    assert friday.day(-5) == date(2026, 10, 9)
    saturday = seed_seeder.Timeline(today=date(2026, 10, 17))
    assert (saturday.day(0), saturday.day(1), saturday.day(-1)) == (
        date(2026, 10, 17),
        date(2026, 10, 19),
        date(2026, 10, 16),
    )


def test_seeded_firms_are_isolated_through_the_api(
    app: FastAPI, db: Session, settings: Settings, make_client: Callable[..., ApiClient]
) -> None:
    code, _, err = run_seed(settings)
    assert code == 0, err
    db.expire_all()
    firm_a, firm_b = firm_by_slug(db, "kovacs-tarsai"), firm_by_slug(db, "horvath-legal")
    case_a = sample_case(db, firm_a)
    case_b = db.scalars(select(Case).where(Case.firm_id == firm_b.id)).one()
    document = db.scalars(select(Document).where(Document.case_id == case_a.id)).first()
    run = db.scalars(select(AnalysisRun).where(AnalysisRun.case_id == case_a.id)).first()
    draft = db.scalars(select(Draft).where(Draft.case_id == case_a.id)).first()
    assert document is not None and run is not None and draft is not None
    firm_a_urls = [
        f"/api/cases/{case_a.id}",
        f"/api/cases/{case_a.id}/analyses",
        f"/api/cases/{case_a.id}/qa",
        f"/api/cases/{case_a.id}/drafts",
        f"/api/documents/{document.id}",
        f"/api/documents/{document.id}/file",
        f"/api/analyses/{run.id}",
        f"/api/drafts/{draft.id}",
        f"/api/drafts/{draft.id}/versions/1",
    ]

    admin_a = make_client()
    login(admin_a, "admin@kovacs-tarsai.example", seed.DEFAULT_PASSWORD)
    for url in firm_a_urls:  # positive control: the ids are real and readable in their own firm
        assert admin_a.get(url).status_code == 200, url
    assert admin_a.get(f"/api/cases/{case_b.id}").status_code == 404

    admin_b = make_client()
    login(admin_b, "admin@horvath-legal.example", seed.DEFAULT_PASSWORD)
    listing = admin_b.get("/api/cases").json()
    assert [item["id"] for item in listing["items"]] == [str(case_b.id)]
    for url in firm_a_urls:
        response = admin_b.get(url)
        assert response.status_code == 404, url
        assert response.json()["error"]["code"] == "not_found"
    ask = admin_b.post(f"/api/cases/{case_a.id}/qa", json={"question": "Mekkora a végszámla összege?"})
    assert ask.status_code == 404
    assert {u["email"] for u in admin_b.get("/api/admin/users").json()} == {"admin@horvath-legal.example"}
    assert admin_b.get("/api/admin/invitations").json() == []

    # the MFA colleague's password alone never signs in: the second step needs the unknown TOTP secret
    body = login(make_client(), "toth.marton@kovacs-tarsai.example", seed.DEFAULT_PASSWORD)
    assert body["mfa_required"] is True

    if not (IN_SAMPLES / "manifest.json").exists():
        return
    # the Indian firm sees only its own cases, and none of the Hungarian ids
    firm_c = firm_by_slug(db, IN_SLUG)
    admin_c = make_client()
    login(admin_c, seed.ADMIN_C, seed.DEFAULT_PASSWORD)
    own = {str(c.id) for c in db.scalars(select(Case).where(Case.firm_id == firm_c.id))}
    assert {item["id"] for item in admin_c.get("/api/cases").json()["items"]} == own and len(own) == 4
    for url in firm_a_urls:
        assert admin_c.get(url).status_code == 404, url
    in_case = db.scalars(
        select(Case).where(Case.firm_id == firm_c.id, Case.reference_no == "DA/2026/0138")
    ).one()
    assert admin_a.get(f"/api/cases/{in_case.id}").status_code == 404
    assert admin_b.get(f"/api/cases/{in_case.id}/qa").status_code == 404


# --------------------------------------------------------------------- --skip-ai, idempotency, partial runs
def test_skip_ai_seeds_base_data_only_and_a_second_run_changes_nothing(
    app: FastAPI, db: Session, settings: Settings
) -> None:
    code, out, err = run_seed(settings, "--skip-ai")
    assert code == 0, err
    assert "skipped (--skip-ai)" in out
    counts = table_counts(db)
    india = (IN_SAMPLES / "manifest.json").exists()
    assert counts["firms"] == 2 + india and counts["users"] == 5 + 3 * india
    assert counts["cases"] == 6 + 4 * india
    assert counts["templates"] == 2 * len(DEFAULT_TEMPLATES) + india * len(IN_PROFILE_TEMPLATES)
    assert counts["taxonomy_items"] == 2 * len(seed.TAXONOMY) + india * len(IN_TAXONOMY)
    assert counts["documents"] == 5 + 5 * india
    assert set(db.scalars(select(Document.status))) == {"ready"}
    for table in ("analysis_runs", "qa_exchanges", "drafts", "draft_versions", "ai_usage"):
        assert counts[table] == 0, table

    code, out, err = run_seed(settings)  # idempotent: the demo data is complete, nothing is added
    assert code == 0, err
    assert "already loaded" in out
    assert table_counts(db) == counts


def test_no_history_keeps_the_real_timestamps(app: FastAPI, db: Session, settings: Settings) -> None:
    started = utcnow() - timedelta(seconds=1)
    code, _, err = run_seed(settings, "--skip-ai", "--no-history")
    assert code == 0, err
    db.expire_all()
    assert all(value >= started for value in db.scalars(select(Case.created_at)))
    assert all(user.last_login_at is None for user in db.scalars(select(User)))
    firm_a = firm_by_slug(db, "kovacs-tarsai")
    completed = db.scalars(
        select(AuditEvent).where(AuditEvent.action == "seed.completed", AuditEvent.firm_id == firm_a.id)
    ).one()
    assert completed.details == {"with_ai": False, "history": False}
    markers = db.scalars(select(AuditEvent).where(AuditEvent.action == "seed.completed")).all()
    assert all(marker.details == {"with_ai": False, "history": False} for marker in markers)


def test_an_interrupted_seed_is_reported_instead_of_taken_for_complete(
    app: FastAPI, db: Session, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: seed.Seeder, *args: Any, **kwargs: Any) -> Case:
        raise seed.SeedError("simulated failure after the first firm")

    with monkeypatch.context() as patch:
        patch.setattr(seed.Seeder, "seed_sample_case", broken)
        code, _, err = run_seed(settings, "--skip-ai")
    assert code == seed.EXIT_FAILED
    assert "simulated failure" in err and "partial demo data" in err
    assert table_counts(db)["firms"] == 1

    code, out, err = run_seed(settings, "--skip-ai")  # the rerun must not report success
    assert code == seed.EXIT_FAILED
    assert "did not finish" in err and "already loaded" not in out


def test_no_ai_content_and_no_api_calls_with_another_ai_provider(
    app: FastAPI, db: Session, make_settings: Callable[..., Settings]
) -> None:
    paid = make_settings(llm_provider="anthropic")
    override_settings(paid)
    code, out, err = run_seed(paid)
    assert code == 0, err
    assert "AI content skipped" in out
    db.expire_all()
    india = (IN_SAMPLES / "manifest.json").exists()
    assert db.scalar(select(func.count()).select_from(Document)) == 5 + 5 * india
    for model in (AnalysisRun, QAExchange, Draft, AIUsage):
        assert db.scalar(select(func.count()).select_from(model)) == 0


def test_the_seed_never_runs_another_firms_jobs(
    app: FastAPI, db: Session, make_settings: Callable[..., Settings]
) -> None:
    other = make_firm(db, slug="masik-iroda")
    job = jobs.enqueue(db, firm_id=other.id, kind="analysis.run", payload={"run_id": str(other.id)})
    db.commit()
    paid = make_settings(llm_provider="anthropic")  # a paid provider: running that job would be an API call
    override_settings(paid)
    code, _, err = run_seed(paid, "--skip-ai")
    assert code == 0, err
    db.expire_all()
    untouched = db.get(Job, job.id)
    assert untouched is not None and (untouched.status, untouched.attempts) == ("queued", 0)
    assert set(db.scalars(select(Job.status).where(Job.firm_id != other.id))) == {"succeeded"}


# --------------------------------------------------------------------------- production and passwords
def test_production_is_refused_without_explicit_opt_in_and_own_password(
    make_settings: Callable[..., Settings], tmp_path: Path
) -> None:
    production = make_settings(env="production")
    cases: list[tuple[tuple[str, ...], dict[str, str], str]] = [
        ((), {}, "--allow-production"),
        ((), {seed.PASSWORD_ENV: CUSTOM_PASSWORD}, "--allow-production"),
        (("--allow-production",), {}, seed.PASSWORD_ENV),
        (("--allow-production",), {seed.PASSWORD_ENV: seed.DEFAULT_PASSWORD}, "public demo password"),
    ]
    for args, environ, message in cases:
        code, out, err = run_seed(production, *args, environ=environ)
        assert code == seed.EXIT_REFUSED, (args, environ)
        assert message in err
        assert CUSTOM_PASSWORD not in out + err and seed.DEFAULT_PASSWORD not in out + err
    if production.is_sqlite:
        assert not (tmp_path / "test.db").exists()  # refused before the database is even opened


def test_a_missing_environment_with_postgresql_is_treated_as_production(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("VERDICTUM_ENV", raising=False)
    unset = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://u:p@127.0.0.1:1/x",
        storage_dir=tmp_path / "storage",
    )
    assert unset.env == "development" and "env" not in unset.model_fields_set

    def no_connection(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("the seed must not connect")

    monkeypatch.setattr(seed_cli, "make_engine", no_connection)
    code, out, err = run_seed(unset)
    assert code == seed.EXIT_REFUSED
    assert "VERDICTUM_ENV=development" in err and seed.DEFAULT_PASSWORD not in out + err


def test_the_public_demo_password_needs_a_localhost_public_url(
    make_settings: Callable[..., Settings], tmp_path: Path
) -> None:
    public = make_settings(env="development", public_url="https://verdictum.example.com")
    code, _, err = run_seed(public)
    assert code == seed.EXIT_REFUSED and "localhost" in err
    assert not (tmp_path / "test.db").exists()
    assert seed.resolve_password(public, {seed.PASSWORD_ENV: CUSTOM_PASSWORD}, allow_production=False) == (
        CUSTOM_PASSWORD
    )
    with pytest.raises(seed.SeedRefused):
        seed.resolve_password(public, {seed.PASSWORD_ENV: seed.DEFAULT_PASSWORD}, allow_production=False)
    for url in ("http://localhost:8080", "http://127.0.0.1:5173", "http://[::1]:8080"):
        local = make_settings(public_url=url)
        assert seed.resolve_password(local, {}, allow_production=False) == seed.DEFAULT_PASSWORD


def test_production_must_pass_the_production_configuration_checks(
    make_settings: Callable[..., Settings],
) -> None:
    production = make_settings(env="production")  # SQLite, plain-HTTP URLs, insecure cookies
    code, _, err = run_seed(production, "--allow-production", environ={seed.PASSWORD_ENV: CUSTOM_PASSWORD})
    assert code == seed.EXIT_REFUSED
    assert "production configuration is invalid" in err and "VERDICTUM_COOKIE_SECURE" in err
    assert CUSTOM_PASSWORD not in err


def test_production_with_opt_in_uses_the_supplied_password_and_never_prints_it(
    app: FastAPI,
    db: Session,
    make_settings: Callable[..., Settings],
    make_client: Callable[..., ApiClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    production = make_settings(env="production")  # same database and storage as the app (schema exists)
    monkeypatch.setattr(Settings, "production_problems", lambda self: [])  # SQLite test database
    code, out, err = run_seed(
        production, "--allow-production", "--skip-ai", "--password-stdin", stdin=CUSTOM_PASSWORD + "\n"
    )
    assert code == 0, err
    assert "WARNING: seeding a production environment" in out
    assert "(not shown)" in out
    assert CUSTOM_PASSWORD not in out + err and seed.DEFAULT_PASSWORD not in out + err
    login(make_client(), "admin@kovacs-tarsai.example", CUSTOM_PASSWORD)
    login(make_client(), "lawyer@kovacs-tarsai.example", seed.DEFAULT_PASSWORD, expect_status=401)
    db.expire_all()
    # never an illustrative history in production
    assert db.scalar(select(func.count()).select_from(AIUsage)) == 0
    assert db.scalars(select(User.last_login_at).where(User.email == seed.ASSISTANT_A)).one() is None


def test_password_from_stdin_wins_and_must_not_be_empty(
    make_settings: Callable[..., Settings], monkeypatch: pytest.MonkeyPatch
) -> None:
    production = make_settings(env="production")
    monkeypatch.setattr(Settings, "production_problems", lambda self: [])
    assert seed.read_password(io.StringIO("Jelszo-Stdin-2026!\r\nmasodik sor\n")) == "Jelszo-Stdin-2026!"
    code, _, err = run_seed(production, "--allow-production", "--password-stdin", stdin="")
    assert code == seed.EXIT_REFUSED and "standard input" in err
    environ = {seed.PASSWORD_ENV: seed.DEFAULT_PASSWORD}  # the environment would be refused ...
    assert (
        seed.resolve_password(production, environ, allow_production=True, supplied=CUSTOM_PASSWORD)
        == CUSTOM_PASSWORD
    )  # ... but the stdin password takes precedence


def test_a_weak_seed_password_is_rejected_by_the_policy(
    app: FastAPI, db: Session, settings: Settings
) -> None:
    code, out, err = run_seed(settings, environ={seed.PASSWORD_ENV: "Rovid-77"})
    assert code == seed.EXIT_REFUSED
    assert "password policy" in err and "password_too_short" in err
    assert "Rovid-77" not in out + err
    assert table_counts(db)["firms"] == 0


def test_invalid_settings_are_refused_without_echoing_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERDICTUM_MASTER_KEY", "SuperSecret%%notbase64")
    monkeypatch.setattr(seed_cli, "get_settings", lambda: Settings(_env_file=None))
    code, out, err = run_seed(None)
    assert code == seed.EXIT_REFUSED
    assert "invalid configuration" in err and "master_key" in err
    assert "SuperSecret" not in out + err


def test_validation_errors_are_described_without_their_input() -> None:
    secret_text = "Bizalmas ügyfélszöveg a dokumentumból"
    with pytest.raises(ValidationError) as caught:
        DraftVersionCreate.model_validate({"base_version_no": 0, "sections": secret_text})
    described = seed_cli._describe(caught.value)
    assert described.startswith("invalid data: ") and "base_version_no" in described
    assert secret_text not in described


def test_the_default_samples_dir_is_the_repository_samples_folder() -> None:
    """Without ``--samples-dir`` and ``VERDICTUM_SAMPLES_DIR`` the seed reads ``<repo>/samples``."""
    assert seed.default_samples_dir({}) == SAMPLES
    assert seed.default_samples_dir({seed.SAMPLES_ENV: " /srv/samples "}) == Path("/srv/samples")


# --------------------------------------------------------------------------- preflight
def test_tampered_sample_files_are_refused_before_anything_is_written(
    app: FastAPI, db: Session, settings: Settings, tmp_path: Path
) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    for path in SAMPLES.iterdir():
        if path.is_file():
            shutil.copyfile(path, samples / path.name)
    target = samples / "04_levelezes.docx"
    data = bytearray(target.read_bytes())
    data[-1] ^= 0xFF
    target.write_bytes(bytes(data))

    code, _, err = run_seed(settings, samples=samples)
    assert code == seed.EXIT_REFUSED
    assert "04_levelezes.docx does not match the SHA-256" in err
    assert table_counts(db)["firms"] == 0

    code, _, err = run_seed(settings, samples=tmp_path / "missing")
    assert code == seed.EXIT_REFUSED and "no manifest.json" in err
    assert table_counts(db)["firms"] == 0


def test_bad_samples_are_refused_before_the_database_is_opened(
    make_settings: Callable[..., Settings], tmp_path: Path
) -> None:
    fresh = make_settings()
    code, _, err = run_seed(fresh, samples=tmp_path / "missing")
    assert code == seed.EXIT_REFUSED and "no manifest.json" in err
    if fresh.is_sqlite:
        assert not (tmp_path / "test.db").exists()


@pytest.mark.parametrize(
    "email",
    [
        "admin@horvath-legal.example",
        "gyakornok@kovacs-tarsai.example",
        "toth.marton@kovacs-tarsai.example",
        pytest.param("advocate@deshpande-advocates.example", marks=needs_in_samples),
        pytest.param("junior@deshpande-advocates.example", marks=needs_in_samples),
    ],
)
def test_existing_accounts_with_demo_addresses_are_never_taken_over(
    app: FastAPI, db: Session, settings: Settings, email: str
) -> None:
    other = make_firm(db, slug="masik-iroda")
    make_user(db, other, role="admin", email=email)
    before = table_counts(db)
    code, _, err = run_seed(settings)
    assert code == seed.EXIT_REFUSED
    assert f"user {email}" in err
    assert table_counts(db) == before


@pytest.mark.parametrize("value", ["0", "-5", "abc", "100000"])
def test_timeout_must_be_a_sensible_number_of_seconds(value: str) -> None:
    with pytest.raises(SystemExit):
        seed.build_parser().parse_args(["--timeout", value])


def test_demo_addresses_use_the_reserved_example_domain() -> None:
    emails = seed.demo_emails()
    assert "gyakornok@kovacs-tarsai.example" in emails and "toth.marton@kovacs-tarsai.example" in emails
    assert {seed.ADMIN_C, seed.ADVOCATE_C, seed.CLERK_C, "junior@deshpande-advocates.example"} <= set(emails)
    assert seed.demo_emails(["hu"]) == [e for e in emails if not e.endswith("@deshpande-advocates.example")]
    assert all(email.endswith(".example") for email in emails)  # RFC 2606: never a real mailbox
    seed.check_contract()


def test_the_hungarian_seed_taxonomy_is_the_hungarian_profile_taxonomy() -> None:
    assert tuple((s.kind, s.key, s.labels["hu"], s.labels["en"]) for s in HU_TAXONOMY) == seed.TAXONOMY
    assert len(seed.TAXONOMY) == 14
    assert seed.TAXONOMY[0] == ("case_type", "polgari", "Polgári jog", "Civil law")
    assert seed.TAXONOMY[-1] == ("objective", "jogi_velemeny", "Jogi vélemény", "Legal opinion")


# --------------------------------------------------------------------------- the Indian demo firm
@needs_in_samples
def test_the_indian_firm_constants_come_from_the_sample_case_facts() -> None:
    demo = case_facts_in().DEMO_FIRM
    firm = seed.FIRM_C
    assert (firm.name, firm.slug, firm.legal_profile) == (demo["name"], demo["slug"], demo["legal_profile"])
    assert (firm.default_content_language, firm.ocr_vision_fallback) == (
        demo["default_content_language"],
        demo["ocr_vision_fallback"],
    )
    assert firm.monthly_ai_budget_usd == Decimal(str(demo["monthly_ai_budget_usd"]))
    assert [(u.email, u.full_name, u.role, u.locale) for u in firm.users] == [
        (u["email"], u["name"], u["role"], u["locale"]) for u in demo["users"]
    ]
    invitation = demo["pending_invitation"]
    assert firm.invitations == ((invitation["email"], invitation["role"]),)
    assert tuple(case.title for case in firm.cases) == demo["metadata_only_cases"]
    assert all(email.endswith("@" + demo["email_domain"]) for email in seed.demo_emails(["in"]))
    manifest = json.loads((IN_SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["case"]["law_firm"] == firm.name


def test_sample_sets_read_language_neutral_manifest_keys(settings: Settings) -> None:
    sets = seed.load_sample_sets(SAMPLES, only="all", max_file_bytes=settings.max_upload_bytes)
    hungarian = sets["hu"]
    assert hungarian.case.content_language is None
    assert (hungarian.case.description or "").startswith("Az Építő-Mester Kft. (Vállalkozó)")
    assert {sample.content_language for sample in hungarian.files} == {None}
    assert list(seed.load_sample_sets(SAMPLES, only="hu", max_file_bytes=settings.max_upload_bytes)) == ["hu"]
    if not (IN_SAMPLES / "manifest.json").exists():
        return
    manifest = json.loads((IN_SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    india = sets["in"]
    assert india.case.content_language == "en" and india.case.description == manifest["case"]["description"]
    assert [sample.name for sample in india.files] == manifest["upload_order"]
    assert [sample.content_language for sample in india.files] == ["en", "hi", "mr", "mr", "en"]


@needs_in_samples
def test_the_indian_demo_firm_contract(app: FastAPI, db: Session, settings: Settings) -> None:
    started = utcnow()
    code, out, err = run_seed(settings, "--only", "in")
    assert code == 0, err
    assert 'Firm "Deshpande & Associates, Advocates" (deshpande-advocates)' in out and seed.ADVOCATE_C in out
    db.expire_all()
    assert set(db.scalars(select(Firm.slug))) == {IN_SLUG}  # --only in
    facts = case_facts_in()

    # firm, users and their interface languages, invitation
    firm = firm_by_slug(db, IN_SLUG)
    assert (firm.name, firm.legal_profile, firm.default_content_language) == (facts.LAW_FIRM.en, "in", "en")
    assert firm.ocr_vision_fallback is False and Decimal(firm.monthly_ai_budget_usd or 0) == Decimal("30.00")
    assert {(u.email, u.role, u.locale) for u in users_of(db, firm).values()} == {
        (seed.ADMIN_C, "admin", "en"),
        (seed.ADVOCATE_C, "lawyer", "mr"),
        (seed.CLERK_C, "assistant", "hi"),
    }
    invitation = db.scalars(select(Invitation).where(Invitation.firm_id == firm.id)).one()
    assert (invitation.email, invitation.role, invitation.accepted_at) == (
        "junior@deshpande-advocates.example",
        "lawyer",
        None,
    )

    # the India taxonomy and the 25 starter templates (9 general, 16 DRT), installed with the profile defaults
    items = db.scalars(select(TaxonomyItem).where(TaxonomyItem.firm_id == firm.id)).all()
    assert {(i.kind, i.key) for i in items} == {(s.kind, s.key) for s in IN_TAXONOMY}
    cheque = next(i for i in items if i.key == "cheque_dishonour")
    assert cheque.label_hi and cheque.label_mr and cheque.label_hu == cheque.label_en
    templates = db.scalars(select(Template).where(Template.firm_id == firm.id)).all()
    assert {t.name for t in templates} == {spec["name"] for spec in IN_PROFILE_TEMPLATES}
    assert all(t.is_starter and t.is_active for t in templates)
    installed = db.scalars(
        select(AuditEvent).where(
            AuditEvent.firm_id == firm.id, AuditEvent.action == "firm.defaults_installed"
        )
    ).one()
    assert installed.details is not None
    assert (installed.details["legal_profile"], installed.details["via"]) == ("in", "seed")

    # cases: three metadata-only cases and the sample case, all in English
    cases = {c.reference_no: c for c in db.scalars(select(Case).where(Case.firm_id == firm.id))}
    assert {c.title for c in cases.values()} == {*facts.DEMO_FIRM["metadata_only_cases"], facts.CASE_TITLE}
    case = cases["DA/2026/0138"]
    assert (case.case_type, case.procedural_stage) == ("cheque_dishonour", "pre_litigation")
    assert (case.client_name, case.opposing_party) == (facts.CLIENT.en, facts.DRAWER.en)
    assert {c.content_language for c in cases.values()} == {"en"}

    # court details and hearing diaries (India profile): the bail case and the consumer complaint, dated
    # around the seed day so that the diary and the calendar always show past and coming hearings
    timeline = seed_seeder.Timeline(today=started.date())
    by_title = {c.title.split(" – ")[0]: c for c in cases.values()}
    bail, consumer = by_title["State v. Amit Pawar"], by_title["Joshi v. Namuna Motors (fictional)"]
    assert (bail.court_case_number, bail.cnr_number, bail.court_hall) == (
        "Bail Application 1187/2026",
        "MHPU010011872026",
        "12",
    )
    assert consumer.court_name and consumer.filing_date is not None and consumer.judge_name is None
    assert case.court_name is None  # the sample case is still before filing
    diary = {
        (h.case_id, h.hearing_date): h for h in db.scalars(select(Hearing).where(Hearing.firm_id == firm.id))
    }
    assert set(diary) == {
        (bail.id, timeline.day(-3)),
        (bail.id, timeline.day(1)),
        (bail.id, timeline.day(9)),
        (consumer.id, timeline.day(-8)),
        (consumer.id, timeline.day(3)),
    }
    assert diary[(bail.id, timeline.day(-3))].outcome.startswith("Adjourned")
    tomorrow = diary[(bail.id, timeline.day(1))]
    assert (tomorrow.hearing_time.isoformat(), tomorrow.purpose, tomorrow.outcome) == (
        "11:30:00",
        "Arguments on bail",
        None,
    )
    assert diary[(bail.id, timeline.day(9))].hearing_time is None
    # each user's own calendar (FU-50): the author of a case's hearings has it, and the admin (whom the
    # screenshots sign in as) has both diaries; the clerk, an editor of the bail case, added neither
    people = {u.id: u.email for u in users_of(db, firm).values()}
    in_calendar = {
        (people[m.user_id], m.case_id)
        for m in db.scalars(select(CaseMember).where(CaseMember.firm_id == firm.id, CaseMember.in_calendar))
    }
    assert in_calendar == {
        (seed.ADMIN_C, bail.id),
        (seed.ADMIN_C, consumer.id),
        (seed.ADVOCATE_C, consumer.id),
    }

    # documents in upload order, each in its own language (chunks too)
    manifest = json.loads((IN_SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    documents = {
        d.filename: d
        for d in db.scalars(
            select(Document).where(Document.case_id == case.id).order_by(Document.created_at, Document.id)
        )
    }
    assert list(documents) == manifest["upload_order"]
    assert {name: d.content_language for name, d in documents.items()} == {
        d["filename"]: d["content_language"] for d in manifest["documents"]
    }
    assert all(d.status == "ready" for d in documents.values())
    assert "ocr_unavailable" in documents["03_cheque_return_memo_scanned.pdf"].warnings  # OCR is off in tests
    for name in ("02_delivery_receipt_hi.docx", "04_reply_notice_mr.docx"):
        chunk_languages = set(
            db.scalars(select(Chunk.language).where(Chunk.document_id == documents[name].id))
        )
        assert chunk_languages == {documents[name].content_language}

    # analysis: the Indian sample case is recognised (English fixture prose) and every quote verifies
    fixtures = demo_analysis.load_sample_fixtures("in")
    runs = db.scalars(
        select(AnalysisRun).where(AnalysisRun.case_id == case.id).order_by(AnalysisRun.created_at)
    ).all()
    assert [(r.step, r.status) for r in runs] == [
        ("facts", "succeeded"),
        ("issues", "succeeded"),
        ("evidence", "succeeded"),
    ]
    assert all(r.result and r.result["review"]["unverified"] == 0 for r in runs)
    facts_result = runs[0].result or {}
    assert facts_result["case_summary"] == fixtures.facts.case_summary
    memo_note = fixtures.documents.missing_optional_notes["03_cheque_return_memo_scanned.pdf"]
    assert memo_note in facts_result["open_questions"]  # the scan has no text without OCR
    issues = runs[1].result or {}
    assert runs[1].instructions == seed.IN_ANALYSIS_PLAN[1][1]
    assert issues["issues"][0]["title"] == "The 'security cheque' defence"
    assert "“security”" in issues["overall_assessment"]

    # questions: answers in the case language (English) with citations; the Marathi question finds the reply
    exchanges = {e.question: e for e in db.scalars(select(QAExchange).where(QAExchange.case_id == case.id))}
    assert set(exchanges) == {question for _, question, _ in seed.IN_QUESTIONS}
    for exchange in exchanges.values():
        blocks = exchange.answer["blocks"]
        assert blocks[0]["text"].startswith("The following passages relate to the question")
        assert any(block["citations"] for block in blocks)
    marathi = [block for block in exchanges[seed.IN_QUESTIONS[3][1]].answer["blocks"] if block["citations"]]
    assert marathi[0]["citations"][0]["filename"] == "04_reply_notice_mr.docx"  # the best match: the reply
    security = exchanges[seed.IN_QUESTIONS[2][1]].answer["blocks"]
    assert any("सुरक्षा" in block["text"] for block in security if block["citations"])

    # drafts: the English complaint v1-v3 and the Marathi complaint v1
    drafts = {d.title: d for d in db.scalars(select(Draft).where(Draft.case_id == case.id))}
    assert set(drafts) == {seed.COMPLAINT_TITLE, seed.COMPLAINT_MR_TITLE}
    versions = db.scalars(
        select(DraftVersion)
        .where(DraftVersion.draft_id == drafts[seed.COMPLAINT_TITLE].id)
        .order_by(DraftVersion.version_no)
    ).all()
    assert [(v.version_no, v.source) for v in versions] == [
        (1, "ai_generate"),
        (2, "ai_revise"),
        (3, "manual_edit"),
    ]
    assert versions[0].content["generation"]["output_language"] == "en"
    assert versions[1].feedback == seed.COMPLAINT_FEEDBACK
    added = section_texts(versions[1], "dishonour_and_notice")[-1]
    assert added.startswith("Further, the reply of the accused dated 22.09.2026") and "१४.०९.२०२६" in added
    edited = [
        p
        for s in versions[2].content["sections"]
        if s["key"] == seed.COMPLAINT_EDIT_SECTION
        for p in s["paragraphs"]
        if p.get("edited")
    ]
    assert len(edited) == 1 and seed.COMPLAINT_EDIT_TEXT in edited[0]["text"]
    assert not has_missing_marker(edited[0]["text"]) and edited[0]["needs_review"] is False
    for version in versions[:2]:
        sources = [src for s in version.content["sections"] for p in s["paragraphs"] for src in p["sources"]]
        assert sources and all(src["verified"] for src in sources)
    (marathi_version,) = db.scalars(
        select(DraftVersion).where(DraftVersion.draft_id == drafts[seed.COMPLAINT_MR_TITLE].id)
    ).all()
    assert marathi_version.content["generation"]["output_language"] == "mr"
    stored = json.dumps(marathi_version.content, ensure_ascii=False)
    assert "HIÁNYZÓ" not in stored and "Hiányzó" not in stored and "[[MISSING:" in stored
    synopsis = "\n".join(section_texts(marathi_version, "synopsis"))
    assert synopsis.startswith("तारखा व घटनांचा सारांश") and "004512" in synopsis

    # audit trail and the firm's own completion marker; the history dates the demo on past working days
    assert audit_actions(db, [IN_SLUG]) == {
        "user.created": 3,
        "settings.updated": 1,
        "user.invited": 1,
        "firm.defaults_installed": 1,
        "case.created": 4,
        "case.member.added": 5,
        "case.hearing.added": 5,
        "hearing.calendar_added": 3,
        "document.uploaded": 5,
        "analysis.requested": 3,
        "qa.asked": 4,
        "draft.created": 2,
        "draft.revised": 1,
        "draft.edited": 1,
        "seed.completed": 1,
    }
    dated = [
        *db.scalars(select(Case.created_at).where(Case.firm_id == firm.id)),
        *db.scalars(select(DraftVersion.created_at).where(DraftVersion.firm_id == firm.id)),
    ]
    assert all(value < started - timedelta(hours=12) and value.weekday() < 5 for value in dated)
    usage = db.scalars(
        select(AIUsage).where(AIUsage.firm_id == firm.id, AIUsage.model == seed.ILLUSTRATIVE_MODEL_LABEL)
    ).all()
    assert usage and sum((row.cost_usd for row in usage), Decimal(0)) < Decimal("30.00")


@needs_in_samples
def test_add_on_mode_adds_only_the_indian_firm_to_a_hungarian_demo(
    app: FastAPI, db: Session, settings: Settings
) -> None:
    code, _, err = run_seed(settings, "--only", "hu", "--skip-ai")  # a demo seeded before the Indian set
    assert code == 0, err
    hungarian = firm_counts(db, HU_SLUGS)

    code, out, err = run_seed(settings, "--skip-ai")
    assert code == 0, err
    assert "partly loaded" in out and "adding the Indian demo firm only" in out
    assert "(kovacs-tarsai)" not in out  # the Hungarian firms are not seeded again
    db.expire_all()
    assert set(db.scalars(select(Firm.slug))) == {*HU_SLUGS, IN_SLUG}
    assert firm_counts(db, HU_SLUGS) == hungarian
    assert audit_actions(db, [IN_SLUG])["seed.completed"] == 1

    everything = table_counts(db)
    code, out, err = run_seed(settings)  # both sets complete: idempotent
    assert code == 0, err
    assert 'already loaded (firms "kovacs-tarsai", "deshpande-advocates" exist)' in out
    assert table_counts(db) == everything


@needs_in_samples
def test_an_interrupted_indian_set_keeps_the_hungarian_set_complete(
    app: FastAPI, db: Session, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: Any, **kwargs: Any) -> None:
        raise seed.SeedError("simulated failure while installing the India defaults")

    with monkeypatch.context() as patch:
        patch.setattr(seed_seeder.legal_profiles, "install_profile_defaults", broken)
        code, _, err = run_seed(settings, "--skip-ai")
    assert code == seed.EXIT_FAILED and "simulated failure" in err
    db.expire_all()
    assert audit_actions(db, HU_SLUGS)["seed.completed"] == 1  # the Hungarian set finished first
    assert IN_SLUG in set(db.scalars(select(Firm.slug)))

    code, out, err = run_seed(settings, "--skip-ai")  # the rerun reports the interrupted Indian set
    assert code == seed.EXIT_FAILED
    assert f'firm "{IN_SLUG}" exists, but the seed that created it did not finish' in err
    assert "already loaded" not in out


@needs_in_samples
def test_an_existing_firm_with_the_indian_slug_is_never_taken_for_the_demo(
    app: FastAPI, db: Session, settings: Settings
) -> None:
    make_firm(db, slug=IN_SLUG, legal_profile="in")
    before = table_counts(db)
    code, _, err = run_seed(settings, "--only", "in")
    assert code == seed.EXIT_FAILED and "did not finish" in err
    assert table_counts(db) == before


def test_only_in_needs_the_indian_samples(
    app: FastAPI, db: Session, settings: Settings, tmp_path: Path
) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    for path in SAMPLES.iterdir():
        if path.is_file():
            shutil.copyfile(path, samples / path.name)
    code, _, err = run_seed(settings, "--only", "in", samples=samples)
    assert code == seed.EXIT_REFUSED and "no manifest.json" in err
    assert table_counts(db)["firms"] == 0

    code, out, err = run_seed(settings, "--skip-ai", "--no-history", samples=samples)
    assert code == 0, err
    assert "Indian sample set not found" in out
    assert set(db.scalars(select(Firm.slug))) == set(HU_SLUGS)

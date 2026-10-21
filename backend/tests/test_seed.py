"""Demo seed (``python -m verdictum.seed``): the demo data contract, the illustrative history, idempotency
and interrupted runs, production refusal, the password rules, tenant isolation of the seeded firms through
the API, ``--skip-ai`` and the preflight checks.

Runs on SQLite with the offline demo provider and OCR off (the scanned invoice is stored with
``ocr_unavailable``); nothing touches the network.
"""

from __future__ import annotations

import io
import re
import shutil
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.conftest import ApiClient
from tests.factories import login, make_firm, make_user
from verdictum import jobs, seed
from verdictum.ai.schemas.drafting import has_missing_marker
from verdictum.config import Settings, override_settings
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
    Invitation,
    Job,
    QAExchange,
    TaxonomyItem,
    Template,
    User,
)
from verdictum.schemas.drafts import DraftVersionCreate
from verdictum.services.template_library import DEFAULT_TEMPLATES, REQUIRED_TAXONOMY
from verdictum.timeutils import utcnow

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
pytestmark = pytest.mark.skipif(not (SAMPLES / "manifest.json").exists(), reason="samples/ is not available")

CUSTOM_PASSWORD = "Sajat-Demo-Jelszo-2026"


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
    code, out, err = run_seed(settings)
    assert code == 0, err
    assert seed.DEFAULT_PASSWORD in out  # printed outside production only
    db.expire_all()

    # firms, users, invitation
    firm_a, firm_b = firm_by_slug(db, "kovacs-tarsai"), firm_by_slug(db, "horvath-legal")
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
    # every demo account opens the English UI (Magyar stays one click away in the language menu)
    assert {u.locale for u in db.scalars(select(User))} == {"en"}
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
    actions: dict[str, int] = {}
    for action in db.scalars(select(AuditEvent.action)):
        actions[action] = actions.get(action, 0) + 1
    assert actions == {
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


def test_the_illustrative_history_dates_the_demo_on_past_working_days(
    app: FastAPI, db: Session, settings: Settings
) -> None:
    started = utcnow()
    code, out, err = run_seed(settings)
    assert code == 0, err
    assert "Illustrative AI usage" in out and "no API call" in out
    db.expire_all()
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


# --------------------------------------------------------------------- --skip-ai, idempotency, partial runs
def test_skip_ai_seeds_base_data_only_and_a_second_run_changes_nothing(
    app: FastAPI, db: Session, settings: Settings
) -> None:
    code, out, err = run_seed(settings, "--skip-ai")
    assert code == 0, err
    assert "skipped (--skip-ai)" in out
    counts = table_counts(db)
    assert counts["firms"] == 2 and counts["users"] == 5 and counts["cases"] == 6
    assert counts["templates"] == 2 * len(DEFAULT_TEMPLATES)
    assert counts["taxonomy_items"] == 2 * len(seed.TAXONOMY)
    assert counts["documents"] == 5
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
    completed = db.scalars(select(AuditEvent).where(AuditEvent.action == "seed.completed")).one()
    assert completed.details == {"with_ai": False, "history": False}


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
    assert db.scalar(select(func.count()).select_from(Document)) == 5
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

    monkeypatch.setattr(seed, "make_engine", no_connection)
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
    monkeypatch.setattr(seed, "get_settings", lambda: Settings(_env_file=None))
    code, out, err = run_seed(None)
    assert code == seed.EXIT_REFUSED
    assert "invalid configuration" in err and "master_key" in err
    assert "SuperSecret" not in out + err


def test_validation_errors_are_described_without_their_input() -> None:
    secret_text = "Bizalmas ügyfélszöveg a dokumentumból"
    with pytest.raises(ValidationError) as caught:
        DraftVersionCreate.model_validate({"base_version_no": 0, "sections": secret_text})
    described = seed._describe(caught.value)
    assert described.startswith("invalid data: ") and "base_version_no" in described
    assert secret_text not in described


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
    ["admin@horvath-legal.example", "gyakornok@kovacs-tarsai.example", "toth.marton@kovacs-tarsai.example"],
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
    assert all(email.endswith(".example") for email in emails)  # RFC 2606: never a real mailbox
    seed.check_contract()

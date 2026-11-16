"""The seeding steps (:class:`Seeder`) and the illustrative history (:class:`Timeline`).

Everything is written through the same services, request schemas and audit events as the API, with every
tenant session scoped by :func:`verdictum.db.set_tenant`; background jobs run inline, limited to the demo
firms.
"""

from __future__ import annotations

import io
import os
import random
import re
import time
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock_time
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, sessionmaker

from verdictum import jobs
from verdictum.ai.pricing import cost as usage_cost
from verdictum.ai.provider import LLMUsage
from verdictum.ai.schemas.drafting import MISSING_MARKER_RE
from verdictum.api.deps import AuthContext
from verdictum.config import Settings
from verdictum.db import set_tenant
from verdictum.models import (
    AIUsage,
    AnalysisRun,
    AuthSession,
    Case,
    CaseMember,
    Document,
    Draft,
    DraftVersion,
    Firm,
    Hearing,
    Job,
    QAExchange,
    Template,
    User,
)
from verdictum.schemas.admin import FirmSettingsUpdate, TaxonomyCreate
from verdictum.schemas.analysis import AnalysisRequest
from verdictum.schemas.cases import CaseCreate, MemberCreate
from verdictum.schemas.common import clean_text, normalize_email
from verdictum.schemas.drafts import DraftCreate, DraftRevise, DraftVersionCreate
from verdictum.schemas.hearings import HearingCreate
from verdictum.schemas.qa import QARequest
from verdictum.security import mfa
from verdictum.security.passwords import hash_password
from verdictum.seed.data import (
    ADMIN_A,
    ADMIN_C,
    ADVOCATE_C,
    ANALYSIS_PLAN,
    CLAIM_CREATED,
    CLAIM_TITLE,
    COMPLAINT_CREATED,
    COMPLAINT_EDIT_MARKER,
    COMPLAINT_EDIT_SECTION,
    COMPLAINT_EDIT_TEXT,
    COMPLAINT_EDITED,
    COMPLAINT_FEEDBACK,
    COMPLAINT_INSTRUCTIONS,
    COMPLAINT_MR_CREATED,
    COMPLAINT_MR_TITLE,
    COMPLAINT_REVISED,
    COMPLAINT_REVISION_SECTIONS,
    COMPLAINT_TEMPLATE_EN,
    COMPLAINT_TEMPLATE_MR,
    COMPLAINT_TITLE,
    COMPLETED_ACTION,
    FIRM_A,
    FIRM_B,
    FIRM_C,
    ILLUSTRATIVE_DAYS,
    ILLUSTRATIVE_MODEL,
    ILLUSTRATIVE_MODEL_LABEL,
    ILLUSTRATIVE_PROFILES,
    ILLUSTRATIVE_RANDOM_SEED,
    IN_ANALYSIS_PLAN,
    IN_ILLUSTRATIVE_DAYS,
    IN_ILLUSTRATIVE_RANDOM_SEED,
    IN_QUESTIONS,
    IN_SAMPLE_CASE_CREATOR,
    IN_SAMPLE_CASE_MEMBERS,
    IN_SAMPLE_CASE_OPENED,
    IN_SAMPLE_DOCUMENTS_UPLOADED,
    LAWYER_A,
    MANUAL_EDIT_DONE,
    MANUAL_EDIT_MARKER,
    MANUAL_EDIT_SECTION,
    MANUAL_EDIT_TEXT,
    PAYMENT_DEMAND_CREATED,
    PAYMENT_DEMAND_INSTRUCTIONS,
    PAYMENT_DEMAND_TITLE,
    QUESTIONS,
    REVISION_FEEDBACK,
    REVISION_REQUESTED,
    REVISION_SECTIONS,
    SAMPLE_CASE_CREATOR,
    SAMPLE_CASE_MEMBERS,
    SAMPLE_CASE_OPENED,
    SAMPLE_DOCUMENTS_UPLOADED,
    TAXONOMY,
    FirmSpec,
    HearingSpec,
    Moment,
    UserSpec,
)
from verdictum.seed.preflight import SampleSet
from verdictum.services import admin as admin_service
from verdictum.services import analysis as analysis_service
from verdictum.services import audit, drafting, legal_profiles
from verdictum.services import cases as case_service
from verdictum.services import hearings as hearing_service
from verdictum.services import qa as qa_service
from verdictum.services import templates as template_service
from verdictum.services.ingestion.pipeline import accept_upload
from verdictum.services.storage import StorageBackend, get_storage
from verdictum.services.template_library import PAYMENT_DEMAND, STATEMENT_OF_CLAIM
from verdictum.services.usage import check_budget
from verdictum.timeutils import ensure_utc, utcnow

DEFAULT_TIMEOUT_S: Final = 600.0
POLL_INTERVAL_S: Final = 1.0
JOBS_PER_PASS: Final = 20


class SeedError(Exception):
    """The seed failed while writing (the message is shown to the operator)."""


# =========================================================================== seeding
def principal(user: User, firm: Firm) -> AuthContext:
    """The admin services take the request's :class:`AuthContext`. The seed acts as ``user`` without an HTTP
    session, so the context carries a transient placeholder session that is never added to the database."""
    now = utcnow()
    placeholder = AuthSession(
        id=uuid.uuid4(),
        user_id=user.id,
        firm_id=firm.id,
        token_hash="",
        created_at=now,
        last_seen_at=now,
        expires_at=now,
        mfa_verified=False,
    )
    return AuthContext(user=user, session=placeholder, firm=firm)


@dataclass
class SeededFirm:
    firm: Firm
    users: dict[str, User]

    @property
    def admin(self) -> User:
        return next(user for user in self.users.values() if user.role == "admin")


@dataclass
class Timeline:
    """Maps the seed's real write times to an illustrative history.

    :meth:`mark` records an anchor ``(now, illustrative moment)`` before each step; :meth:`shift` moves a time
    written during a step to the step's moment plus the real time elapsed since the step began, so the order
    and the gaps inside a step stay as they were.
    """

    today: date
    anchors: list[tuple[datetime, datetime]] = field(default_factory=list)

    def at(self, moment: Moment) -> datetime:
        """The moment's time: ``days`` working days (Monday to Friday) before :attr:`today`."""
        days, hour, minute = moment
        day = self.today
        while days > 0:
            day -= timedelta(days=1)
            if day.weekday() < 5:
                days -= 1
        return datetime.combine(day, clock_time(hour, minute), tzinfo=UTC)

    def day(self, offset: int) -> date:
        """The working day (Monday to Friday) ``offset`` working days after :attr:`today` (before it when
        negative; ``0`` is today, a weekend today included)."""
        day = self.today
        step = timedelta(days=1 if offset > 0 else -1)
        remaining = abs(offset)
        while remaining > 0:
            day += step
            if day.weekday() < 5:
                remaining -= 1
        return day

    def mark(self, moment: Moment) -> None:
        self.anchors.append((utcnow(), self.at(moment)))

    def shift(self, value: datetime) -> datetime:
        value = ensure_utc(value)
        if not self.anchors:
            return value
        real, fake = self.anchors[0]
        for anchor_real, anchor_fake in self.anchors:
            if anchor_real > value:
                break
            real, fake = anchor_real, anchor_fake
        return fake + (value - real)


@dataclass
class Seeder:
    """Builds the demo data. ``say`` receives one progress line at a time."""

    factory: sessionmaker[Session]
    settings: Settings
    password: str
    samples: Mapping[str, SampleSet]
    """The sample sets to seed (``hu``, ``in``), see :func:`load_sample_sets`."""
    say: Callable[[str], None]
    timeout_s: float = DEFAULT_TIMEOUT_S
    poll_s: float = POLL_INTERVAL_S
    storage: StorageBackend | None = None
    history: bool = True
    """Illustrative history (dates, sign-ins, AI usage); the caller switches it off in production."""
    worker_id: str = field(default_factory=lambda: f"seed-{os.getpid()}")
    wrote: bool = False
    firm_ids: set[uuid.UUID] = field(default_factory=set)
    timeline: Timeline = field(default_factory=lambda: Timeline(today=utcnow().date()))

    # ------------------------------------------------------------------ entry point
    def run(self, *, with_ai: bool) -> None:
        """Seed every set of :attr:`samples` (Hungarian first). One session per firm, each scoped to its
        tenant (``seed_firm`` calls ``set_tenant``). Each set's completion marker is written last, so an
        interrupted run is never mistaken for a finished one."""
        if "hu" in self.samples:
            self.run_hungarian(self.samples["hu"], with_ai=with_ai)
        if "in" in self.samples:
            self.run_indian(self.samples["in"], with_ai=with_ai)

    def run_hungarian(self, samples: SampleSet, *, with_ai: bool) -> None:
        with self.factory() as db:
            firm = self.seed_firm(db, FIRM_A)
            case = self.seed_sample_case(db, firm)
            with self.factory() as db_b:
                firm_b = self.seed_firm(db_b, FIRM_B)
            self.say(f"Sample case {case.reference_no}: documents")
            self.upload_samples(db, firm, case, samples)
            if with_ai:
                self.seed_ai_content(db, firm, case)
            if self.history:
                if with_ai:
                    self.seed_illustrative_usage(db, firm, case)
                self.apply_history(db, firm, FIRM_A, sample_case=case if with_ai else None)
                with self.factory() as db_b:
                    self.apply_history(db_b, firm_b, FIRM_B)
            self.mark_completed(db, firm, with_ai=with_ai)

    def run_indian(self, samples: SampleSet, *, with_ai: bool) -> None:
        """The Indian demo firm (legal profile ``in``) and its sample case (design 5.1, 5.5)."""
        with self.factory() as db:
            firm = self.seed_firm(db, FIRM_C)
            self.timeline.mark(IN_SAMPLE_CASE_OPENED)
            case = self.create_case(
                db, firm, samples.case, created_by=IN_SAMPLE_CASE_CREATOR, members=IN_SAMPLE_CASE_MEMBERS
            )
            self.say(f"Sample case {case.reference_no}: documents")
            self.upload_samples(
                db,
                firm,
                case,
                samples,
                uploader=IN_SAMPLE_CASE_CREATOR,
                moment=IN_SAMPLE_DOCUMENTS_UPLOADED,
            )
            if with_ai:
                self.seed_ai_content_in(db, firm, case)
            if self.history:
                if with_ai:
                    self.seed_illustrative_usage(
                        db,
                        firm,
                        case,
                        users=(ADVOCATE_C, ADVOCATE_C, ADMIN_C),
                        days=IN_ILLUSTRATIVE_DAYS,
                        random_seed=IN_ILLUSTRATIVE_RANDOM_SEED,
                    )
                self.apply_history(
                    db,
                    firm,
                    FIRM_C,
                    sample_case=case if with_ai else None,
                    sample_touched=COMPLAINT_MR_CREATED,
                )
            self.mark_completed(db, firm, with_ai=with_ai)

    def mark_completed(self, db: Session, seeded: SeededFirm, *, with_ai: bool) -> None:
        """The set's completion marker (``seed.completed`` of its marker firm), committed last."""
        audit.record(
            db,
            action=COMPLETED_ACTION,
            actor=None,
            firm_id=seeded.firm.id,
            target_type="firm",
            target_id=seeded.firm.id,
            details={"with_ai": with_ai, "history": self.history},
        )
        db.commit()

    # ------------------------------------------------------------------ firms, users, settings
    def seed_firm(self, db: Session, spec: FirmSpec) -> SeededFirm:
        self.say(f'Firm "{spec.name}" ({spec.slug})')
        self.timeline.mark(spec.founded)
        profile: dict[str, Any] = {}
        if spec.legal_profile != "hu":  # Hungarian firms are created exactly as before the profiles existed
            profile["legal_profile"] = spec.legal_profile
            if spec.default_content_language is not None:
                profile["default_content_language"] = spec.default_content_language
            if spec.ocr_vision_fallback is not None:
                profile["ocr_vision_fallback"] = spec.ocr_vision_fallback
        firm = Firm(
            id=uuid.uuid4(), name=clean_text(spec.name), slug=spec.slug, mfa_required=False, **profile
        )
        db.add(firm)
        db.flush()
        set_tenant(db, firm.id)
        self.firm_ids.add(firm.id)
        users: dict[str, User] = {}
        for user_spec in spec.users:
            users[user_spec.email] = self.create_user(db, firm, user_spec)
        db.commit()
        self.wrote = True
        self.say(
            "  users: "
            + ", ".join(f"{u.email} ({u.role}{', MFA on' if u.mfa_enabled else ''})" for u in users.values())
        )
        seeded = SeededFirm(firm=firm, users=users)
        auth = principal(seeded.admin, firm)

        if spec.monthly_ai_budget_usd is not None:
            budget = FirmSettingsUpdate(monthly_ai_budget_usd=spec.monthly_ai_budget_usd)
            admin_service.update_settings(db, auth, budget)
            self.say(f"  settings: monthly AI budget USD {spec.monthly_ai_budget_usd}")
        for email, role in spec.invitations:
            # The invitation link (with its token) is returned only here and deliberately discarded.
            admin_service.create_invitation(
                db, auth, email=normalize_email(email), role=role, public_url=self.settings.public_url
            )
            self.say(f"  invitation: {email} ({role}), pending")

        if spec.legal_profile == "hu":
            self.seed_hungarian_defaults(db, seeded, auth)
        else:
            # The profile's taxonomy and starter templates, like the CLI's --install-defaults (the session's
            # tenant is this firm: set_tenant above).
            installed = legal_profiles.install_profile_defaults(db, firm, actor=seeded.admin, via="seed")
            db.commit()
            self.say(f"  categories: {len(installed.taxonomy_keys)} ({spec.legal_profile} profile)")
            self.say(f"  templates: {', '.join(installed.template_names)}")

        for case_spec in spec.cases:
            self.timeline.mark(case_spec.opened)
            case = self.create_case(
                db,
                seeded,
                case_spec.request(),
                created_by=case_spec.created_by,
                members=case_spec.members,
                status=case_spec.status,
            )
            if case_spec.hearings:
                self.add_hearings(db, seeded, case, case_spec.hearings, created_by=case_spec.created_by)
            if case_spec.calendar:
                self.add_to_calendars(db, seeded, case, case_spec.calendar)
        return seeded

    def add_hearings(
        self,
        db: Session,
        seeded: SeededFirm,
        case: Case,
        hearings: Sequence[HearingSpec],
        *,
        created_by: str,
    ) -> None:
        """The case's hearing diary, like ``POST /cases/{id}/hearings`` (validated, audited, committed)."""
        creator = seeded.users[created_by]
        for spec in hearings:
            body = HearingCreate.model_validate(
                {
                    "hearing_date": self.timeline.day(spec.days),
                    "hearing_time": spec.time,
                    "purpose": spec.purpose,
                    "outcome": spec.outcome,
                }
            )
            hearing_service.create_hearing(db, case=case, actor=creator, data=body.model_dump())
        db.commit()
        self.say(f"    hearings: {len(hearings)}")

    def add_to_calendars(self, db: Session, seeded: SeededFirm, case: Case, emails: Sequence[str]) -> None:
        """Put the case into these members' own calendars, like ``PUT /cases/{id}/calendar`` (audited,
        committed)."""
        for email in emails:
            hearing_service.set_in_calendar(db, case=case, actor=seeded.users[email], value=True)
        db.commit()
        self.say(f"    in the calendar of: {', '.join(seeded.users[email].full_name for email in emails)}")

    def seed_hungarian_defaults(self, db: Session, seeded: SeededFirm, auth: AuthContext) -> None:
        """The Hungarian categories (like ``POST /api/admin/taxonomy``: validated, audited and committed per
        item) and the four default templates (audited ``template.created``)."""
        firm = seeded.firm
        for order, (kind, key, label_hu, label_en) in enumerate(TAXONOMY):
            body = TaxonomyCreate.model_validate(
                {"kind": kind, "key": key, "label_hu": label_hu, "label_en": label_en, "sort_order": order}
            )
            admin_service.create_taxonomy_item(db, auth, body)
        self.say(f"  categories: {len(TAXONOMY)}")

        created_templates = template_service.install_default_templates(
            db, firm.id, created_by_id=seeded.admin.id
        )
        for template in created_templates:
            audit.record(
                db,
                action="template.created",
                actor=seeded.admin,
                firm_id=firm.id,
                target_type="template",
                target_id=template.id,
                details={
                    "version": template.version,
                    "sections": len(template.sections),
                    "is_active": template.is_active,
                },
            )
        db.commit()
        self.say(f"  templates: {', '.join(t.name for t in created_templates)}")

    def create_user(self, db: Session, firm: Firm, spec: UserSpec) -> User:
        """A user exactly like ``cli.create_admin`` creates one (audited ``user.created``, via ``seed``)."""
        email = normalize_email(spec.email)
        full_name = clean_text(spec.full_name)
        now = utcnow()
        user = User(
            id=uuid.uuid4(),
            firm_id=firm.id,
            email=email,
            full_name=full_name,
            password_hash=hash_password(self.password),
            role=spec.role,
            locale=spec.locale,  # the Hungarian demo accounts open in English; Magyar is in the language menu
            is_active=True,
            mfa_enabled=False,
            failed_login_count=0,
            password_changed_at=now,
        )
        if spec.mfa:
            # A fresh random secret, stored only encrypted (bound to the user id) and never shown; the
            # recovery codes are discarded as well, so nobody can complete this account's sign-in.
            user.mfa_secret_enc = mfa.encrypt_secret(
                mfa.generate_secret(), user_id=user.id, settings=self.settings
            )
            user.mfa_recovery_hashes = [
                mfa.hash_recovery_code(code, self.settings) for code in mfa.generate_recovery_codes()
            ]
            user.mfa_enabled = True
        db.add(user)
        db.flush()
        audit.record(
            db,
            action="user.created",
            actor=None,
            firm_id=firm.id,
            target_type="user",
            target_id=user.id,
            details={"role": spec.role, "via": "seed", "mfa_enabled": spec.mfa},
        )
        return user

    # ------------------------------------------------------------------ cases
    def create_case(
        self,
        db: Session,
        seeded: SeededFirm,
        body: CaseCreate,
        *,
        created_by: str,
        members: Sequence[tuple[str, str]],
        status: str = "open",
    ) -> Case:
        """Create a case like ``POST /api/cases`` (the creator is the owner), add members, set the status."""
        creator = seeded.users[created_by]
        case = case_service.create_case(db, actor=creator, data=body.model_dump())
        for email, role in members:
            member = MemberCreate.model_validate({"user_id": seeded.users[email].id, "role": role})
            case_service.add_member(db, case=case, actor=creator, user_id=member.user_id, role=member.role)
        if status != "open":
            case_service.update_case(db, case=case, actor=creator, changes={"status": status})
        db.commit()
        names = ", ".join(f"{seeded.users[email].full_name} {role}" for email, role in members)
        self.say(
            f"  case {case.reference_no}: {case.title} ({case.status}; owner {creator.full_name}"
            + (f"; {names})" if names else ")")
        )
        return case

    def seed_sample_case(self, db: Session, seeded: SeededFirm) -> Case:
        self.timeline.mark(SAMPLE_CASE_OPENED)
        return self.create_case(
            db, seeded, self.samples["hu"].case, created_by=SAMPLE_CASE_CREATOR, members=SAMPLE_CASE_MEMBERS
        )

    # ------------------------------------------------------------------ documents
    def upload_samples(
        self,
        db: Session,
        seeded: SeededFirm,
        case: Case,
        samples: SampleSet,
        *,
        uploader: str = SAMPLE_CASE_CREATOR,
        moment: Moment = SAMPLE_DOCUMENTS_UPLOADED,
    ) -> list[Document]:
        """Upload the sample files in manifest order, each with its manifest document language (the Hungarian
        files have none: the case language), and wait until they are processed."""
        self.timeline.mark(moment)
        actor = seeded.users[uploader]
        storage = self.storage or get_storage(self.settings)
        documents = [
            accept_upload(
                db,
                case=case,
                actor=actor,
                source=io.BytesIO(sample.data),
                raw_filename=sample.name,
                settings=self.settings,
                storage=storage,
                content_language=sample.content_language,
            )
            for sample in samples.files
        ]
        ids = [document.id for document in documents]

        def processed() -> bool:
            rows = self.fetch_documents(db, seeded.firm.id, ids)
            return len(rows) == len(ids) and all(row.status in ("ready", "failed") for row in rows)

        self.wait("the sample documents to be processed", processed)
        for document in documents:
            details = [f"{document.page_count} page(s)"]
            if document.ocr_used:
                details.append("OCR")
            if document.warnings:
                details.append("warnings: " + ", ".join(document.warnings))
            if document.status == "failed":
                details.append(f"error: {document.error_code}")
            self.say(f"  {document.filename}: {document.status} ({'; '.join(details)})")
        if not analysis_service.case_has_ready_content(db, firm_id=seeded.firm.id, case_id=case.id):
            raise SeedError("no sample document produced text; the case cannot be analysed")
        db.commit()
        return documents

    # ------------------------------------------------------------------ AI content (demo provider)
    def seed_ai_content(self, db: Session, seeded: SeededFirm, case: Case) -> None:
        lawyer = seeded.users[LAWYER_A]
        self.say("Sample case: analysis (offline demo provider)")
        for step, instructions, moment in ANALYSIS_PLAN:
            self.timeline.mark(moment)
            run = self.run_analysis(db, seeded.firm, case, lawyer, step, instructions)
            review = (run.result or {}).get("review") or {}
            self.say(
                f"  {step}: {run.status} ({review.get('items_total', 0)} items, "
                f"{review.get('unverified', 0)} unverified)"
            )
        self.say("Sample case: questions")
        for email, question, moment in QUESTIONS:
            self.timeline.mark(moment)
            exchange = self.ask(db, seeded.firm, case, seeded.users[email], question)
            citations = qa_service.citation_count(exchange.answer)
            self.say(f"  {question} ({citations} citation(s))")
        self.say("Sample case: drafts")
        self.timeline.mark(PAYMENT_DEMAND_CREATED)
        demand = self.create_draft(
            db,
            seeded.firm,
            case,
            lawyer,
            PAYMENT_DEMAND["name"],
            PAYMENT_DEMAND_TITLE,
            PAYMENT_DEMAND_INSTRUCTIONS,
        )
        self.say(f"  {demand.title}: v{demand.current_version_no}")
        self.timeline.mark(CLAIM_CREATED)
        claim = self.create_draft(
            db, seeded.firm, case, lawyer, STATEMENT_OF_CLAIM["name"], CLAIM_TITLE, None
        )
        self.timeline.mark(REVISION_REQUESTED)
        self.revise_draft(db, seeded.firm, case, claim, lawyer, REVISION_FEEDBACK, REVISION_SECTIONS)
        self.timeline.mark(MANUAL_EDIT_DONE)
        self.edit_draft(db, case, claim, seeded.users[ADMIN_A])
        self.say(f"  {claim.title}: v1 (AI), v2 (AI revision), v3 (manual edit)")

    def seed_ai_content_in(self, db: Session, seeded: SeededFirm, case: Case) -> None:
        """The Indian sample case with the offline demo provider: analysis, questions, the s.138 complaint in
        English (v1 AI, v2 AI revision, v3 manual edit) and in Marathi (v1)."""
        advocate = seeded.users[ADVOCATE_C]
        self.say("Sample case: analysis (offline demo provider)")
        for step, instructions, moment in IN_ANALYSIS_PLAN:
            self.timeline.mark(moment)
            run = self.run_analysis(db, seeded.firm, case, advocate, step, instructions)
            review = (run.result or {}).get("review") or {}
            self.say(
                f"  {step}: {run.status} ({review.get('items_total', 0)} items, "
                f"{review.get('unverified', 0)} unverified)"
            )
        self.say("Sample case: questions")
        for email, question, moment in IN_QUESTIONS:
            self.timeline.mark(moment)
            exchange = self.ask(db, seeded.firm, case, seeded.users[email], question)
            citations = qa_service.citation_count(exchange.answer)
            self.say(f"  {question} ({citations} citation(s))")
        self.say("Sample case: drafts")
        self.timeline.mark(COMPLAINT_CREATED)
        complaint = self.create_draft(
            db, seeded.firm, case, advocate, COMPLAINT_TEMPLATE_EN, COMPLAINT_TITLE, COMPLAINT_INSTRUCTIONS
        )
        self.timeline.mark(COMPLAINT_REVISED)
        self.revise_draft(
            db, seeded.firm, case, complaint, advocate, COMPLAINT_FEEDBACK, COMPLAINT_REVISION_SECTIONS
        )
        self.timeline.mark(COMPLAINT_EDITED)
        self.edit_draft(
            db,
            case,
            complaint,
            seeded.users[ADMIN_C],
            section_key=COMPLAINT_EDIT_SECTION,
            marker=COMPLAINT_EDIT_MARKER,
            replacement=COMPLAINT_EDIT_TEXT,
        )
        self.say(f"  {complaint.title}: v1 (AI), v2 (AI revision), v3 (manual edit)")
        self.timeline.mark(COMPLAINT_MR_CREATED)
        marathi = self.create_draft(
            db, seeded.firm, case, advocate, COMPLAINT_TEMPLATE_MR, COMPLAINT_MR_TITLE, None
        )
        self.say(f"  {marathi.title}: v{marathi.current_version_no}")

    def run_analysis(
        self, db: Session, firm: Firm, case: Case, actor: User, step: str, instructions: str | None
    ) -> AnalysisRun:
        body = AnalysisRequest.model_validate({"step": step, "instructions": instructions})
        check_budget(db, firm)
        if not analysis_service.case_has_ready_content(db, firm_id=firm.id, case_id=case.id):
            raise SeedError("the case has no processed documents to analyse")
        if analysis_service.find_active_run(db, firm_id=firm.id, case_id=case.id, step=body.step) is not None:
            raise SeedError(f"an analysis of step {body.step} is already queued or running")
        run = analysis_service.create_analysis_run(
            db, case=case, actor=actor, step=body.step, instructions=body.instructions
        )
        audit.record(
            db,
            action="analysis.requested",
            actor=actor,
            firm_id=firm.id,
            target_type="analysis_run",
            target_id=run.id,
            case_id=case.id,
            details={"step": body.step, "instructions_length": len(body.instructions or "")},
        )
        db.commit()

        def finished() -> bool:
            current = self.fetch(db, AnalysisRun, firm.id, run.id)
            if current.status == "failed":
                raise SeedError(f"analysis step {step} failed ({current.error_code})")
            return current.status == "succeeded"

        self.wait(f"analysis step {step}", finished)
        return run

    def ask(self, db: Session, firm: Firm, case: Case, actor: User, question: str) -> QAExchange:
        body = QARequest(question=question)
        check_budget(db, firm)
        if not analysis_service.case_has_ready_content(db, firm_id=firm.id, case_id=case.id):
            raise SeedError("the case has no processed documents to answer from")
        exchange = qa_service.ask_question(
            db, case=case, actor=actor, question=body.question, settings=self.settings
        )
        audit.record(
            db,
            action="qa.asked",
            actor=actor,
            firm_id=firm.id,
            target_type="qa_exchange",
            target_id=exchange.id,
            case_id=case.id,
            details={
                "question_length": len(body.question),
                "citations": qa_service.citation_count(exchange.answer),
                "has_uncited_content": exchange.has_uncited_content,
            },
        )
        db.commit()
        return exchange

    def create_draft(
        self,
        db: Session,
        firm: Firm,
        case: Case,
        actor: User,
        template_name: str,
        title: str,
        instructions: str | None,
    ) -> Draft:
        template = db.scalar(
            select(Template).where(
                Template.firm_id == firm.id, Template.name == template_name, Template.is_active.is_(True)
            )
        )
        if template is None or not template_service.template_sections(template):
            raise SeedError(f"template {template_name!r} not found")
        body = DraftCreate(template_id=template.id, title=title, instructions=instructions)
        check_budget(db, firm)
        drafting.ensure_documents_ready(db, firm.id, case.id)
        draft = drafting.create_draft(
            db,
            firm_id=firm.id,
            case=case,
            template=template,
            user_id=actor.id,
            title=body.title,
            instructions=body.instructions,
        )
        audit.record(
            db,
            action="draft.created",
            actor=actor,
            firm_id=firm.id,
            target_type="draft",
            target_id=draft.id,
            case_id=case.id,
            details={
                "template_id": str(template.id),
                "template_version": template.version,
                "has_instructions": bool(body.instructions),
            },
        )
        db.commit()
        self.wait_for_version(db, firm, draft, 1)
        return draft

    def revise_draft(
        self,
        db: Session,
        firm: Firm,
        case: Case,
        draft: Draft,
        actor: User,
        feedback: str,
        section_keys: Sequence[str],
    ) -> None:
        body = DraftRevise(feedback=feedback, section_keys=list(section_keys))
        check_budget(db, firm)
        drafting.ensure_not_running(draft)
        drafting.ensure_documents_ready(db, firm.id, case.id)
        base_version_no = draft.current_version_no
        targets = drafting.request_revision(
            db, draft=draft, user_id=actor.id, feedback=body.feedback, section_keys=body.section_keys
        )
        audit.record(
            db,
            action="draft.revised",
            actor=actor,
            firm_id=firm.id,
            target_type="draft",
            target_id=draft.id,
            case_id=case.id,
            details={
                "base_version_no": base_version_no,
                "section_keys": targets,
                "feedback_length": len(body.feedback),
            },
        )
        db.commit()
        self.wait_for_version(db, firm, draft, base_version_no + 1)

    def edit_draft(
        self,
        db: Session,
        case: Case,
        draft: Draft,
        actor: User,
        *,
        section_key: str = MANUAL_EDIT_SECTION,
        marker: str = MANUAL_EDIT_MARKER,
        replacement: str = MANUAL_EDIT_TEXT,
    ) -> DraftVersion:
        """The lawyer fills in a missing-data placeholder (``[[HIÁNYZÓ: …]]`` / ``[[MISSING: …]]``) whose text
        contains ``marker`` in the section ``section_key`` and marks the paragraph as reviewed (a
        ``manual_edit`` version). The Hungarian demo fills in the fee-payment exhibit of ``mellekletek``."""
        version = drafting.get_version(db, draft, draft.current_version_no)
        if version is None:
            raise SeedError("the draft has no current version to edit")
        sections = [s for s in (version.content or {}).get("sections", []) if isinstance(s, dict)]
        section = next((s for s in sections if s.get("key") == section_key), None)
        paragraphs = [p for p in (section or {}).get("paragraphs", []) if isinstance(p, dict)]

        def fill(match: re.Match[str]) -> str:
            return replacement if marker in match.group("what").casefold() else match.group(0)

        edited: tuple[dict[str, Any], str] | None = None
        for paragraph in paragraphs:
            original = str(paragraph.get("text", ""))
            text = MISSING_MARKER_RE.sub(fill, original)
            if text != original:
                edited = (paragraph, text)
                break
        if edited is None:
            raise SeedError(f"the draft's {section_key!r} section has no {marker!r} placeholder to fill in")
        paragraph, text = edited
        body = DraftVersionCreate.model_validate(
            {
                "base_version_no": draft.current_version_no,
                "sections": [
                    {
                        "key": section_key,
                        "paragraphs": [{"id": paragraph["id"], "text": text, "needs_review": False}],
                    }
                ],
            }
        )
        result = drafting.apply_manual_edit(db, draft=draft, user_id=actor.id, body=body)
        audit.record(
            db,
            action="draft.edited",
            actor=actor,
            firm_id=draft.firm_id,
            target_type="draft",
            target_id=draft.id,
            case_id=case.id,
            details={
                "base_version_no": body.base_version_no,
                "version_no": result.version.version_no,
                "paragraphs_changed": result.changed,
                "paragraphs_removed": result.removed,
            },
        )
        db.commit()
        return result.version

    def wait_for_version(self, db: Session, firm: Firm, draft: Draft, version_no: int) -> None:
        def ready() -> bool:
            current = self.fetch(db, Draft, firm.id, draft.id)
            if current.generation_state == "failed":
                raise SeedError(f'draft "{current.title}" failed ({current.generation_error_code})')
            return current.generation_state == "idle" and current.current_version_no >= version_no

        self.wait(f'draft "{draft.title}" version {version_no}', ready)

    # ------------------------------------------------------------------ illustrative history (not production)
    def seed_illustrative_usage(
        self,
        db: Session,
        seeded: SeededFirm,
        case: Case,
        *,
        users: Sequence[str] = (LAWYER_A, LAWYER_A, ADMIN_A),
        days: int = ILLUSTRATIVE_DAYS,
        random_seed: int = ILLUSTRATIVE_RANDOM_SEED,
    ) -> None:
        """AI usage rows for the last ``days`` working days, with the token counts and the cost
        (``ai.pricing``) a Claude model could have had. The model column says ``(illustrative)``; no API call
        is made."""
        rng = random.Random(random_seed)  # noqa: S311 - deterministic demo figures, not security
        actors = tuple(seeded.users[email] for email in users)
        total = Decimal(0)
        rows = 0
        for day in range(days, 0, -1):
            moment = self.timeline.at((day, 7, 30)) + timedelta(minutes=rng.randint(0, 60))
            purposes = ["qa"] * rng.randint(4, 8)
            if rng.random() < 0.9:
                steps = ("analysis.facts", "analysis.issues", "analysis.evidence")
                purposes += [rng.choice(steps) for _ in range(rng.randint(1, 3))]
            if rng.random() < 0.5:
                purposes += ["draft.generate"] * rng.randint(7, 10)
            if rng.random() < 0.4:
                purposes += ["draft.revise"] * rng.randint(1, 3)
            for purpose in purposes:
                profile = ILLUSTRATIVE_PROFILES["analysis" if purpose.startswith("analysis.") else purpose]
                input_tokens, cache_write, cache_read, output_tokens = (
                    rng.randint(*bounds) for bounds in profile
                )
                usage = LLMUsage(
                    provider="anthropic",
                    model=ILLUSTRATIVE_MODEL,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cache_creation_input_tokens=cache_write,
                    cache_read_input_tokens=cache_read,
                    latency_ms=rng.randint(6_000, 95_000 if purpose.startswith("analysis.") else 30_000),
                    request_id=None,
                    stop_reason="end_turn",
                )
                amount = usage_cost(usage)
                db.add(
                    AIUsage(
                        id=uuid.uuid4(),
                        firm_id=seeded.firm.id,
                        user_id=rng.choice(actors).id,
                        case_id=case.id,
                        purpose=purpose,
                        provider=usage.provider,
                        model=ILLUSTRATIVE_MODEL_LABEL,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        cache_creation_input_tokens=cache_write,
                        cache_read_input_tokens=cache_read,
                        cost_usd=amount,
                        latency_ms=usage.latency_ms,
                        status="ok",
                        created_at=moment,
                    )
                )
                moment += timedelta(minutes=rng.randint(4, 20))
                total += amount
                rows += 1
        db.commit()
        self.say(f"Illustrative AI usage: {rows} rows, USD {total:.2f} in {days} days (no API call)")

    def apply_history(
        self,
        db: Session,
        seeded: SeededFirm,
        spec: FirmSpec,
        *,
        sample_case: Case | None = None,
        sample_touched: Moment = MANUAL_EDIT_DONE,
    ) -> None:
        """Move the firm's seeded rows to the illustrative timeline (audit events keep their real times, and
        the invitation keeps its real expiry), then set the last-change and last-sign-in moments."""
        firm_id = seeded.firm.id
        set_tenant(db, firm_id)
        shift = self.timeline.shift
        firm = db.get(Firm, firm_id)
        if firm is None:
            raise SeedError("the demo firm disappeared")
        firm.created_at = shift(firm.created_at)
        queries: Iterable[tuple[Select[Any], tuple[str, ...]]] = (
            (select(User).where(User.firm_id == firm_id), ("created_at", "password_changed_at")),
            (select(Template).where(Template.firm_id == firm_id), ("created_at", "updated_at")),
            (select(Case).where(Case.firm_id == firm_id), ("created_at", "updated_at")),
            (select(CaseMember).where(CaseMember.firm_id == firm_id), ("created_at",)),
            (select(Document).where(Document.firm_id == firm_id), ("created_at", "processed_at")),
            (
                select(AnalysisRun).where(AnalysisRun.firm_id == firm_id),
                ("created_at", "started_at", "completed_at"),
            ),
            (select(QAExchange).where(QAExchange.firm_id == firm_id), ("created_at",)),
            (select(Hearing).where(Hearing.firm_id == firm_id), ("created_at", "updated_at")),
            (select(Draft).where(Draft.firm_id == firm_id), ("created_at", "updated_at")),
            (select(DraftVersion).where(DraftVersion.firm_id == firm_id), ("created_at",)),
            (
                select(Job).where(Job.firm_id == firm_id),
                ("created_at", "run_after", "locked_at", "finished_at"),
            ),
            # Illustrative usage rows are already dated; only the demo provider's real calls move.
            (
                select(AIUsage).where(AIUsage.firm_id == firm_id, AIUsage.model != ILLUSTRATIVE_MODEL_LABEL),
                ("created_at",),
            ),
        )
        for query, columns in queries:
            for row in db.scalars(query):
                for column in columns:
                    value = getattr(row, column)
                    if value is not None:
                        setattr(row, column, shift(value))
        db.flush()

        touched = {case.reference_no: case.touched for case in spec.cases if case.touched is not None}
        if sample_case is not None:
            touched[sample_case.reference_no or ""] = sample_touched
        for case in db.scalars(select(Case).where(Case.firm_id == firm_id)):
            moment = touched.get(case.reference_no or "")
            if moment is not None:
                case.updated_at = max(self.timeline.at(moment), case.created_at)
        logins = {normalize_email(user.email): user.last_login for user in spec.users}
        for user in db.scalars(select(User).where(User.firm_id == firm_id)):
            login = logins.get(user.email)
            if login is not None:
                user.last_login_at = self.timeline.at(login)
        db.commit()

    # ------------------------------------------------------------------ jobs
    def wait(self, description: str, done: Callable[[], bool]) -> None:
        """Run the demo firms' due jobs inline until ``done()`` (a separate worker may take them instead),
        with a timeout. Jobs of any other firm are never touched."""
        deadline = time.monotonic() + self.timeout_s
        while True:
            jobs.run_pending_jobs(
                self.factory, max_jobs=JOBS_PER_PASS, worker_id=self.worker_id, firm_ids=self.firm_ids
            )
            if done():
                return
            if time.monotonic() >= deadline:
                raise SeedError(
                    f"timed out after {self.timeout_s:.0f} s waiting for {description} "
                    "(check the background jobs in the admin area and the worker log)"
                )
            time.sleep(self.poll_s)

    @staticmethod
    def fetch[M: (AnalysisRun, Document, Draft)](
        db: Session, model: type[M], firm_id: uuid.UUID, row_id: uuid.UUID
    ) -> M:
        """Re-read one row of the firm, then end the read transaction (no idle transaction while waiting)."""
        row = db.scalar(
            select(model)
            .where(model.id == row_id, model.firm_id == firm_id)
            .execution_options(populate_existing=True)
        )
        db.commit()
        if row is None:
            raise SeedError(f"{model.__tablename__} row {row_id} disappeared")
        return row

    @staticmethod
    def fetch_documents(db: Session, firm_id: uuid.UUID, ids: Sequence[uuid.UUID]) -> list[Document]:
        rows = list(
            db.scalars(
                select(Document)
                .where(Document.id.in_(ids), Document.firm_id == firm_id)
                .execution_options(populate_existing=True)
            )
        )
        db.commit()
        return rows

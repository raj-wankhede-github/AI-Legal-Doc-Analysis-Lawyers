"""Fictional demo data: ``python -m verdictum.seed`` (``make seed``; the compose ``seed`` service).

Every person, firm, company and address below is fictional. The seed builds, through the same services,
request schemas and audit events as the API:

* firm **Kovács & Társai Ügyvédi Iroda** (``kovacs-tarsai``, monthly AI budget USD 50.00) with an admin, two
  lawyers and an assistant (``…@kovacs-tarsai.example``) and one pending invitation. One lawyer has two-factor
  sign-in switched on with a random TOTP secret that is stored only encrypted and is never shown, so that
  account is for display only;
* firm **Horváth Legal Kft.** (``horvath-legal``) with an admin and one case without documents, for
  tenant-isolation demos;
* the categories (case types, procedural stages, drafting objectives) and the four default templates of
  :mod:`verdictum.services.template_library` in both firms;
* the sample case of ``samples/manifest.json`` with its five documents (uploaded with
  :func:`~verdictum.services.ingestion.pipeline.accept_upload` and processed by the ``document.ingest`` job)
  plus four metadata-only cases;
* with the offline ``demo`` AI provider only (deterministic, no API cost): the analysis steps facts → issues →
  evidence, three questions with citations, a payment demand draft and a statement of claim draft with an AI
  revision and a manual edit (versions 1-3). With ``--skip-ai``, or when another provider is configured, no
  AI content is generated, so the seed never makes a paid API call.

Outside production, unless ``--no-history`` is given, the demo also gets an illustrative history so that the
screens look like a firm at work rather than data created in one minute: the seeded rows are moved to
deterministic working days of the last seven weeks (the audit log keeps its real times), the users get
plausible last sign-in times, and AI usage rows labelled ``… (illustrative)`` (illustrative Claude token
counts and costs of about USD 20 over three weeks; no API call is made) fill the usage and budget pages.

Background jobs run inline (:func:`verdictum.jobs.run_pending_jobs`, limited to the two demo firms, so the
seed never works on another firm's jobs); a separate worker (compose) may claim them as well, so the seed
always waits for the domain row (document, analysis run, draft) to reach its final state, with a timeout.
Every tenant session is scoped with :func:`verdictum.db.set_tenant` (PostgreSQL RLS).

Safety rules:

* Production is refused unless ``--allow-production`` is passed **and** a password other than the public
  default is supplied (``--password-stdin`` or ``VERDICTUM_SEED_PASSWORD``): the well-known demo password
  never reaches production. The seed treats the environment as production when
  ``VERDICTUM_ENV=production`` and also when ``VERDICTUM_ENV`` is not set at all while the database is not
  SQLite. A production run must also pass the application's own production configuration checks.
* The public demo password is only used when ``VERDICTUM_PUBLIC_URL`` points to this machine (localhost).
* The password must pass the regular password policy. Only the default demo password is ever printed; a
  supplied password, invitation links, MFA secrets and the database URL never are.
* Idempotent: when the demo firm already exists and the previous run completed, the seed changes nothing and
  exits 0; data of an interrupted run is reported (exit 1) instead of being taken for a finished seed. Demo
  e-mail addresses (users and invitations) or the second firm's slug already taken by other data are refused
  before anything is written.
* The sample files are checked against the SHA-256 and size in ``manifest.json`` before the database is
  opened, and the verified bytes are what gets uploaded.

Exit codes: 0 done (or already seeded), 1 the seed failed or found partial data, 2 refused (environment,
configuration, password, samples).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import os
import random
import re
import sys
import time
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock_time
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, TextIO
from urllib.parse import urlsplit

from pydantic import ValidationError
from sqlalchemy import Select, select
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from verdictum import jobs
from verdictum.ai.pricing import cost as usage_cost
from verdictum.ai.provider import LLMUsage
from verdictum.ai.schemas.drafting import MISSING_MARKER_RE
from verdictum.api.deps import AuthContext
from verdictum.cli import SLUG_RE
from verdictum.config import Settings, get_settings
from verdictum.db import create_dev_schema, make_engine, make_session_factory, set_tenant
from verdictum.errors import AppError
from verdictum.logging import configure_logging
from verdictum.models import (
    DEFAULT_LOCALE,
    AIUsage,
    AnalysisRun,
    AuditEvent,
    AuthSession,
    Case,
    CaseMember,
    Document,
    Draft,
    DraftVersion,
    Firm,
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
from verdictum.schemas.qa import QARequest
from verdictum.security import mfa
from verdictum.security.passwords import hash_password, password_policy_violations
from verdictum.services import admin as admin_service
from verdictum.services import analysis as analysis_service
from verdictum.services import audit, drafting
from verdictum.services import cases as case_service
from verdictum.services import qa as qa_service
from verdictum.services import templates as template_service
from verdictum.services.ingestion.pipeline import accept_upload
from verdictum.services.storage import StorageBackend, StorageError, get_storage
from verdictum.services.template_library import PAYMENT_DEMAND, REQUIRED_TAXONOMY, STATEMENT_OF_CLAIM
from verdictum.services.usage import check_budget
from verdictum.timeutils import ensure_utc, utcnow

logger = logging.getLogger("verdictum.seed")

PASSWORD_ENV: Final = "VERDICTUM_SEED_PASSWORD"  # noqa: S105 - the variable name, not a password
SAMPLES_ENV: Final = "VERDICTUM_SAMPLES_DIR"
# Public, documented demo password. Refused in production and for a non-local public URL (resolve_password).
DEFAULT_PASSWORD: Final = "Verdictum-Demo-2026!"  # noqa: S105
LOOPBACK_HOSTS: Final = frozenset({"localhost", "127.0.0.1", "::1"})
COMPLETED_ACTION: Final = "seed.completed"
DEFAULT_TIMEOUT_S: Final = 600.0
MAX_TIMEOUT_S: Final = 86_400.0
POLL_INTERVAL_S: Final = 1.0
JOBS_PER_PASS: Final = 20
MAX_MANIFEST_BYTES: Final = 2 * 1024 * 1024
SAMPLE_NAME_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")
SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_REFUSED: Final = 2


class SeedError(Exception):
    """The seed failed while writing (the message is shown to the operator)."""


class SeedRefused(Exception):
    """The seed refuses to start (environment, password, samples); nothing has been written."""


# =========================================================================== demo data (all fictional)
TAXONOMY: Final[tuple[tuple[str, str, str, str], ...]] = (
    ("case_type", "polgari", "Polgári jog", "Civil law"),
    ("case_type", "munkajog", "Munkajog", "Employment law"),
    ("case_type", "gazdasagi", "Gazdasági jog", "Commercial law"),
    ("case_type", "csaladjog", "Családjog", "Family law"),
    ("case_type", "kozigazgatasi", "Közigazgatási jog", "Administrative law"),
    ("procedural_stage", "peren_kivuli", "Peren kívüli szakasz", "Pre-litigation"),
    ("procedural_stage", "elsofoku", "Elsőfokú eljárás", "First instance"),
    ("procedural_stage", "masodfoku", "Másodfokú eljárás", "Second instance"),
    ("procedural_stage", "vegrehajtas", "Végrehajtás", "Enforcement"),
    ("objective", "fizetesi_felszolitas", "Fizetési felszólítás", "Payment demand"),
    ("objective", "keresetlevel", "Keresetlevél", "Statement of claim"),
    ("objective", "ellenkerelem", "Ellenkérelem", "Statement of defence"),
    ("objective", "fellebbezes", "Fellebbezés", "Appeal"),
    ("objective", "jogi_velemeny", "Jogi vélemény", "Legal opinion"),
)

Moment = tuple[int, int, int]
"""A point of the illustrative history: ``(working days before the seed day, hour UTC, minute)``."""


@dataclass(frozen=True)
class UserSpec:
    email: str
    full_name: str
    role: str
    mfa: bool = False
    """Two-factor sign-in on, with a random TOTP secret stored only encrypted and never shown: the account
    shows an MFA-protected colleague in the user list and cannot be used to sign in."""
    last_login: Moment | None = None
    """Illustrative last sign-in (history only); ``None`` = never, or the real sign-in later."""


@dataclass(frozen=True)
class CaseSpec:
    title: str
    reference_no: str
    case_type: str
    procedural_stage: str
    client_name: str | None
    opposing_party: str | None
    description: str
    created_by: str
    opened: Moment
    """Illustrative creation time (history only)."""
    touched: Moment | None = None
    """Illustrative last change (history only); ``None`` keeps the mapped time of the last real change."""
    members: tuple[tuple[str, str], ...] = ()
    """``(e-mail, case role)`` pairs besides the creator, who becomes the owner."""
    status: str = "open"

    def request(self) -> CaseCreate:
        """The ``POST /api/cases`` body (validated like a request)."""
        return CaseCreate(
            title=self.title,
            reference_no=self.reference_no,
            case_type=self.case_type,
            procedural_stage=self.procedural_stage,
            client_name=self.client_name,
            opposing_party=self.opposing_party,
            description=self.description,
        )


@dataclass(frozen=True)
class FirmSpec:
    name: str
    slug: str
    monthly_ai_budget_usd: Decimal | None
    users: tuple[UserSpec, ...]
    invitations: tuple[tuple[str, str], ...]
    cases: tuple[CaseSpec, ...]
    founded: Moment
    """Illustrative time the firm, its users, categories and templates were set up (history only)."""


ADMIN_A: Final = "admin@kovacs-tarsai.example"
LAWYER_A: Final = "lawyer@kovacs-tarsai.example"
ASSISTANT_A: Final = "assistant@kovacs-tarsai.example"
MFA_LAWYER_A: Final = "toth.marton@kovacs-tarsai.example"
ADMIN_B: Final = "admin@horvath-legal.example"

FIRM_A: Final = FirmSpec(
    name="Kovács & Társai Ügyvédi Iroda",
    slug="kovacs-tarsai",
    monthly_ai_budget_usd=Decimal("50.00"),
    users=(
        UserSpec(ADMIN_A, "Dr. Kovács Anna", "admin"),
        UserSpec(LAWYER_A, "Dr. Szabó Péter", "lawyer", last_login=(1, 14, 20)),
        UserSpec(ASSISTANT_A, "Nagy Eszter", "assistant", last_login=(2, 7, 5)),
        UserSpec(MFA_LAWYER_A, "Dr. Tóth Márton", "lawyer", mfa=True, last_login=(1, 6, 50)),
    ),
    invitations=(("gyakornok@kovacs-tarsai.example", "lawyer"),),
    founded=(34, 7, 40),
    cases=(
        CaseSpec(
            title="Ipari Gépház Kft. kontra Fémszerkezet Zrt. — szavatossági igény (fellebbezés)",
            reference_no="KT/2025/1187",
            case_type="gazdasagi",
            procedural_stage="masodfoku",
            client_name="Ipari Gépház Kft.",
            opposing_party="Fémszerkezet Zrt.",
            description=(
                "Hibás teljesítés miatti árleszállítási igény; az elsőfokú ítélet ellen benyújtott "
                "fellebbezés elbírálása lezárult."
            ),
            created_by=LAWYER_A,
            opened=(32, 8, 15),
            touched=(9, 13, 5),
            members=((ADMIN_A, "editor"),),
            status="closed",
        ),
        CaseSpec(
            title="Napfény Agrár Zrt. — környezetvédelmi bírság bírósági felülvizsgálata",
            reference_no="KT/2026/0367",
            case_type="kozigazgatasi",
            procedural_stage="elsofoku",
            client_name="Napfény Agrár Zrt.",
            opposing_party="Mintavárosi Kormányhivatal",
            description=(
                "Közigazgatási per a hatóság által kiszabott környezetvédelmi bírság ellen; a keresetlevél "
                "határidőben benyújtva, a tárgyalás kitűzésére várunk."
            ),
            created_by=MFA_LAWYER_A,
            opened=(26, 13, 30),
            touched=(7, 11, 25),
            members=((ADMIN_A, "editor"),),
        ),
        CaseSpec(
            title="Zöldfa Logisztika Kft. — munkaviszony munkáltatói felmondásának jogszerűsége",
            reference_no="KT/2026/0388",
            case_type="munkajog",
            procedural_stage="peren_kivuli",
            client_name="Zöldfa Logisztika Kft.",
            opposing_party=None,
            description=(
                "Jogi vélemény a raktárvezető munkaviszonyának munkáltatói felmondással történő "
                "megszüntetéséről: a felmondás indokolása, a felmondási idő és a végkielégítés kérdése."
            ),
            created_by=ADMIN_A,
            opened=(22, 9, 20),
            touched=(2, 14, 10),
            members=((ASSISTANT_A, "editor"),),
        ),
        CaseSpec(
            title="Dunapart Irodaház Kft. kontra Pixelműhely Bt. — bérleti díj behajtása",
            reference_no="KT/2026/0425",
            case_type="polgari",
            procedural_stage="vegrehajtas",
            client_name="Dunapart Irodaház Kft.",
            opposing_party="Pixelműhely Bt.",
            description=(
                "Hat havi elmaradt irodabérleti díj és közös költség behajtása; a jogerős fizetési meghagyás "
                "alapján a végrehajtási eljárás folyamatban van."
            ),
            created_by=LAWYER_A,
            opened=(12, 10, 5),
            touched=(1, 8, 45),
            members=((ASSISTANT_A, "editor"),),
        ),
    ),
)

FIRM_B: Final = FirmSpec(
    name="Horváth Legal Kft.",
    slug="horvath-legal",
    monthly_ai_budget_usd=None,
    users=(UserSpec(ADMIN_B, "Dr. Horváth Gábor", "admin", last_login=(3, 9, 30)),),
    invitations=(),
    founded=(31, 9, 0),
    cases=(
        CaseSpec(
            title="Kisvárosi Pékség Kft. — beszállítói keretszerződés felülvizsgálata",
            reference_no="HL/2026/0007",
            case_type="polgari",
            procedural_stage="peren_kivuli",
            client_name="Kisvárosi Pékség Kft.",
            opposing_party=None,
            description="A liszt beszállítói keretszerződés felmondási és kötbérszabályainak áttekintése.",
            created_by=ADMIN_B,
            opened=(23, 10, 0),
            touched=(4, 15, 10),
        ),
    ),
)

SAMPLE_CASE_CREATOR: Final = LAWYER_A
SAMPLE_CASE_MEMBERS: Final = ((ADMIN_A, "owner"), (ASSISTANT_A, "viewer"))

# Illustrative history of the sample case (moments: days before the seed day, hour and minute UTC).
SAMPLE_CASE_OPENED: Final[Moment] = (18, 8, 40)
SAMPLE_DOCUMENTS_UPLOADED: Final[Moment] = (18, 9, 5)
ANALYSIS_PLAN: Final[tuple[tuple[str, str | None, Moment], ...]] = (
    ("facts", None, (17, 10, 30)),
    ("issues", "Különösen a kötbért és a beszámítást vizsgáld.", (16, 13, 15)),
    ("evidence", None, (16, 14, 2)),
)
QUESTIONS: Final[tuple[tuple[str, str, Moment], ...]] = (
    (LAWYER_A, "Mikor történt a műszaki átadás-átvétel?", (13, 8, 55)),
    (LAWYER_A, "Mekkora a végszámla bruttó összege és mikor volt esedékes?", (11, 11, 20)),
    (ADMIN_A, "Volt írásos megrendelés a pótmunkára?", (8, 15, 40)),
)
PAYMENT_DEMAND_TITLE: Final = "Fizetési felszólítás – Lakóház Beruházó Zrt."
PAYMENT_DEMAND_INSTRUCTIONS: Final = "Hivatkozz a végszámla esedékességére és a késedelmi kamatra."
PAYMENT_DEMAND_CREATED: Final[Moment] = (10, 9, 10)
CLAIM_TITLE: Final = "Keresetlevél – vállalkozói díj megfizetése"
CLAIM_CREATED: Final[Moment] = (6, 10, 25)
REVISION_FEEDBACK: Final = (
    "Egészítsd ki a tényállást a szerződés 7.3. pontjával: csekély jelentőségű hiányok miatt a Megrendelő az "
    "átvételt nem tagadhatja meg."
)
REVISION_SECTIONS: Final = ("tenyek",)
REVISION_REQUESTED: Final[Moment] = (5, 13, 50)
MANUAL_EDIT_SECTION: Final = "mellekletek"
MANUAL_EDIT_MARKER: Final = "illeték"
MANUAL_EDIT_TEXT: Final = "az illeték megfizetését igazoló átutalási bizonylat"
"""The lawyer fills in the fee-payment exhibit (``[[HIÁNYZÓ: az illeték megfizetésének igazolása]]``); the
court marker of the first section stays open, so the current version still shows a flagged paragraph."""
MANUAL_EDIT_DONE: Final[Moment] = (4, 9, 35)

# Illustrative AI usage (history only): what three weeks of Claude use on the sample case could cost.
ILLUSTRATIVE_MODEL: Final = "claude-opus-5-5"
ILLUSTRATIVE_MODEL_LABEL: Final = f"{ILLUSTRATIVE_MODEL} (illustrative)"
ILLUSTRATIVE_DAYS: Final = 15
ILLUSTRATIVE_RANDOM_SEED: Final = 20260412
ILLUSTRATIVE_PROFILES: Final[Mapping[str, tuple[tuple[int, int], ...]]] = {
    # purpose: token ranges of one call (input, cache write, cache read, output)
    "qa": ((2_000, 5_500), (0, 0), (28_000, 62_000), (500, 1_600)),
    "analysis": ((60_000, 95_000), (20_000, 35_000), (0, 0), (5_000, 10_000)),
    "draft.generate": ((6_000, 12_000), (0, 0), (30_000, 52_000), (1_000, 2_600)),
    "draft.revise": ((5_000, 10_000), (0, 0), (30_000, 50_000), (900, 2_200)),
}


def demo_users() -> list[UserSpec]:
    return [user for firm in (FIRM_A, FIRM_B) for user in firm.users]


def demo_emails() -> list[str]:
    """Every address the seed creates: users and invitations."""
    users = [user.email for user in demo_users()]
    return users + [email for firm in (FIRM_A, FIRM_B) for email, _ in firm.invitations]


# =========================================================================== preflight
def production_like(settings: Settings) -> bool:
    """``VERDICTUM_ENV=production``, or no ``VERDICTUM_ENV`` at all with a database that is not SQLite.

    ``config.py`` defaults a missing ``VERDICTUM_ENV`` to development, but a host run pointed at a PostgreSQL
    database may well be pointed at production, so the seed assumes production until told otherwise.
    """
    return settings.is_production or ("env" not in settings.model_fields_set and not settings.is_sqlite)


def resolve_password(
    settings: Settings,
    environ: Mapping[str, str],
    *,
    allow_production: bool,
    supplied: str | None = None,
) -> str:
    """The demo users' password: ``supplied`` (``--password-stdin``), ``VERDICTUM_SEED_PASSWORD`` or, outside
    production and for a localhost public URL only, the public default."""
    configured = supplied if supplied is not None else environ.get(PASSWORD_ENV, "")
    if production_like(settings):
        if not allow_production:
            if settings.is_production:
                reason = (
                    "refusing to load demo data into a production environment (VERDICTUM_ENV=production)."
                )
            else:
                reason = (
                    "VERDICTUM_ENV is not set and the database is not SQLite, so the seed assumes "
                    "production: set VERDICTUM_ENV=development explicitly to seed a local PostgreSQL."
                )
            raise SeedRefused(
                f"{reason} Demo accounts must not exist in production; to seed anyway pass "
                f"--allow-production and a password of your own (--password-stdin or {PASSWORD_ENV})."
            )
        if not configured or configured == DEFAULT_PASSWORD:
            raise SeedRefused(
                f"--allow-production requires a password of your own (--password-stdin or {PASSWORD_ENV}): "
                "the public demo password is never used in production"
            )
        return configured
    password = configured or DEFAULT_PASSWORD
    host = urlsplit(settings.public_url).hostname
    if password == DEFAULT_PASSWORD and host not in LOOPBACK_HOSTS:
        raise SeedRefused(
            "the public demo password is only used with a localhost VERDICTUM_PUBLIC_URL; this stack is "
            f"reachable as {host or 'an unknown host'}, so supply a password of your own (--password-stdin "
            f"or {PASSWORD_ENV})"
        )
    return password


def read_password(stdin: TextIO) -> str:
    """First line of ``stdin`` without its line ending (like ``cli create-admin --password-stdin``)."""
    password = stdin.readline().rstrip("\r\n")
    if not password:
        raise SeedRefused("no password received on standard input (--password-stdin)")
    return password


def check_password(password: str) -> None:
    """The password must pass the regular policy for every demo account (it is never echoed)."""
    problems: set[str] = set()
    for user in demo_users():
        problems.update(password_policy_violations(password, email=normalize_email(user.email)))
    if problems:
        raise SeedRefused(
            f"the demo password is rejected by the password policy: {', '.join(sorted(problems))}"
        )


def check_production_settings(settings: Settings) -> None:
    """A production seed must pass the checks the API refuses to start without (master key, HTTPS, …)."""
    if production_like(settings) and (problems := settings.production_problems()):
        raise SeedRefused("production configuration is invalid: " + "; ".join(problems))


@dataclass(frozen=True)
class SampleFile:
    name: str
    data: bytes


@dataclass(frozen=True)
class SampleSet:
    case: CaseCreate
    files: tuple[SampleFile, ...]


def default_samples_dir(environ: Mapping[str, str]) -> Path:
    configured = environ.get(SAMPLES_ENV, "").strip()
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "samples"


def _manifest_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SeedRefused(f"samples/manifest.json: case.{field_name} is missing")
    return value


def _error_fields(exc: ValidationError) -> str:
    """Field locations and error types of ``exc`` only: never the (possibly secret or document) input."""
    return ", ".join(
        sorted({".".join(str(part) for part in error["loc"]) + ":" + error["type"] for error in exc.errors()})
    )


def load_samples(directory: Path, *, max_file_bytes: int) -> SampleSet:
    """Read ``manifest.json`` and the files of ``upload_order``, verified against the manifest's SHA-256."""
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        raise SeedRefused(f"no manifest.json in the samples directory {directory} (see --samples-dir)")
    if manifest_path.stat().st_size > MAX_MANIFEST_BYTES:
        raise SeedRefused("samples/manifest.json is unexpectedly large")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SeedRefused(f"samples/manifest.json cannot be read: {type(exc).__name__}") from None
    if not isinstance(manifest, dict) or not isinstance(manifest.get("case"), dict):
        raise SeedRefused("samples/manifest.json has no 'case' object")
    info: dict[str, Any] = manifest["case"]
    try:
        case = CaseCreate(
            title=_manifest_text(info.get("title"), "title"),
            reference_no=_manifest_text(info.get("suggested_reference_no"), "suggested_reference_no"),
            case_type=_manifest_text(info.get("suggested_case_type"), "suggested_case_type"),
            procedural_stage=_manifest_text(
                info.get("suggested_procedural_stage"), "suggested_procedural_stage"
            ),
            client_name=_manifest_text(info.get("client_name"), "client_name"),
            opposing_party=_manifest_text(info.get("opposing_party"), "opposing_party"),
            description=_manifest_text(info.get("description_hu"), "description_hu"),
        )
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in error["loc"]) for error in exc.errors()})
        raise SeedRefused(f"samples/manifest.json: invalid case fields: {', '.join(fields)}") from None

    order = manifest.get("upload_order")
    documents = manifest.get("documents")
    if not isinstance(order, list) or not order or not isinstance(documents, list):
        raise SeedRefused("samples/manifest.json has no upload_order / documents")
    expected = {d.get("filename"): d for d in documents if isinstance(d, dict)}
    files: list[SampleFile] = []
    for name in order:
        if not isinstance(name, str) or not SAMPLE_NAME_RE.fullmatch(name) or ".." in name:
            raise SeedRefused(f"samples/manifest.json: invalid file name in upload_order: {name!r}")
        entry = expected.get(name)
        digest = entry.get("sha256") if entry else None
        size = entry.get("size_bytes") if entry else None
        if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest) or not isinstance(size, int):
            raise SeedRefused(f"samples/manifest.json: no sha256/size_bytes for {name}")
        path = directory / name
        if not path.is_file():
            raise SeedRefused(f"sample file missing: {path}")
        if size > max_file_bytes or path.stat().st_size != size:
            raise SeedRefused(f"sample file {name} does not match the size in manifest.json")
        data = path.read_bytes()
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise SeedRefused(f"sample file {name} does not match the SHA-256 in manifest.json")
        files.append(SampleFile(name=name, data=data))
    return SampleSet(case=case, files=tuple(files))


def check_contract() -> None:
    """Internal consistency of the demo data (a broken edit of this module fails here, before any write)."""
    keys = {(kind, key) for kind, key, _, _ in TAXONOMY}
    missing = sorted(f"{kind}:{key}" for kind, key in REQUIRED_TAXONOMY if (kind, key) not in keys)
    if missing:
        raise SeedRefused(f"the seed taxonomy lacks items the default templates need: {', '.join(missing)}")
    for firm in (FIRM_A, FIRM_B):
        if not SLUG_RE.fullmatch(firm.slug):
            raise SeedRefused(f"invalid firm slug {firm.slug!r}")
        emails = {user.email for user in firm.users}
        for case in firm.cases:
            people = [case.created_by, *(email for email, _ in case.members)]
            if any(email not in emails for email in people):
                raise SeedRefused(f"case {case.reference_no} names a user of another firm")
    for email in demo_emails():
        try:
            normalize_email(email)
        except ValueError:
            raise SeedRefused(f"invalid demo e-mail address {email!r}") from None
    if not any(user.role == "admin" and not user.mfa for user in FIRM_A.users):
        raise SeedRefused("the demo firm needs an admin who can sign in without MFA")


def existing_conflicts(db: Session) -> list[str]:
    """Data that would collide with the demo data although the demo firm does not exist."""
    problems: list[str] = []
    if db.scalar(select(Firm.id).where(Firm.slug == FIRM_B.slug)) is not None:
        problems.append(f"firm slug {FIRM_B.slug!r}")
    emails = [normalize_email(email) for email in demo_emails()]
    taken = sorted(db.scalars(select(User.email).where(User.email.in_(emails))))
    problems.extend(f"user {email}" for email in taken)
    return problems


def seed_state(db: Session) -> str:
    """``"absent"``, ``"complete"`` (a previous run finished) or ``"partial"`` (an interrupted run)."""
    firm_id = db.scalar(select(Firm.id).where(Firm.slug == FIRM_A.slug))
    if firm_id is None:
        return "absent"
    set_tenant(db, firm_id)  # audit_events is under RLS
    marker = db.scalar(
        select(AuditEvent.id)
        .where(AuditEvent.firm_id == firm_id, AuditEvent.action == COMPLETED_ACTION)
        .limit(1)
    )
    db.rollback()
    set_tenant(db, None)
    return "complete" if marker is not None else "partial"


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
    samples: SampleSet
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
        """One session per firm, each scoped to its tenant (``seed_firm`` calls ``set_tenant``). The
        completion marker is written last, so an interrupted run is never mistaken for a finished one."""
        with self.factory() as db:
            firm = self.seed_firm(db, FIRM_A)
            case = self.seed_sample_case(db, firm)
            with self.factory() as db_b:
                firm_b = self.seed_firm(db_b, FIRM_B)
            self.say(f"Sample case {case.reference_no}: documents")
            self.upload_samples(db, firm, case)
            if with_ai:
                self.seed_ai_content(db, firm, case)
            if self.history:
                if with_ai:
                    self.seed_illustrative_usage(db, firm, case)
                self.apply_history(db, firm, FIRM_A, sample_case=case if with_ai else None)
                with self.factory() as db_b:
                    self.apply_history(db_b, firm_b, FIRM_B)
            audit.record(
                db,
                action=COMPLETED_ACTION,
                actor=None,
                firm_id=firm.firm.id,
                target_type="firm",
                target_id=firm.firm.id,
                details={"with_ai": with_ai, "history": self.history},
            )
            db.commit()

    # ------------------------------------------------------------------ firms, users, settings
    def seed_firm(self, db: Session, spec: FirmSpec) -> SeededFirm:
        self.say(f'Firm "{spec.name}" ({spec.slug})')
        self.timeline.mark(spec.founded)
        firm = Firm(id=uuid.uuid4(), name=clean_text(spec.name), slug=spec.slug, mfa_required=False)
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

        # Like POST /api/admin/taxonomy: validated, audited and committed per item.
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

        for case_spec in spec.cases:
            self.timeline.mark(case_spec.opened)
            self.create_case(
                db,
                seeded,
                case_spec.request(),
                created_by=case_spec.created_by,
                members=case_spec.members,
                status=case_spec.status,
            )
        return seeded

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
            locale=DEFAULT_LOCALE,  # the demo accounts open in English; Magyar is in the language menu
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
            db, seeded, self.samples.case, created_by=SAMPLE_CASE_CREATOR, members=SAMPLE_CASE_MEMBERS
        )

    # ------------------------------------------------------------------ documents
    def upload_samples(self, db: Session, seeded: SeededFirm, case: Case) -> list[Document]:
        self.timeline.mark(SAMPLE_DOCUMENTS_UPLOADED)
        uploader = seeded.users[SAMPLE_CASE_CREATOR]
        storage = self.storage or get_storage(self.settings)
        documents = [
            accept_upload(
                db,
                case=case,
                actor=uploader,
                source=io.BytesIO(sample.data),
                raw_filename=sample.name,
                settings=self.settings,
                storage=storage,
            )
            for sample in self.samples.files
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

    def edit_draft(self, db: Session, case: Case, draft: Draft, actor: User) -> DraftVersion:
        """The lawyer fills in the fee-payment exhibit's ``[[HIÁNYZÓ: …]]`` placeholder in the ``mellekletek``
        section and marks the paragraph as reviewed (a ``manual_edit`` version)."""
        version = drafting.get_version(db, draft, draft.current_version_no)
        if version is None:
            raise SeedError("the draft has no current version to edit")
        sections = [s for s in (version.content or {}).get("sections", []) if isinstance(s, dict)]
        section = next((s for s in sections if s.get("key") == MANUAL_EDIT_SECTION), None)
        paragraphs = [p for p in (section or {}).get("paragraphs", []) if isinstance(p, dict)]

        def fill(match: re.Match[str]) -> str:
            return (
                MANUAL_EDIT_TEXT if MANUAL_EDIT_MARKER in match.group("what").casefold() else match.group(0)
            )

        edited: tuple[dict[str, Any], str] | None = None
        for paragraph in paragraphs:
            original = str(paragraph.get("text", ""))
            text = MISSING_MARKER_RE.sub(fill, original)
            if text != original:
                edited = (paragraph, text)
                break
        if edited is None:
            raise SeedError(
                f"the draft's {MANUAL_EDIT_SECTION!r} section has no {MANUAL_EDIT_MARKER!r} placeholder to "
                "fill in"
            )
        paragraph, text = edited
        body = DraftVersionCreate.model_validate(
            {
                "base_version_no": draft.current_version_no,
                "sections": [
                    {
                        "key": MANUAL_EDIT_SECTION,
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
    def seed_illustrative_usage(self, db: Session, seeded: SeededFirm, case: Case) -> None:
        """AI usage rows for the last three weeks, with the token counts and the cost (``ai.pricing``) a
        Claude model could have had. The model column says ``(illustrative)``; no API call is made."""
        rng = random.Random(ILLUSTRATIVE_RANDOM_SEED)  # noqa: S311 - deterministic demo figures, not security
        users = (seeded.users[LAWYER_A], seeded.users[LAWYER_A], seeded.users[ADMIN_A])
        total = Decimal(0)
        rows = 0
        for days in range(ILLUSTRATIVE_DAYS, 0, -1):
            moment = self.timeline.at((days, 7, 30)) + timedelta(minutes=rng.randint(0, 60))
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
                        user_id=rng.choice(users).id,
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
        self.say(
            f"Illustrative AI usage: {rows} rows, USD {total:.2f} in {ILLUSTRATIVE_DAYS} days (no API call)"
        )

    def apply_history(
        self, db: Session, seeded: SeededFirm, spec: FirmSpec, *, sample_case: Case | None = None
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
            touched[sample_case.reference_no or ""] = MANUAL_EDIT_DONE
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


# =========================================================================== command line
def _timeout(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a number of seconds") from None
    if not 0 < seconds <= MAX_TIMEOUT_S:
        raise argparse.ArgumentTypeError(f"must be between 0 and {MAX_TIMEOUT_S:.0f} seconds")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m verdictum.seed",
        description=(
            "Load the fictional Verdictum demo data: two firms with users, categories and templates, cases, "
            "the sample case from samples/ with its documents and, with the offline demo AI provider, "
            "analyses, questions and drafts. Does nothing if the demo data is already loaded."
        ),
    )
    parser.add_argument(
        "--samples-dir",
        type=Path,
        default=None,
        help=f"folder with manifest.json and the sample files (default: ${SAMPLES_ENV}, else <repo>/samples)",
    )
    parser.add_argument(
        "--skip-ai",
        action="store_true",
        help="only firms, users, categories, templates, cases and documents (no analyses, questions, drafts)",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="keep the real timestamps and add no illustrative AI usage (always the case in production)",
    )
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help=f"read the demo password from the first line of stdin (takes precedence over {PASSWORD_ENV})",
    )
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="seed a production environment (requires a password of your own; never on real client data)",
    )
    parser.add_argument(
        "--timeout",
        type=_timeout,
        default=DEFAULT_TIMEOUT_S,
        help=f"seconds to wait for each background job (default {DEFAULT_TIMEOUT_S:.0f})",
    )
    return parser


def _log_level(configured: str) -> str:
    """Progress goes to stdout; the JSON log (stderr) shows only warnings and errors unless DEBUG is set."""
    if configured == "DEBUG" or logging.getLevelName(configured) >= logging.WARNING:
        return configured
    return "WARNING"


def _tolerate_unencodable(stream: TextIO) -> None:
    """Hungarian text must not crash the seed on a legacy console code page (e.g. a cp1252 pipe, Windows)."""
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="replace")


def _describe(exc: BaseException) -> str:
    if isinstance(exc, AppError):
        return f"{exc.code}: {exc.message}"
    if isinstance(exc, SQLAlchemyError):
        # The driver's first line only: bound parameters are hidden by the engine and never printed here.
        lines = str(getattr(exc, "orig", None) or exc).strip().splitlines()
        return f"database error ({type(exc).__name__})" + (f": {lines[0][:300]}" if lines else "")
    if isinstance(exc, StorageError):
        return f"storage error ({type(exc).__name__})"
    if isinstance(exc, ValidationError):
        # Locations and error types only: the input may be document-derived draft text.
        return f"invalid data: {_error_fields(exc)}"
    if isinstance(exc, SeedError | OSError):
        return str(exc) or type(exc).__name__
    return f"unexpected {type(exc).__name__} (details in the log)"


PARTIAL_DATA_HINT: Final = (
    "The database now holds partial demo data and the seed will not complete it. Reset the database "
    "(docker compose down -v, or delete the SQLite file) and run the seed again."
)


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    environ: Mapping[str, str] | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    if stdout is None:
        _tolerate_unencodable(sys.stdout)
    if stderr is None:
        _tolerate_unencodable(sys.stderr)
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    env = os.environ if environ is None else environ
    try:
        s = settings or get_settings()
    except ValidationError as exc:  # the settings hide input values; print the field names only
        print(f"error: invalid configuration: {_error_fields(exc)}", file=err)
        return EXIT_REFUSED
    configure_logging(_log_level(s.log_level))

    def say(line: str) -> None:
        print(line, file=out, flush=True)

    production = production_like(s)
    try:
        check_contract()
        supplied = read_password(stdin or sys.stdin) if args.password_stdin else None
        password = resolve_password(s, env, allow_production=args.allow_production, supplied=supplied)
        check_password(password)
        check_production_settings(s)
        samples_dir = args.samples_dir or default_samples_dir(env)
        samples = load_samples(samples_dir, max_file_bytes=s.max_upload_bytes)  # before the database opens
    except SeedRefused as exc:
        print(f"error: {exc}", file=err)
        return EXIT_REFUSED

    dialect = "sqlite" if s.is_sqlite else "postgresql"
    with_ai = not args.skip_ai and s.llm_provider == "demo"
    history = not production and not args.no_history
    if args.skip_ai:
        ai_mode = "skipped (--skip-ai)"
    elif with_ai:
        ai_mode = "offline demo provider"
    else:
        ai_mode = f"skipped (VERDICTUM_LLM_PROVIDER={s.llm_provider})"
    say(f"Verdictum demo seed (environment {s.env}, database {dialect}, AI {ai_mode})")
    if production:
        say("WARNING: seeding a production environment (--allow-production). Never do this on client data.")

    started = time.monotonic()
    try:
        engine = make_engine(s)
    except (ArgumentError, ValueError) as exc:
        print(f"error: invalid configuration: VERDICTUM_DATABASE_URL ({type(exc).__name__})", file=err)
        return EXIT_REFUSED
    seeder: Seeder | None = None
    try:
        create_dev_schema(engine, s)
        factory = make_session_factory(engine)
        with factory() as db:
            state = seed_state(db)
            if state == "complete":
                say(f'The demo data is already loaded (firm "{FIRM_A.slug}" exists); nothing to do.')
                return EXIT_OK
            if state == "partial":
                print(
                    f'error: firm "{FIRM_A.slug}" exists, but the seed that created it did not finish. '
                    + PARTIAL_DATA_HINT,
                    file=err,
                )
                return EXIT_FAILED
            conflicts = existing_conflicts(db)
        if conflicts:
            raise SeedRefused(
                "the database already contains " + ", ".join(conflicts) + " although the demo firm does not "
                "exist; refusing to mix demo data with existing data"
            )
        seeder = Seeder(
            factory=factory,
            settings=s,
            password=password,
            samples=samples,
            say=say,
            timeout_s=args.timeout,
            history=history,
        )
        seeder.run(with_ai=with_ai)
    except SeedRefused as exc:
        print(f"error: {exc}", file=err)
        return EXIT_REFUSED
    except KeyboardInterrupt:
        print("error: the demo seed was interrupted.", file=err)
        if seeder is not None and seeder.wrote:
            print(PARTIAL_DATA_HINT, file=err)
        return EXIT_FAILED
    except Exception as exc:
        expected = (SeedError, AppError, SQLAlchemyError, StorageError, OSError, ValidationError)
        if isinstance(exc, expected):
            logger.error("seed failed", extra={"error_type": type(exc).__name__})
        else:  # a bug: keep the traceback in the (JSON) log
            logger.exception("seed failed unexpectedly", extra={"error_type": type(exc).__name__})
        print(f"error: the demo seed failed: {_describe(exc)}", file=err)
        if seeder is not None and seeder.wrote:
            print(PARTIAL_DATA_HINT, file=err)
        return EXIT_FAILED
    finally:
        engine.dispose()

    if not args.skip_ai and not with_ai:
        say(
            f"AI content skipped: VERDICTUM_LLM_PROVIDER={s.llm_provider}. The seed generates analyses, "
            "questions and drafts only with the offline demo provider, so it never spends API budget."
        )
    say(f"Done in {time.monotonic() - started:.1f} s.")
    say("")
    say("Demo accounts:")
    for user in demo_users():
        if not user.mfa:
            say(f"  {user.email:<34} {user.role:<10} {user.full_name}")
    if password == DEFAULT_PASSWORD and not production:
        say(f"  password (all accounts): {DEFAULT_PASSWORD}")
    else:
        say("  password (all accounts): the password you supplied (not shown)")
    for user in demo_users():
        if user.mfa:
            say(
                f"Also seeded: {user.email} ({user.role}, {user.full_name}) with two-factor sign-in on; its "
                "TOTP secret is stored only encrypted and never shown, so the account is for display only."
            )
    say(f"Sign in at {s.public_url}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())

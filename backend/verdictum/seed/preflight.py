"""Checks that run before anything is written; a failed check raises :class:`SeedRefused` (exit code 2).

The environment (production is refused unless explicitly allowed with a supplied password), the password
(the public demo password only for a localhost public URL, the regular password policy), the sample files
(SHA-256 and size from the manifests), the demo data contract, data that would collide with the demo
data, and the state of each demo set.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, TextIO
from urllib.parse import urlsplit

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum.cli import SLUG_RE
from verdictum.config import Settings
from verdictum.db import set_tenant
from verdictum.languages import UI_LOCALES, is_content_language
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.legal_content.in_templates import IN_TEMPLATES
from verdictum.models import AuditEvent, Firm, User
from verdictum.schemas.cases import CaseCreate
from verdictum.schemas.common import normalize_email
from verdictum.security.passwords import password_policy_violations
from verdictum.seed.data import (
    COMPLAINT_TEMPLATE_EN,
    COMPLAINT_TEMPLATE_MR,
    COMPLETED_ACTION,
    FIRM_A,
    FIRM_B,
    FIRM_C,
    SEED_SETS,
    TAXONOMY,
    FirmSpec,
    demo_emails,
    demo_users,
)
from verdictum.services.template_library import REQUIRED_TAXONOMY

PASSWORD_ENV: Final = "VERDICTUM_SEED_PASSWORD"  # noqa: S105 - the variable name, not a password
SAMPLES_ENV: Final = "VERDICTUM_SAMPLES_DIR"
# Public, documented demo password. Refused in production and for a non-local public URL (resolve_password).
DEFAULT_PASSWORD: Final = "Verdictum-Demo-2026!"  # noqa: S105
LOOPBACK_HOSTS: Final = frozenset({"localhost", "127.0.0.1", "::1"})
MAX_MANIFEST_BYTES: Final = 2 * 1024 * 1024
SAMPLE_NAME_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")
SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")
IN_SAMPLES_SUBDIR: Final = "in"


class SeedRefused(Exception):
    """The seed refuses to start (environment, password, samples); nothing has been written."""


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
    content_language: str | None = None
    """``documents[].content_language`` of the manifest (``None``: the case language)."""


@dataclass(frozen=True)
class SampleSet:
    case: CaseCreate
    files: tuple[SampleFile, ...]


def default_samples_dir(environ: Mapping[str, str]) -> Path:
    configured = environ.get(SAMPLES_ENV, "").strip()
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[3] / "samples"  # <repo>/backend/verdictum/seed/preflight.py


def _manifest_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SeedRefused(f"samples/manifest.json: case.{field_name} is missing")
    return value


def _manifest_language(value: Any, where: str) -> str | None:
    if value is None:
        return None
    if not is_content_language(value):
        raise SeedRefused(f"samples/manifest.json: invalid {where}")
    return value


def _error_fields(exc: ValidationError) -> str:
    """Field locations and error types of ``exc`` only: never the (possibly secret or document) input."""
    return ", ".join(
        sorted({".".join(str(part) for part in error["loc"]) + ":" + error["type"] for error in exc.errors()})
    )


def load_samples(directory: Path, *, max_file_bytes: int) -> SampleSet:
    """Read ``manifest.json`` and the files of ``upload_order``, verified against the manifest's SHA-256.

    The case keys are language-neutral: ``description`` (the Indian manifest) or ``description_hu`` (the
    Hungarian one), and the optional ``case.content_language`` / ``documents[].content_language``.
    """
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
        case_fields: dict[str, Any] = {
            "title": _manifest_text(info.get("title"), "title"),
            "reference_no": _manifest_text(info.get("suggested_reference_no"), "suggested_reference_no"),
            "case_type": _manifest_text(info.get("suggested_case_type"), "suggested_case_type"),
            "procedural_stage": _manifest_text(
                info.get("suggested_procedural_stage"), "suggested_procedural_stage"
            ),
            "client_name": _manifest_text(info.get("client_name"), "client_name"),
            "opposing_party": _manifest_text(info.get("opposing_party"), "opposing_party"),
            "description": _manifest_text(
                info.get("description") or info.get("description_hu"), "description"
            ),
        }
        language = _manifest_language(info.get("content_language"), "case.content_language")
        if language is not None:
            case_fields["content_language"] = language
        case = CaseCreate.model_validate(case_fields)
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
        language = _manifest_language(entry.get("content_language") if entry else None, f"language of {name}")
        files.append(SampleFile(name=name, data=data, content_language=language))
    return SampleSet(case=case, files=tuple(files))


def load_sample_sets(directory: Path, *, only: str, max_file_bytes: int) -> dict[str, SampleSet]:
    """The sample sets to seed: ``hu`` from ``directory`` and ``in`` from ``directory/in``.

    ``only="all"`` loads the Indian set when ``directory/in/manifest.json`` exists and skips it otherwise;
    ``only="hu"`` / ``only="in"`` loads that set and refuses when it is missing.
    """
    sets: dict[str, SampleSet] = {}
    if only in ("all", "hu"):
        sets["hu"] = load_samples(directory, max_file_bytes=max_file_bytes)
    in_directory = directory / IN_SAMPLES_SUBDIR
    if only == "in" or (only == "all" and (in_directory / "manifest.json").is_file()):
        sets["in"] = load_samples(in_directory, max_file_bytes=max_file_bytes)
    return sets


def check_contract() -> None:
    """Internal consistency of the demo data (a broken edit of this module fails here, before any write)."""
    keys = {(kind, key) for kind, key, _, _ in TAXONOMY}
    missing = sorted(f"{kind}:{key}" for kind, key in REQUIRED_TAXONOMY if (kind, key) not in keys)
    if missing:
        raise SeedRefused(f"the seed taxonomy lacks items the default templates need: {', '.join(missing)}")
    in_keys = {(item.kind, item.key) for item in IN_TAXONOMY}
    for case in FIRM_C.cases:
        if {("case_type", case.case_type), ("procedural_stage", case.procedural_stage)} - in_keys:
            raise SeedRefused(f"case {case.reference_no} uses a category the India taxonomy lacks")
    template_names = {spec["name"] for spec in IN_TEMPLATES}
    if {COMPLAINT_TEMPLATE_EN, COMPLAINT_TEMPLATE_MR} - template_names:
        raise SeedRefused("the India starter templates lack the s.138 complaint")
    for firm in (FIRM_A, FIRM_B, FIRM_C):
        if not SLUG_RE.fullmatch(firm.slug):
            raise SeedRefused(f"invalid firm slug {firm.slug!r}")
        emails = {user.email for user in firm.users}
        for case in firm.cases:
            people = [case.created_by, *(email for email, _ in case.members)]
            if any(email not in emails for email in people):
                raise SeedRefused(f"case {case.reference_no} names a user of another firm")
        if any(user.locale not in UI_LOCALES for user in firm.users):
            raise SeedRefused(f"a user of {firm.slug!r} has an unknown interface language")
    for email in demo_emails():
        try:
            normalize_email(email)
        except ValueError:
            raise SeedRefused(f"invalid demo e-mail address {email!r}") from None
    for firm in (FIRM_A, FIRM_C):
        if not any(user.role == "admin" and not user.mfa for user in firm.users):
            raise SeedRefused(f"the demo firm {firm.slug!r} needs an admin who can sign in without MFA")


def existing_conflicts(db: Session, sets: Sequence[str] = SEED_SETS) -> list[str]:
    """Data that would collide with the demo data of ``sets`` although their marker firms do not exist: the
    second Hungarian firm's slug, and the users and invitations of every firm of the sets."""
    problems: list[str] = []
    if "hu" in sets and db.scalar(select(Firm.id).where(Firm.slug == FIRM_B.slug)) is not None:
        problems.append(f"firm slug {FIRM_B.slug!r}")
    emails = [normalize_email(email) for email in demo_emails(sets)]
    taken = sorted(db.scalars(select(User.email).where(User.email.in_(emails))))
    problems.extend(f"user {email}" for email in taken)
    return problems


def seed_state(db: Session, spec: FirmSpec = FIRM_A) -> str:
    """State of the set whose marker firm is ``spec``: ``"absent"``, ``"complete"`` (a previous run finished)
    or ``"partial"`` (an interrupted run)."""
    firm_id = db.scalar(select(Firm.id).where(Firm.slug == spec.slug))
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

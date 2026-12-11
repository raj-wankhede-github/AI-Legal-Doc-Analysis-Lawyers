"""Drafting templates: firm-scoped CRUD, validation and fixed-text placeholder rendering.

Fixed-text placeholders (spec §5) are rendered by **plain, single-pass string replacement from an allowlist**:

* only the names of :data:`ALLOWED_PLACEHOLDERS` are replaced (whitespace inside the braces is tolerated):
  ``{{case.title}}``, ``{{case.reference_no}}``, ``{{case.client_name}}``, ``{{case.opposing_party}}``,
  ``{{today}}`` and ``{{firm.name}}``; the court details of the case (India profile, revision 0007)
  ``{{case.court_name}}``, ``{{case.court_case_number}}``, ``{{case.cnr_number}}``, ``{{case.judge_name}}``,
  ``{{case.filing_date}}`` (a long date in the template language, like ``{{today}}``) and
  ``{{case.opposing_advocate}}``; and the drafting advocate's profile ``{{advocate.name}}``,
  ``{{advocate.designation}}``, ``{{advocate.enrolment_no}}``, ``{{advocate.phone}}``, ``{{advocate.email}}``
  and ``{{advocate.office_address}}`` (2026-12-11, for the DRT templates; the caller passes the profile);
* anything else that looks like a placeholder (``{{7*7}}``, ``{{case.__class__}}``) is left verbatim and
  reported so the paragraph can be flagged; ``{% … %}`` blocks are plain text;
* replacement values are never re-scanned, so a case title containing ``{{firm.name}}`` stays literal;
* there is no template engine, no attribute lookup and no evaluation anywhere.

Dates and missing-value markers follow the template's language (``hu``: ``2026. október 20.`` and
``[[HIÁNYZÓ: …]]``; ``en``/``hi``/``mr``: ``20 October 2026`` and ``[[MISSING: …]]`` with the description in
that language). "Today" is the date in the timezone of the firm's legal profile. An empty case field or
advocate detail becomes such a marker, as for the first six placeholders.

Template language: it must be one of the output languages of the firm's legal profile when it is set or
changed (Hungarian firms: ``hu`` only). A ``PUT`` that keeps the stored language is accepted even when the
profile no longer allows it (after a profile switch), so old templates stay editable. ``is_starter`` marks a
starter template of a legal profile (a lawyer must review it before use).

Removing a template: deactivation (a soft delete) keeps it for the drafts made from it; the permanent
delete (FU-25) removes a template that no draft of the firm refers to and is refused with ``409
template_in_use`` otherwise. The foreign key ``drafts.template_id`` (no ``ON DELETE``) guards the same rule in
the database, also against a draft created at the same moment (a draft that loses that race is refused with
``422 invalid_template``, as for a missing template); of two permanent deletes at the same moment, the second
finds nothing (``404``). A default or starter template deleted this way is installed again by *Install missing
defaults*, which matches templates by name.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from verdictum.errors import AppError, conflict, not_found, validation_failed
from verdictum.languages import (
    MONTH_NAMES,
    ContentLanguage,
    is_content_language,
    missing_marker,
    profile_spec,
)
from verdictum.legal_content import strip_starter_disclaimer
from verdictum.models import Case, Draft, Firm, TaxonomyItem, Template
from verdictum.schemas.templates import MAX_NAME, TemplateIn
from verdictum.services import taxonomy
from verdictum.services.template_library import DEFAULT_TEMPLATES, TemplateSpec
from verdictum.timeutils import utcnow

# The error code of a permanent delete refused because drafts refer to the template.
TEMPLATE_IN_USE = "template_in_use"
# The drafting advocate's details (the keys of the ``advocate`` mapping of placeholder_values()).
ADVOCATE_FIELDS: tuple[str, ...] = ("name", "designation", "enrolment_no", "phone", "email", "office_address")
ALLOWED_PLACEHOLDERS: tuple[str, ...] = (
    "case.title",
    "case.reference_no",
    "case.client_name",
    "case.opposing_party",
    "today",
    "firm.name",
    "case.court_name",
    "case.court_case_number",
    "case.cnr_number",
    "case.judge_name",
    "case.filing_date",
    "case.opposing_advocate",
    *(f"advocate.{field}" for field in ADVOCATE_FIELDS),
)
# A placeholder candidate: ``{{`` + up to 100 characters without braces + ``}}``. Bounded, linear-time.
_PLACEHOLDER_RE = re.compile(r"\{\{([^{}\n]{0,100})\}\}")
# What a missing placeholder value is called inside the marker, per template language. The hi and mr labels
# are machine-written and need native review (verify).
MISSING_VALUE_LABELS: dict[str, dict[str, str]] = {
    "hu": {
        "case.title": "az ügy megnevezése",
        "case.reference_no": "ügyszám",
        "case.client_name": "az ügyfél neve",
        "case.opposing_party": "az ellenérdekű fél neve",
        "firm.name": "az iroda neve",
        "today": "dátum",
        "case.court_name": "a bíróság neve",
        "case.court_case_number": "bírósági ügyszám",
        "case.cnr_number": "CNR-szám",
        "case.judge_name": "a bíró neve",
        "case.filing_date": "a benyújtás napja",
        "case.opposing_advocate": "az ellenérdekű fél jogi képviselőjének neve",
        "advocate.name": "az ügyvéd neve",
        "advocate.designation": "az ügyvéd titulusa",
        "advocate.enrolment_no": "az ügyvéd kamarai nyilvántartási száma",
        "advocate.phone": "az ügyvéd telefonszáma",
        "advocate.email": "az ügyvéd e-mail-címe",
        "advocate.office_address": "az ügyvédi iroda címe",
    },
    "en": {
        "case.title": "case title",
        "case.reference_no": "reference number",
        "case.client_name": "client's name",
        "case.opposing_party": "opposing party's name",
        "firm.name": "firm name",
        "today": "date",
        "case.court_name": "name of the court",
        "case.court_case_number": "court case number",
        "case.cnr_number": "CNR number",
        "case.judge_name": "name of the judge",
        "case.filing_date": "filing date",
        "case.opposing_advocate": "opposing advocate's name",
        "advocate.name": "advocate's name",
        "advocate.designation": "advocate's designation",
        "advocate.enrolment_no": "advocate's enrolment number",
        "advocate.phone": "advocate's phone number",
        "advocate.email": "advocate's e-mail address",
        "advocate.office_address": "advocate's office address",
    },
    "hi": {
        "case.title": "मामले का शीर्षक",
        "case.reference_no": "संदर्भ संख्या",
        "case.client_name": "मुवक्किल का नाम",
        "case.opposing_party": "विरोधी पक्ष का नाम",
        "firm.name": "फर्म का नाम",
        "today": "दिनांक",
        "case.court_name": "न्यायालय का नाम",
        "case.court_case_number": "न्यायालय वाद संख्या",
        "case.cnr_number": "सीएनआर संख्या",
        "case.judge_name": "न्यायाधीश का नाम",
        "case.filing_date": "दाखिल करने की तिथि",
        "case.opposing_advocate": "विरोधी पक्ष के अधिवक्ता का नाम",
        "advocate.name": "अधिवक्ता का नाम",
        "advocate.designation": "अधिवक्ता का पदनाम",
        "advocate.enrolment_no": "अधिवक्ता की नामांकन संख्या",
        "advocate.phone": "अधिवक्ता का फ़ोन नंबर",
        "advocate.email": "अधिवक्ता का ई-मेल पता",
        "advocate.office_address": "अधिवक्ता के कार्यालय का पता",
    },
    "mr": {
        "case.title": "प्रकरणाचे शीर्षक",
        "case.reference_no": "संदर्भ क्रमांक",
        "case.client_name": "अशिलाचे नाव",
        "case.opposing_party": "विरुद्ध पक्षाचे नाव",
        "firm.name": "फर्मचे नाव",
        "today": "दिनांक",
        "case.court_name": "न्यायालयाचे नाव",
        "case.court_case_number": "न्यायालयीन प्रकरण क्रमांक",
        "case.cnr_number": "सीएनआर क्रमांक",
        "case.judge_name": "न्यायाधीशांचे नाव",
        "case.filing_date": "दाखल केल्याचा दिनांक",
        "case.opposing_advocate": "विरुद्ध पक्षाच्या वकिलांचे नाव",
        "advocate.name": "वकिलांचे नाव",
        "advocate.designation": "वकिलांचे पदनाम",
        "advocate.enrolment_no": "वकिलांचा सनद क्रमांक",
        "advocate.phone": "वकिलांचा फोन क्रमांक",
        "advocate.email": "वकिलांचा ई-मेल पत्ता",
        "advocate.office_address": "वकिलांच्या कार्यालयाचा पत्ता",
    },
}
HU_MONTHS = (
    "január",
    "február",
    "március",
    "április",
    "május",
    "június",
    "július",
    "augusztus",
    "szeptember",
    "október",
    "november",
    "december",
)
TAXONOMY_FIELDS: tuple[tuple[str, str], ...] = (
    ("case_type", "case_type"),
    ("procedural_stage", "procedural_stage"),
    ("objective", "objective"),
)


# --------------------------------------------------------------------------- dates
def local_today(profile: str = "hu", *, now: datetime | None = None) -> date:
    """Today's date in the legal calendar of ``profile`` (its timezone), from the application clock.

    ``hu``: Europe/Budapest; ``in``: Asia/Kolkata. ``now`` replaces the clock (for a stored timestamp).
    """
    current = now or utcnow()
    try:
        return current.astimezone(ZoneInfo(profile_spec(profile).timezone)).date()
    except ZoneInfoNotFoundError:  # pragma: no cover - tzdata missing on the host
        return current.date()


def hu_date(value: date) -> str:
    """Hungarian long date: ``2026. október 17.``"""
    return f"{value.year}. {HU_MONTHS[value.month - 1]} {value.day}."


def format_date(value: date, language: str) -> str:
    """Long date in ``language`` with Latin digits.

    ``hu``: ``2026. október 20.``; ``en``: ``20 October 2026``; ``hi``: ``20 अक्टूबर 2026``; ``mr``:
    ``20 ऑक्टोबर 2026``. An unknown language gives the Hungarian form.
    """
    if language == "hu" or not is_content_language(language):
        return hu_date(value)
    return f"{value.day} {MONTH_NAMES[language][value.month - 1]} {value.year}"


# --------------------------------------------------------------------------- placeholders
@dataclass(frozen=True)
class RenderedText:
    text: str
    unknown_placeholders: tuple[str, ...]
    missing_values: tuple[str, ...]


def placeholder_values(
    case: Case,
    firm: Firm,
    *,
    language: str = "hu",
    today: date | None = None,
    advocate: Mapping[str, str | None] | None = None,
) -> dict[str, str | None]:
    """Values of the allowlisted placeholders (``None`` = not set on the case or in the advocate's profile).

    ``{{today}}`` is the firm's local date and ``{{case.filing_date}}`` the case's filing date, both written
    in ``language`` (the template's language). ``advocate`` is the drafting advocate's profile, keyed by
    :data:`ADVOCATE_FIELDS` (``name``, ``designation``, ``enrolment_no``, ``phone``, ``email``,
    ``office_address``); a missing or blank detail, or no profile at all, gives ``None``.
    """

    def opt(value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None

    profile: Mapping[str, str | None] = advocate or {}
    values: dict[str, str | None] = {
        "case.title": opt(case.title),
        "case.reference_no": opt(case.reference_no),
        "case.client_name": opt(case.client_name),
        "case.opposing_party": opt(case.opposing_party),
        "today": format_date(today or local_today(firm.legal_profile), language),
        "firm.name": opt(firm.name),
        "case.court_name": opt(case.court_name),
        "case.court_case_number": opt(case.court_case_number),
        "case.cnr_number": opt(case.cnr_number),
        "case.judge_name": opt(case.judge_name),
        "case.filing_date": format_date(case.filing_date, language) if case.filing_date else None,
        "case.opposing_advocate": opt(case.opposing_advocate),
    }
    for field in ADVOCATE_FIELDS:
        values[f"advocate.{field}"] = opt(profile.get(field))
    return values


def missing_value_label(name: str, language: str = "hu") -> str:
    """What the case field of an allowlisted placeholder is called in ``language``.

    ``case.reference_no`` -> ``ügyszám``, ``reference number``, ``संदर्भ संख्या``: the description in its
    missing-data marker and the name in the review note of the paragraph. Hungarian for an unknown language;
    an unknown name stays as it is.
    """
    return MISSING_VALUE_LABELS.get(language, MISSING_VALUE_LABELS["hu"]).get(name, name)


def render_fixed_text(text: str, values: Mapping[str, str | None], *, language: str = "hu") -> RenderedText:
    """Replace allowlisted ``{{placeholders}}`` in one pass (see module docstring).

    A placeholder whose value is missing (e.g. a case without ``reference_no``) becomes a missing-data marker
    in ``language`` (``[[HIÁNYZÓ: ügyszám]]``, ``[[MISSING: reference number]]``) so the lawyer sees the gap.
    Unknown placeholders stay verbatim.
    """
    unknown: list[str] = []
    missing: list[str] = []

    def replace(match: re.Match[str]) -> str:
        name = match.group(1).strip()
        if name not in ALLOWED_PLACEHOLDERS or name not in values:
            unknown.append(match.group(0))
            return match.group(0)
        value = values[name]
        if value is None:
            missing.append(name)
            return missing_marker(language, missing_value_label(name, language))
        return value

    rendered = _PLACEHOLDER_RE.sub(replace, text)
    return RenderedText(
        text=rendered,
        unknown_placeholders=tuple(dict.fromkeys(unknown)),
        missing_values=tuple(dict.fromkeys(missing)),
    )


def unknown_placeholders(text: str) -> list[str]:
    """Placeholder-looking tokens in ``text`` that are not on the allowlist (for editor warnings/tests)."""
    found = [
        m.group(0) for m in _PLACEHOLDER_RE.finditer(text) if m.group(1).strip() not in ALLOWED_PLACEHOLDERS
    ]
    return list(dict.fromkeys(found))


# --------------------------------------------------------------------------- serialisation
def section_dicts(data: TemplateIn) -> list[dict[str, Any]]:
    return [
        {
            "key": s.key,
            "title": s.title,
            "kind": s.kind,
            "instructions": s.instructions,
            "fixed_text": s.fixed_text,
            "required": s.required,
        }
        for s in data.sections
    ]


def template_sections(template: Template) -> list[dict[str, Any]]:
    """The stored sections, normalised (tolerates rows written by older code or by hand)."""
    result: list[dict[str, Any]] = []
    for raw in template.sections or []:
        if not isinstance(raw, Mapping):
            continue
        kind = raw.get("kind")
        result.append(
            {
                "key": str(raw.get("key", "")),
                "title": str(raw.get("title", "")),
                "kind": kind if kind in ("ai", "fixed") else "ai",
                "instructions": str(raw.get("instructions") or ""),
                "fixed_text": str(raw.get("fixed_text") or ""),
                "required": bool(raw.get("required", True)),
            }
        )
    return result


# --------------------------------------------------------------------------- languages
def default_output_language(firm: Firm) -> ContentLanguage:
    """The language of a new case or template that names none: the firm's default language when its legal
    profile allows it as an output language, otherwise the profile's first output language."""
    spec = profile_spec(firm.legal_profile)
    for code in spec.output_languages:
        if code == firm.default_content_language:
            return code
    return spec.output_languages[0]


def _firm(db: Session, firm_id: uuid.UUID) -> Firm:
    firm = db.get(Firm, firm_id)
    if firm is None:  # templates always belong to an existing firm
        raise not_found()
    return firm


def template_language(db: Session, firm_id: uuid.UUID, data: TemplateIn, *, stored: str | None = None) -> str:
    """The language a create (``stored`` is None) or a replacement stores: the requested one, else the stored
    one (PUT) or the firm's default language (create)."""
    if data.language is not None:
        return data.language
    return stored if stored is not None else default_output_language(_firm(db, firm_id))


# --------------------------------------------------------------------------- validation
def validate_template(
    db: Session,
    firm_id: uuid.UUID,
    data: TemplateIn,
    *,
    stored_language: str | None = None,
    inactive_taxonomy_ok: bool = False,
) -> None:
    """Rules beyond the request schema. Raises 422 with ``details.fields`` (paths like ``sections.2.key``).

    ``stored_language`` is the language of the template a ``PUT`` replaces: keeping it is always allowed.
    Any other language must be an output language of the firm's legal profile (``invalid_language``).
    Taxonomy keys must name active items, or existing ones when ``inactive_taxonomy_ok`` (default templates).
    """
    seen: dict[str, int] = {}
    for index, section in enumerate(data.sections):
        if section.key in seen:
            raise AppError(
                "duplicate_section_key",
                422,
                "Section keys must be unique within a template",
                {"fields": {f"sections.{index}.key": ["duplicate_section_key"]}, "key": section.key},
            )
        seen[section.key] = index

    fields: dict[str, list[str]] = {}
    for index, section in enumerate(data.sections):
        if section.kind == "fixed" and not section.fixed_text:
            fields[f"sections.{index}.fixed_text"] = ["required_for_fixed_section"]
        if section.kind == "ai" and not section.instructions:
            fields[f"sections.{index}.instructions"] = ["required_for_ai_section"]
    language = template_language(db, firm_id, data, stored=stored_language)
    allowed = profile_spec(_firm(db, firm_id).legal_profile).output_languages
    if language != stored_language and language not in allowed:
        fields["language"] = ["invalid_language"]
    if fields:
        raise validation_failed(fields)

    taxonomy_errors: dict[str, list[str]] = {}
    for field, kind in TAXONOMY_FIELDS:
        key = getattr(data, field)
        if key is not None and not taxonomy.is_valid_key(
            db, firm_id, kind, key, active_only=not inactive_taxonomy_ok
        ):
            taxonomy_errors[field] = ["unknown_taxonomy_key"]
    if taxonomy_errors:
        raise AppError(
            "invalid_template",
            422,
            "The template refers to a case type, procedural stage or objective that does not exist",
            {"fields": taxonomy_errors},
        )


# --------------------------------------------------------------------------- CRUD
def list_templates(
    db: Session,
    firm_id: uuid.UUID,
    *,
    case_type: str | None = None,
    procedural_stage: str | None = None,
    objective: str | None = None,
    language: str | None = None,
    include_inactive: bool = False,
) -> list[Template]:
    """Templates of the firm. A taxonomy filter matches templates with that key **or** with no restriction
    (NULL); ``language`` matches exactly."""
    stmt = select(Template).where(Template.firm_id == firm_id)
    if not include_inactive:
        stmt = stmt.where(Template.is_active.is_(True))
    if language:
        stmt = stmt.where(Template.language == language)
    for column, value in (
        (Template.case_type, case_type),
        (Template.procedural_stage, procedural_stage),
        (Template.objective, objective),
    ):
        if value:
            stmt = stmt.where(or_(column == value, column.is_(None)))
    stmt = stmt.order_by(Template.name, Template.created_at, Template.id)
    return list(db.scalars(stmt))


def get_template(db: Session, firm_id: uuid.UUID, template_id: uuid.UUID) -> Template:
    template = db.scalar(select(Template).where(Template.id == template_id, Template.firm_id == firm_id))
    if template is None:
        raise not_found()
    return template


def create_template(
    db: Session,
    firm_id: uuid.UUID,
    data: TemplateIn,
    *,
    created_by_id: uuid.UUID | None,
    inactive_taxonomy_ok: bool = False,
) -> Template:
    """Validate and add a template (flushed, not committed). ``inactive_taxonomy_ok``: see
    :func:`validate_template`."""
    validate_template(db, firm_id, data, inactive_taxonomy_ok=inactive_taxonomy_ok)
    language = template_language(db, firm_id, data)
    now = utcnow()
    template = Template(
        id=uuid.uuid4(),
        firm_id=firm_id,
        name=data.name,
        description=data.description or None,
        case_type=data.case_type,
        procedural_stage=data.procedural_stage,
        objective=data.objective,
        language=language,
        sections=section_dicts(data),
        is_active=data.is_active,
        is_starter=bool(data.is_starter),
        version=1,
        created_by_id=created_by_id,
        created_at=now,
        updated_at=now,
    )
    db.add(template)
    db.flush()
    return template


def replace_template(db: Session, template: Template, data: TemplateIn) -> Template:
    """Full replacement (``PUT``); bumps ``version``. Drafts keep the version they were generated from.

    ``language`` and ``is_starter`` left out (``None``) keep their stored values. Clearing the starter flag
    (*Mark as reviewed*) also drops the starter notice the description starts with: the advocate has reviewed
    the template, so "must be reviewed" no longer holds.
    """
    validate_template(db, template.firm_id, data, stored_language=template.language)
    template.language = template_language(db, template.firm_id, data, stored=template.language)
    description = data.description or ""
    if data.is_starter is False and template.is_starter:
        description = strip_starter_disclaimer(description)
    if data.is_starter is not None:
        template.is_starter = data.is_starter
    template.name = data.name
    template.description = description or None
    template.case_type = data.case_type
    template.procedural_stage = data.procedural_stage
    template.objective = data.objective
    template.sections = section_dicts(data)
    template.is_active = data.is_active
    template.version = (template.version or 0) + 1
    template.updated_at = utcnow()
    db.flush()
    return template


def copy_template(
    db: Session, source: Template, *, name: str | None, created_by_id: uuid.UUID | None
) -> Template:
    """A copy of ``source`` in its firm (flushed, not committed): a new template at version 1, **inactive**
    (not offered for new drafts until an administrator activates it), with the source's description,
    taxonomy filters, language, starter flag and sections; it shares nothing with the source.

    ``name`` is cut to the name limit; without it the copy keeps the source's name. Nothing is validated
    again: the copy holds what the source holds (a taxonomy item deactivated since, or a language another
    legal profile allows, is kept, and the editor shows it as such until the next save).
    """
    now = utcnow()
    template = Template(
        id=uuid.uuid4(),
        firm_id=source.firm_id,
        name=(name or source.name)[:MAX_NAME].rstrip(),
        description=source.description,
        case_type=source.case_type,
        procedural_stage=source.procedural_stage,
        objective=source.objective,
        language=source.language,
        sections=template_sections(source),
        is_active=False,
        is_starter=bool(source.is_starter),
        version=1,
        created_by_id=created_by_id,
        created_at=now,
        updated_at=now,
    )
    db.add(template)
    db.flush()
    return template


def deactivate_template(db: Session, template: Template) -> bool:
    """Soft delete. Returns ``True`` if the template was active before."""
    was_active = bool(template.is_active)
    if was_active:
        template.is_active = False
        template.updated_at = utcnow()
        db.flush()
    return was_active


def template_draft_counts(
    db: Session, firm_id: uuid.UUID, template_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, int]:
    """How many drafts of the firm were made from each of ``template_ids`` (every id is a key, 0 included).

    Counts every draft of the firm, also those in cases the caller is not a member of: the permanent delete
    depends on all of them. One grouped query.
    """
    counts = dict.fromkeys(template_ids, 0)
    if not counts:
        return counts
    rows = db.execute(
        select(Draft.template_id, func.count(Draft.id))
        .where(Draft.firm_id == firm_id, Draft.template_id.in_(list(counts)))
        .group_by(Draft.template_id)
    )
    for template_id, count in rows:
        counts[template_id] = int(count)
    return counts


def template_draft_count(db: Session, firm_id: uuid.UUID, template_id: uuid.UUID) -> int:
    """How many drafts of the firm were made from the template (see :func:`template_draft_counts`)."""
    return template_draft_counts(db, firm_id, [template_id])[template_id]


def template_in_use(draft_count: int) -> AppError:
    """``409 template_in_use``: drafts refer to the template, so it can be deactivated but not deleted."""
    return conflict(
        TEMPLATE_IN_USE,
        "Drafts were made from this template; it can be deactivated but not deleted",
        {"draft_count": draft_count},
    )


def unknown_template() -> AppError:
    """``422 invalid_template``: a new draft names a template the firm does not have (any more)."""
    return AppError(
        "invalid_template", 422, "Unknown template", {"fields": {"template_id": ["unknown_template"]}}
    )


def delete_template(db: Session, template: Template) -> None:
    """Permanent delete of a template that no draft of the firm refers to (executed, not committed).

    Raises ``409 template_in_use`` while a draft refers to it. Should a draft appear between the count and
    the delete, the foreign key ``drafts.template_id`` refuses the delete and the same 409 is raised; the
    transaction is then rolled back (the caller only reports the error). Raises ``404 not_found`` when the
    delete finds no row: a concurrent permanent delete of the same template committed first (on PostgreSQL
    this ``DELETE`` waits for it), so only that request deletes and audits the template.
    """
    firm_id, template_id = template.firm_id, template.id
    in_use = template_draft_count(db, firm_id, template_id)
    if in_use:
        raise template_in_use(in_use)
    try:
        result = db.execute(delete(Template).where(Template.id == template_id, Template.firm_id == firm_id))
    except IntegrityError:
        # The foreign key saw a draft that the count did not (made in the meantime): at least one. No
        # savepoint: on SQLite one that opens the transaction commits when it is released.
        db.rollback()
        raise template_in_use(max(1, template_draft_count(db, firm_id, template_id))) from None
    if getattr(result, "rowcount", 0) != 1:
        raise not_found()


# --------------------------------------------------------------------------- defaults (seed)
def missing_taxonomy(
    db: Session, firm_id: uuid.UUID, specs: Sequence[TemplateSpec] = DEFAULT_TEMPLATES
) -> list[str]:
    """``kind:key`` items referenced by ``specs`` that the firm's taxonomy lacks."""
    wanted: set[tuple[str, str]] = set()
    for spec in specs:
        for kind, key in (
            ("case_type", spec["case_type"]),
            ("procedural_stage", spec["procedural_stage"]),
            ("objective", spec["objective"]),
        ):
            if key is not None:
                wanted.add((kind, key))
    existing = {
        (item.kind, item.key)
        for item in db.scalars(select(TaxonomyItem).where(TaxonomyItem.firm_id == firm_id))
    }
    return sorted(f"{kind}:{key}" for kind, key in wanted - existing)


def install_default_templates(
    db: Session,
    firm_id: uuid.UUID,
    *,
    created_by_id: uuid.UUID | None = None,
    specs: Sequence[TemplateSpec] = DEFAULT_TEMPLATES,
) -> list[Template]:
    """Create the default templates the firm does not have yet (matched by name). Idempotent; caller commits.

    Every spec goes through the same validation as ``POST /api/templates``; a missing taxonomy item raises
    422 ``invalid_template`` (seed the taxonomy first). An item the firm deactivated is accepted: the
    template is installed and the item stays inactive (one deactivated category never blocks the install or
    a legal-profile switch).
    """
    existing = set(db.scalars(select(Template.name).where(Template.firm_id == firm_id)))
    created: list[Template] = []
    for spec in specs:
        if spec["name"] in existing:
            continue
        data = TemplateIn.model_validate(dict(spec))
        created.append(
            create_template(db, firm_id, data, created_by_id=created_by_id, inactive_taxonomy_ok=True)
        )
        existing.add(spec["name"])
    return created


__all__ = [
    "ADVOCATE_FIELDS",
    "ALLOWED_PLACEHOLDERS",
    "HU_MONTHS",
    "TEMPLATE_IN_USE",
    "RenderedText",
    "create_template",
    "deactivate_template",
    "default_output_language",
    "delete_template",
    "format_date",
    "get_template",
    "hu_date",
    "install_default_templates",
    "list_templates",
    "local_today",
    "missing_taxonomy",
    "missing_value_label",
    "placeholder_values",
    "render_fixed_text",
    "replace_template",
    "section_dicts",
    "template_draft_count",
    "template_draft_counts",
    "template_in_use",
    "template_language",
    "template_sections",
    "unknown_placeholders",
    "unknown_template",
    "validate_template",
]

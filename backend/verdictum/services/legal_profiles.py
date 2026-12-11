"""Legal profiles in a firm: the default taxonomy and starter templates a profile installs.

The profiles themselves are a code-side registry (:data:`verdictum.languages.PROFILES`); this module holds
what they install and the one function that installs it:

* ``hu``: :data:`~verdictum.legal_content.hu_taxonomy.HU_TAXONOMY` (14 items) and the four Hungarian default
  templates (:data:`~verdictum.services.template_library.DEFAULT_TEMPLATES`);
* ``in``: :data:`~verdictum.legal_content.in_taxonomy.IN_TAXONOMY` (37 items) and the 25 India starter
  templates of :data:`IN_PROFILE_TEMPLATES`: the nine general ones
  (:data:`~verdictum.legal_content.in_templates.IN_TEMPLATES`) and the sixteen Debts Recovery Tribunal ones
  (:data:`~verdictum.legal_content.in_drt_templates.IN_DRT_TEMPLATES`, 2026-12-11). An India firm created
  earlier gets the DRT items and templates through "Install missing defaults" or ``create-admin
  --install-defaults``.

:func:`install_profile_defaults` is idempotent and non-destructive: taxonomy items are matched by
``(kind, key)`` and templates by name, nothing existing is rewritten or deleted, and it never commits.
Entry points: the CLI (``create-admin --install-defaults``), ``POST /api/admin/settings/install-defaults``,
a profile switch in the admin settings, and the demo seed.

Tenancy: ``taxonomy_items`` and ``templates`` are under FORCE ROW LEVEL SECURITY on PostgreSQL, so the
session's tenant must already be this firm (:func:`verdictum.db.set_tenant`). The function checks that and
raises :class:`TenantNotSetError` otherwise; it never sets the tenant itself, because only the caller knows
that it is authorised to act for the firm.

Concurrency: the firm row is locked first (:func:`verdictum.services.firm_lock.lock_firm`,
``SELECT … FOR UPDATE``; a no-op on SQLite, where writers are serialised anyway), and the firm and its
existing items are read only after that. Two concurrent installs or profile switches therefore run one after
the other, and the second installs nothing.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.db import TENANT_KEY
from verdictum.languages import LegalProfile, profile_spec
from verdictum.legal_content import TaxonomySeed
from verdictum.legal_content.hu_taxonomy import HU_TAXONOMY
from verdictum.legal_content.in_drt_templates import IN_DRT_TEMPLATES
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.legal_content.in_templates import IN_TEMPLATES
from verdictum.models import Firm, User
from verdictum.services import audit, taxonomy
from verdictum.services import templates as template_service
from verdictum.services.firm_lock import lock_firm
from verdictum.services.template_library import DEFAULT_TEMPLATES, TemplateSpec

_TAXONOMY: dict[LegalProfile, tuple[TaxonomySeed, ...]] = {"hu": HU_TAXONOMY, "in": IN_TAXONOMY}
# The India starter templates in install and display order: the general ones, then the DRT pack.
IN_PROFILE_TEMPLATES: tuple[TemplateSpec, ...] = (*IN_TEMPLATES, *IN_DRT_TEMPLATES)
_TEMPLATES: dict[LegalProfile, tuple[TemplateSpec, ...]] = {
    "hu": DEFAULT_TEMPLATES,
    "in": IN_PROFILE_TEMPLATES,
}


class TenantNotSetError(RuntimeError):
    """The session is not scoped to the firm whose rows are about to be written (call ``set_tenant``)."""


@dataclass(frozen=True)
class InstalledDefaults:
    """What an installation added: taxonomy items as ``kind:key`` and template names, in install order."""

    taxonomy_keys: list[str] = field(default_factory=list)
    template_names: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.taxonomy_keys and not self.template_names


def taxonomy_for(profile: str) -> tuple[TaxonomySeed, ...]:
    """Default taxonomy of ``profile`` (an unknown code gives the Hungarian one, like ``profile_spec``)."""
    return _TAXONOMY[profile_spec(profile).code]


def templates_for(profile: str) -> tuple[TemplateSpec, ...]:
    """Default (starter) templates of ``profile``, in the shape of ``POST /api/templates``."""
    return _TEMPLATES[profile_spec(profile).code]


def require_tenant(db: Session, firm: Firm) -> None:
    """Raise :class:`TenantNotSetError` unless ``db`` is scoped to ``firm`` (``set_tenant(db, firm.id)``)."""
    if db.info.get(TENANT_KEY) != str(firm.id):
        raise TenantNotSetError(
            f"the session tenant is not firm {firm.id}; call verdictum.db.set_tenant(db, firm.id) first"
        )


def install_missing_defaults(
    db: Session, firm: Firm, *, created_by_id: uuid.UUID | None = None
) -> InstalledDefaults:
    """Install what the firm's current profile is missing, without an audit event (flushed, not committed).

    For callers that record their own audit event (the profile switch records ``firm.legal_profile_changed``).
    Pending changes of ``firm`` are flushed before the lock, then the firm is re-read under the lock.
    """
    require_tenant(db, firm)
    db.flush()
    lock_firm(db, firm.id)
    db.refresh(firm)
    profile = firm.legal_profile
    items = taxonomy.seed_items(db, firm.id, taxonomy_for(profile))
    created = template_service.install_default_templates(
        db,
        firm.id,
        created_by_id=created_by_id,
        specs=templates_for(profile),
    )
    return InstalledDefaults(
        taxonomy_keys=[f"{item.kind}:{item.key}" for item in items],
        template_names=[template.name for template in created],
    )


def install_profile_defaults(
    db: Session,
    firm: Firm,
    *,
    actor: User | None,
    request: Request | None = None,
    via: str | None = None,
) -> InstalledDefaults:
    """Install the missing default taxonomy and templates of the firm's legal profile (not committed).

    Idempotent and non-destructive (see the module docstring). When anything was installed, the audit event
    ``firm.defaults_installed`` records ``{legal_profile, taxonomy_keys, template_names}`` (plus ``via``,
    e.g. ``"cli"``). Raises :class:`TenantNotSetError` unless the session's tenant is ``firm``.
    """
    installed = install_missing_defaults(db, firm, created_by_id=actor.id if actor is not None else None)
    if not installed.empty:
        details: dict[str, object] = {
            "legal_profile": firm.legal_profile,
            "taxonomy_keys": installed.taxonomy_keys,
            "template_names": installed.template_names,
        }
        if via is not None:
            details["via"] = via
        audit.record(
            db,
            action="firm.defaults_installed",
            actor=actor,
            firm_id=firm.id,
            target_type="firm",
            target_id=firm.id,
            request=request,
            details=details,
        )
    return installed


__all__ = [
    "IN_PROFILE_TEMPLATES",
    "InstalledDefaults",
    "TenantNotSetError",
    "install_missing_defaults",
    "install_profile_defaults",
    "require_tenant",
    "taxonomy_for",
    "templates_for",
]

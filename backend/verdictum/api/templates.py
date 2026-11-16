"""Drafting templates API (spec §5 "Templates & taxonomy admin").

* ``GET /api/templates`` / ``GET /api/templates/{id}`` — every user of the firm (lawyers pick templates when
  creating drafts). ``include_inactive`` is honoured for firm admins only.
* ``POST`` / ``PUT`` / ``DELETE`` — firm admins only (403 ``forbidden`` otherwise). ``PUT`` replaces the
  template and bumps ``version``; ``DELETE`` deactivates (soft delete) so existing drafts keep their template.
  ``POST /api/templates/{id}/copy`` makes an inactive copy at version 1 (audited ``template.created`` with
  ``source_template_id``).
  ``DELETE ?permanent=true`` deletes a template that no draft of the firm refers to (409 ``template_in_use``
  otherwise; audited ``template.deleted``).
* ``draft_count`` (the drafts of the firm made from the template) is filled in for firm admins only, so that
  the editor can offer the permanent delete; other roles get ``null``.
* ``language`` must be an output language of the firm's legal profile when it is set or changed (422
  ``validation_error`` with ``fields.language = ["invalid_language"]``); a ``PUT`` keeping the stored language
  is always accepted. ``?language=`` filters the list.
* Templates of another firm are indistinguishable from missing ones (404 ``not_found``).

Mounted by ``verdictum.main`` with prefix ``/api``.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from verdictum.api.deps import AuthContext, get_auth, get_db, require_firm_role
from verdictum.languages import ContentLanguage
from verdictum.models import Template
from verdictum.schemas.templates import (
    MAX_TAXONOMY_KEY,
    TemplateCopyIn,
    TemplateIn,
    TemplateOut,
    TemplateSectionOut,
)
from verdictum.services import audit
from verdictum.services import templates as service

router = APIRouter(tags=["templates"])


def _audit_details(template: Template, body: TemplateIn) -> dict[str, object]:
    return {
        "version": template.version,
        "sections": len(body.sections),
        "is_active": body.is_active,
        "language": template.language,
        "is_starter": bool(template.is_starter),
    }


def to_out(template: Template, *, draft_count: int | None = None) -> TemplateOut:
    return TemplateOut(
        id=template.id,
        name=template.name,
        description=template.description,
        case_type=template.case_type,
        procedural_stage=template.procedural_stage,
        objective=template.objective,
        language=template.language,
        is_active=template.is_active,
        is_starter=bool(template.is_starter),
        version=template.version,
        sections=[TemplateSectionOut.model_validate(s) for s in service.template_sections(template)],
        updated_at=template.updated_at,
        draft_count=draft_count,
    )


def _admin_draft_count(db: Session, auth: AuthContext, template: Template) -> int | None:
    """The template's ``draft_count`` for a firm admin, ``None`` for anyone else."""
    return service.template_draft_count(db, auth.firm_id, template.id) if auth.is_admin else None


@router.get("/templates", response_model=list[TemplateOut])
def list_templates(
    case_type: str | None = Query(None, max_length=MAX_TAXONOMY_KEY),
    procedural_stage: str | None = Query(None, max_length=MAX_TAXONOMY_KEY),
    objective: str | None = Query(None, max_length=MAX_TAXONOMY_KEY),
    language: ContentLanguage | None = Query(None),
    include_inactive: bool = Query(False),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> list[TemplateOut]:
    """Templates of the caller's firm; a taxonomy filter also matches templates that are not restricted
    (NULL), ``language`` matches exactly."""
    rows = service.list_templates(
        db,
        auth.firm_id,
        case_type=case_type or None,
        procedural_stage=procedural_stage or None,
        objective=objective or None,
        language=language,
        include_inactive=include_inactive and auth.is_admin,
    )
    if not auth.is_admin:
        return [to_out(t) for t in rows]
    counts = service.template_draft_counts(db, auth.firm_id, [t.id for t in rows])
    return [to_out(t, draft_count=counts[t.id]) for t in rows]


@router.get("/templates/{template_id}", response_model=TemplateOut)
def get_template(
    template_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> TemplateOut:
    template = service.get_template(db, auth.firm_id, template_id)
    return to_out(template, draft_count=_admin_draft_count(db, auth, template))


@router.post("/templates", response_model=TemplateOut, status_code=201)
def create_template(
    body: TemplateIn,
    request: Request,
    auth: AuthContext = Depends(require_firm_role("admin")),
    db: Session = Depends(get_db),
) -> TemplateOut:
    template = service.create_template(db, auth.firm_id, body, created_by_id=auth.user_id)
    audit.record(
        db,
        action="template.created",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="template",
        target_id=template.id,
        request=request,
        details=_audit_details(template, body),
    )
    db.commit()
    return to_out(template, draft_count=0)


@router.post("/templates/{template_id}/copy", response_model=TemplateOut, status_code=201)
def copy_template(
    template_id: uuid.UUID,
    request: Request,
    body: TemplateCopyIn | None = None,
    auth: AuthContext = Depends(require_firm_role("admin")),
    db: Session = Depends(get_db),
) -> TemplateOut:
    """Copy a template of the firm: a new, inactive template (version 1) with the same description,
    filters, language, starter flag and sections, named ``name`` (cut to 200 characters) or as the
    original. Audited as ``template.created`` with the source template's id and version."""
    source = service.get_template(db, auth.firm_id, template_id)
    template = service.copy_template(
        db, source, name=body.name if body is not None else None, created_by_id=auth.user_id
    )
    audit.record(
        db,
        action="template.created",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="template",
        target_id=template.id,
        request=request,
        details={
            "version": template.version,
            "sections": len(template.sections),
            "is_active": template.is_active,
            "language": template.language,
            "is_starter": bool(template.is_starter),
            "source_template_id": str(source.id),
            "source_version": source.version,
        },
    )
    db.commit()
    return to_out(template, draft_count=0)


@router.put("/templates/{template_id}", response_model=TemplateOut)
def replace_template(
    template_id: uuid.UUID,
    body: TemplateIn,
    request: Request,
    auth: AuthContext = Depends(require_firm_role("admin")),
    db: Session = Depends(get_db),
) -> TemplateOut:
    template = service.get_template(db, auth.firm_id, template_id)
    service.replace_template(db, template, body)
    audit.record(
        db,
        action="template.updated",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="template",
        target_id=template.id,
        request=request,
        details=_audit_details(template, body),
    )
    db.commit()
    return to_out(template, draft_count=_admin_draft_count(db, auth, template))


@router.delete("/templates/{template_id}", status_code=204)
def deactivate_template(
    template_id: uuid.UUID,
    request: Request,
    permanent: bool = Query(False),
    auth: AuthContext = Depends(require_firm_role("admin")),
    db: Session = Depends(get_db),
) -> Response:
    """Deactivate the template (soft delete, idempotent), or with ``permanent=true`` delete it for good."""
    template = service.get_template(db, auth.firm_id, template_id)
    if permanent:
        details: dict[str, object] = {
            "name": template.name,
            "language": template.language,
            "is_starter": bool(template.is_starter),
            "version": template.version,
        }
        service.delete_template(db, template)
        audit.record(
            db,
            action="template.deleted",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="template",
            target_id=template_id,
            request=request,
            details=details,
        )
        db.commit()
        return Response(status_code=204)
    if service.deactivate_template(db, template):
        audit.record(
            db,
            action="template.updated",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="template",
            target_id=template.id,
            request=request,
            details={"change": "deactivated", "version": template.version},
        )
        db.commit()
    return Response(status_code=204)

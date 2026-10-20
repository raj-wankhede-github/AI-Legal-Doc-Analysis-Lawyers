"""Firm directory, taxonomy and instance metadata (``/api/users/directory``, ``/api/taxonomy``,
``/api/meta``)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum import __version__
from verdictum.api.deps import AuthContext, get_auth, get_db, get_settings
from verdictum.languages import ocr_content_languages
from verdictum.models import User
from verdictum.schemas.common import DirectoryUser, MetaResponse, TaxItem, TaxonomyResponse
from verdictum.services import taxonomy
from verdictum.services.ingestion.ocr import ocr_languages

router = APIRouter(tags=["users"])


@router.get("/users/directory", response_model=list[DirectoryUser])
def directory(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> list[DirectoryUser]:
    """Active users of the caller's firm (for member pickers)."""
    users = db.scalars(
        select(User)
        .where(User.firm_id == auth.firm_id, User.is_active.is_(True))
        .order_by(User.full_name, User.email)
    )
    return [DirectoryUser.model_validate(u) for u in users]


@router.get("/taxonomy", response_model=TaxonomyResponse)
def get_taxonomy(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> TaxonomyResponse:
    groups = taxonomy.grouped(db, auth.firm_id)
    return TaxonomyResponse(
        case_types=[TaxItem.model_validate(i) for i in groups["case_types"]],
        procedural_stages=[TaxItem.model_validate(i) for i in groups["procedural_stages"]],
        objectives=[TaxItem.model_validate(i) for i in groups["objectives"]],
    )


@router.get("/meta", response_model=MetaResponse)
def get_meta(request: Request, _: AuthContext = Depends(get_auth)) -> MetaResponse:
    settings = get_settings(request)
    if settings.llm_provider == "demo":
        model = "demo"
    elif settings.llm_provider == "bedrock":
        model = f"anthropic.{settings.anthropic_model}"
    else:
        model = settings.anthropic_model
    return MetaResponse(
        version=__version__,
        llm_provider=settings.llm_provider,
        model=model,
        demo_mode=settings.llm_provider == "demo",
        ocr_engine=settings.ocr_engine,
        max_upload_mb=settings.max_upload_mb,
        ocr_content_languages=ocr_content_languages(ocr_languages(settings), settings.ocr_engine),
        ocr_vision_fallback=settings.ocr_vision_fallback and settings.llm_provider != "demo",
    )

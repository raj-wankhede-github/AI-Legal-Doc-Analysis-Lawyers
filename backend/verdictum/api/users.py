"""Firm directory, taxonomy and instance metadata (``/api/users/directory``, ``/api/taxonomy``,
``/api/meta``)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum import __version__
from verdictum.api.deps import AuthContext, get_auth, get_db, get_settings
from verdictum.languages import ocr_content_languages
from verdictum.models import TaxonomyItem, User
from verdictum.schemas.common import DirectoryUser, MetaResponse, TaxItem, TaxonomyGroups, TaxonomyResponse
from verdictum.services import taxonomy
from verdictum.services.ingestion.ocr import ocr_languages
from verdictum.services.pdf_export import pdf_export_available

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
    def items(groups: dict[str, list[TaxonomyItem]], name: str) -> list[TaxItem]:
        return [TaxItem.model_validate(i) for i in groups[name]]

    active = taxonomy.grouped(db, auth.firm_id)
    inactive = taxonomy.grouped(db, auth.firm_id, inactive=True)
    return TaxonomyResponse(
        case_types=items(active, "case_types"),
        procedural_stages=items(active, "procedural_stages"),
        objectives=items(active, "objectives"),
        inactive=TaxonomyGroups(
            case_types=items(inactive, "case_types"),
            procedural_stages=items(inactive, "procedural_stages"),
            objectives=items(inactive, "objectives"),
        ),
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
        # The demo provider simulates vision OCR (FU-30), so the deployment switch is reported as it is.
        ocr_vision_fallback=settings.ocr_vision_fallback,
        usd_inr_rate=float(settings.usd_inr_rate),
        email_enabled=settings.mail_enabled,
        pdf_export=pdf_export_available(settings),
    )

"""Guided multi-step analysis of a case (facts → issues → evidence) and its ``analysis.run`` job.

Request side (API): :func:`create_analysis_run` adds an ``AnalysisRun`` (``queued``) and its job in the
caller's transaction, so a job exists iff the run commits.

Job side (:func:`run_analysis_job`), one step per run:

1. status ``running``; the model and effort of the ``analysis`` feature are resolved
   (:func:`verdictum.ai.model_choice.resolve`);
2. select passages within the model's passage budget
   (:func:`verdictum.ai.model_choice.context_token_budget`: ``VERDICTUM_AI_CONTEXT_TOKEN_BUDGET``, at most
   80,000 tokens on Claude Haiku 5.5; focus terms = step terms + lawyer guidance);
3. prompts ``system_legal_analyst`` + the step prompt, rendered with case metadata, lawyer guidance, the
   context note and — for later steps — the latest *succeeded* earlier results as compact JSON in which only
   verified quotes survive (refs are re-mapped onto this request's passages, see :func:`prior_result_view`);
4. ``provider.generate_structured`` with the step's output schema, the firm's legal profile and the output
   cap of the feature (:func:`verdictum.ai.model_choice.max_output_tokens`); the job's lock is refreshed
   before and after the call (:func:`verdictum.jobs.refresh_lock`) and every minute during it
   (:func:`verdictum.jobs.lock_heartbeat`), so a long job is not re-queued as stale;
5. ``ai.verification.annotate`` → ``result``; ``context_info``, model and prompt version are stored;
6. an ``AIUsage`` row is recorded for every provider call, also for failed ones (status error / refusal /
   truncated).

AI errors: :class:`~verdictum.ai.provider.AIRetryableError` → the job is retried with backoff
(:class:`~verdictum.jobs.RetryableJobError`; the run goes back to ``queued``); every other AI error fails the
run with its code (``ai_refused``, ``ai_output_truncated``, ``ai_misconfigured``, ``ai_request_failed``). The
job payload holds the run id only; logs and error messages carry ids and codes, never document text.

Legal profiles (:mod:`verdictum.languages`): a Hungarian-profile firm gets exactly the Hungarian prompts,
focus terms, labels and schema. An India-profile firm gets the ``_in`` prompts (``languages.prompt_id``),
English metadata labels, taxonomy labels in the output language, the India focus terms
(:data:`IN_FOCUS_TERMS`) and ``$output_language`` = the case language (``languages.output_language_for``).
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Final

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum import jobs
from verdictum.ai import model_choice, output_text
from verdictum.ai.context import (
    PassageSelection,
    case_metadata,
    context_note,
    demo_context,
    format_case_metadata,
    render_bundle,
    select_passages,
)
from verdictum.ai.prompts import load_prompt
from verdictum.ai.provider import AIError, AIRetryableError, get_provider
from verdictum.ai.schemas.analysis import EvidenceOutput, FactsOutput, IssuesOutput
from verdictum.ai.verification import annotate
from verdictum.config import Settings, get_settings
from verdictum.languages import (
    OUTPUT_LANGUAGE_NAMES,
    ContentLanguage,
    output_language_for,
    pick_label,
    profile_spec,
    prompt_id,
)
from verdictum.models import AIUsage, AnalysisRun, Case, Chunk, Document, Firm, Job, TaxonomyItem, User
from verdictum.services.usage import record_failure, record_usage
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.services.analysis")

JOB_KIND: Final = "analysis.run"
STEPS: Final = ("facts", "issues", "evidence")
ACTIVE_STATUSES: Final = ("queued", "running")
IN_PROGRESS_WINDOW: Final = timedelta(hours=2)
"""A queued/running run younger than this blocks a new run of the same step (double-click / cost guard)."""

NO_GUIDANCE: Final = output_text.NO_GUIDANCE["hu"]
NO_PRIOR_RESULT: Final = ""
MAX_PRIOR_RESULT_CHARS: Final = 120_000
MAX_ERROR_MESSAGE_CHARS: Final = 500

RUN_ERROR_MESSAGES: Final[dict[str, str]] = {
    "ai_unavailable": "The AI service is temporarily unavailable. Please try again later.",
    "ai_refused": "The AI model declined to process this request.",
    "ai_output_truncated": "The AI output exceeded the maximum length and was discarded.",
    "ai_misconfigured": "The AI provider is not configured correctly.",
    "ai_request_failed": "The AI request failed.",
    "ai_error": "The AI request failed.",
    "no_documents_ready": "The case has no processed documents to analyse.",
    "internal_error": "The analysis failed because of an internal error.",
}


@dataclass(frozen=True)
class StepSpec:
    """Everything that differs between the three analysis steps."""

    step: str
    prompt_id: str
    output_model: type[BaseModel]
    purpose: str
    focus_terms: tuple[str, ...]
    prerequisites: tuple[str, ...]


STEP_SPECS: Final[dict[str, StepSpec]] = {
    "facts": StepSpec(
        step="facts",
        prompt_id="analysis_facts",
        output_model=FactsOutput,
        purpose="analysis.facts",
        focus_terms=("felek", "szerződés", "dátum", "határidő", "összeg", "számla", "díj", "fizetés"),
        prerequisites=(),
    ),
    "issues": StepSpec(
        step="issues",
        prompt_id="analysis_issues",
        output_model=IssuesOutput,
        purpose="analysis.issues",
        focus_terms=(
            "igény",
            "kötelezettség",
            "késedelem",
            "kötbér",
            "beszámítás",
            "hiba",
            "felelősség",
            "vitatja",
        ),
        prerequisites=("facts",),
    ),
    "evidence": StepSpec(
        step="evidence",
        prompt_id="analysis_evidence",
        output_model=EvidenceOutput,
        purpose="analysis.evidence",
        focus_terms=(
            "igazol",
            "bizonyíték",
            "jegyzőkönyv",
            "elismervény",
            "tanú",
            "állítás",
            "vitat",
            "napló",
        ),
        prerequisites=("facts", "issues"),
    ),
}

# Focus terms of the India profile (design A.4): English stems plus Hindi and Marathi words of cheque,
# recovery and evidence matters. Like the Hungarian ones they only matter when the passages do not all fit.
IN_FOCUS_TERMS: Final[dict[str, tuple[str, ...]]] = {
    "facts": (
        "party", "agreement", "invoice", "cheque", "amount", "date", "payment", "notice", "delivery",
        "धनादेश", "चेक", "रक्कम", "राशि", "दिनांक", "पावती",
    ),
    "issues": (
        "liability", "debt", "dishonour", "security", "limitation", "jurisdiction", "defence", "reply",
        "दायित्व", "कर्ज", "सुरक्षा", "जबाबदारी",
    ),
    "evidence": (
        "receipt", "acknowledg", "memo", "ledger", "tracking", "witness", "affidavit", "original",
        "पावती", "प्राप्ति", "साक्षी", "शपथपत्र",
    ),
}  # fmt: skip


# --------------------------------------------------------------------------- queries
def case_has_ready_content(db: Session, *, firm_id: uuid.UUID, case_id: uuid.UUID) -> bool:
    """True if the case has at least one ready document with extracted text (something to cite)."""
    stmt = (
        select(Chunk.id)
        .join(Document, Document.id == Chunk.document_id)
        .where(
            Chunk.case_id == case_id,
            Chunk.firm_id == firm_id,
            Document.case_id == case_id,
            Document.firm_id == firm_id,
            Document.status == "ready",
        )
        .limit(1)
    )
    return db.scalar(stmt) is not None


def find_active_run(db: Session, *, firm_id: uuid.UUID, case_id: uuid.UUID, step: str) -> AnalysisRun | None:
    """A recent queued/running run of ``step`` for the case, if any."""
    return db.scalar(
        select(AnalysisRun)
        .where(
            AnalysisRun.firm_id == firm_id,
            AnalysisRun.case_id == case_id,
            AnalysisRun.step == step,
            AnalysisRun.status.in_(ACTIVE_STATUSES),
            AnalysisRun.created_at >= utcnow() - IN_PROGRESS_WINDOW,
        )
        .order_by(AnalysisRun.created_at.desc())
        .limit(1)
    )


def latest_succeeded_run(
    db: Session, *, firm_id: uuid.UUID, case_id: uuid.UUID, step: str
) -> AnalysisRun | None:
    """The newest succeeded run of ``step`` (drafting may use this too); succeeded runs always have a
    result (a JSON ``null`` is never stored for them)."""
    return db.scalar(
        select(AnalysisRun)
        .where(
            AnalysisRun.firm_id == firm_id,
            AnalysisRun.case_id == case_id,
            AnalysisRun.step == step,
            AnalysisRun.status == "succeeded",
        )
        .order_by(AnalysisRun.completed_at.desc(), AnalysisRun.created_at.desc())
        .limit(1)
    )


def taxonomy_label(
    db: Session, firm_id: uuid.UUID, kind: str, key: str, *, language: str = "hu"
) -> str | None:
    """Label of a taxonomy key in ``language`` (``None`` if unknown).

    ``hu``: the Hungarian label, as always. Other languages: ``languages.pick_label`` (``language`` → en →
    hu).
    """
    if language == "hu":
        return db.scalar(
            select(TaxonomyItem.label_hu).where(
                TaxonomyItem.firm_id == firm_id, TaxonomyItem.kind == kind, TaxonomyItem.key == key
            )
        )
    item = db.scalar(
        select(TaxonomyItem).where(
            TaxonomyItem.firm_id == firm_id, TaxonomyItem.kind == kind, TaxonomyItem.key == key
        )
    )
    return pick_label(item.as_dict(), language) if item is not None else None


def case_prompt_metadata(db: Session, case: Case, *, language: str = "hu") -> dict[str, str]:
    """:func:`verdictum.ai.context.case_metadata` with the firm's taxonomy labels in ``language`` (the
    output language; Hungarian for Hungarian-profile firms)."""
    return case_metadata(
        case,
        case_type_label=taxonomy_label(db, case.firm_id, "case_type", case.case_type, language=language),
        procedural_stage_label=taxonomy_label(
            db, case.firm_id, "procedural_stage", case.procedural_stage, language=language
        ),
    )


@dataclass(frozen=True)
class LanguageContext:
    """The legal profile of the case's firm and the language the AI writes in for the case."""

    legal_profile: str
    output_language: ContentLanguage

    @property
    def metadata_labels(self) -> output_text.MetadataLabels:
        """Language of the case metadata labels and the fixed prompt fill-ins (English for India)."""
        return profile_spec(self.legal_profile).metadata_labels

    @property
    def output_language_name(self) -> str:
        """The value of the ``$output_language`` placeholder of the profile's prompts."""
        return OUTPUT_LANGUAGE_NAMES[self.output_language]

    def prompt_id(self, base: str) -> str:
        return prompt_id(base, self.legal_profile)

    def demo_extras(self) -> dict[str, str]:
        """The keys every :class:`~verdictum.ai.provider.DemoContext` carries (design Appendix C)."""
        return {"legal_profile": self.legal_profile, "output_language": self.output_language}


def firm_legal_profile(db: Session, firm_id: uuid.UUID) -> str:
    """The firm's legal profile code (``hu`` when the firm cannot be loaded)."""
    firm = db.get(Firm, firm_id)
    return profile_spec(firm.legal_profile if firm is not None else None).code


def language_context(db: Session, case: Case) -> LanguageContext:
    """Profile and output language for analysis and Q&A of ``case`` (the case language, design D3)."""
    profile = firm_legal_profile(db, case.firm_id)
    return LanguageContext(
        legal_profile=profile,
        output_language=output_language_for(profile, case_language=case.content_language),
    )


# --------------------------------------------------------------------------- request side
def create_analysis_run(
    db: Session, *, case: Case, actor: User, step: str, instructions: str | None
) -> AnalysisRun:
    """Add a queued run and its ``analysis.run`` job to ``db`` (the caller audits and commits)."""
    if step not in STEP_SPECS:
        raise ValueError(f"unknown analysis step {step!r}")
    run = AnalysisRun(
        id=uuid.uuid4(),
        firm_id=case.firm_id,
        case_id=case.id,
        step=step,
        status="queued",
        instructions=instructions or None,
        created_by_id=actor.id,
        created_at=utcnow(),
    )
    db.add(run)
    jobs.enqueue(
        db, firm_id=case.firm_id, kind=JOB_KIND, payload={"analysis_id": str(run.id)}, case_id=case.id
    )
    return run


# --------------------------------------------------------------------------- prompt building
def focus_terms_for(step: str, instructions: str | None, *, legal_profile: str = "hu") -> list[str]:
    """The step's focus terms for ``legal_profile`` plus the lawyer's guidance."""
    if profile_spec(legal_profile).code == "in":
        terms = list(IN_FOCUS_TERMS[step])
    else:
        terms = list(STEP_SPECS[step].focus_terms)
    if instructions:
        terms.append(instructions)
    return terms


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=False)


def prior_result_view(result: Mapping[str, Any], chunk_refs: Mapping[str, str]) -> dict[str, Any]:
    """A stored (verified) result reduced to what a later step's prompt may contain.

    * ``review`` and every ``support`` value are dropped;
    * each ``sources`` list keeps only **verified** sources as ``{ref, quote}`` — ``ref`` is re-mapped through
      ``chunk_refs`` (``chunk id -> ref of this request``) so it points at the same passage in the new
      bundle; a verified source whose passage is not part of this request keeps only its quote;
    * database ids, file names, page numbers and scores never reach the prompt.
    """

    def walk(value: Any) -> Any:
        if isinstance(value, Mapping):
            out: dict[str, Any] = {}
            for key, item in value.items():
                if key == "sources" and isinstance(item, list):
                    out["sources"] = [
                        _prior_source(source, chunk_refs) for source in item if _is_verified(source)
                    ]
                elif key == "support" and "sources" in value:
                    continue
                else:
                    out[key] = walk(item)
            return out
        if isinstance(value, list):
            return [walk(item) for item in value]
        return value

    view: dict[str, Any] = walk({k: v for k, v in result.items() if k != "review"})
    return view


def _is_verified(source: Any) -> bool:
    return (
        isinstance(source, Mapping)
        and source.get("verified") is True
        and isinstance(source.get("quote"), str)
    )


def _prior_source(source: Mapping[str, Any], chunk_refs: Mapping[str, str]) -> dict[str, str]:
    ref = chunk_refs.get(str(source.get("chunk_id")))
    quote = str(source["quote"])
    return {"ref": ref, "quote": quote} if ref else {"quote": quote}


def _strip_sources(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _strip_sources(v) for k, v in value.items() if k != "sources"}
    if isinstance(value, list):
        return [_strip_sources(item) for item in value]
    return value


def prior_result_text(view: Mapping[str, Any] | None) -> str:
    """Compact JSON for the prompt; sources are dropped if the result would be unreasonably large."""
    if not view:
        return NO_PRIOR_RESULT
    text = compact_json(view)
    if len(text) > MAX_PRIOR_RESULT_CHARS:
        text = compact_json(_strip_sources(view))[:MAX_PRIOR_RESULT_CHARS]
    return text


@dataclass(frozen=True)
class PreparedStep:
    """Prompt material of one analysis call."""

    selection: PassageSelection
    system: str
    instruction: str
    prompt_ref: str
    metadata: dict[str, str]
    prior_views: dict[str, dict[str, Any] | None]
    languages: LanguageContext = LanguageContext(legal_profile="hu", output_language="hu")


def prepare_step(
    db: Session, *, run: AnalysisRun, case: Case, settings: Settings, budget_tokens: int | None = None
) -> PreparedStep:
    """Prompt material of one analysis call.

    ``budget_tokens`` is the passage budget: the job passes the one of its model
    (``model_choice.context_token_budget``); default ``VERDICTUM_AI_CONTEXT_TOKEN_BUDGET``.
    """
    spec = STEP_SPECS[run.step]
    languages = language_context(db, case)
    selection = select_passages(
        db,
        case.id,
        budget_tokens=budget_tokens or settings.ai_context_token_budget,
        focus_terms=focus_terms_for(run.step, run.instructions, legal_profile=languages.legal_profile),
        firm_id=case.firm_id,
    )
    chunk_refs = {str(p.chunk_id): p.ref for p in selection.passages}
    prior_views: dict[str, dict[str, Any] | None] = {}
    for prerequisite in spec.prerequisites:
        prior = latest_succeeded_run(db, firm_id=case.firm_id, case_id=case.id, step=prerequisite)
        prior_views[prerequisite] = (
            prior_result_view(prior.result, chunk_refs) if prior is not None and prior.result else None
        )
    metadata = case_prompt_metadata(db, case, language=languages.output_language)
    labels = languages.metadata_labels
    values: dict[str, Any] = {
        "case_metadata": format_case_metadata(metadata, labels=labels),
        "lawyer_guidance": run.instructions or output_text.NO_GUIDANCE[labels],
        "context_note": context_note(selection),
    }
    for prerequisite in spec.prerequisites:
        values[f"{prerequisite}_result"] = prior_result_text(prior_views[prerequisite])
    step_prompt = load_prompt(languages.prompt_id(spec.prompt_id))
    if "output_language" in step_prompt.placeholders:  # the _in prompts; the Hungarian ones have none
        values["output_language"] = languages.output_language_name
    return PreparedStep(
        selection=selection,
        system=load_prompt(languages.prompt_id("system_legal_analyst")).text,
        instruction=step_prompt.render(values),
        prompt_ref=step_prompt.ref,
        metadata=metadata,
        prior_views=prior_views,
        languages=languages,
    )


# --------------------------------------------------------------------------- job
def _load_run(db: Session, job: Job) -> AnalysisRun | None:
    raw = job.payload.get("analysis_id") if isinstance(job.payload, Mapping) else None
    try:
        run_id = uuid.UUID(str(raw))
    except ValueError:
        return None
    return db.scalar(select(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.firm_id == job.firm_id))


def _error_code(code: str) -> str:
    return code if code in RUN_ERROR_MESSAGES else "internal_error"


def fail_run(run: AnalysisRun, code: str, *, usage_id: uuid.UUID | None = None) -> None:
    """Mark ``run`` failed with a safe (fixed) English message for ``code``."""
    safe_code = _error_code(code)
    run.status = "failed"
    run.error_code = safe_code
    run.error_message = RUN_ERROR_MESSAGES[safe_code][:MAX_ERROR_MESSAGE_CHARS]
    run.completed_at = utcnow()
    if usage_id is not None:
        run.ai_usage_id = usage_id


def _mark_failed_from_job(db: Session, job: Job, exc: BaseException) -> None:
    """``on_failure`` hook: the job failed permanently (retries exhausted, stale lock, unexpected error)."""
    run = _load_run(db, job)
    if run is None or run.status in ("succeeded", "failed"):
        return
    fail_run(run, jobs.error_code(exc))
    logger.warning(
        "analysis.failed",
        extra={"analysis_id": str(run.id), "case_id": str(run.case_id), "error_code": run.error_code},
    )


@jobs.register_handler(JOB_KIND, on_failure=_mark_failed_from_job)
def run_analysis_job(db: Session, job: Job) -> None:
    """Handler of ``analysis.run {analysis_id}`` (idempotent: a succeeded run is never re-run)."""
    run = _load_run(db, job)
    if run is None:
        logger.warning("analysis.run_missing", extra={"job_id": str(job.id)})
        return
    if run.status == "succeeded":
        return
    case = db.scalar(select(Case).where(Case.id == run.case_id, Case.firm_id == run.firm_id))
    if case is None:
        raise jobs.JobFailure("not_found", "case not found")
    spec = STEP_SPECS.get(run.step)
    if spec is None:
        raise jobs.JobFailure("internal_error", "unknown analysis step")
    settings = get_settings()

    run.status = "running"
    run.started_at = utcnow()
    run.completed_at = None
    run.error_code = None
    run.error_message = None
    db.commit()

    firm = db.get(Firm, case.firm_id)
    choice = model_choice.resolve(settings, firm.ai_model_settings if firm else None, "analysis")
    budget = model_choice.context_token_budget(settings, choice.model)
    log_extra = {"analysis_id": str(run.id), "case_id": str(case.id), "step": run.step}
    logger.info(
        "analysis.context_budget", extra={**log_extra, "model": choice.model, "budget_tokens": budget}
    )
    prepared = prepare_step(db, run=run, case=case, settings=settings, budget_tokens=budget)
    if not prepared.selection.passages:
        fail_run(run, "no_documents_ready")
        db.commit()
        raise jobs.JobFailure("no_documents_ready", RUN_ERROR_MESSAGES["no_documents_ready"])

    usage_kwargs: dict[str, Any] = {
        "firm_id": case.firm_id,
        "user_id": run.created_by_id,
        "case_id": case.id,
        "purpose": spec.purpose,
    }
    provider_name: str = settings.llm_provider
    model_name: str = choice.model
    # The job may already have waited through a long preparation: refresh the lock before the AI call and
    # again after it, so that a job making progress is not re-queued as stale (follow-up FU-6), and keep it
    # fresh during the call itself, which can outlast the stale-lock window (follow-up FU-17).
    jobs.refresh_lock(db, job)
    try:
        provider = get_provider(settings, model=choice.model)
        provider_name, model_name = provider.name, provider.model
        with jobs.lock_heartbeat(db, job):
            result = provider.generate_structured(
                purpose=spec.purpose,
                system=prepared.system,
                bundle=render_bundle(prepared.selection),
                instruction=prepared.instruction,
                output_model=spec.output_model,
                effort=choice.effort,
                max_tokens=model_choice.max_output_tokens(settings, "analysis"),
                demo_hint=demo_context(
                    prepared.selection,
                    case=prepared.metadata,
                    extras={
                        "step": run.step,
                        "lawyer_guidance": run.instructions or "",
                        "truncated": prepared.selection.truncated,
                        **{name: view for name, view in prepared.prior_views.items()},
                        **prepared.languages.demo_extras(),
                    },
                ),
                legal_profile=prepared.languages.legal_profile,
            )
    except AIRetryableError as exc:
        record_failure(db, error=exc, provider=provider_name, model=model_name, **usage_kwargs)
        run.status = "queued"
        db.commit()
        logger.warning("analysis.ai_retryable", extra={**log_extra, "error_code": exc.code})
        raise jobs.RetryableJobError("The AI service is temporarily unavailable", code=exc.code) from exc
    except AIError as exc:
        usage_row = record_failure(db, error=exc, provider=provider_name, model=model_name, **usage_kwargs)
        fail_run(run, exc.code, usage_id=usage_row.id)
        db.commit()
        logger.warning("analysis.ai_failed", extra={**log_extra, "error_code": run.error_code})
        raise jobs.JobFailure(
            run.error_code or "ai_error", RUN_ERROR_MESSAGES[_error_code(exc.code)]
        ) from exc

    jobs.refresh_lock(db, job)
    try:
        annotated = annotate(result.output, prepared.selection.ref_map(), prepared.selection.chunk_texts())
    except Exception as exc:
        # The call was answered (and billed): keep its cost on record even though the output is unusable.
        usage_row = record_usage(
            db, usage=result.usage, status="error", error_code="internal_error", **usage_kwargs
        )
        fail_run(run, "internal_error", usage_id=usage_row.id)
        db.commit()
        logger.error("analysis.verification_failed", extra={**log_extra, "error_type": type(exc).__name__})
        raise jobs.JobFailure("internal_error", RUN_ERROR_MESSAGES["internal_error"]) from None
    usage_row = record_usage(db, usage=result.usage, status="ok", **usage_kwargs)
    run.result = annotated
    run.context_info = prepared.selection.context_info()
    run.model = result.usage.model[:100]
    run.prompt_version = prepared.prompt_ref
    run.ai_usage_id = usage_row.id
    run.status = "succeeded"
    run.completed_at = utcnow()
    run.error_code = None
    run.error_message = None
    db.commit()
    review = annotated.get("review", {})
    logger.info(
        "analysis.succeeded",
        extra={
            **log_extra,
            "passages": len(prepared.selection.passages),
            "truncated": prepared.selection.truncated,
            "items_total": review.get("items_total"),
            "unverified": review.get("unverified"),
        },
    )


def users_by_id(db: Session, *, firm_id: uuid.UUID, user_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, User]:
    """Users of the firm by id (for ``created_by`` references in list responses)."""
    wanted = set(user_ids)
    if not wanted:
        return {}
    rows = db.scalars(select(User).where(User.firm_id == firm_id, User.id.in_(wanted)))
    return {user.id: user for user in rows}


def usage_for(db: Session, *, firm_id: uuid.UUID, usage_id: uuid.UUID | None) -> AIUsage | None:
    if usage_id is None:
        return None
    return db.scalar(select(AIUsage).where(AIUsage.id == usage_id, AIUsage.firm_id == firm_id))


def runs_for_case(
    db: Session, *, firm_id: uuid.UUID, case_id: uuid.UUID, step: str | None, limit: int
) -> Sequence[AnalysisRun]:
    """Runs of a case, newest first (optionally one step only)."""
    stmt = select(AnalysisRun).where(AnalysisRun.firm_id == firm_id, AnalysisRun.case_id == case_id)
    if step is not None:
        stmt = stmt.where(AnalysisRun.step == step)
    return db.scalars(stmt.order_by(AnalysisRun.created_at.desc(), AnalysisRun.id).limit(limit)).all()


__all__ = [
    "ACTIVE_STATUSES",
    "IN_FOCUS_TERMS",
    "JOB_KIND",
    "RUN_ERROR_MESSAGES",
    "STEPS",
    "STEP_SPECS",
    "LanguageContext",
    "PreparedStep",
    "StepSpec",
    "case_has_ready_content",
    "case_prompt_metadata",
    "compact_json",
    "create_analysis_run",
    "fail_run",
    "find_active_run",
    "firm_legal_profile",
    "focus_terms_for",
    "language_context",
    "latest_succeeded_run",
    "prepare_step",
    "prior_result_text",
    "prior_result_view",
    "run_analysis_job",
    "runs_for_case",
    "taxonomy_label",
    "usage_for",
    "users_by_id",
]

"""All ORM models. Importing this package registers every table on ``Base.metadata``."""

from __future__ import annotations

from verdictum.db import Base
from verdictum.models.analysis import ANALYSIS_STATUSES, ANALYSIS_STEPS, AnalysisRun, QAExchange
from verdictum.models.auth import AuthSession, Invitation, RateLimitBucket, Session
from verdictum.models.cases import CASE_ROLES, CASE_STATUSES, COURT_FIELDS, Case, CaseMember, Hearing
from verdictum.models.documents import DOCUMENT_STATUSES, PAGE_METHODS, Chunk, Document, DocumentPage
from verdictum.models.drafting import (
    DRAFT_STATUSES,
    GENERATION_STATES,
    VERSION_SOURCES,
    Draft,
    DraftVersion,
    Template,
)
from verdictum.models.ops import (
    AI_USAGE_STATUSES,
    BUDGET_ALERT_EMAIL_STATUSES,
    BUDGET_ALERT_THRESHOLDS,
    JOB_STATUSES,
    AIUsage,
    AuditEvent,
    FirmBudgetAlert,
    Job,
)
from verdictum.models.tenancy import (
    DEFAULT_LOCALE,
    FIRM_ROLES,
    LOCALES,
    TAXONOMY_KINDS,
    Firm,
    TaxonomyItem,
    User,
)

__all__ = [
    "AI_USAGE_STATUSES",
    "ANALYSIS_STATUSES",
    "ANALYSIS_STEPS",
    "BUDGET_ALERT_EMAIL_STATUSES",
    "BUDGET_ALERT_THRESHOLDS",
    "CASE_ROLES",
    "CASE_STATUSES",
    "COURT_FIELDS",
    "DEFAULT_LOCALE",
    "DOCUMENT_STATUSES",
    "DRAFT_STATUSES",
    "FIRM_ROLES",
    "GENERATION_STATES",
    "JOB_STATUSES",
    "LOCALES",
    "PAGE_METHODS",
    "TAXONOMY_KINDS",
    "VERSION_SOURCES",
    "AIUsage",
    "AnalysisRun",
    "AuditEvent",
    "AuthSession",
    "Base",
    "Case",
    "CaseMember",
    "Chunk",
    "Document",
    "DocumentPage",
    "Draft",
    "DraftVersion",
    "Firm",
    "FirmBudgetAlert",
    "Hearing",
    "Invitation",
    "Job",
    "QAExchange",
    "RateLimitBucket",
    "Session",
    "TaxonomyItem",
    "Template",
    "User",
]

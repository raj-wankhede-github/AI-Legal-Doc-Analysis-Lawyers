"""Firm administration: users, invitations, firm settings, AI usage reporting, audit log, jobs and taxonomy.

Every function is scoped to one firm (the administrator's): objects of other firms behave exactly like missing
ones (404 ``not_found``). Mutations write an audit event in the same transaction and commit.

Notable rules:

* A firm always keeps at least one active administrator (409 ``last_admin``); concurrent admin changes are
  serialized with a row lock on the firm (PostgreSQL).
* Administrators cannot deactivate themselves or reset their own MFA (409 ``cannot_modify_self``); the latter
  would bypass the password + code check of ``/api/auth/mfa/disable``.
* Invitation tokens are 256-bit random values; only their SHA-256 is stored and the link is returned once.
* Usage totals are summed as integer micro-dollars in SQL, so they are exact ``Decimal`` values on SQLite and
  PostgreSQL alike.
* The audit CSV export pages through the log with keyset pagination, one short transaction per batch, so a
  slow download never holds a database transaction open; the AI usage CSV export (one row per AI call of a
  period, amounts in US$) works the same way.
* Switching the firm's legal profile is non-destructive: it installs the new profile's missing taxonomy and
  starter templates, moves a default language the new profile does not allow to the profile default, and for
  a profile whose new firms have vision OCR off (``in``) switches the firm's vision fallback off unless the
  same request sets it. A switch never turns vision on (``firm.legal_profile_changed``).
* The Claude model and effort per AI feature (``firms.ai_model_settings``, :mod:`verdictum.ai.model_choice`)
  are changed by firm administrators only; each feature whose stored choice changes is audited separately as
  ``firm.ai_model_settings_changed`` with the previous and the new model and effort. Batch drafting
  (``firms.ai_batch_drafting``, :mod:`verdictum.ai.batch`) is switched in the same place, only where the
  deployment allows it, and audited as ``firm.ai_batch_drafting_changed``.
* The firm's hearing reminder times (India profile, FU-51): the hours of the evening-before and the morning
  reminder and whether the morning one is sent, within fixed bounds; audited as
  ``firm.hearing_reminders_changed``.
* Taxonomy labels: Hungarian-profile firms need ``label_hu`` and ``label_en``; other profiles need
  ``label_en``, and ``label_hu`` mirrors it. ``label_hi``/``label_mr`` are optional everywhere.

The package re-exports every public name of the former module ``services/admin.py``, so
``from verdictum.services import admin as service`` keeps working. Its modules: :mod:`.users`,
:mod:`.invitations`, :mod:`.settings`, :mod:`.ai_settings`, :mod:`.hearing_reminders`, :mod:`.usage`,
:mod:`.audit`, :mod:`.jobs`, :mod:`.taxonomy` and :mod:`.common` (helpers they share); the firm row lock is
:func:`verdictum.services.firm_lock.lock_firm`. No module imports a name with a leading underscore from
another.
"""

from __future__ import annotations

from verdictum.services.admin.ai_settings import ai_model_settings, update_ai_settings
from verdictum.services.admin.audit import (
    AUDIT_EXPORT_LIMIT,
    AUDIT_EXPORT_WINDOW_S,
    CSV_COLUMNS,
    CSV_FORMULA_PREFIXES,
    EXPORT_BATCH_SIZE,
    EXPORT_MAX_ROWS,
    UTF8_BOM,
    AuditFilters,
    count_audit,
    csv_safe,
    iter_audit_csv,
    list_audit,
    parse_audit_filters,
    record_audit_export,
)
from verdictum.services.admin.common import MAX_REPORT_DATE, MIN_REPORT_DATE, parse_date_param
from verdictum.services.admin.hearing_reminders import (
    hearing_reminder_settings,
    update_hearing_reminder_settings,
)
from verdictum.services.admin.invitations import (
    INVITATION_TTL,
    INVITE_CREATE_LIMIT,
    INVITE_CREATE_WINDOW_S,
    create_invitation,
    list_pending_invitations,
    revoke_invitation,
)
from verdictum.services.admin.jobs import ACTIVE_JOB_STATUSES, job_views, list_jobs, retry_job
from verdictum.services.admin.settings import firm_settings, install_defaults, update_settings
from verdictum.services.admin.taxonomy import (
    TAXONOMY_KEY_RE,
    TAXONOMY_LABEL_MAX,
    create_taxonomy_item,
    list_taxonomy,
    update_taxonomy_item,
)
from verdictum.services.admin.usage import (
    MAX_PERIOD_DAYS,
    RECENT_CALLS,
    TOP_CASES,
    USAGE_CSV_COLUMNS,
    USAGE_EXPORT_LIMIT,
    USAGE_EXPORT_WINDOW_S,
    budget_status,
    count_usage,
    iter_usage_csv,
    record_usage_export,
    resolve_usage_period,
    usage_report,
)
from verdictum.services.admin.users import (
    active_session_counts,
    admin_user_view,
    get_firm_user,
    list_users,
    reset_mfa,
    revoke_sessions,
    unlock_user,
    update_user,
    user_view,
)
from verdictum.services.firm_lock import lock_firm

__all__ = [
    "ACTIVE_JOB_STATUSES",
    "AUDIT_EXPORT_LIMIT",
    "AUDIT_EXPORT_WINDOW_S",
    "CSV_COLUMNS",
    "CSV_FORMULA_PREFIXES",
    "EXPORT_BATCH_SIZE",
    "EXPORT_MAX_ROWS",
    "INVITATION_TTL",
    "INVITE_CREATE_LIMIT",
    "INVITE_CREATE_WINDOW_S",
    "MAX_PERIOD_DAYS",
    "MAX_REPORT_DATE",
    "MIN_REPORT_DATE",
    "RECENT_CALLS",
    "TAXONOMY_KEY_RE",
    "TAXONOMY_LABEL_MAX",
    "TOP_CASES",
    "USAGE_CSV_COLUMNS",
    "USAGE_EXPORT_LIMIT",
    "USAGE_EXPORT_WINDOW_S",
    "UTF8_BOM",
    "AuditFilters",
    "active_session_counts",
    "admin_user_view",
    "ai_model_settings",
    "budget_status",
    "count_audit",
    "count_usage",
    "create_invitation",
    "create_taxonomy_item",
    "csv_safe",
    "firm_settings",
    "get_firm_user",
    "hearing_reminder_settings",
    "install_defaults",
    "iter_audit_csv",
    "iter_usage_csv",
    "job_views",
    "list_audit",
    "list_jobs",
    "list_pending_invitations",
    "list_taxonomy",
    "list_users",
    "lock_firm",
    "parse_audit_filters",
    "parse_date_param",
    "record_audit_export",
    "record_usage_export",
    "reset_mfa",
    "resolve_usage_period",
    "retry_job",
    "revoke_invitation",
    "revoke_sessions",
    "unlock_user",
    "update_ai_settings",
    "update_hearing_reminder_settings",
    "update_settings",
    "update_taxonomy_item",
    "update_user",
    "usage_report",
    "user_view",
]

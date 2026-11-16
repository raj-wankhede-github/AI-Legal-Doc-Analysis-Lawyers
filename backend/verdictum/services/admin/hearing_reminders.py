"""The firm's hearing reminder times (India profile; follow-up FU-51), changed by firm administrators only.

The owner, 2026-11-16: "yes also need morning of the hearing reminder and also reminder per firm for the
admin." A firm administrator sets, in *Admin > Settings*:

* the local hour of the reminder the evening before a hearing (``firms.hearing_reminder_hour``), a whole hour
  from :data:`~verdictum.services.hearing_reminders.EVENING_HOURS` (14:00 to 22:00), or ``null`` for the
  deployment default (``VERDICTUM_HEARING_REMINDER_HOUR``, 18);
* whether the reminder on the morning of the hearing is sent (``firms.hearing_morning_reminders``, on by
  default), and its hour (``firms.hearing_morning_reminder_hour``) from
  :data:`~verdictum.services.hearing_reminders.MORNING_HOURS` (05:00 to 11:00), or ``null`` for the deployment
  default (``VERDICTUM_HEARING_MORNING_REMINDER_HOUR``, 8).

The hours are in the timezone of the firm's legal profile (Asia/Kolkata). A firm without a hearing diary
(Hungary) gets ``404 not_found``, as for every hearing endpoint. A change is audited as
``firm.hearing_reminders_changed`` with, per changed field, the previous and the new value (an hour as the
hour in use, with whether it is the deployment default); a request that changes nothing writes no event. The
next reminder pass uses the new hours; hearings already claimed are not claimed again.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.api.deps import AuthContext
from verdictum.config import Settings
from verdictum.errors import not_found, validation_failed
from verdictum.languages import profile_spec
from verdictum.models import Firm
from verdictum.schemas.admin import (
    HearingReminderSettings,
    HearingReminderSettingsUpdate,
    HearingReminderTime,
)
from verdictum.services import audit
from verdictum.services import hearings as hearing_service
from verdictum.services.hearing_reminders import EVENING_HOURS, MORNING_HOURS, evening_hour, morning_hour

OUT_OF_RANGE = "out_of_range"


def hearing_reminder_settings(firm: Firm, settings: Settings) -> HearingReminderSettings:
    """The firm's reminder times, the deployment defaults and the bounds (404 without a hearing diary)."""
    if not hearing_service.has_hearing_diary(firm):
        raise not_found()
    return HearingReminderSettings(
        timezone=profile_spec(firm.legal_profile).timezone,
        deployment_enabled=settings.hearing_reminders_enabled,
        email_enabled=settings.mail_enabled,
        evening=HearingReminderTime(
            hour=evening_hour(firm, settings),
            default_hour=settings.hearing_reminder_hour,
            override=firm.hearing_reminder_hour,
            min_hour=EVENING_HOURS[0],
            max_hour=EVENING_HOURS[1],
        ),
        morning_enabled=bool(firm.hearing_morning_reminders),
        morning=HearingReminderTime(
            hour=morning_hour(firm, settings),
            default_hour=settings.hearing_morning_reminder_hour,
            override=firm.hearing_morning_reminder_hour,
            min_hour=MORNING_HOURS[0],
            max_hour=MORNING_HOURS[1],
        ),
    )


def _errors(body: HearingReminderSettingsUpdate) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}
    for name, (low, high) in (("evening_hour", EVENING_HOURS), ("morning_hour", MORNING_HOURS)):
        value = getattr(body, name)
        if name in body.model_fields_set and value is not None and not low <= value <= high:
            errors[name] = [OUT_OF_RANGE]
    return errors


def _hour_change(previous: int | None, new: int | None, default: int) -> dict[str, Any]:
    return {
        "previous": previous if previous is not None else default,
        "new": new if new is not None else default,
        "previous_is_default": previous is None,
        "new_is_default": new is None,
    }


def update_hearing_reminder_settings(
    db: Session,
    auth: AuthContext,
    body: HearingReminderSettingsUpdate,
    settings: Settings,
    *,
    request: Request | None = None,
) -> Firm:
    """Apply the fields present in ``body`` (module docstring). Commits.

    422 ``validation_error`` with ``fields.evening_hour`` or ``fields.morning_hour`` ``["out_of_range"]`` for
    an hour outside its bounds; then nothing is stored.
    """
    firm = db.scalar(
        select(Firm)
        .where(Firm.id == auth.firm_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if firm is None or not hearing_service.has_hearing_diary(firm):
        raise not_found()
    errors = _errors(body)
    if errors:
        raise validation_failed(errors)
    fields = body.model_fields_set
    details: dict[str, Any] = {}
    if "evening_hour" in fields and body.evening_hour != firm.hearing_reminder_hour:
        details["evening_hour"] = _hour_change(
            firm.hearing_reminder_hour, body.evening_hour, settings.hearing_reminder_hour
        )
        firm.hearing_reminder_hour = body.evening_hour
    if body.morning_enabled is not None and body.morning_enabled != bool(firm.hearing_morning_reminders):
        details["morning_enabled"] = {
            "previous": bool(firm.hearing_morning_reminders),
            "new": body.morning_enabled,
        }
        firm.hearing_morning_reminders = body.morning_enabled
    if "morning_hour" in fields and body.morning_hour != firm.hearing_morning_reminder_hour:
        details["morning_hour"] = _hour_change(
            firm.hearing_morning_reminder_hour, body.morning_hour, settings.hearing_morning_reminder_hour
        )
        firm.hearing_morning_reminder_hour = body.morning_hour
    if details:
        audit.record(
            db,
            action="firm.hearing_reminders_changed",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="firm",
            target_id=firm.id,
            request=request,
            details={"fields": sorted(details), **details},
        )
    db.commit()
    return firm


__all__ = ["OUT_OF_RANGE", "hearing_reminder_settings", "update_hearing_reminder_settings"]

"""E-mail to a firm's administrators when its monthly AI budget is 90% or fully used (follow-up FU-2).

``services/usage.py`` records the moment as a ``FirmBudgetAlert`` and queues one ``budget_alert.email`` job
per alert (registered here; :data:`verdictum.jobs.HANDLER_MODULES` imports this module in the worker). The job
sends one plain-text e-mail to every active administrator of the firm, in that administrator's interface
language (``users.locale``: en, hu, hi, mr), with the spend and the budget at that moment and links to *Usage
and costs* and the budget setting (``VERDICTUM_PUBLIC_URL``). Money is shown as the interface shows it
(``frontend/src/i18n/format.ts``): US$ in Hungarian, rupees at ``VERDICTUM_USD_INR_RATE`` with Indian digit
grouping in English, Hindi and Marathi; nothing is stored in rupees.

What the job records on the alert (``email_status``):

* ``sent`` (with ``emailed_at``) once every active administrator got it; ``emailed_user_ids`` grows after each
  message, so a retried job never writes to an administrator twice;
* ``skipped_no_smtp`` when e-mail is off (``VERDICTUM_SMTP_HOST`` empty), ``skipped_no_recipients`` when the
  firm has no active administrator;
* ``superseded`` for a 90% alert once the 100% alert of the same month exists (that e-mail says more);
* ``failed`` when the job fails for good (sign-in or TLS refused, an address refused, out of retries). A mail
  server that cannot be reached or answers ``4xx`` makes the job retry with the job queue's back-off.

Logs carry ids, thresholds and counts only: never addresses, subjects, bodies or amounts. The Hindi and
Marathi texts are machine-written (``docs/translations.md``); Hindi sentences end with the danda, Marathi ones
with the full stop.
"""

from __future__ import annotations

import logging
import math
import uuid
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum import jobs
from verdictum.config import Settings, get_settings
from verdictum.models import BUDGET_ALERT_THRESHOLDS, Firm, FirmBudgetAlert, Job, User
from verdictum.services import mail
from verdictum.services.usage import BUDGET_ALERT_JOB
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.services.budget_alerts")

# Statuses in which the job still has something to send (``failed``: an administrator retried the job).
_OPEN_STATUSES = frozenset({"pending", "failed"})
_TOP_THRESHOLD = max(BUDGET_ALERT_THRESHOLDS)
_CENT = Decimal("0.01")
_NBSP = " "


@dataclass(frozen=True)
class AlertTexts:
    """The e-mail texts of one interface language. ``{placeholders}`` are filled by :func:`compose_email`."""

    nearly_used_title: str
    used_up_title: str
    greeting: str
    nearly_used_text: str
    used_up_text: str
    firm_label: str
    month_label: str
    usage_label: str
    settings_label: str
    rate_hint: str  # rupee interfaces only; empty for Hungarian (US$)
    footer: str


# The titles and the two main sentences are the administrators' budget notice of the interface
# (``admin:usage.budget.notice.*``), so the e-mail and the page say the same.
TEXTS: dict[str, AlertTexts] = {
    "en": AlertTexts(
        nearly_used_title="The monthly AI budget is nearly used up",
        used_up_title="The monthly AI budget is used up",
        greeting="Hello {name},",
        nearly_used_text=(
            "{percent}% of this month's AI budget is used ({spent} of {limit}). Once it is used up, new AI "
            "work is refused for the whole firm."
        ),
        used_up_text=(
            "{spent} of {limit} has been spent this month. New AI work (questions, analysis steps, drafts "
            "and revisions) is refused for the whole firm until the budget is raised or the next month "
            "begins (UTC)."
        ),
        firm_label="Firm",
        month_label="Month",
        usage_label="Usage and costs",
        settings_label="Change budget",
        rate_hint="Amounts in rupees at a fixed rate of US$1 = {rate}. AI costs are billed in US$.",
        footer=(
            "You receive this e-mail because you are an administrator of this firm in Verdictum. It is sent "
            "at most twice a month: when 90% of the budget is used and when the budget is used up."
        ),
    ),
    "hu": AlertTexts(
        nearly_used_title="A havi MI-költségkeret hamarosan elfogy",
        used_up_title="A havi MI-költségkeret elfogyott",
        greeting="Tisztelt {name}!",
        nearly_used_text=(
            "Az e havi MI-költségkeret {percent}%-a már fel van használva ({spent} / {limit}). Ha elfogy, a "
            "rendszer az egész iroda új MI-feladatait elutasítja."
        ),
        used_up_text=(
            "Ebben a hónapban felhasználva: {spent} / {limit}. A rendszer az egész iroda új MI-feladatait "
            "(kérdések, elemzési lépések, tervezetek és átdolgozások) elutasítja, amíg a keretet meg nem "
            "emelik, vagy el nem kezdődik a következő hónap (UTC)."
        ),
        firm_label="Iroda",
        month_label="Hónap",
        usage_label="Használat és költségek",
        settings_label="Keret módosítása",
        rate_hint="",
        footer=(
            "Ezt az e-mailt azért kapja, mert Ön ennek az irodának az adminisztrátora a Verdictumban. "
            "Havonta legfeljebb kétszer küldjük: amikor a keret 90%-át felhasználták, és amikor a keret "
            "elfogyott."
        ),
    ),
    "hi": AlertTexts(
        nearly_used_title="मासिक AI बजट लगभग समाप्त हो गया है",
        used_up_title="मासिक AI बजट समाप्त हो गया है",
        greeting="नमस्ते {name},",
        nearly_used_text=(
            "इस महीने के AI बजट का {percent}% उपयोग हो चुका है ({limit} में से {spent})। बजट समाप्त होने पर पूरी "
            "फ़र्म के लिए नया AI कार्य अस्वीकार किया जाएगा।"
        ),
        used_up_text=(
            "इस महीने {limit} में से {spent} खर्च हो चुका है। जब तक बजट बढ़ाया नहीं जाता या अगला महीना (UTC) "
            "शुरू नहीं होता, तब तक पूरी फ़र्म के लिए नया AI कार्य (प्रश्न, विश्लेषण चरण, मसौदे और संशोधन) "
            "अस्वीकार किया जाता है।"
        ),
        firm_label="फ़र्म",
        month_label="महीना",
        usage_label="उपयोग और लागत",
        settings_label="बजट बदलें",
        rate_hint="राशियाँ US$1 = {rate} की निश्चित दर पर रुपये में दिखाई गई हैं। AI लागत का बिल US$ में बनता है।",
        footer=(
            "आपको यह ई-मेल इसलिए मिला है क्योंकि आप Verdictum में इस फ़र्म के प्रशासक हैं। यह महीने में अधिकतम दो "
            "बार भेजा जाता है: जब बजट का 90% उपयोग हो जाता है और जब बजट समाप्त हो जाता है।"
        ),
    ),
    "mr": AlertTexts(
        nearly_used_title="मासिक AI अंदाजपत्रक जवळजवळ संपले आहे",
        used_up_title="मासिक AI अंदाजपत्रक संपले आहे",
        greeting="नमस्कार {name},",
        nearly_used_text=(
            "या महिन्याच्या AI अंदाजपत्रकाचा {percent}% वापर झाला आहे ({limit} पैकी {spent}). अंदाजपत्रक "
            "संपल्यावर संपूर्ण फर्मसाठी नवीन AI काम नाकारले जाईल."
        ),
        used_up_text=(
            "या महिन्यात {limit} पैकी {spent} खर्च झाले आहेत. अंदाजपत्रक वाढवले जाईपर्यंत किंवा पुढील महिना "
            "(UTC) सुरू होईपर्यंत संपूर्ण फर्मसाठी नवीन AI काम (प्रश्न, विश्लेषणाचे टप्पे, मसुदे आणि सुधारणा) "
            "नाकारले जाते."
        ),
        firm_label="फर्म",
        month_label="महिना",
        usage_label="वापर आणि खर्च",
        settings_label="अंदाजपत्रक बदला",
        rate_hint="रकमा US$1 = {rate} या निश्चित दराने रुपयांमध्ये दाखवल्या आहेत. AI खर्चाचे बिल US$ मध्ये येते.",
        footer=(
            "तुम्ही Verdictum मध्ये या फर्मचे प्रशासक असल्यामुळे तुम्हाला हा ई-मेल मिळाला आहे. तो महिन्यातून "
            "जास्तीत जास्त दोनदा पाठवला जातो: अंदाजपत्रकाचा 90% वापर झाल्यावर आणि अंदाजपत्रक संपल्यावर."
        ),
    ),
}
DEFAULT_LANGUAGE = "en"


# --------------------------------------------------------------------------- money (as in format.ts)
def _group(digits: str, *, indian: bool, separator: str) -> str:
    """``1234567`` -> ``1,234,567`` (thousands) or ``12,34,567`` (Indian: the last three, then pairs)."""
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    size = 2 if indian else 3
    groups: list[str] = []
    while len(head) > size:
        groups.insert(0, head[-size:])
        head = head[:-size]
    return separator.join([head, *groups, tail])


def _two_decimals(value: Decimal) -> tuple[str, str]:
    integer, fraction = f"{value.quantize(_CENT, rounding=ROUND_HALF_UP):.2f}".split(".")
    return integer, fraction


def format_usd_hu(usd: Decimal) -> str:
    """US$ as the Hungarian interface writes it (``Intl`` ``hu-HU``): ``22,29 USD``, ``12 345,68 USD``.

    No-break spaces, and no grouping below five digits (``1234,50 USD``), as ``Intl`` does in Hungarian.
    """
    integer, fraction = _two_decimals(usd)
    if len(integer) >= 5:
        integer = _group(integer, indian=False, separator=_NBSP)
    return f"{integer},{fraction}{_NBSP}USD"


def format_rupees(inr: Decimal) -> str:
    """A rupee amount as the interface writes it (``Intl`` ``en-IN``): ``₹12,34,567.50``."""
    integer, fraction = _two_decimals(inr)
    return f"₹{_group(integer, indian=True, separator=',')}.{fraction}"


def format_rate(rate: Decimal) -> str:
    """The rupee rate with 2 to 4 decimals, as the interface's rate hint writes it: ``₹95.95``."""
    text = f"{rate.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP):.4f}"
    integer, fraction = text.split(".")
    fraction = fraction.rstrip("0").ljust(2, "0")
    return f"₹{_group(integer, indian=True, separator=',')}.{fraction}"


def format_money(usd: Decimal, language: str, rate: Decimal) -> str:
    """A US$ amount in the currency of ``language``: US$ in Hungarian, else rupees at ``rate``."""
    if language == "hu":
        return format_usd_hu(usd)
    return format_rupees(usd * rate)


# --------------------------------------------------------------------------- the e-mail
def compose_email(alert: FirmBudgetAlert, firm: Firm, user: User, settings: Settings) -> tuple[str, str]:
    """``(subject, body)`` of ``alert``'s e-mail to ``user``, in the user's interface language."""
    language = user.locale if user.locale in TEXTS else DEFAULT_LANGUAGE
    texts = TEXTS[language]
    rate = Decimal(settings.usd_inr_rate)
    spent = format_money(Decimal(alert.spent_usd), language, rate)
    limit = format_money(Decimal(alert.budget_usd), language, rate)
    used_up = alert.threshold >= _TOP_THRESHOLD
    title = texts.used_up_title if used_up else texts.nearly_used_title
    if used_up:
        main = texts.used_up_text.format(spent=spent, limit=limit)
    else:
        # Rounded down like the interface's notice, so it never says 100% before the budget is used up.
        share = Decimal(alert.spent_usd) * 100 / Decimal(alert.budget_usd)
        main = texts.nearly_used_text.format(percent=math.floor(share), spent=spent, limit=limit)
    base = settings.public_url.rstrip("/")
    lines = [
        texts.greeting.format(name=user.full_name),
        "",
        main,
        "",
        f"{texts.firm_label}: {firm.name}",
        f"{texts.month_label}: {alert.month.strftime('%Y-%m')} (UTC)",
        f"{texts.usage_label}: {base}/admin/usage",
        f"{texts.settings_label}: {base}/admin/settings",
    ]
    if texts.rate_hint:
        lines += ["", texts.rate_hint.format(rate=format_rate(rate))]
    lines += ["", texts.footer, ""]
    return f"Verdictum: {title} – {firm.name}", "\n".join(lines)


def active_admins(db: Session, firm_id: uuid.UUID) -> list[User]:
    """The firm's active administrators, oldest account first."""
    return list(
        db.scalars(
            select(User)
            .where(User.firm_id == firm_id, User.role == "admin", User.is_active.is_(True))
            .order_by(User.created_at, User.id)
        )
    )


# --------------------------------------------------------------------------- the job
def _load_alert(db: Session, job: Job) -> FirmBudgetAlert | None:
    payload = job.payload if isinstance(job.payload, dict) else {}
    try:
        alert_id = uuid.UUID(str(payload.get("alert_id")))
    except ValueError:
        return None
    return db.scalar(
        select(FirmBudgetAlert).where(FirmBudgetAlert.id == alert_id, FirmBudgetAlert.firm_id == job.firm_id)
    )


def _superseded(db: Session, alert: FirmBudgetAlert) -> bool:
    """True for an alert below 100% once a higher alert of the same firm and month exists."""
    if alert.threshold >= _TOP_THRESHOLD:
        return False
    higher = db.scalar(
        select(FirmBudgetAlert.id).where(
            FirmBudgetAlert.firm_id == alert.firm_id,
            FirmBudgetAlert.month == alert.month,
            FirmBudgetAlert.threshold > alert.threshold,
        )
    )
    return higher is not None


def _mark_failed(db: Session, job: Job, exc: BaseException) -> None:
    """``on_failure`` hook: the job failed for good, so the alert's e-mail is ``failed``."""
    alert = _load_alert(db, job)
    if alert is not None and alert.email_status == "pending":
        alert.email_status = "failed"


@jobs.register_handler(BUDGET_ALERT_JOB, on_failure=_mark_failed)
def send_budget_alert(db: Session, job: Job) -> None:
    """Send the alert's e-mail to each active administrator who has not got it yet (module docstring)."""
    alert = _load_alert(db, job)
    log_extra: dict[str, object] = {"job_id": str(job.id), "alert_id": str(alert.id) if alert else None}
    if alert is None:
        logger.warning("budget_alert.missing", extra=log_extra)
        return
    log_extra["threshold"] = alert.threshold
    if alert.email_status not in _OPEN_STATUSES:
        return  # done before (a re-queued job): nothing to send
    if _superseded(db, alert):
        alert.email_status = "superseded"
        logger.info("budget_alert.superseded", extra=log_extra)
        return
    settings = get_settings()
    if not settings.mail_enabled:
        alert.email_status = "skipped_no_smtp"
        logger.info("budget_alert.email_off", extra=log_extra)
        return
    firm = db.get(Firm, alert.firm_id)
    admins = active_admins(db, alert.firm_id)
    if firm is None or not admins:
        alert.email_status = "skipped_no_recipients"
        logger.info("budget_alert.no_recipients", extra=log_extra)
        return
    sent = [str(user_id) for user_id in alert.emailed_user_ids or []]
    todo = [admin for admin in admins if str(admin.id) not in sent]
    refused = 0
    if todo:
        try:
            with mail.connect(settings) as mailer:
                for admin in todo:
                    subject, body = compose_email(alert, firm, admin, settings)
                    try:
                        mailer.send(to=admin.email, subject=subject, body=body)
                    except mail.MailRecipientRefused:
                        refused += 1
                        logger.warning(
                            "budget_alert.recipient_refused", extra={**log_extra, "user_id": str(admin.id)}
                        )
                        continue
                    sent.append(str(admin.id))
                    alert.emailed_user_ids = list(sent)
                    db.commit()  # a later failure or retry must not e-mail this administrator again
        except mail.MailTemporaryError as exc:
            logger.warning("budget_alert.mail_unavailable", extra={**log_extra, "error_code": exc.code})
            raise jobs.RetryableJobError(
                "The mail server is not available; the e-mail is sent later", code=exc.code
            ) from None
        except mail.MailPermanentError as exc:
            raise jobs.JobFailure(exc.code, "The mail server refused the e-mail") from None
    if refused:
        raise jobs.JobFailure(
            "smtp_recipient_refused", f"The mail server refused {refused} of {len(admins)} administrators"
        )
    alert.email_status = "sent"
    alert.emailed_at = utcnow()
    logger.info("budget_alert.sent", extra={**log_extra, "recipients": len(sent)})

"""E-mail notices when an administrator changes a user's sign-in address (follow-up FU-41).

``services/admin/users.update_user`` changes ``users.email``, writes the audit event ``user.email_changed``
(with the old and the new address) and, when e-mail is configured, queues two ``email_change.notice`` jobs in
the same transaction: one to the previous address, one to the new one. A job's payload holds ids only (the
audit event and which address, ``"old"`` or ``"new"``); the addresses are read from the audit event, so they
are never copied into the job queue. The job (registered here; :data:`verdictum.jobs.HANDLER_MODULES` imports
this module in the worker) sends one short plain-text e-mail in the user's interface language
(``users.locale``: en, hu, hi, mr), as the other e-mails do (``services/draft_emails.py``).

* **Never affects the change:** the address is changed and committed before a job runs. E-mail off
  (``VERDICTUM_SMTP_HOST`` empty) when the change is made: no job is queued; turned off later: logged, the
  job succeeds. A mail server that cannot be reached or answers ``4xx``: the job retries with the queue's
  back-off; a refused sign-in, TLS or address: the job fails (shown under *Admin > Jobs*), the address stays
  changed. One job per address, so a retry never writes to the other address twice.
* **Content:** the user's name, the firm's name, the day of the change (UTC), the new address (also in the
  notice to the old one, so its owner knows where the account went) and the sign-in link
  (``VERDICTUM_PUBLIC_URL``). Nothing about cases or documents.

Logs carry ids, which address and error codes only: never addresses, names, subjects or bodies. The Hindi and
Marathi texts are machine-written (``docs/translations.md``); Hindi sentences end with the danda, Marathi ones
with the full stop.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum import jobs
from verdictum.config import Settings, get_settings
from verdictum.models import AuditEvent, Firm, Job, User
from verdictum.services import mail
from verdictum.timeutils import ensure_utc

logger = logging.getLogger("verdictum.services.email_change_notices")

EMAIL_CHANGE_NOTICE_JOB = "email_change.notice"
EMAIL_CHANGE_NOTICE_ATTEMPTS = 5
EMAIL_CHANGED_ACTION = "user.email_changed"
RECIPIENTS = ("old", "new")


@dataclass(frozen=True)
class NoticeTexts:
    """The notice texts of one interface language. ``{placeholders}`` are filled by :func:`compose_notice`."""

    title: str
    greeting: str
    old_text: str
    new_text: str
    unexpected_note: str
    firm_label: str
    sign_in_label: str
    footer: str


TEXTS: dict[str, NoticeTexts] = {
    "en": NoticeTexts(
        title="Your sign-in address was changed",
        greeting="Hello {name},",
        old_text=(
            "On {date} (UTC) an administrator of your firm changed the e-mail address you sign in to "
            "Verdictum with to {new_email}. This address can no longer be used to sign in."
        ),
        new_text=(
            "On {date} (UTC) an administrator of your firm made this the e-mail address you sign in to "
            "Verdictum with. Your password and two-step verification are unchanged."
        ),
        unexpected_note="If you did not expect this change, contact your firm's administrator.",
        firm_label="Firm",
        sign_in_label="Sign in",
        footer=(
            "You receive this e-mail because the sign-in address of your Verdictum account was changed. It "
            "is sent once to the previous and once to the new address."
        ),
    ),
    "hu": NoticeTexts(
        title="Megváltozott a bejelentkezési e-mail-címe",
        greeting="Tisztelt {name}!",
        old_text=(
            "{date} napján (UTC) az iroda egyik adminisztrátora a Verdictumba való bejelentkezéshez használt "
            "e-mail-címét erre módosította: {new_email}. Ezzel a címmel már nem lehet bejelentkezni."
        ),
        new_text=(
            "{date} napján (UTC) az iroda egyik adminisztrátora ezt a címet állította be a Verdictumba való "
            "bejelentkezéshez. Jelszava és kétlépcsős azonosítása nem változott."
        ),
        unexpected_note="Ha nem számított erre a változásra, forduljon az iroda adminisztrátorához.",
        firm_label="Iroda",
        sign_in_label="Bejelentkezés",
        footer=(
            "Ezt az e-mailt azért kapja, mert megváltozott Verdictum-fiókjának bejelentkezési címe. Egyszer "
            "a korábbi, egyszer az új címre küldjük."
        ),
    ),
    "hi": NoticeTexts(
        title="आपका साइन-इन ईमेल पता बदल दिया गया",
        greeting="नमस्ते {name},",
        old_text=(
            "{date} (UTC) को आपकी फ़र्म के एक प्रशासक ने Verdictum में साइन इन करने का आपका ईमेल पता बदलकर "
            "{new_email} कर दिया। इस पते से अब साइन इन नहीं किया जा सकता।"
        ),
        new_text=(
            "{date} (UTC) को आपकी फ़र्म के एक प्रशासक ने इस पते को Verdictum में साइन इन करने का आपका ईमेल पता बना "
            "दिया। आपका पासवर्ड और द्वि-चरणीय सत्यापन नहीं बदले हैं।"
        ),
        unexpected_note="यदि आपको इस बदलाव की अपेक्षा नहीं थी, तो अपनी फ़र्म के प्रशासक से संपर्क करें।",
        firm_label="फ़र्म",
        sign_in_label="साइन इन करें",
        footer=(
            "आपको यह ई-मेल इसलिए मिला है क्योंकि आपके Verdictum खाते का साइन-इन पता बदला गया है। यह एक बार पिछले पते "
            "पर और एक बार नए पते पर भेजा जाता है।"
        ),
    ),
    "mr": NoticeTexts(
        title="तुमचा साइन इन ईमेल पत्ता बदलला",
        greeting="नमस्कार {name},",
        old_text=(
            "{date} (UTC) रोजी तुमच्या फर्मच्या एका प्रशासकाने Verdictum मध्ये साइन इन करण्याचा तुमचा ईमेल पत्ता "
            "बदलून {new_email} केला. या पत्त्याने आता साइन इन करता येणार नाही."
        ),
        new_text=(
            "{date} (UTC) रोजी तुमच्या फर्मच्या एका प्रशासकाने हा पत्ता Verdictum मध्ये साइन इन करण्याचा तुमचा ईमेल "
            "पत्ता केला. तुमचा पासवर्ड आणि द्वि-स्तरीय पडताळणी बदललेली नाही."
        ),
        unexpected_note="हा बदल अपेक्षित नसल्यास तुमच्या फर्मच्या प्रशासकाशी संपर्क साधा.",
        firm_label="फर्म",
        sign_in_label="साइन इन करा",
        footer=(
            "तुमच्या Verdictum खात्याचा साइन इन पत्ता बदलल्यामुळे तुम्हाला हा ई-मेल मिळाला आहे. तो एकदा आधीच्या आणि "
            "एकदा नवीन पत्त्यावर पाठवला जातो."
        ),
    ),
}
DEFAULT_LANGUAGE = "en"


def sign_in_url(settings: Settings) -> str:
    return f"{settings.public_url.rstrip('/')}/login"


def compose_notice(
    event: AuditEvent, firm: Firm, user: User, recipient: str, settings: Settings
) -> tuple[str, str, str]:
    """``(to, subject, body)`` of the notice to the ``recipient`` (``"old"`` or ``"new"``) address of the
    change recorded by ``event``, in the user's interface language."""
    details = event.details if isinstance(event.details, dict) else {}
    old_email, new_email = str(details.get("old_email") or ""), str(details.get("new_email") or "")
    language = user.locale if user.locale in TEXTS else DEFAULT_LANGUAGE
    texts = TEXTS[language]
    date = ensure_utc(event.created_at).date().isoformat()
    main = (texts.old_text if recipient == "old" else texts.new_text).format(date=date, new_email=new_email)
    lines = [
        texts.greeting.format(name=user.full_name),
        "",
        main,
        "",
        texts.unexpected_note,
        "",
        f"{texts.firm_label}: {firm.name}",
        f"{texts.sign_in_label}: {sign_in_url(settings)}",
        "",
        texts.footer,
        "",
    ]
    to = old_email if recipient == "old" else new_email
    return to, f"Verdictum: {texts.title} – {firm.name}", "\n".join(lines)


def queue_notices(db: Session, *, firm_id: uuid.UUID, event_id: uuid.UUID, settings: Settings) -> int:
    """Queue the two notices of an address change (in the caller's transaction). Nothing while e-mail is
    off. Returns the number of jobs queued."""
    if not settings.mail_enabled:
        return 0
    for recipient in RECIPIENTS:
        jobs.enqueue(
            db,
            firm_id=firm_id,
            kind=EMAIL_CHANGE_NOTICE_JOB,
            payload={"audit_event_id": str(event_id), "to": recipient},
            max_attempts=EMAIL_CHANGE_NOTICE_ATTEMPTS,
        )
    return len(RECIPIENTS)


def _uuid(raw: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        return None


@jobs.register_handler(EMAIL_CHANGE_NOTICE_JOB)
def send_email_change_notice(db: Session, job: Job) -> None:
    """Send one notice of an address change (module docstring)."""
    payload = job.payload if isinstance(job.payload, dict) else {}
    event_id = _uuid(payload.get("audit_event_id"))
    recipient = payload.get("to")
    log_extra: dict[str, object] = {"job_id": str(job.id), "audit_event_id": str(event_id), "to": recipient}
    if event_id is None or recipient not in RECIPIENTS:
        raise jobs.JobFailure("invalid_payload", "The notice job has no valid audit event or recipient")
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.id == event_id,
            AuditEvent.firm_id == job.firm_id,
            AuditEvent.action == EMAIL_CHANGED_ACTION,
        )
    )
    user_id = _uuid(event.target_id) if event is not None else None
    user = (
        db.scalar(select(User).where(User.id == user_id, User.firm_id == job.firm_id))
        if user_id is not None
        else None
    )
    firm = db.get(Firm, job.firm_id)
    if event is None or user is None or firm is None:
        logger.info("email_change_notice.missing", extra=log_extra)
        return
    settings = get_settings()
    if not settings.mail_enabled:
        logger.info("email_change_notice.email_off", extra=log_extra)
        return
    to, subject, body = compose_notice(event, firm, user, str(recipient), settings)
    if not to:
        logger.info("email_change_notice.no_address", extra=log_extra)
        return
    try:
        with mail.connect(settings) as mailer:
            mailer.send(to=to, subject=subject, body=body)
    except mail.MailTemporaryError as exc:
        logger.warning("email_change_notice.mail_unavailable", extra={**log_extra, "error_code": exc.code})
        raise jobs.RetryableJobError(
            "The mail server is not available; the notice is sent later", code=exc.code
        ) from None
    except mail.MailPermanentError as exc:
        logger.warning("email_change_notice.mail_refused", extra={**log_extra, "error_code": exc.code})
        raise jobs.JobFailure(exc.code, "The mail server refused the notice") from None
    logger.info("email_change_notice.sent", extra=log_extra)


__all__ = [
    "EMAIL_CHANGED_ACTION",
    "EMAIL_CHANGE_NOTICE_ATTEMPTS",
    "EMAIL_CHANGE_NOTICE_JOB",
    "RECIPIENTS",
    "TEXTS",
    "compose_notice",
    "queue_notices",
    "send_email_change_notice",
    "sign_in_url",
]

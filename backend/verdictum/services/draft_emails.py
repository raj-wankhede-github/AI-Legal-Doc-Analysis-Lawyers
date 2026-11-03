"""E-mail to the lawyer whose batch draft is ready or could not be finished (follow-up FU-8).

A draft generated in batch mode (:mod:`verdictum.ai.batch`) can take up to 24 hours, so the lawyer who started
it is told by e-mail when it is done. ``services/drafting.py`` queues one ``draft.email`` job in the same
transaction that stores the first version (``outcome: "ready"``) or marks the generation failed
(``"failed"``); drafts generated the normal way get none. The job (registered here;
:data:`verdictum.jobs.HANDLER_MODULES` imports this module in the worker) sends one plain-text e-mail in the
recipient's interface language (``users.locale``: en, hu, hi, mr), as the budget alerts do
(``services/budget_alerts.py``).

* **Recipient:** the user who started the draft (the request's ``user_id``), else the draft's creator, if that
  account is active in the draft's firm; otherwise nothing is sent.
* **Content:** the recipient's name, the firm's name, the day the draft was started (UTC) and a link to the
  draft (``VERDICTUM_PUBLIC_URL``; ids only). No case or draft title, no document content: a mail provider is
  a sub-processor, and titles can name clients. The recipient signs in to see the draft.
* **Never affects the draft:** the draft is stored (or marked failed) before the job runs. E-mail off
  (``VERDICTUM_SMTP_HOST`` empty), a missing draft or recipient: logged, the job succeeds. A mail server that
  cannot be reached or answers ``4xx``: the job retries with the queue's back-off; a refused sign-in, TLS or
  address: the job fails (shown under *Admin > Jobs*), the draft is unchanged.

Logs carry ids, the outcome and error codes only: never addresses, names, subjects or bodies. The Hindi and
Marathi texts are machine-written (``docs/translations.md``); Hindi sentences end with the danda, Marathi ones
with the full stop.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum import jobs
from verdictum.config import Settings, get_settings
from verdictum.models import Draft, Firm, Job, User
from verdictum.services import mail
from verdictum.services.drafting import DRAFT_EMAIL_JOB
from verdictum.timeutils import ensure_utc

logger = logging.getLogger("verdictum.services.draft_emails")

OUTCOMES = ("ready", "failed")


@dataclass(frozen=True)
class DraftEmailTexts:
    """The e-mail texts of one interface language. ``{placeholders}`` are filled by :func:`compose_email`."""

    ready_title: str
    failed_title: str
    greeting: str
    ready_text: str
    failed_text: str
    firm_label: str
    link_label: str
    privacy_note: str
    footer: str


TEXTS: dict[str, DraftEmailTexts] = {
    "en": DraftEmailTexts(
        ready_title="Your draft is ready",
        failed_title="Your draft could not be finished",
        greeting="Hello {name},",
        ready_text=(
            "The draft you started on {date} (UTC) has been prepared in batch mode, at half price, and is "
            "ready for your review in Verdictum."
        ),
        failed_text=(
            "The draft you started on {date} (UTC) could not be finished in batch mode. Open it in Verdictum "
            "to see the reason. You can create a new draft, or ask an administrator to retry the job."
        ),
        firm_label="Firm",
        link_label="Open the draft",
        privacy_note=(
            "For confidentiality this e-mail names no case and no document. Sign in to Verdictum to see the "
            "draft."
        ),
        footer=(
            "You receive this e-mail because you started a draft in batch mode in Verdictum. It is sent once "
            "per draft."
        ),
    ),
    "hu": DraftEmailTexts(
        ready_title="Elkészült a tervezete",
        failed_title="A tervezetét nem sikerült elkészíteni",
        greeting="Tisztelt {name}!",
        ready_text=(
            "Az Ön által indított tervezet (indítva: {date}, UTC) kötegelt módban, fél áron elkészült, és a "
            "Verdictumban átnézhető."
        ),
        failed_text=(
            "Az Ön által indított tervezetet (indítva: {date}, UTC) kötegelt módban nem sikerült "
            "elkészíteni. Az okát a Verdictumban, a tervezetnél látja. Készíthet új tervezetet, vagy "
            "kérheti egy adminisztrátortól a feladat újraindítását."
        ),
        firm_label="Iroda",
        link_label="Tervezet megnyitása",
        privacy_note=(
            "Titoktartási okból ez az e-mail nem nevez meg ügyet és dokumentumot. A tervezetet a Verdictumba "
            "bejelentkezve látja."
        ),
        footer=(
            "Ezt az e-mailt azért kapja, mert kötegelt módban indított tervezetet a Verdictumban. "
            "Tervezetenként egyszer küldjük."
        ),
    ),
    "hi": DraftEmailTexts(
        ready_title="आपका मसौदा तैयार है",
        failed_title="आपका मसौदा पूरा नहीं हो सका",
        greeting="नमस्ते {name},",
        ready_text=(
            "आपके द्वारा {date} (UTC) को शुरू किया गया मसौदा बैच मोड में आधी कीमत पर तैयार हो गया है और Verdictum "
            "में आपकी समीक्षा के लिए उपलब्ध है।"
        ),
        failed_text=(
            "आपके द्वारा {date} (UTC) को शुरू किया गया मसौदा बैच मोड में पूरा नहीं हो सका। कारण देखने के लिए उसे "
            "Verdictum में खोलें। आप नया मसौदा बना सकते हैं, या किसी प्रशासक से कार्य फिर से चलाने के लिए कह सकते "
            "हैं।"
        ),
        firm_label="फ़र्म",
        link_label="मसौदा खोलें",
        privacy_note=(
            "गोपनीयता के लिए इस ई-मेल में किसी मामले या दस्तावेज़ का नाम नहीं है। मसौदा देखने के लिए Verdictum में "
            "साइन इन करें।"
        ),
        footer=(
            "आपको यह ई-मेल इसलिए मिला है क्योंकि आपने Verdictum में बैच मोड में एक मसौदा शुरू किया था। यह हर मसौदे "
            "के लिए एक बार भेजा जाता है।"
        ),
    ),
    "mr": DraftEmailTexts(
        ready_title="तुमचा मसुदा तयार आहे",
        failed_title="तुमचा मसुदा पूर्ण होऊ शकला नाही",
        greeting="नमस्कार {name},",
        ready_text=(
            "तुम्ही {date} (UTC) रोजी सुरू केलेला मसुदा बॅच पद्धतीने निम्म्या किमतीत तयार झाला आहे आणि Verdictum "
            "मध्ये तुमच्या तपासणीसाठी उपलब्ध आहे."
        ),
        failed_text=(
            "तुम्ही {date} (UTC) रोजी सुरू केलेला मसुदा बॅच पद्धतीने पूर्ण होऊ शकला नाही. कारण पाहण्यासाठी तो "
            "Verdictum मध्ये उघडा. तुम्ही नवीन मसुदा तयार करू शकता, किंवा प्रशासकाला काम पुन्हा चालवण्यास सांगू "
            "शकता."
        ),
        firm_label="फर्म",
        link_label="मसुदा उघडा",
        privacy_note=(
            "गोपनीयतेसाठी या ई-मेलमध्ये कोणत्याही प्रकरणाचे किंवा दस्तऐवजाचे नाव नाही. मसुदा पाहण्यासाठी Verdictum "
            "मध्ये साइन इन करा."
        ),
        footer=(
            "तुम्ही Verdictum मध्ये बॅच पद्धतीने मसुदा सुरू केल्यामुळे तुम्हाला हा ई-मेल मिळाला आहे. तो प्रत्येक "
            "मसुद्यासाठी एकदाच पाठवला जातो."
        ),
    ),
}
DEFAULT_LANGUAGE = "en"


def draft_url(settings: Settings, draft: Draft) -> str:
    """The draft's page in the web interface (ids only)."""
    return f"{settings.public_url.rstrip('/')}/cases/{draft.case_id}/drafts/{draft.id}"


def compose_email(draft: Draft, firm: Firm, user: User, outcome: str, settings: Settings) -> tuple[str, str]:
    """``(subject, body)`` of the e-mail about ``draft`` to ``user``, in the user's interface language."""
    language = user.locale if user.locale in TEXTS else DEFAULT_LANGUAGE
    texts = TEXTS[language]
    ready = outcome == "ready"
    title = texts.ready_title if ready else texts.failed_title
    date = ensure_utc(draft.created_at).date().isoformat()
    main = (texts.ready_text if ready else texts.failed_text).format(date=date)
    lines = [
        texts.greeting.format(name=user.full_name),
        "",
        main,
        "",
        f"{texts.firm_label}: {firm.name}",
        f"{texts.link_label}: {draft_url(settings, draft)}",
        "",
        texts.privacy_note,
        "",
        texts.footer,
        "",
    ]
    return f"Verdictum: {title} – {firm.name}", "\n".join(lines)


def _payload_uuid(payload: dict[str, Any], key: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(payload.get(key)))
    except ValueError:
        return None


def recipient(db: Session, draft: Draft, requested_by: uuid.UUID | None) -> User | None:
    """The active user of the draft's firm who started it (else the draft's creator), or ``None``."""
    for user_id in dict.fromkeys(uid for uid in (requested_by, draft.created_by_id) if uid is not None):
        user = db.scalar(select(User).where(User.id == user_id, User.firm_id == draft.firm_id))
        if user is not None and user.is_active:
            return user
    return None


@jobs.register_handler(DRAFT_EMAIL_JOB)
def send_draft_email(db: Session, job: Job) -> None:
    """Send the e-mail about one batch draft (module docstring)."""
    payload = job.payload if isinstance(job.payload, dict) else {}
    draft_id = _payload_uuid(payload, "draft_id")
    outcome = payload.get("outcome")
    log_extra: dict[str, object] = {"job_id": str(job.id), "draft_id": str(draft_id), "outcome": outcome}
    if draft_id is None or outcome not in OUTCOMES:
        raise jobs.JobFailure("invalid_payload", "The e-mail job has no valid draft or outcome")
    draft = db.scalar(select(Draft).where(Draft.id == draft_id, Draft.firm_id == job.firm_id))
    if draft is None:
        logger.info("draft_email.draft_missing", extra=log_extra)
        return
    settings = get_settings()
    if not settings.mail_enabled:
        logger.info("draft_email.email_off", extra=log_extra)
        return
    user = recipient(db, draft, _payload_uuid(payload, "user_id"))
    firm = db.get(Firm, draft.firm_id)
    if user is None or firm is None:
        logger.info("draft_email.no_recipient", extra=log_extra)
        return
    log_extra["user_id"] = str(user.id)
    subject, body = compose_email(draft, firm, user, str(outcome), settings)
    try:
        with mail.connect(settings) as mailer:
            mailer.send(to=user.email, subject=subject, body=body)
    except mail.MailTemporaryError as exc:
        logger.warning("draft_email.mail_unavailable", extra={**log_extra, "error_code": exc.code})
        raise jobs.RetryableJobError(
            "The mail server is not available; the e-mail is sent later", code=exc.code
        ) from None
    except mail.MailPermanentError as exc:
        logger.warning("draft_email.mail_refused", extra={**log_extra, "error_code": exc.code})
        raise jobs.JobFailure(exc.code, "The mail server refused the e-mail") from None
    logger.info("draft_email.sent", extra=log_extra)


__all__ = ["OUTCOMES", "TEXTS", "compose_email", "draft_url", "recipient", "send_draft_email"]

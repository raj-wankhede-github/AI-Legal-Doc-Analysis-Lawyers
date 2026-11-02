"""Outgoing e-mail over SMTP (standard library only).

``VERDICTUM_SMTP_HOST`` empty turns e-mail off (:attr:`Settings.mail_enabled`); callers check it and record
that nothing was sent. :func:`connect` opens one connection (``starttls``, implicit ``tls`` or ``none``, with
the ``VERDICTUM_SMTP_TIMEOUT_SECONDS`` timeout), signs in when a user name is set, and yields a
:class:`Mailer` that sends plain-text UTF-8 messages one recipient at a time.

Errors are mapped to three types so a background job can decide what to do:

* :class:`MailTemporaryError` (connection refused or lost, time-out, a ``4xx`` reply): retry later;
* :class:`MailRecipientRefused`: the server refused this one address for good (``5xx``); other recipients can
  still be tried;
* :class:`MailPermanentError` (sign-in refused, TLS failure, any other ``5xx``): retrying will not help.

Their messages are fixed texts with a machine-readable ``code``; server replies are never copied into them,
because a reply can echo an address. Nothing here logs addresses, subjects, bodies or the password.
"""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from verdictum.config import Settings

_CONTROL = {ord(char): " " for char in "\r\n\t\x0b\x0c"}


class MailError(Exception):
    """An e-mail could not be sent. ``code`` is safe to store and show; the message never holds addresses."""

    code = "mail_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class MailTemporaryError(MailError):
    """The mail server could not be reached or asked to try again later (``4xx``)."""

    code = "smtp_unavailable"


class MailPermanentError(MailError):
    """The mail server refused the message or the configuration is wrong; retrying will not help."""

    code = "smtp_refused"


class MailRecipientRefused(MailPermanentError):
    """The mail server refused one recipient address for good."""

    code = "smtp_recipient_refused"


def _reply_code(exc: smtplib.SMTPException) -> int | None:
    code = getattr(exc, "smtp_code", None)
    return code if isinstance(code, int) else None


def _translate(exc: BaseException) -> MailError:
    """The :class:`MailError` for an exception of :mod:`smtplib`, :mod:`ssl` or the socket layer."""
    if isinstance(exc, MailError):
        return exc
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return MailPermanentError("The mail server refused the sign-in", code="smtp_auth_failed")
    if isinstance(exc, smtplib.SMTPNotSupportedError):
        return MailPermanentError(
            "The mail server does not support a required feature", code="smtp_unsupported"
        )
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        codes = [reply[0] for reply in exc.recipients.values() if reply and isinstance(reply[0], int)]
        if codes and all(400 <= code < 500 for code in codes):
            return MailTemporaryError("The mail server asked to try the recipient again later")
        return MailRecipientRefused("The mail server refused the recipient")
    if isinstance(exc, smtplib.SMTPServerDisconnected | smtplib.SMTPConnectError):
        return MailTemporaryError("The connection to the mail server failed")
    if isinstance(exc, smtplib.SMTPResponseException):
        code = _reply_code(exc)
        if code is not None and 400 <= code < 500:
            return MailTemporaryError("The mail server asked to try again later")
        if isinstance(exc, smtplib.SMTPSenderRefused):
            return MailPermanentError(
                "The mail server refused the sender address", code="smtp_sender_refused"
            )
        return MailPermanentError("The mail server refused the message")
    if isinstance(exc, ssl.SSLError):  # before OSError: certificate and protocol errors are configuration
        return MailPermanentError("The TLS connection to the mail server failed", code="smtp_tls_failed")
    if isinstance(exc, OSError):  # time-outs, refused connections, DNS failures
        return MailTemporaryError("The mail server could not be reached")
    if isinstance(exc, smtplib.SMTPException):
        return MailTemporaryError("The mail server could not be reached")
    return MailPermanentError("The e-mail could not be sent", code="mail_error")


def _header_text(value: str) -> str:
    """A header value on one line (names and subjects come from the database)."""
    return " ".join(value.translate(_CONTROL).split())


def build_message(settings: Settings, *, to: str, subject: str, body: str) -> EmailMessage:
    """A plain-text UTF-8 message from ``VERDICTUM_SMTP_FROM`` to ``to``, marked as automatically sent."""
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = _header_text(to)
    message["Subject"] = _header_text(subject)
    message["Date"] = formatdate(usegmt=True)
    domain = parseaddr(settings.smtp_from)[1].rpartition("@")[2] or None
    message["Message-ID"] = make_msgid(domain=domain)
    # RFC 3834: an automatic message; out-of-office replies and similar should not answer it.
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(body, subtype="plain", charset="utf-8")
    return message


class Mailer:
    """An open, signed-in SMTP connection (from :func:`connect`)."""

    def __init__(self, client: smtplib.SMTP, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    def send(self, *, to: str, subject: str, body: str) -> None:
        """Send one message to one recipient. Raises a :class:`MailError` subclass."""
        message = build_message(self._settings, to=to, subject=subject, body=body)
        try:
            self._client.send_message(message)
        except Exception as exc:
            raise _translate(exc) from None


def _open(settings: Settings) -> smtplib.SMTP:
    host, port, timeout = settings.smtp_host, settings.smtp_port, settings.smtp_timeout_seconds
    context = ssl.create_default_context()
    client: smtplib.SMTP
    if settings.smtp_security == "tls":
        client = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
    else:
        client = smtplib.SMTP(host, port, timeout=timeout)
    try:
        if settings.smtp_security == "starttls":
            client.starttls(context=context)
        if settings.smtp_username and settings.smtp_password is not None:
            client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
    except BaseException:
        _close(client)
        raise
    return client


def _close(client: smtplib.SMTP) -> None:
    try:
        client.quit()
    except Exception:  # the connection is gone already; closing is all that is left
        client.close()


@contextmanager
def connect(settings: Settings) -> Iterator[Mailer]:
    """One SMTP connection for several messages. Raises :class:`MailError` when e-mail is off or fails."""
    if not settings.mail_enabled:
        raise MailPermanentError("E-mail is not configured", code="mail_disabled")
    try:
        client = _open(settings)
    except Exception as exc:
        raise _translate(exc) from None
    try:
        yield Mailer(client, settings)
    finally:
        _close(client)

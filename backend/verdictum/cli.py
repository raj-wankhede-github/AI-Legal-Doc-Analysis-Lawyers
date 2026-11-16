"""Administrative command line: ``python -m verdictum.cli create-admin ...`` (and three testing aids).

``create-admin`` bootstraps a firm and its first administrator. The password is never accepted as a
command-line argument (it would end up in shell history and the process list): it is read with ``getpass``
(typed twice) or, for automation, from the first line of standard input with ``--password-stdin``.

``--legal-profile {hu,in}`` chooses the jurisdiction pack of a new firm (default ``hu``; the firm gets the
profile's default document language and vision-OCR default, which is off for ``in``). ``--install-defaults``
adds the profile's default taxonomy and starter templates (audited ``firm.defaults_installed`` with
``via: "cli"``). The profile of an existing firm (``--use-existing-firm``) is changed in the admin settings,
never here.

``expire-invitation`` is a testing aid for the browser journeys (FU-23): it makes a pending invitation
expire now, so the invalid-invitation page of an expired link can be checked without changing a clock. It
selects the invitation by ``--invitation-id`` (as the admin API lists it), or by ``--firm-slug`` with
``--email`` (the invitee's address); given together, all of them must match. It never sees the invitation
token (only its hash is stored), audits ``invitation.expired`` (``via: "cli"``) in the invitation's firm, and
exits 2 when no pending invitation matches (accepted, revoked and expired ones are not pending).

``expire-lock`` is the second testing aid (FU-29): it lets the running sign-in lock of the account with
``--email`` end now and keeps its count of consecutive failed sign-ins, so the next wrong password locks for
twice as long (``api/auth.py``, ``_lock_duration``) and the second lock and the 4-hour cap can be checked in a
browser without waiting for a lock to run out. An administrator's *Unlock sign-in* resets the count instead.
It audits ``user.lock_expired`` (``via: "cli"``) in the user's firm and exits 2 for an unknown address and for
an account that is not locked (never locked, unlocked, or its lock has run out).

``queue-hearing-reminders`` is the third testing aid (FU-45): it claims and queues the e-mail reminders of the
next day's hearings of the firm ``--firm-slug`` now, whatever the firm's evening hour, as the worker's pass
does from that hour on (``services/hearing_reminders.py``); the worker then sends them. With ``--morning``
(FU-51) it queues the morning reminders of today's hearings that have not started yet instead, whatever the
firm's morning hour. A hearing already claimed is not queued twice. It writes no audit row (the worker's pass
writes none) and exits 2 for an unknown firm, a firm whose legal profile keeps no hearing diary, while e-mail
or the reminders are off, and with ``--morning`` while the firm has switched the morning reminder off.
"""

from __future__ import annotations

import argparse
import getpass
import re
import sys
import uuid
from collections.abc import Sequence
from datetime import date
from typing import TextIO

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from verdictum.config import Settings, get_settings
from verdictum.db import create_dev_schema, make_engine, make_session_factory, set_tenant
from verdictum.errors import AppError
from verdictum.languages import LEGAL_PROFILES, is_legal_profile, profile_spec
from verdictum.logging import configure_logging
from verdictum.models import DEFAULT_LOCALE, Firm, Invitation, User
from verdictum.schemas.common import clean_text, normalize_email
from verdictum.security.passwords import hash_password, password_policy_violations
from verdictum.services import audit
from verdictum.services.hearing_reminders import queue_firm_reminders_now
from verdictum.services.legal_profiles import install_profile_defaults
from verdictum.timeutils import isoformat, utcnow

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,98}[a-z0-9])?$")


class CLIError(Exception):
    """A user-facing command error (printed without a traceback)."""


def create_admin(
    session_factory: sessionmaker[Session],
    *,
    firm_name: str,
    firm_slug: str,
    email: str,
    full_name: str,
    password: str,
    mfa_required: bool = False,
    use_existing_firm: bool = False,
    legal_profile: str | None = None,
    install_defaults: bool = False,
) -> tuple[Firm, User]:
    """Create (or reuse, with ``use_existing_firm``) a firm and add an ``admin`` user to it.

    ``legal_profile`` (``None``: ``hu`` for a new firm, the firm's own profile for an existing one) must
    match an existing firm's profile. ``install_defaults`` adds the profile's missing default taxonomy and
    starter templates. The session is scoped to the firm (``set_tenant``) as soon as the firm row exists,
    before any write to a row-level-security table.
    """
    if legal_profile is not None and not is_legal_profile(legal_profile):
        raise CLIError("legal profile must be one of: " + ", ".join(LEGAL_PROFILES))
    name = clean_text(firm_name)
    if not name or len(name) > 200:
        raise CLIError("firm name must be 1-200 characters")
    if not SLUG_RE.fullmatch(firm_slug):
        raise CLIError("firm slug must be lowercase letters, digits and hyphens (max 100)")
    try:
        normalized_email = normalize_email(email)
    except ValueError as exc:
        raise CLIError("invalid e-mail address") from exc
    person = clean_text(full_name)
    if not person or len(person) > 200:
        raise CLIError("full name must be 1-200 characters")
    violations = password_policy_violations(password, email=normalized_email)
    if violations:
        raise CLIError("password rejected by policy: " + ", ".join(violations))

    with session_factory() as db:
        if db.scalar(select(User.id).where(User.email == normalized_email)) is not None:
            raise CLIError("a user with this e-mail already exists")
        firm = db.scalar(select(Firm).where(Firm.slug == firm_slug))
        if firm is not None and not use_existing_firm:
            raise CLIError(
                "a firm with this slug already exists (use --use-existing-firm to add an admin to it)"
            )
        if firm is not None and legal_profile is not None and legal_profile != firm.legal_profile:
            raise CLIError(
                f"the firm's legal profile is {firm.legal_profile!r}; change an existing firm's profile in "
                "the admin settings"
            )
        if firm is None:
            spec = profile_spec(legal_profile)
            firm = Firm(
                id=uuid.uuid4(),
                name=name,
                slug=firm_slug,
                mfa_required=mfa_required,
                legal_profile=spec.code,
                default_content_language=spec.default_content_language,
                ocr_vision_fallback=spec.vision_fallback_default,
            )
            db.add(firm)
            db.flush()
        # Row-level security: scope the session before anything is written to a tenant table.
        set_tenant(db, firm.id)
        now = utcnow()
        user = User(
            id=uuid.uuid4(),
            firm_id=firm.id,
            email=normalized_email,
            full_name=person,
            password_hash=hash_password(password),
            role="admin",
            locale=DEFAULT_LOCALE,
            is_active=True,
            mfa_enabled=False,
            failed_login_count=0,
            password_changed_at=now,
        )
        db.add(user)
        db.flush()
        audit.record(
            db,
            action="user.created",
            actor=None,
            firm_id=firm.id,
            target_type="user",
            target_id=user.id,
            details={"role": "admin", "via": "cli"},
        )
        if install_defaults:
            install_profile_defaults(db, firm, actor=None, via="cli")
        db.commit()
        return firm, user


def expire_invitation(
    session_factory: sessionmaker[Session],
    *,
    invitation_id: uuid.UUID | None = None,
    firm_slug: str | None = None,
    email: str | None = None,
) -> tuple[Firm, list[Invitation]]:
    """Make the pending invitations that match expire now (a testing aid); returns their firm and them.

    Matches by ``invitation_id``, or by ``firm_slug`` together with ``email``; every filter given must match.
    Pending means not accepted, not revoked and not expired. Re-inviting an address revokes its earlier
    pending invitations, so ``firm_slug`` + ``email`` normally matches one; should it match more, all of them
    expire. ``invitations`` and ``firms`` have no row-level security; the audit rows are written with the
    session scoped to the invitation's firm.
    """
    if invitation_id is None and (firm_slug is None or email is None):
        raise CLIError("give --invitation-id, or --firm-slug together with --email")
    now = utcnow()
    with session_factory() as db:
        query = select(Invitation).where(
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > now,
        )
        if invitation_id is not None:
            query = query.where(Invitation.id == invitation_id)
        if firm_slug is not None:
            firm_id = db.scalar(select(Firm.id).where(Firm.slug == firm_slug))
            if firm_id is None:
                raise CLIError(f"no firm with the slug {firm_slug!r}")
            query = query.where(Invitation.firm_id == firm_id)
        if email is not None:
            try:
                query = query.where(Invitation.email == normalize_email(email))
            except ValueError as exc:
                raise CLIError("invalid e-mail address") from exc
        invitations = list(db.scalars(query.order_by(Invitation.created_at, Invitation.id)))
        if not invitations:
            raise CLIError(
                "no pending invitation matches (accepted, revoked and expired invitations are not pending)"
            )
        firm = db.get(Firm, invitations[0].firm_id)
        if firm is None or any(i.firm_id != firm.id for i in invitations):  # pragma: no cover - FK, filters
            raise CLIError("the matching invitations do not belong to one firm")
        # Row-level security: scope the session before the audit rows are written.
        set_tenant(db, firm.id)
        for invitation in invitations:
            invitation.expires_at = now
            audit.record(
                db,
                action="invitation.expired",
                actor=None,
                firm_id=firm.id,
                target_type="invitation",
                target_id=invitation.id,
                details={"email": invitation.email, "role": invitation.role, "via": "cli"},
            )
        db.commit()
        return firm, invitations


def expire_lock(session_factory: sessionmaker[Session], *, email: str) -> tuple[Firm, User]:
    """End the running sign-in lock of the account with ``email`` now (a testing aid); returns its firm and
    the user.

    ``locked_until`` is set to now, as if the lock had run out, and ``failed_login_count`` is kept, so the
    next wrong password locks the account again for twice as long, up to the cap (``LOCKOUT_MAX`` of
    ``api/auth.py``). An account that is not locked is refused and left as it is. ``users`` and ``firms``
    have no row-level security; the audit row is written with the session scoped to the user's firm.
    """
    try:
        normalized_email = normalize_email(email)
    except ValueError as exc:
        raise CLIError("invalid e-mail address") from exc
    now = utcnow()
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == normalized_email))
        if user is None:
            raise CLIError("no user with this e-mail address")
        if user.locked_until is None or user.locked_until <= now:
            raise CLIError("the account is not locked (no running sign-in lock to end)")
        firm = db.get(Firm, user.firm_id)
        if firm is None:  # pragma: no cover - foreign key
            raise CLIError("the user's firm does not exist")
        # Row-level security: scope the session before the audit row is written.
        set_tenant(db, firm.id)
        user.locked_until = now
        audit.record(
            db,
            action="user.lock_expired",
            actor=None,
            firm_id=firm.id,
            target_type="user",
            target_id=user.id,
            details={"failed_count": user.failed_login_count, "via": "cli"},
        )
        db.commit()
        return firm, user


def queue_hearing_reminders(
    session_factory: sessionmaker[Session], settings: Settings, *, firm_slug: str, morning: bool = False
) -> tuple[Firm, date, int]:
    """Queue the reminders of the next day's hearings of the firm ``firm_slug`` now, or with ``morning`` the
    morning reminders of today's (a testing aid); returns the firm, the day and the hearings claimed (module
    docstring)."""
    if not settings.hearing_reminders_enabled:
        raise CLIError("hearing reminders are switched off (VERDICTUM_HEARING_REMINDERS_ENABLED=false)")
    if not settings.mail_enabled:
        raise CLIError("e-mail is off (VERDICTUM_SMTP_HOST is empty): no reminder would be sent")
    with session_factory() as db:
        firm = db.scalar(select(Firm).where(Firm.slug == firm_slug.strip().lower()))
        if firm is None:
            raise CLIError(f"no firm with the slug {firm_slug!r}")
        if not profile_spec(firm.legal_profile).hearing_diary:
            raise CLIError(f"the legal profile of firm {firm.slug} keeps no hearing diary")
        if morning and not firm.hearing_morning_reminders:
            raise CLIError(f"firm {firm.slug} has switched the morning reminder off (Admin > Settings)")
        # Row-level security: the hearings, cases, members and jobs are read and written in the firm's scope.
        set_tenant(db, firm.id)
        day, claimed = queue_firm_reminders_now(db, firm, reminder="morning" if morning else "evening")
        db.commit()
        return firm, day, claimed


def _read_password(from_stdin: bool, stdin: TextIO) -> str:
    if from_stdin:
        line = stdin.readline()
        password = line.rstrip("\r\n")
        if not password:
            raise CLIError("no password received on standard input")
        return password
    first = getpass.getpass("Password: ")
    second = getpass.getpass("Repeat password: ")
    if first != second:
        raise CLIError("passwords do not match")
    return first


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m verdictum.cli", description="Verdictum administration")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="create a firm and its first administrator")
    admin.add_argument("--firm-name", required=True)
    admin.add_argument("--firm-slug", required=True, help="unique lowercase identifier, e.g. kovacs-tarsai")
    admin.add_argument("--email", required=True)
    admin.add_argument("--full-name", required=True)
    admin.add_argument(
        "--password-stdin", action="store_true", help="read the password from stdin (first line)"
    )
    admin.add_argument(
        "--mfa-required", action="store_true", help="require MFA for every user of the new firm"
    )
    admin.add_argument("--use-existing-firm", action="store_true", help="add the admin to an existing firm")
    admin.add_argument(
        "--legal-profile",
        choices=LEGAL_PROFILES,
        default=None,
        help="legal profile of a new firm (default: hu); must match an existing firm's profile",
    )
    admin.add_argument(
        "--install-defaults",
        action="store_true",
        help="install the legal profile's default categories and starter templates",
    )
    expire = sub.add_parser(
        "expire-invitation",
        help="testing aid: make a pending invitation expire now",
        description=(
            "Testing aid for the browser journeys: make a pending invitation expire now, so that its link "
            "shows the invalid-invitation page. Select it by --invitation-id, or by --firm-slug with --email "
            "(given together, all must match). Exits 2 when no pending invitation matches."
        ),
    )
    expire.add_argument("--invitation-id", type=uuid.UUID, help="id of the invitation (admin API)")
    expire.add_argument("--firm-slug", help="the firm's slug, e.g. horvath-legal (with --email)")
    expire.add_argument("--email", help="the invitee's e-mail address (with --firm-slug)")
    lock = sub.add_parser(
        "expire-lock",
        help="testing aid: end a running sign-in lock now and keep the failure count",
        description=(
            "Testing aid for the browser journeys: let the running sign-in lock of an account end now, as "
            "if it had run out, and keep its count of failed sign-ins, so that the next wrong password locks "
            "the account for twice as long (up to 4 hours). Exits 2 for an unknown address and for an "
            "account that is not locked."
        ),
    )
    lock.add_argument("--email", required=True, help="the account's e-mail address")
    reminders = sub.add_parser(
        "queue-hearing-reminders",
        help="testing aid: queue the next day's (or with --morning today's) hearing reminders of a firm now",
        description=(
            "Testing aid for the browser journeys: claim and queue the e-mail reminders of the next day's "
            "hearings of an India-profile firm now, whatever the firm's evening hour; the worker sends "
            "them. With --morning, the morning reminders of today's hearings that have not started yet, "
            "whatever the firm's morning hour. Hearings already claimed are not queued again. Exits 2 for an "
            "unknown firm, a firm without a hearing diary, while e-mail or the reminders are off, and with "
            "--morning while the firm has switched the morning reminder off."
        ),
    )
    reminders.add_argument("--firm-slug", required=True, help="the firm's slug, e.g. deshpande-advocates")
    reminders.add_argument(
        "--morning", action="store_true", help="queue the morning reminders of today's hearings instead"
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    s = settings or get_settings()
    configure_logging(s.log_level)
    engine = make_engine(s)
    try:
        create_dev_schema(engine, s)
        factory = make_session_factory(engine)
        if args.command == "create-admin":
            password = _read_password(args.password_stdin, stdin or sys.stdin)
            firm, user = create_admin(
                factory,
                firm_name=args.firm_name,
                firm_slug=args.firm_slug,
                email=args.email,
                full_name=args.full_name,
                password=password,
                mfa_required=args.mfa_required,
                use_existing_firm=args.use_existing_firm,
                legal_profile=args.legal_profile,
                install_defaults=args.install_defaults,
            )
            print(
                f"Created admin {user.email} (user id {user.id}) in firm {firm.slug} (firm id {firm.id}, "
                f"legal profile {firm.legal_profile})",
                file=out,
            )
            if args.install_defaults:
                print("Default categories and starter templates of the legal profile are installed", file=out)
            return 0
        if args.command == "expire-invitation":
            firm, invitations = expire_invitation(
                factory, invitation_id=args.invitation_id, firm_slug=args.firm_slug, email=args.email
            )
            for invitation in invitations:
                print(
                    f"Expired invitation {invitation.id} for {invitation.email} in firm {firm.slug} "
                    f"(expires_at {isoformat(invitation.expires_at)}; testing aid)",
                    file=out,
                )
            return 0
        if args.command == "expire-lock":
            firm, user = expire_lock(factory, email=args.email)
            print(
                f"Ended the sign-in lock of {user.email} in firm {firm.slug} (locked_until "
                f"{isoformat(user.locked_until)}; failed_login_count {user.failed_login_count} kept; "
                "testing aid)",
                file=out,
            )
            return 0
        if args.command == "queue-hearing-reminders":
            firm, day, claimed = queue_hearing_reminders(
                factory, s, firm_slug=args.firm_slug, morning=args.morning
            )
            which = "morning reminders" if args.morning else "reminders"
            print(
                f"Queued the {which} of {claimed} hearing(s) on {day.isoformat()} in firm {firm.slug} "
                "(the worker sends them; testing aid)",
                file=out,
            )
            return 0
    except CLIError as exc:
        print(f"error: {exc}", file=err)
        return 2
    except (
        AppError
    ) as exc:  # a service rule (for example while installing the defaults); nothing is committed
        print(f"error: {exc.message} ({exc.code})", file=err)
        return 2
    finally:
        engine.dispose()
    return 1  # pragma: no cover - argparse enforces a known command


if __name__ == "__main__":
    raise SystemExit(main())

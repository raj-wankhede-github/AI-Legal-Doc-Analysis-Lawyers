"""Fictional demo data: ``python -m verdictum.seed`` (``make seed``; the compose ``seed`` service).

Every person, firm, company and address below is fictional. The seed builds, through the same services,
request schemas and audit events as the API:

* firm **Kovács & Társai Ügyvédi Iroda** (``kovacs-tarsai``, monthly AI budget USD 50.00) with an admin, two
  lawyers and an assistant (``…@kovacs-tarsai.example``) and one pending invitation. One lawyer has two-factor
  sign-in switched on with a random TOTP secret that is stored only encrypted and is never shown, so that
  account is for display only;
* firm **Horváth Legal Kft.** (``horvath-legal``) with an admin and one case without documents, for
  tenant-isolation demos;
* the categories (case types, procedural stages, drafting objectives) and the four default templates of
  :mod:`verdictum.services.template_library` in both firms;
* the sample case of ``samples/manifest.json`` with its five documents (uploaded with
  :func:`~verdictum.services.ingestion.pipeline.accept_upload` and processed by the ``document.ingest`` job)
  plus four metadata-only cases;
* with the offline ``demo`` AI provider only (deterministic, no API cost): the analysis steps facts → issues →
  evidence, three questions with citations, a payment demand draft and a statement of claim draft with an AI
  revision and a manual edit (versions 1-3). With ``--skip-ai``, or when another provider is configured, no
  AI content is generated, so the seed never makes a paid API call;
* the Indian demo firm **Deshpande & Associates, Advocates** (``deshpande-advocates``, legal profile ``in``,
  default document language English, AI vision OCR off, monthly AI budget USD 30.00) with an admin, an
  advocate and a clerk whose interface languages are English, Marathi and Hindi
  (``…@deshpande-advocates.example``), one pending invitation, the India taxonomy and the 25 starter
  templates, nine general and sixteen for the Debts Recovery Tribunal
  (:func:`verdictum.services.legal_profiles.install_profile_defaults`), three metadata-only cases and the
  Indian sample case of ``samples/in/manifest.json`` (English, Hindi and Marathi documents, each
  uploaded with its document language). With the demo provider: the three analysis steps, four questions
  (one in Marathi; the answers are in the case language, English), the s.138 complaint in English (an AI
  revision and a manual edit, versions 1-3) and in Marathi (version 1). ``--only hu`` / ``--only in`` seeds
  one set.

Outside production, unless ``--no-history`` is given, the demo also gets an illustrative history so that the
screens look like a firm at work rather than data created in one minute: the seeded rows are moved to
deterministic working days of the last seven weeks (the audit log keeps its real times), the users get
plausible last sign-in times, and AI usage rows labelled ``… (illustrative)`` (illustrative Claude token
counts and costs of about USD 20 over three weeks; no API call is made) fill the usage and budget pages.

Background jobs run inline (:func:`verdictum.jobs.run_pending_jobs`, limited to the two demo firms, so the
seed never works on another firm's jobs); a separate worker (compose) may claim them as well, so the seed
always waits for the domain row (document, analysis run, draft) to reach its final state, with a timeout.
Every tenant session is scoped with :func:`verdictum.db.set_tenant` (PostgreSQL RLS).

Safety rules:

* Production is refused unless ``--allow-production`` is passed **and** a password other than the public
  default is supplied (``--password-stdin`` or ``VERDICTUM_SEED_PASSWORD``): the well-known demo password
  never reaches production. The seed treats the environment as production when
  ``VERDICTUM_ENV=production`` and also when ``VERDICTUM_ENV`` is not set at all while the database is not
  SQLite. A production run must also pass the application's own production configuration checks.
* The public demo password is only used when ``VERDICTUM_PUBLIC_URL`` points to this machine (localhost).
* The password must pass the regular password policy. Only the default demo password is ever printed; a
  supplied password, invitation links, MFA secrets and the database URL never are.
* Idempotent, per set: each set (Hungarian: the two Hungarian firms; Indian: the Indian firm) has its own
  completion marker (the ``seed.completed`` audit event of ``kovacs-tarsai`` and of ``deshpande-advocates``).
  A completed set is left alone, so a database seeded before the Indian set existed only gets the Indian firm
  on the next run (add-on mode), and a run with everything in place changes nothing and exits 0. Data of an
  interrupted run is reported (exit 1) instead of being taken for a finished seed. Demo e-mail addresses
  (users and invitations) or the second Hungarian firm's slug already taken by other data are refused before
  anything is written.
* The sample files are checked against the SHA-256 and size in ``manifest.json`` (and ``in/manifest.json``)
  before the database is opened, and the verified bytes are what gets uploaded. Without ``samples/in`` the
  Indian set is skipped (``--only in`` is refused).

Exit codes: 0 done (or already seeded), 1 the seed failed or found partial data, 2 refused (environment,
configuration, password, samples).

The package re-exports the names its callers and tests use. Its modules (names with a leading underscore are
shared only between them):

* :mod:`~verdictum.seed.data`: the fictional demo data of both sets;
* :mod:`~verdictum.seed.preflight`: the checks that run before anything is written (:class:`SeedRefused`);
* :mod:`~verdictum.seed.seeder`: the seeding steps (:class:`Seeder`) and the illustrative history;
* :mod:`~verdictum.seed.cli`: the command line (:func:`main`), run by ``__main__.py``.
"""

from __future__ import annotations

from verdictum.seed.cli import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, build_parser, main
from verdictum.seed.data import (
    ADMIN_A,
    ADMIN_B,
    ADMIN_C,
    ADVOCATE_C,
    ASSISTANT_A,
    CLAIM_TITLE,
    CLERK_C,
    COMPLAINT_EDIT_SECTION,
    COMPLAINT_EDIT_TEXT,
    COMPLAINT_FEEDBACK,
    COMPLAINT_MR_TITLE,
    COMPLAINT_TITLE,
    COMPLETED_ACTION,
    FIRM_A,
    FIRM_B,
    FIRM_C,
    ILLUSTRATIVE_MODEL_LABEL,
    IN_ANALYSIS_PLAN,
    IN_QUESTIONS,
    LAWYER_A,
    MANUAL_EDIT_TEXT,
    PAYMENT_DEMAND_TITLE,
    QUESTIONS,
    REVISION_FEEDBACK,
    SEED_SETS,
    TAXONOMY,
    CaseSpec,
    FirmSpec,
    UserSpec,
    demo_emails,
    demo_users,
)
from verdictum.seed.preflight import (
    DEFAULT_PASSWORD,
    PASSWORD_ENV,
    SAMPLES_ENV,
    SeedRefused,
    check_contract,
    check_password,
    default_samples_dir,
    load_sample_sets,
    load_samples,
    read_password,
    resolve_password,
)
from verdictum.seed.seeder import Seeder, SeedError, Timeline

__all__ = [
    "ADMIN_A",
    "ADMIN_B",
    "ADMIN_C",
    "ADVOCATE_C",
    "ASSISTANT_A",
    "CLAIM_TITLE",
    "CLERK_C",
    "COMPLAINT_EDIT_SECTION",
    "COMPLAINT_EDIT_TEXT",
    "COMPLAINT_FEEDBACK",
    "COMPLAINT_MR_TITLE",
    "COMPLAINT_TITLE",
    "COMPLETED_ACTION",
    "DEFAULT_PASSWORD",
    "EXIT_FAILED",
    "EXIT_OK",
    "EXIT_REFUSED",
    "FIRM_A",
    "FIRM_B",
    "FIRM_C",
    "ILLUSTRATIVE_MODEL_LABEL",
    "IN_ANALYSIS_PLAN",
    "IN_QUESTIONS",
    "LAWYER_A",
    "MANUAL_EDIT_TEXT",
    "PASSWORD_ENV",
    "PAYMENT_DEMAND_TITLE",
    "QUESTIONS",
    "REVISION_FEEDBACK",
    "SAMPLES_ENV",
    "SEED_SETS",
    "TAXONOMY",
    "CaseSpec",
    "FirmSpec",
    "SeedError",
    "SeedRefused",
    "Seeder",
    "Timeline",
    "UserSpec",
    "build_parser",
    "check_contract",
    "check_password",
    "default_samples_dir",
    "demo_emails",
    "demo_users",
    "load_sample_sets",
    "load_samples",
    "main",
    "read_password",
    "resolve_password",
]

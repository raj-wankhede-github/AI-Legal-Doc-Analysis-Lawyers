# Data model

This is the reference for every table Verdictum stores, how the tables relate, how tenants are kept apart,
what the JSON columns contain, and what happens to data when it is deleted.

| | |
|---|---|
| **Sources of truth** | ORM models in `backend/verdictum/models/*.py`; the Alembic migrations `backend/alembic/versions/0001_initial.py` (revision `0001`, the initial schema), `0002_languages_and_legal_profile.py` (revision `0002`, the language and legal-profile columns), `0003_prefix_search_index.py` (revision `0003`, one more full-text index on PostgreSQL), `0004_firm_ai_model_settings.py` (revision `0004`, the firm's AI model and effort per feature), `0005_firm_budget_alerts.py` (revision `0005`, the AI budget alerts), `0006_batch_drafting.py` (revision `0006`, batch drafting), `0007_court_details_and_hearings.py` (revision `0007`, the court details of a case and the hearing diary, India profile) `0008_user_hearing_reminders.py` (revision `0008`, each user's choice of the hearing reminders), `0009_user_calendar_feed.py` (revision `0009`, the private calendar subscription link), `0010_case_member_calendar.py` (revision `0010`, each user's own calendar of hearings) `0011_hearing_reminder_times.py` (revision `0011`, the morning reminder and each firm's reminder times) and `0012_user_advocate_profile.py` (revision `0012`, each user's details for court papers) |
| **Databases** | PostgreSQL 16+ in production, as stated in `verdictum/db.py` (the compose stack, CI and the test script use `postgres:17-alpine`; only 17 has been tested), with UTF-8 encoding (migration `0002` refuses any other, §12); SQLite for local development and most tests |
| **Tables** | 20 application tables, plus Alembic's own `alembic_version` |
| **Status** | Describes the code as of 2026-10-17; the language and legal-profile columns of migration `0002` (Hindi, Marathi and the India legal profile, built and merged into `main` in phases; per-phase status in [the design folder](design/indic/README.md)) rechecked against the code on 2026-10-27, as were the changes of the 2026-10-27 UI audit (migration `0003`, `auth.login.mfa_pending`); `firms.ai_model_settings` (migration `0004`) added on 2026-10-28; `firm_budget_alerts` (migration `0005`) added on 2026-11-02; `firms.ai_batch_drafting` and `ai_usage.batch` (migration `0006`, batch drafting) and the batch keys of `drafts.generation_progress` and `jobs.payload` added on 2026-11-03; the court details of `cases` and the table `hearings` (migration `0007`, India profile) `users.hearing_reminders` (migration `0008`) and the calendar subscription columns of `users` (migration `0009`) added on 2026-11-16 |

Related documents: [Architecture](architecture.md) · [Building blocks](building-blocks.md) ·
[Security](security.md) · [AI pipeline](ai-pipeline.md) · [Workflows](workflows.md) ·
[Operations](operations.md)

---

## Contents

1. [Conventions](#1-conventions)
2. [Entity-relationship overview](#2-entity-relationship-overview)
3. [Detailed diagrams](#3-detailed-diagrams)
4. [Table catalogue](#4-table-catalogue)
5. [Tenant isolation and Row-Level Security](#5-tenant-isolation-and-row-level-security)
6. [PostgreSQL-only objects created by the migration](#6-postgresql-only-objects-created-by-the-migration)
7. [JSON column shapes](#7-json-column-shapes)
8. [Enumerations (CHECK constraints)](#8-enumerations-check-constraints)
9. [Sensitive data at rest](#9-sensitive-data-at-rest)
10. [Retention and deletion](#10-retention-and-deletion)
11. [Known gaps and discrepancies](#11-known-gaps-and-discrepancies)
12. [Migrations](#12-migrations)

---

## 1. Conventions

| Convention | Detail | Where |
|---|---|---|
| Primary keys | `UUID`. The application generates them with `uuid.uuid4()` (not the database). `rate_limit_buckets` is the exception: its key is a string. | `models/*.py` |
| Timestamps | Always timezone-aware UTC. The `UTCDateTime` type stores `timestamptz` on PostgreSQL. On SQLite it stores naive UTC values and re-attaches the UTC zone on read. Defaults come from `verdictum.timeutils.utcnow()`, so tests can freeze the clock. | `verdictum/db.py` |
| JSON | `JSONType` = `JSON` on SQLite and `JSONB` on PostgreSQL. | `verdictum/db.py` |
| Enumerations | Plain `varchar` columns guarded by named `CHECK` constraints (for example `ck_users_role`). The allowed values are also exported as Python tuples (`FIRM_ROLES`, `DOCUMENT_STATUSES`, …). | `models/__init__.py` |
| Constraint names | Fixed by a naming convention: `pk_<table>`, `fk_<table>_<column>_<referred>`, `uq_<table>_<columns>`, `ck_<table>_<name>`, and `ix_<table>_<column>` for single-column indexes. Composite indexes have explicit names (for example `ix_cases_firm_updated`). | `verdictum/db.py` (`NAMING_CONVENTION`) |
| Tenant column | Every table except `firms` and `rate_limit_buckets` has a `firm_id` column. Child tables repeat `firm_id` instead of inheriting it through a join, so both the application filters and the RLS policies stay simple. | all models |
| Schema management | **Production:** Alembic only (`alembic upgrade head`, run by the one-shot `migrate` container). **Development and tests:** `create_dev_schema()` creates the tables straight from the ORM metadata when `VERDICTUM_ENV` is not `production`. That path creates no RLS, no triggers and no full-text index (see §6). | `verdictum/db.py`, `backend/alembic/` |
| Migration safety | On PostgreSQL every pending migration runs in **one transaction** behind a transaction-level advisory lock (`pg_advisory_xact_lock(7265100418001)`). Concurrent upgrades therefore run one after another, and a failed upgrade leaves the schema untouched. | `backend/alembic/env.py` |

---

## 2. Entity-relationship overview

All 21 tables. Most `firm_id` links and every "created by" link to `users` are left out to keep the diagram
readable; §3 and §4 show them.

```mermaid
erDiagram
    firms ||--o{ users : "employs"
    firms ||--o{ taxonomy_items : "defines"
    firms ||--o{ invitations : "issues"
    firms ||--o{ cases : "owns"
    firms ||--o{ templates : "maintains"
    firms ||--o{ jobs : "queues"
    firms ||--o{ ai_usage : "is billed for"
    firms ||--o{ firm_budget_alerts : "is alerted through"
    firms |o--o{ audit_events : "is audited in"
    users ||--o{ auth_sessions : "signs in with"
    users ||--o{ case_members : "is member through"
    cases ||--o{ case_members : "grants access through"
    cases ||--o{ documents : "contains"
    documents ||--o{ document_pages : "has"
    document_pages ||--o{ chunks : "is split into"
    cases ||--o{ analysis_runs : "is analysed in"
    cases ||--o{ qa_exchanges : "is questioned in"
    cases ||--o{ drafts : "has"
    cases ||--o{ hearings : "is heard in"
    templates ||--o{ drafts : "shapes"
    drafts ||--o{ draft_versions : "is versioned as"
    cases |o--o{ jobs : "case_id"
    cases |o--o{ ai_usage : "case_id"
    ai_usage |o--o{ analysis_runs : "costs"
    ai_usage |o--o{ qa_exchanges : "costs"
    rate_limit_buckets {
        string key PK
    }
```

`rate_limit_buckets` has no relationships. It holds fixed-window counters keyed by strings that contain an
IP address, a user id or a hash of an e-mail address.

---

## 3. Detailed diagrams

### 3.1 Tenancy and identity

```mermaid
erDiagram
    firms ||--o{ users : "firm_id"
    firms ||--o{ taxonomy_items : "firm_id"
    firms ||--o{ invitations : "firm_id"
    firms ||--o{ auth_sessions : "firm_id"
    users ||--o{ auth_sessions : "user_id"
    users |o--o{ invitations : "invited_by_id"
    firms {
        uuid id PK
        string slug UK
        string name
        bool mfa_required
        numeric monthly_ai_budget_usd "null means unlimited"
        string legal_profile "hu or in"
        string default_content_language "hu, en, hi or mr"
        bool ocr_vision_fallback
        json ai_model_settings "null means deployment defaults"
        bool ai_batch_drafting "batch drafting, off by default"
        int hearing_reminder_hour "null means the deployment default"
        int hearing_morning_reminder_hour "null means the deployment default"
        bool hearing_morning_reminders "on by default"
    }
    users {
        uuid id PK
        uuid firm_id FK
        string email UK "lowercase, unique across all firms"
        string role "admin, lawyer or assistant"
        string password_hash "Argon2id"
        bytes mfa_secret_enc "AES-256-GCM"
        json mfa_recovery_hashes "HMAC-SHA256"
        int failed_login_count
        timestamp locked_until
    }
    auth_sessions {
        uuid id PK
        uuid user_id FK
        uuid firm_id FK
        string token_hash UK "SHA-256 of the cookie token"
        timestamp expires_at
        bool mfa_verified
        timestamp revoked_at
    }
    invitations {
        uuid id PK
        uuid firm_id FK
        string email
        string role
        string token_hash UK
        timestamp expires_at
    }
    taxonomy_items {
        uuid id PK
        uuid firm_id FK
        string kind "case_type, procedural_stage or objective"
        string key "unique per firm and kind"
        string label_hu
        string label_en
        string label_hi "optional, set for IN items"
        string label_mr "optional, set for IN items"
    }
```

### 3.2 Cases and documents

```mermaid
erDiagram
    cases ||--o{ case_members : "case_id"
    users ||--o{ case_members : "user_id"
    cases ||--o{ documents : "case_id"
    documents ||--o{ document_pages : "document_id"
    document_pages ||--o{ chunks : "page_id"
    documents ||--o{ chunks : "document_id"
    cases ||--o{ chunks : "case_id"
    cases ||--o{ hearings : "case_id"
    cases {
        uuid id PK
        uuid firm_id FK
        string title
        string reference_no
        string case_type "taxonomy key"
        string procedural_stage "taxonomy key"
        string status "open, closed or archived"
        string content_language "hu, en, hi or mr"
        string court_name "India profile; also court_case_number, cnr_number, judge_name, court_hall, filing_date, opposing_advocate"
        uuid created_by_id FK
    }
    hearings {
        uuid id PK
        uuid firm_id FK
        uuid case_id FK
        date hearing_date "court's local day"
        time hearing_time "null when not known"
        string purpose
        text outcome
        timestamptz reminder_queued_at
        timestamptz morning_reminder_queued_at
    }
    case_members {
        uuid id PK
        uuid firm_id FK
        uuid case_id FK
        uuid user_id FK
        string role "owner, editor or viewer"
        boolean in_calendar "the case is in this member's own calendar"
    }
    documents {
        uuid id PK
        uuid firm_id FK
        uuid case_id FK
        string filename "sanitised display name"
        string sha256
        string storage_key "encrypted blob name"
        string status "uploaded, processing, ready or failed"
        json warnings
        bool ocr_used
        string content_language "hu, en, hi or mr"
        string language "detected, null when unsure"
    }
    document_pages {
        uuid id PK
        uuid firm_id FK
        uuid document_id FK
        int page_no "unique per document"
        string label
        text text "normalised page text"
        string method "text, ocr, vision or docx"
        float ocr_confidence
    }
    chunks {
        uuid id PK
        uuid firm_id FK
        uuid case_id FK
        uuid document_id FK
        uuid page_id FK
        int chunk_index
        text text "exact slice of the page text"
        int char_start
        int char_end
        string language "copy of the document's content_language"
    }
```

### 3.3 AI results, drafting and operations

```mermaid
erDiagram
    cases ||--o{ analysis_runs : "case_id"
    cases ||--o{ qa_exchanges : "case_id"
    cases ||--o{ drafts : "case_id"
    templates ||--o{ drafts : "template_id"
    drafts ||--o{ draft_versions : "draft_id"
    ai_usage |o--o{ analysis_runs : "ai_usage_id"
    ai_usage |o--o{ qa_exchanges : "ai_usage_id"
    cases |o--o{ ai_usage : "case_id"
    cases |o--o{ jobs : "case_id"
    draft_versions }o..o{ ai_usage : "ai_usage_ids JSON, no FK"
    cases |o..o{ audit_events : "case_id, no FK"
    firms ||--o{ firm_budget_alerts : "firm_id"
    analysis_runs {
        uuid id PK
        uuid case_id FK
        string step "facts, issues or evidence"
        string status "queued, running, succeeded or failed"
        json result "verified model output"
        json context_info
        string prompt_version
    }
    qa_exchanges {
        uuid id PK
        uuid case_id FK
        text question
        json answer "blocks with citations"
        bool has_uncited_content
    }
    templates {
        uuid id PK
        uuid firm_id FK
        string name
        string language "hu, en, hi or mr"
        json sections
        int version
        bool is_active
        bool is_starter
    }
    drafts {
        uuid id PK
        uuid case_id FK
        uuid template_id FK
        int template_version
        string status "draft, in_review or final"
        int current_version_no
        string generation_state "idle, running or failed"
        json generation_progress
    }
    draft_versions {
        uuid id PK
        uuid draft_id FK
        int version_no "unique per draft"
        json content
        string source "ai_generate, ai_revise or manual_edit"
        text feedback
    }
    ai_usage {
        uuid id PK
        uuid firm_id FK
        string purpose
        string model
        int input_tokens
        int output_tokens
        numeric cost_usd
        string status "ok, error, refusal or truncated"
    }
    jobs {
        uuid id PK
        uuid firm_id FK
        string kind
        json payload "ids only"
        string status "queued, running, succeeded or failed"
        int attempts
        timestamp run_after
    }
    firm_budget_alerts {
        uuid id PK
        uuid firm_id FK
        date month "first day of the UTC month"
        int threshold "90 or 100, unique per firm and month"
        numeric budget_usd
        numeric spent_usd
        string email_status
        json emailed_user_ids "ids only"
    }
    audit_events {
        uuid id PK
        uuid firm_id FK "nullable"
        uuid actor_user_id FK "nullable"
        string action
        uuid case_id "no FK"
        json details
    }
```

---

## 4. Table catalogue

Notation:

* **FK** = foreign key, with its `ON DELETE` behaviour in brackets. "NO ACTION" means the referenced row
  cannot be deleted while it is still referenced.
* **RLS** = PostgreSQL Row-Level Security. See §5 for the policy.
* `timestamptz` columns are UTC.

### 4.1 Tenancy and identity

#### `firms`: tenants (law firms)

`backend/verdictum/models/tenancy.py` · `Firm` · **RLS: no** (resolved during login and session lookup,
before a tenant is known)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `name` | varchar(200) | Display name; appears in DOCX headers and the `{{firm.name}}` template placeholder |
| `slug` | varchar(100) | Unique (`uq_firms_slug`). Set by `python -m verdictum.cli create-admin --firm-slug` |
| `mfa_required` | boolean | Firm-wide MFA enforcement. Users without MFA are sent to enrolment (`mfa_enrollment_required`) |
| `monthly_ai_budget_usd` | numeric(10,2), null | `NULL` = unlimited, `0` = AI disabled. Checked by `services/usage.check_budget` (HTTP 402 `ai_budget_exceeded`) |
| `legal_profile` | varchar(8) | `hu` (default) · `in` (`ck_firms_legal_profile`). The jurisdiction pack; its behaviour is defined in code (`verdictum/languages.py`, `PROFILES`), the row stores only the code. Read and changed in the admin settings (`GET`/`PATCH /api/admin/settings`) and returned in `Me.firm` |
| `default_content_language` | varchar(5) | `hu` · `en` · `hi` · `mr` (`ck_firms_default_content_language`). Default language of new cases. Existing firms were backfilled `hu` by migration `0002`; a new row without a value gets its profile's default (`hu` for `hu`, `en` for `in`). The default of new cases and uploads; set in the admin settings |
| `ocr_vision_fallback` | boolean | Per-firm switch for the AI vision OCR fallback (the deployment setting stays the master switch). Existing firms were backfilled `true` by migration `0002`; a new row gets its profile's default (`true` for `hu`, `false` for `in`). Ingestion uses vision only when both switches are on (with the demo provider the reading is simulated, a fixed demo text at $0, since 2026-11-12, [FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)) |
| `ai_model_settings` | json (JSONB on PostgreSQL), null | The Claude model and effort per AI feature chosen by a firm administrator (migration `0004`): `{"qa": {"model": "claude-sonnet-5-5", "effort": "medium"}, …}` with the features `analysis`, `draft`, `revise`, `qa`, `ocr`. A missing feature, or `NULL` (every existing firm), runs on the deployment default. Validated by the application against an allow-list (`ai/model_choice.py`), not by the database; an entry that fails the check is ignored. Written only by `PATCH /api/admin/ai-settings` (§7.10 for its audit event) |
| `ai_batch_drafting` | boolean, default false | Batch drafting (migration `0006`, follow-up FU-8): new drafts of the firm are generated through the Message Batches API at half price. Existing and new firms get `false`. Written only by `PATCH /api/admin/ai-settings` (`batch_drafting`, audited as `firm.ai_batch_drafting_changed`); it can be switched on only where the deployment allows batches (not on Bedrock, not with `VERDICTUM_AI_BATCH_ENABLED=false`) |
| `hearing_reminder_hour`, `hearing_morning_reminder_hour` | integer, null | The firm's local hour of the hearing reminder the evening before a hearing and of the one on its morning (India profile, migration `0011`, [FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)); `NULL` is the deployment default (`VERDICTUM_HEARING_REMINDER_HOUR`, 18, and `VERDICTUM_HEARING_MORNING_REMINDER_HOUR`, 8). Written only by `PATCH /api/admin/hearing-reminders` (audited as `firm.hearing_reminders_changed`), which keeps them within 14 to 22 and 5 to 11 (the application checks the bounds, not the database). Never read in a firm without a hearing diary |
| `hearing_morning_reminders` | boolean, default true | Whether the firm sends the reminder on the morning of a hearing (migration `0011`); existing and new firms get `true`. Written by `PATCH /api/admin/hearing-reminders` (`morning_enabled`) |
| `created_at` | timestamptz | |

#### `users`: firm members

`models/tenancy.py` · `User` · **RLS: no** (login looks users up by e-mail before a tenant exists). The
application always filters by `firm_id`.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `email` | varchar(254) | **Unique across all firms**: one e-mail address belongs to exactly one firm. Stored lowercase |
| `full_name` | varchar(200) | |
| `password_hash` | varchar(255) | Argon2id (`security/passwords.py`) |
| `role` | varchar(20) | `admin` · `lawyer` · `assistant` (`ck_users_role`) |
| `locale` | varchar(5) | `en` · `hu` · `hi` · `mr` (`ck_users_locale`; `hi` and `mr` since migration `0002`, whose downgrade moves them to `en`). New accounts get `en` (`DEFAULT_LOCALE` in `models/tenancy.py`, passed by every code path that creates a user; there is no server default). An invitee gets the language of the invitation page (`hu`, `hi` or `mr` as well; the optional `locale` of the accept request, which the page sends) |
| `is_active` | boolean | Deactivation replaces deletion (see §10) |
| `mfa_enabled` | boolean | |
| `mfa_secret_enc` | bytea, null | TOTP secret, AES-256-GCM with HKDF purpose `mfa-secrets` and AAD `mfa:<user id>` |
| `mfa_pending_secret_enc` | bytea, null | Secret of an enrolment that has not been confirmed yet |
| `mfa_recovery_hashes` | JSON, null | List of HMAC-SHA256 hashes (HKDF `tokens` key) of the 10 recovery codes. A used code is removed from the list; new recovery codes (`POST /api/auth/mfa/recovery-codes`) replace the whole list |
| `mfa_last_step` | integer, null | Last accepted TOTP time step (stops a code from being replayed) |
| `failed_login_count` | integer | Lockout counter: 5 failures lock the account for 15 min, doubling up to 4 h (`api/auth.py`) |
| `locked_until` | timestamptz, null | End of the running sign-in lock; cleared by a successful sign-in and by an administrator's *Unlock sign-in* (which also resets `failed_login_count`); set to now by the CLI testing aid `expire-lock`, which keeps the count (since 2026-11-12) |
| `last_login_at` | timestamptz, null | Last completed sign-in; for an MFA user only after the second factor (a correct password alone is `auth.login.mfa_pending`) |
| `password_changed_at`, `created_at` | timestamptz | |
| `hearing_reminders` | boolean, default true | Whether the user gets the hearing reminder e-mails of the India profile (migration `0008`, [FU-46](follow-ups.md#fu-46-let-each-user-choose-whether-and-when-they-get-hearing-reminders)). Existing and new accounts get `true`; the user switches it on *Account security* (`PATCH /api/auth/me`, audited as `user.updated`). The reminder pass queues no job for a user with `false`, and a job queued before sends nothing. Never read in a firm without a hearing diary (`GET /api/auth/me` returns `null` there) |
| `hearing_reminders_morning` | boolean, default true | The same for the reminder on the morning of a hearing (migration `0011`, [FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)): existing and new accounts get `true`; `PATCH /api/auth/me` (`hearing_reminders_morning`) switches it. `hearing_reminders` keeps meaning the evening one |
| `calendar_feed_token_hash` | varchar(64), null, **unique** (`uq_users_calendar_feed_token_hash`) | The SHA-256 (hex) of the secret token of the user's calendar subscription link `/api/calendar/<token>.ics` (migration `0009`, [FU-48](follow-ups.md#fu-48-a-private-calendar-subscription-link-that-stays-up-to-date)); the token itself is stored nowhere. `NULL`: no link. Set by `POST /api/hearings/feed` (a new link replaces the old one); cleared by `DELETE /api/hearings/feed`, a password change, an administrator's *Revoke sessions* and deactivation. The public feed finds the user by it before the tenant is known (this table has no RLS) |
| `calendar_feed_created_at`, `calendar_feed_used_at` | timestamptz, null | When the current link was made, and when a calendar last fetched it (both cleared with the link) |
| `advocate_profile` | JSON (JSONB on PostgreSQL), null | The user's own details for court papers (migration `0012`): an object with the keys `name`, `designation`, `enrolment_no`, `phone`, `email` and `office_address`, only those that are set; `NULL`: none set. Written by `PUT /api/auth/me/advocate-profile` (audited as `user.updated` with the changed field names); read when the user generates a draft, for the `{{advocate.…}}` placeholders (`services/advocate_profile.py`) |

#### `taxonomy_items`: per-firm case types, procedural stages and drafting objectives

`models/tenancy.py` · `TaxonomyItem` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `kind` | varchar(30) | `case_type` · `procedural_stage` · `objective` (`ck_taxonomy_items_kind`) |
| `key` | varchar(64) | Slug that cases and templates refer to. Unique per `(firm_id, kind, key)`. The admin API accepts 2–40 characters of `a-z`, `0-9` and `_`, starting with a letter or digit. Kind and key cannot be changed after creation |
| `label_hu`, `label_en` | varchar(200) | UI labels. The admin API accepts 1–100 characters. In India-profile firms `label_hu` is not maintained: it mirrors `label_en` (the column stays `NOT NULL`, and the display chain is UI language → `en` → `hu`, `languages.pick_label`) |
| `label_hi`, `label_mr` | varchar(200), null | Hindi and Marathi labels (migration `0002`): set for the India-profile items, `NULL` for the seeded Hungarian items (a firm may add them to any item). Returned by `GET /api/taxonomy` and editable in the admin taxonomy |
| `sort_order` | integer | |
| `is_active` | boolean | Inactive keys are rejected for new cases and templates |

`cases.case_type`, `cases.procedural_stage` and the `case_type` / `procedural_stage` / `objective` columns of
`templates` hold these keys as **plain strings, without a foreign key**. `services/taxonomy.is_valid_key`
validates them when a row is written.

#### `auth_sessions`: server-side login sessions

`models/auth.py` · `AuthSession` (alias `Session`) · **RLS: no** (the session cookie is resolved before the
tenant is known)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK. Also the input to the CSRF token HMAC (`security/csrf.py`) |
| `user_id` | uuid | FK → `users` (CASCADE), indexed |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `token_hash` | varchar(64) | Unique. SHA-256 of the 256-bit token in the `vd_session` cookie. The token itself is never stored |
| `created_at`, `last_seen_at` | timestamptz | `last_seen_at` is refreshed at most once a minute (idle timeout). Since 2026-11-04 a session signed in in the background of a browser (one of up to two other accounts in the `vd_accounts` cookie) is refreshed together with the browser's active session, and set to now when the browser switches to it |
| `expires_at` | timestamptz | Absolute expiry. Rotating the session never extends it |
| `mfa_verified` | boolean | Second factor completed for this session |
| `revoked_at` | timestamptz, null | Set on logout, revocation, password change and other events |
| `ip` | varchar(64), null | Client IP (after proxy handling in `security/request_info.py`) |
| `user_agent` | varchar(300), null | Sanitised |

Index `ix_auth_sessions_user_active (user_id, revoked_at)` serves "list my active sessions" and "revoke all
sessions".

#### `invitations`: one-time links for new users

`models/auth.py` · `Invitation` · **RLS: no** (the public link is resolved by token hash)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `email` | varchar(254) | Indexed |
| `role` | varchar(20) | `admin` · `lawyer` · `assistant` |
| `token_hash` | varchar(64) | Unique. SHA-256 of the 256-bit token, which is shown to the admin once |
| `invited_by_id` | uuid, null | FK → `users` (SET NULL) |
| `expires_at` | timestamptz | Creation time + 72 h (`services/admin/invitations.py`, `INVITATION_TTL`); set to now by the CLI testing aid `expire-invitation` (since 2026-11-05) |
| `accepted_at`, `revoked_at` | timestamptz, null | Acceptance claims the row with a conditional UPDATE, so each link works only once |
| `created_at` | timestamptz | |

#### `rate_limit_buckets`: fixed-window counters

`models/auth.py` · `RateLimitBucket` · **RLS: no** (no `firm_id`)

| Column | Type | Notes |
|---|---|---|
| `key` | varchar(200) | PK, for example `login:ip:<address>`, `login:unknown:<e-mail hash>` or `ai:user:<id>`. Keys longer than 200 characters are shortened with a hash suffix |
| `window_start` | timestamptz | |
| `count` | integer | Incremented atomically with `INSERT … ON CONFLICT DO UPDATE … RETURNING` (`security/rate_limit.py`) |

### 4.2 Cases and documents

#### `cases`: the unit of access control for client matters

`models/cases.py` · `Case` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed. Also indexed together with `updated_at` (`ix_cases_firm_updated`) |
| `title` | varchar(300) | |
| `reference_no` | varchar(100), null | Firm's case number (ügyszám) |
| `case_type`, `procedural_stage` | varchar(64) | Taxonomy keys (validated, no FK) |
| `client_name`, `opposing_party` | varchar(300), null | Used by the template placeholders `{{case.client_name}}` and `{{case.opposing_party}}` (the court columns of migration `0007` by `{{case.court_name}}`, `{{case.court_case_number}}`, `{{case.cnr_number}}`, `{{case.judge_name}}`, `{{case.filing_date}}` and `{{case.opposing_advocate}}`, since 2026-12-11) |
| `description` | text, null | |
| `status` | varchar(20) | `open` (default) · `closed` · `archived` |
| `content_language` | varchar(5) | `hu` (default) · `en` · `hi` · `mr` (`ck_cases_content_language`, migration `0002`; existing rows `hu`). Default language of new uploads; set on `POST`/`PATCH /api/cases` (defaults to the firm's language). In India-profile firms also the output language of analysis and Q&A, and of drafting when there is no template or the template's language is not one of the profile's output languages (`languages.output_language_for`). Hungarian-profile firms allow only `hu` here and always get `hu` output |
| `court_name`, `judge_name`, `opposing_advocate` | varchar(300), null | Court details, **India profile only** (migration `0007`; the owner's decision of 2026-11-16): the court or forum, the judge or bench and the other side's advocate, typed by hand. `null` in Hungarian firms (the API refuses a value there, `not_available`) |
| `court_case_number`, `court_hall` | varchar(100), null | Court details (India): the court's case number and year (`RCS 412/2026`) and the court hall |
| `cnr_number` | varchar(16), null | Court details (India): the CNR number of eCourts, 16 Latin letters and digits in capitals (`MHPU010012342026`; the API removes spaces, hyphens and slashes) |
| `filing_date` | date, null | Court details (India): not after today in the firm's timezone |
| `created_by_id` | uuid | FK → `users` (NO ACTION) |
| `created_at`, `updated_at` | timestamptz | `updated_at` is set on every ORM update; adding, changing or deleting a hearing moves it too |

#### `hearings`: the hearing diary of a case (India profile)

`models/cases.py` · `Hearing` · **RLS: yes** · migration `0007`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed. Also indexed together with `hearing_date` (`ix_hearings_firm_date`: the calendar and the reminder pass) |
| `case_id` | uuid | FK → `cases` (CASCADE), indexed. The case purge deletes the rows explicitly as well |
| `hearing_date` | date | The court's local day (the profile's timezone, Asia/Kolkata), 1950-01-01 to 2999-12-31. From today on a hearing is upcoming, before it past |
| `hearing_time` | time, null | The court's local start time, whole minutes; `null` = not known (an all-day event in `.ics` files) |
| `purpose` | varchar(300), null | What the hearing is for (*Evidence of the plaintiff*) |
| `outcome` | text, null | What happened, ≤ 5,000 characters; never written to the audit log or to e-mails |
| `reminder_queued_at` | timestamptz, null | When the worker queued the e-mail reminder of the day before (`services/hearing_reminders.py`; claimed with `UPDATE … RETURNING`, so a hearing is reminded once). Moving the hearing to another day or time clears it |
| `morning_reminder_queued_at` | timestamptz, null | The same for the reminder on the morning of the day (migration `0011`, FU-51): claimed only while the hearing has not started (no time, or a time still ahead). Moving the hearing clears it too |
| `created_by_id` | uuid | FK → `users` (NO ACTION) |
| `created_at`, `updated_at` | timestamptz | |

Only firms whose legal profile keeps a hearing diary (India) get rows: the API answers `404` elsewhere. Case
members read them; editors and owners write them.

#### `case_members`: who may see a case, and with which role

`models/cases.py` · `CaseMember` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `case_id` | uuid | FK → `cases` (CASCADE), indexed |
| `user_id` | uuid | FK → `users` (CASCADE), indexed. Unique together with `case_id` |
| `role` | varchar(20) | `viewer` < `editor` < `owner` (`api/deps.py`, `CASE_ROLE_RANK`) |
| `added_by_id` | uuid, null | FK → `users` (SET NULL) |
| `in_calendar` | boolean, default false | The member put the case into their own calendar (India profile, migration `0010`, [FU-50](follow-ups.md#fu-50-each-user-keeps-their-own-calendar-of-hearings)): their Calendar page, file of upcoming hearings, subscription link and hearing reminders hold its hearings (`services/hearings.calendar_hearings`). Set by `PUT /api/cases/{id}/calendar` and, for its author, by adding a hearing; cleared by `DELETE /api/cases/{id}/calendar`; it goes with the membership when the member leaves. Never set in a Hungarian firm |
| `created_at` | timestamptz | |

Firm admins are **not** implicit members. They get case metadata and member management only
(`get_case_for_user(..., allow_admin_metadata=True)`), never case content. A non-member gets `404 not_found`,
and a member whose role is too low gets `403 forbidden`.

#### `documents`: uploaded files

`models/documents.py` · `Document` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK. Part of the blob's encryption AAD (`<firm_id>:<document_id>`) |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `case_id` | uuid | FK → `cases` (CASCADE). Indexed together with `created_at` (`ix_documents_case_created`) |
| `filename` | varchar(255) | Sanitised display name (`ingestion/validate.sanitize_filename`, at most 200 characters) |
| `mime_type` | varchar(127) | `application/pdf` or the DOCX MIME type, decided by magic bytes plus extension |
| `size_bytes` | integer | |
| `sha256` | varchar(64) | Digest of the original file. A digest that is already present in the same case adds the `duplicate_document` warning |
| `storage_key` | varchar(64) | Random 32-hex name of the encrypted blob, stored as `<storage_dir>/<firm_id>/<key[:2]>/<key>.vde` |
| `status` | varchar(20) | `uploaded` → `processing` → `ready` \| `failed`. A language change (`PATCH /api/documents/{id}`) moves a `ready` or `failed` document back to `uploaded` (§10) |
| `error_code` | varchar(64), null | For example `pdf_encrypted`, `pdf_unreadable`, `docx_unreadable`, `too_many_pages`, `macro_not_allowed`, `archive_suspicious` |
| `warnings` | JSON | List of warning codes (§7.9) |
| `page_count` | integer | |
| `ocr_used` | boolean | |
| `content_language` | varchar(5) | `hu` (default) · `en` · `hi` · `mr` (`ck_documents_content_language`, migration `0002`; existing rows `hu`). The language of the text; it selects the OCR models, the page labels and the search configuration. Set at upload (field `language`, default: the case, then the firm) or with `PATCH /api/documents/{id}` |
| `language` | varchar(10), null | Detected language: `hu`, `en`, `hi` or `mr` (or `NULL` when unsure), a heuristic from the script and function-word counts (`pipeline.detect_language`). Returned as `detected_language`; a clear disagreement with `content_language` adds the warning `language_mismatch`, and the content language is never changed |
| `uploaded_by_id` | uuid | FK → `users` (NO ACTION) |
| `created_at` | timestamptz | |
| `processed_at` | timestamptz, null | |

#### `document_pages`: extracted text per PDF page or DOCX block

`models/documents.py` · `DocumentPage` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `document_id` | uuid | FK → `documents` (CASCADE), indexed. Unique together with `page_no` |
| `page_no` | integer | PDF page number, or the DOCX block number |
| `label` | varchar(100) | PDF pages in the document's content language: `"{n}. oldal"` (hu), `"Page {n}"` (en), `"पृष्ठ {n}"` (hi, mr), always with Latin digits so the label matches `page_no` (`languages.page_label`; `parse_page_label` and the frontend's `i18n/pageLabel.ts` also read Devanagari digits). `"¶ a–b"` (a range of paragraph numbers) for DOCX blocks in every language. Prompts and citations use the stored label; the UI shows the page in the user's interface language |
| `text` | text | Canonical normalised text (`ingestion/normalize.normalize_text`). Every chunk offset points into this text. Tesseract pages (`ocr`) of a Hindi document have each `|` that Tesseract read for a danda stored as `।`, the spaces before it removed (`ingestion/extract_pdf.ocr_page_text`); a line with two or more bars is taken for a table row and stored as read. Vision pages (whose prompt writes the danda itself and `" \| "` between table cells), text-layer and DOCX text are stored as returned or extracted |
| `method` | varchar(20) | `text` (PDF text layer) · `ocr` (Tesseract) · `vision` (Claude vision fallback) · `docx` |
| `ocr_confidence` | float, null | Mean Tesseract word confidence. Below the language's threshold (60; 83 for Hindi and Marathi; `languages.LOW_CONFIDENCE_THRESHOLDS`) the document gets the `ocr_low_confidence` warning |

A DOCX has no stable pages, so its paragraphs and table rows are grouped into blocks of at most 12 units or
about 3,000 characters (`ingestion/extract_docx.py`).

**Invisible characters, ZWJ and ZWNJ.** `normalize_text` removes zero-width characters, the BOM and bidi controls
from page text before it is stored (`text.scripts.INVISIBLE_CODEPOINTS`), and search queries lose them the same way
(`normalize_query`), so hidden characters can neither spoof text nor break a match. This includes the zero-width
joiner (U+200D) and non-joiner (U+200C). In Devanagari they only select a glyph form, never another letter; the one
visible effect is that a Marathi "eyelash ra" encoded as RA + VIRAMA + ZWJ loses its ZWJ and is then rendered in
the ordinary conjunct form (a reph) instead. Unicode-correct Marathi writes the eyelash ra as `ऱ्` (U+0931 RRA +
virama), whose U+0931 is kept, and search and quote verification fold it to `र`, so both spellings still match.
Apart from NFC (which decomposes the nukta letters U+0958–U+095F into letter + nukta), Devanagari text is stored as
extracted: vowel signs, virama, nukta, the danda and Devanagari digits are not changed. The one exception is Tesseract text of Hindi
documents, described in the `text` row above.

#### `chunks`: retrieval and citation units

`models/documents.py` · `Chunk` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK. This id is what analysis sources, Q&A citations and `GET /api/chunks/{chunk_id}` point to |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `case_id` | uuid | FK → `cases` (CASCADE), indexed (`ix_chunks_case_id`). Repeated here so case-scoped selection and search need no join |
| `document_id` | uuid | FK → `documents` (CASCADE). Indexed together with `chunk_index` (`ix_chunks_document_order`) |
| `page_id` | uuid | FK → `document_pages` (CASCADE), indexed |
| `page_no` | integer | Copy of the page number |
| `chunk_index` | integer | Order within the document |
| `text` | text | Always equal to `page.text[char_start:char_end]`. At most 1,200 characters, never crosses a page boundary (`ingestion/chunking.py`) |
| `char_start`, `char_end` | integer | Offsets into `document_pages.text`. The frontend uses them to highlight passages |
| `token_estimate` | integer | `ceil(non-Devanagari characters / 3)` plus one per Devanagari code point (`text.scripts.estimate_tokens`; `ceil(len / 3)` for Hungarian and English text), a deliberately conservative estimate |
| `language` | varchar(5) | Copy of the document's `content_language` (`ck_chunks_language`, migration `0002`; existing rows `hu`). Partial full-text indexes cannot reference `documents`, so the language is stored on the chunk. Search returns it as `language` |

On PostgreSQL the migrations also create the expression GIN index `ix_chunks_fts` on
`to_tsvector('hungarian', text)` and two partial GIN indexes for English and Devanagari chunks (§6).

### 4.3 AI results

#### `analysis_runs`: one guided-analysis step for a case

`models/analysis.py` · `AnalysisRun` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `case_id` | uuid | FK → `cases` (CASCADE). Indexed together with `created_at` |
| `step` | varchar(20) | `facts` · `issues` · `evidence` |
| `status` | varchar(20) | `queued` → `running` → `succeeded` \| `failed`. A retryable AI error puts the run back to `queued` |
| `instructions` | text, null | Optional guidance from the lawyer (at most 4,000 characters) |
| `result` | JSON, null | **Verified** model output (§7.1) |
| `context_info` | JSON, null | Which passages fitted the token budget (§7.2) |
| `model` | varchar(100), null | Model id that the provider reported |
| `prompt_version` | varchar(100), null | `Prompt.ref`, i.e. `"<prompt id>@<version>"` |
| `error_code` | varchar(64), null | `ai_refused`, `ai_output_truncated`, `ai_misconfigured`, `ai_request_failed`, `no_documents_ready`, `internal_error`, … |
| `error_message` | varchar(500), null | Fixed English message for the code. It never contains document text |
| `ai_usage_id` | uuid, null | FK → `ai_usage` (SET NULL) |
| `created_by_id` | uuid | FK → `users` (NO ACTION) |
| `created_at`, `started_at`, `completed_at` | timestamptz | |

A queued or running run of the same step that is younger than 2 hours blocks a new request for that step
(`services/analysis.IN_PROGRESS_WINDOW`). Later steps read the latest *succeeded* run of the earlier steps.

#### `qa_exchanges`: questions and cited answers

`models/analysis.py` · `QAExchange` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `case_id` | uuid | FK → `cases` (CASCADE). Indexed together with `created_at` |
| `question` | text | |
| `answer` | JSON | Answer blocks with resolved native citations (§7.3) |
| `has_uncited_content` | boolean | True if some answer block has no citation but looks factual (digits, dates, amounts, or longer than 60 characters). The UI flags such answers |
| `model`, `prompt_version` | varchar(100), null | |
| `ai_usage_id` | uuid, null | FK → `ai_usage` (SET NULL) |
| `created_by_id` | uuid | FK → `users` (NO ACTION) |
| `created_at` | timestamptz | |

Only successful answers are stored. When the AI call fails, an `ai_usage` row is still committed, but no
`qa_exchanges` row is written.

### 4.4 Drafting

#### `templates`: firm-owned drafting templates

`models/drafting.py` · `Template` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed. Also indexed together with `is_active` |
| `name` | varchar(200) | |
| `description` | text, null | |
| `case_type`, `procedural_stage`, `objective` | varchar(64), null | Taxonomy keys used for filtering (validated, no FK) |
| `language` | varchar(5) | `hu` · `en` · `hi` · `mr` (`ck_templates_language`, migration `0002`). The API accepts one of the firm profile's output languages (a stored language is kept on `PUT`); `hu` for every Hungarian template |
| `sections` | JSON | Ordered section definitions (§7.4) |
| `is_active` | boolean | `DELETE /api/templates/{id}` deactivates a template; `?permanent=true` deletes the row instead, only while no draft refers to it (§10). A copy (`POST /api/templates/{id}/copy`) starts inactive, at `version` 1 |
| `is_starter` | boolean | `false` (default). Marks a starter template shipped with a legal profile, which a lawyer must review before use (migration `0002`). Set by the profile defaults installation and by `TemplateIn.is_starter`; clearing it on `PUT` (*Mark as reviewed*) also removes the starter notice from the start of `description` (`legal_content.strip_starter_disclaimer`) |
| `version` | integer | Increased by 1 on every full replacement (`PUT`) |
| `created_by_id` | uuid, null | FK → `users` (SET NULL) |
| `created_at`, `updated_at` | timestamptz | |

#### `drafts`: a document being drafted for a case

`models/drafting.py` · `Draft` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `case_id` | uuid | FK → `cases` (CASCADE). Indexed together with `created_at` |
| `template_id` | uuid | FK → `templates` (**NO ACTION**). A template that drafts use cannot be hard-deleted |
| `template_version` | integer | Template version that the generation job used |
| `title` | varchar(300) | Defaults to the template name |
| `status` | varchar(20) | `draft` · `in_review` · `final`. Only a case owner can finalise a draft or reopen a final one |
| `current_version_no` | integer | `0` until the first version exists. Updated with a compare-and-swap (`services/drafting._store_version`) |
| `generation_state` | varchar(20) | `idle` · `running` · `failed` |
| `generation_progress` | JSON, null | Progress plus the pending job request (§7.5). The API exposes only `{done, total}` |
| `generation_error_code` | varchar(64), null | |
| `instructions` | text, null | Guidance from the lawyer for generation |
| `created_by_id` | uuid | FK → `users` (NO ACTION) |
| `created_at`, `updated_at` | timestamptz | |

#### `draft_versions`: immutable snapshots of a draft

`models/drafting.py` · `DraftVersion` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `draft_id` | uuid | FK → `drafts` (CASCADE), indexed. Unique together with `version_no` |
| `version_no` | integer | 1, 2, 3, … |
| `content` | JSON | Sections, paragraphs, verified sources and review summary (§7.6) |
| `source` | varchar(20) | `ai_generate` · `ai_revise` · `manual_edit` |
| `feedback` | text, null | The lawyer's revision feedback (`ai_revise` only) |
| `ai_usage_ids` | JSON | List of `ai_usage.id` strings for every provider call of the job. **No FK** |
| `created_by_id` | uuid | FK → `users` (NO ACTION) |
| `created_at` | timestamptz | |

The application never updates a version after it is written. Every change, whether an AI revision or a manual
edit, creates a new version.

### 4.5 Operations

#### `jobs`: the background job queue (no Redis)

`models/ops.py` · `Job` · **RLS: no** (the worker claims due jobs of all firms, then scopes the handler's
session to `job.firm_id`)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed |
| `kind` | varchar(64) | `document.ingest` · `analysis.run` · `draft.generate` · `draft.revise` · `budget_alert.email` · `draft.email` · `email_change.notice` · `hearing.reminder` |
| `payload` | JSON | Ids only, never document text. At most 4 KB (`jobs.MAX_PAYLOAD_BYTES`). See §7.8 |
| `status` | varchar(20) | `queued` · `running` · `succeeded` · `failed` |
| `attempts`, `max_attempts` | integer | `max_attempts` defaults to 3. Retries back off `30 s × 2^attempts`. A run that only waits (a draft job waiting for its Message Batches result, `jobs.JobDeferred`) goes back to `queued` with a later `run_after` and does not count as an attempt |
| `run_after` | timestamptz | Indexed together with `status` (`ix_jobs_status_run_after`) for claiming |
| `locked_at`, `locked_by` | timestamptz / varchar(100) | A `running` job whose lock is older than 15 min is re-queued, or failed if it has no attempts left |
| `last_error` | varchar(500), null | `"<code>: <short message>"`. Only Verdictum's own exception messages are stored |
| `case_id` | uuid, null | FK → `cases` (SET NULL), indexed |
| `created_at`, `finished_at` | timestamptz | |

PostgreSQL claims jobs with `SELECT … FOR UPDATE SKIP LOCKED`. SQLite uses a conditional UPDATE
(`verdictum/jobs.py`, `claim_next`).

#### `ai_usage`: one row per AI provider call, successful or not

`models/ops.py` · `AIUsage` · **RLS: yes**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE), indexed. Also indexed together with `created_at` (monthly budget and usage reports) |
| `user_id` | uuid, null | FK → `users` (SET NULL) |
| `case_id` | uuid, null | FK → `cases` (SET NULL). The cost record outlives the case |
| `purpose` | varchar(50) | `analysis.facts` · `analysis.issues` · `analysis.evidence` · `qa` · `draft.generate` · `draft.revise` · `ocr.vision` (`services/usage.AI_PURPOSES`) |
| `provider` | varchar(30) | `anthropic` · `bedrock` · `demo` |
| `model` | varchar(100) | The demo provider reports `demo-offline` |
| `input_tokens`, `output_tokens` | integer | `input_tokens` excludes cached tokens (Claude API semantics) |
| `cache_creation_input_tokens`, `cache_read_input_tokens` | integer | Prompt-cache accounting. Cache writes are the total of 5-minute and 1-hour writes; `cost_usd` prices each lifetime at its own rate |
| `cost_usd` | numeric(12,6) | Computed by `ai/pricing.cost`. Unknown models are priced at the most expensive known rate |
| `latency_ms` | integer | |
| `status` | varchar(20) | `ok` · `error` · `refusal` · `truncated` |
| `error_code` | varchar(64), null | |
| `request_id` | varchar(200), null | The provider's request id, for support cases; for a batch call the batch id (`msgbatch_…`) |
| `batch` | boolean, default false | The call ran through the Message Batches API (batch drafting, migration `0006`): `cost_usd` is already half the normal price (`ai/pricing.BATCH_PRICE_FACTOR`) and `latency_ms` is the time from submission to result. A request that expired or errored in its batch gets a row with status `error` and no tokens |
| `created_at` | timestamptz | |

#### `firm_budget_alerts`: the first time a firm reached 90% and 100% of its monthly AI budget in a month

`models/ops.py` · `FirmBudgetAlert` · **RLS: yes** · migration `0005` (2026-11-02, follow-up FU-2)

One row per firm, UTC month and threshold, written by `services/usage.py` after a charged usage row when the
firm's spend in that month reaches the threshold of a budget above 0. The row is claimed with
`INSERT … ON CONFLICT DO NOTHING … RETURNING` on the unique key (`claim_budget_alert`) after a `FOR NO KEY UPDATE`
lock on the firm row, so concurrent requests and jobs create it once; only the request that created it writes the
audit event `firm.ai_budget_threshold_reached` and queues the `budget_alert.email` job, in the same transaction as
the usage row. The job (`services/budget_alerts.py`) updates the e-mail columns.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid | FK → `firms` (CASCADE). Leading column of the unique key |
| `month` | date | First day of the UTC month |
| `threshold` | smallint | `90` or `100` (`ck_firm_budget_alerts_threshold`). Unique together with `firm_id` and `month` (`uq_firm_budget_alerts_firm_id_month_threshold`) |
| `budget_usd` | numeric(10,2) | The budget when the threshold was reached, in US$. A budget raised later in the month does not create a second row for the same threshold |
| `spent_usd` | numeric(12,6) | The month's spend at that moment, including the usage row that reached it, in US$ |
| `email_status` | varchar(30) | `pending` (job queued) · `sent` · `skipped_no_smtp` (e-mail off) · `skipped_no_recipients` (no active administrator) · `superseded` (a 90% alert once the 100% alert of the month exists) · `failed` (`ck_firm_budget_alerts_email_status`) |
| `emailed_at` | timestamptz, null | When the e-mail had reached every active administrator |
| `emailed_user_ids` | JSON, null | Ids (strings) of the administrators the e-mail has reached, so a retried job writes to nobody twice. Never addresses |
| `created_at` | timestamptz | |

#### `audit_events`: append-only security and audit log

`models/ops.py` · `AuditEvent` · **RLS: yes**, with special INSERT rules (§5). On PostgreSQL the table is
**append-only** (§6).

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `firm_id` | uuid, null | FK → `firms` (NO ACTION). `NULL` for events without a known firm, for example a failed login for an unknown e-mail |
| `actor_user_id` | uuid, null | FK → `users` (NO ACTION), indexed. `NULL` for system and CLI actions |
| `action` | varchar(100) | Indexed. Dotted name, for example `auth.login.success` or `case.deleted` (list below) |
| `target_type`, `target_id` | varchar(50) / varchar(100), null | |
| `case_id` | uuid, null | Indexed, **deliberately without an FK**, so the history survives case deletion |
| `ip` | varchar(64), null | |
| `user_agent` | varchar(300), null | |
| `details` | JSON, null | Sanitised (§7.10) |
| `created_at` | timestamptz | Indexed together with `firm_id` |

Action names written by the code (2026-10-17, rechecked 2026-10-27, 2026-11-04, 2026-11-05, 2026-11-12 and 2026-11-16;
the `firm.*` and `document.language_changed` actions came with the India legal profile, `auth.login.mfa_pending` with
the UI audit of 2026-10-27, `auth.account.switched` with switching between signed-in accounts on 2026-11-04,
`auth.mfa.recovery_codes_regenerated` with new recovery codes and `invitation.expired` with the CLI testing aid
`expire-invitation` on 2026-11-05, `user.lock_expired` with the CLI testing aid `expire-lock` on 2026-11-12,
`analysis.exported` and `qa.exported` with the Word export of analysis runs and questions and answers on 2026-11-16):
`analysis.exported`, `analysis.requested`, `audit.exported`, `auth.account.switched`, `auth.login.failure`,
`auth.login.locked`, `auth.login.mfa_pending`, `auth.login.success`, `auth.logout`, `auth.mfa.disabled`,
`auth.mfa.enabled`, `auth.mfa.failure`, `auth.mfa.recovery_codes_regenerated`, `auth.mfa.verified`,
`auth.password.changed`, `auth.password.failure`, `auth.session.revoked`, `case.created`, `case.deleted`, `case.hearing.added`,
`case.hearing.deleted`, `case.hearing.updated`,
`case.member.added`, `case.member.removed`, `case.member.updated`, `case.updated`, `document.deleted`,
`document.downloaded`, `document.language_changed`, `document.uploaded`, `draft.created`, `draft.deleted`,
`draft.edited`, `draft.exported`, `draft.revised`, `draft.status_changed`, `draft.updated`,
`firm.ai_budget_threshold_reached` (a system event without actor, since 2026-11-02), `firm.ai_batch_drafting_changed`,
`firm.ai_model_settings_changed`, `firm.defaults_installed`, `firm.hearing_reminders_changed` (since 2026-11-16: the
firm's hearing reminder times, `{fields, …}` with `{previous, new}` per changed field), `firm.legal_profile_changed`,
`hearing.calendar_added`
and `hearing.calendar_removed` (since 2026-11-16: a case put into or taken out of a user's own calendar, target the
case, `{via: "user" | "hearing_added"}`), `hearing.calendar_downloaded`, `hearing.feed_created`,
`hearing.feed_revoked`, `invitation.accepted`,
`invitation.expired` (a system event without actor, written by the CLI testing aid), `invitation.revoked`,
`job.retried`, `qa.asked`, `qa.exported`, `seed.completed` (only the demo seed: one per demo set, the set's completion
marker), `settings.updated`, `taxonomy.created`, `taxonomy.updated`, `template.created`, `template.deleted` (since
2026-11-12), `template.updated`, `user.created`, `user.deactivated`, `user.invited`, `user.mfa_reset`,
`user.reactivated`, `user.lock_expired` (a system event without actor, written by the CLI testing aid), `user.unlocked`,
`user.updated`, `usage.exported` (since 2026-11-16: the AI usage CSV export, `{period: {from, to},
rows}`), `user.email_changed`(since 2026-11-16: an administrator changed the sign-in address, `{old_email, new_email, revoked_sessions,
kept_current}`).


The only write API is `services/audit.record`. It adds the event to the caller's session, so the event commits
in the same transaction as the change it describes.

---

## 5. Tenant isolation and Row-Level Security

Isolation works in two layers:

1. **Application filters (primary control, every database).** Every query filters on
   `firm_id == auth.firm_id`. Case content is loaded through `api/deps.get_case_for_user` or
   `load_case_scoped`, which also check case membership.
2. **PostgreSQL RLS (defence in depth).** `api/deps._resolve_auth` calls `verdictum.db.set_tenant(db,
   user.firm_id)`. It stores the firm in `session.info["firm_id"]`, and an `after_begin` hook runs
   `SELECT set_config('app.firm_id', :fid, true)` at the start of **every transaction**. The setting is
   transaction-local, so it cannot leak through the connection pool. The worker does the same with
   `job.firm_id`.

Policy `tenant_isolation`, created on every RLS table with `ENABLE` **and** `FORCE ROW LEVEL SECURITY` (so the
table owner is bound by it too):

```sql
USING      (firm_id = NULLIF(current_setting('app.firm_id', true), '')::uuid)
WITH CHECK (firm_id = NULLIF(current_setting('app.firm_id', true), '')::uuid)
```

Without a tenant, these tables return zero rows and reject writes (fail closed).

Migration `0005` added the tenant table `firm_budget_alerts` with ENABLE and FORCE RLS, the `tenant_isolation` policy
and the same grants as the other tenant tables; migration `0007` did the same for `hearings` (its court details live in
`cases`, which keeps its policy of `0001`). The worker's hearing-reminder pass lists the firms (`firms` has no RLS) and
claims each India firm's hearings under that firm's tenant. Migration `0010` backfills `case_members.in_calendar` the
same way: `FORCE` binds the schema owner who runs it, so it sets each firm's tenant in turn (`set_config(…, true)`)
and clears it at the end. Migration `0002` (§12) added no table. Its new columns live
in tables that already have the `tenant_isolation` policy (`cases`, `documents`, `chunks`, `taxonomy_items`,
`templates`) or are exempt from RLS by design (`firms`, `users`), and the table-level grants cover new columns. Code
that writes tenant rows outside an HTTP request sets the tenant itself before its first write: the worker per job,
`python -m verdictum.cli create-admin` right after the firm row exists, and the demo seed per firm. Installing a legal
profile's default taxonomy and templates (`services/legal_profiles.py`) refuses to run unless the session is already
scoped to that firm (`TenantNotSetError`); it never sets the tenant itself.

| Table | `firm_id` | RLS | Why |
|---|---|---|---|
| `firms` | (is the tenant) | no | Read during login and session resolution |
| `users` | yes | no | Login looks users up by e-mail before a tenant exists |
| `auth_sessions` | yes | no | The cookie is resolved before a tenant exists |
| `invitations` | yes | no | The public link is resolved by token hash |
| `rate_limit_buckets` | no | no | Keyed by IP address, user id or e-mail hash |
| `jobs` | yes | no | The worker claims jobs across firms, then scopes the handler session |
| `taxonomy_items`, `cases`, `case_members`, `documents`, `document_pages`, `chunks`, `analysis_runs`, `qa_exchanges`, `templates`, `drafts`, `draft_versions`, `ai_usage`, `firm_budget_alerts`, `hearings` | yes | **yes** | `tenant_isolation` |
| `audit_events` | yes (nullable) | **yes** | `tenant_isolation`, plus `audit_insert_untenanted` (below) |

`audit_events` also has the INSERT-only policy `audit_insert_untenanted`:
`WITH CHECK (firm_id IS NULL OR <tenant> IS NULL)`. It allows:

* rows with `firm_id IS NULL`, which the application role can never read back;
* rows for any firm **while no tenant is set**. Login, lockout, invitation acceptance and the CLI bootstrap
  record events before a tenant exists. Once a tenant is set, writing an audit row for another firm is
  rejected.

**Database roles.** The application connects as a least-privilege role (`VERDICTUM_DB_APP_ROLE`, default
`verdictum_app`, created by `deploy/postgres/init/01-roles.sh`). It gets SELECT, INSERT, UPDATE and DELETE on
every application table except `audit_events`, where it gets SELECT and INSERT only. It also gets USAGE and
SELECT on sequences. It has no rights on `alembic_version`, no TRUNCATE and no DDL. Only the one-shot `migrate`
container uses the schema-owner role. If the app role does not exist, as in single-role development databases,
the migration skips the grants with a warning. The role name can be overridden per run with
`alembic -x app_role=NAME`; it must be a plain lowercase identifier. See [Deployment](deployment.md) for the
role setup.

Verified by `backend/tests/test_postgres_rls.py` (every test marked `postgres`) and the `postgres`-marked tests
in `backend/tests/test_migrations.py`. They need `VERDICTUM_TEST_DATABASE_URL` and are skipped without it.
They cover: tenant-only visibility, zero rows without a tenant, a malformed tenant failing closed, rejected
cross-tenant writes, the owner being bound by RLS, append-only audit rows (also for the owner), no DDL or
BYPASSRLS for the app role, no leak through the connection pool, a full API-plus-worker flow on an RLS
database, index use for case search under RLS, no drift between the migrated schema and the ORM, a complete
downgrade, and concurrent upgrades that run one after another. For migration `0002` they also cover the
refusal on a LATIN2 database, the backfill of existing rows, the downgrade to the exact `0001` schema (with the
locale fallback), the CLI's `create-admin --legal-profile in --install-defaults` and a concurrent profile switch
plus defaults installation as the application role (`tests/test_postgres_profiles.py`), and two concurrent
language changes of one document (`tests/test_postgres_document_language.py`: one wins, one job, the other gets
409). For migration `0005`: the downgrade to the exact `0004` schema, and, as the application role, two requests
that reach the AI budget at the same time (one alert, one audit event and one job per threshold), a request that
waits for the firm lock and counts the cost of the one before it, and alerts invisible to another firm
(`tests/test_postgres_budget_alerts.py`).

---

## 6. PostgreSQL-only objects created by the migration

`backend/alembic/versions/0001_initial.py` creates these objects only on PostgreSQL (guarded by dialect), and
`0002_languages_and_legal_profile.py` adds the two partial full-text indexes. They are not part of the ORM metadata,
so SQLite development databases do not have them. Migration `0002` also requires a UTF-8 database
(`server_encoding = UTF8`): its first statement is a `DO` block that aborts the migration otherwise, before anything
has changed.

| Object | Purpose |
|---|---|
| Index `ix_chunks_fts`: `GIN (to_tsvector('hungarian', text))` on `chunks` | Full-text search. `services/search.py` uses exactly this expression. **Caveat from the migration and the tests:** under RLS PostgreSQL does not use this index, because the `@@` operator is not LEAKPROOF. Case-scoped search under the application role uses `ix_chunks_case_id` instead. The GIN index serves sessions that are not subject to RLS (maintenance, reporting). `alembic/env.py` hides it from autogenerate (`MIGRATION_ONLY_INDEXES`) |
| Partial indexes `ix_chunks_fts_en`: `GIN (to_tsvector('english', text)) WHERE language = 'en'`, and `ix_chunks_fts_deva`: `GIN (to_tsvector('simple', translate(text, …))) WHERE language IN ('hi', 'mr')` (migration `0002`) | English and Devanagari (Hindi, Marathi) search. The `translate` folds Devanagari digits to Latin digits, the danda and double danda to a space, chandrabindu to anusvara and the nukta letters ऩ ऱ ऴ to न र ळ, and removes the nukta; its literals equal `verdictum.text.scripts.SEARCH_FOLD_FROM` / `SEARCH_FOLD_TO` (checked by a test). `services/search.py` builds exactly these expressions: one `OR` branch per language with a literal language check equal to the index predicate (a case with Hungarian documents only has no language predicate and uses the `ix_chunks_fts` expression, since 2026-10-27 together with the prefix arm on the expression of `ix_chunks_fts_simple`). Hungarian and English text is not folded: a query with Devanagari digits is searched there in both digit forms on the query side (`websearch_to_tsquery(q) || websearch_to_tsquery(q_latin)`, 2026-10-26), a constant `tsquery` the same indexes serve, so no index changed. The `@postgres` tests assert that the indexes are used outside RLS; under RLS the caveat above applies. Also hidden from autogenerate |
| Index `ix_chunks_fts_simple`: `GIN (to_tsvector('simple', text))` on every chunk (migration `0003`) | The prefix arm of the Hungarian and English search (2026-10-27): a word also matches by the prefix of its stem, as on SQLite, which finds what the Snowball stemmer reduces differently (`kötbért`), phrases across hyphenated words and the later groups of hyphenated numbers. Not partial, because the statement of a Hungarian-only case has no language predicate. With it the Hungarian and English statements stay index-served outside RLS (a `BitmapOr` with `ix_chunks_fts` or `ix_chunks_fts_en`); under RLS the caveat above applies. Also hidden from autogenerate |
| Policies `tenant_isolation` (13 tables) and `audit_insert_untenanted` | §5 |
| Function `audit_events_reject_change()` (plpgsql, `search_path = pg_catalog`) | Raises `insufficient_privilege` |
| Row trigger `audit_events_append_only` (`BEFORE UPDATE OR DELETE`) | Rejects changes to audit rows for **every** role, the table owner included, as long as the trigger exists. The application role cannot remove it (it does not own the table and has no DDL rights). The schema-owner role that `migrate` uses owns the table, so it (or a superuser) could drop or disable the trigger: keep the owner credentials out of the running application |
| Statement trigger `audit_events_no_truncate` (`BEFORE TRUNCATE`) | Rejects TRUNCATE |
| Grants to the app role | §5 |

The four full-text indexes, as the migrations create them (the `0002` statements are one line each in the code;
the `translate()` literals equal `sql_unicode_literal(SEARCH_FOLD_FROM)` and `sql_unicode_literal(SEARCH_FOLD_TO)`
of `verdictum.text.scripts`):

```sql
-- 0001: every chunk, Hungarian configuration
CREATE INDEX ix_chunks_fts ON chunks USING GIN (to_tsvector('hungarian', text));

-- 0002: English chunks only
CREATE INDEX ix_chunks_fts_en ON chunks USING GIN (to_tsvector('english', text)) WHERE language = 'en';

-- 0002: Hindi and Marathi chunks only, Devanagari-folded text with the 'simple' configuration
CREATE INDEX ix_chunks_fts_deva ON chunks USING GIN
  (to_tsvector('simple', translate(text,
     U&'\0966\0967\0968\0969\096A\096B\096C\096D\096E\096F\0964\0965\0901\0929\0931\0934\093C',
     U&'0123456789  \0902\0928\0930\0933')))
  WHERE language IN ('hi', 'mr');

-- 0003: every chunk, 'simple' configuration (the prefix match of Hungarian and English search)
CREATE INDEX ix_chunks_fts_simple ON chunks USING GIN (to_tsvector('simple', text));
```

The first argument lists the ten Devanagari digits, the danda and double danda, chandrabindu, the three
NFC-composed nukta letters and, last, the nukta; the second maps them to `0`–`9`, two spaces, anusvara and the
three base letters. The nukta has no counterpart, so `translate()` deletes it. `ix_chunks_fts` predates the
language column and indexes every chunk; search uses its expression for Hungarian chunks only. A new search
configuration needs a new partial index in a new migration, an entry in `MIGRATION_ONLY_INDEXES`
(`backend/alembic/env.py`) and the same expression in `services/search.py`.

`0001`'s `downgrade()` reverses all of these and then drops the tables. `0002`'s `downgrade()` drops its two indexes,
its CHECK constraints and its columns, and moves users with the locale `hi` or `mr` to `en` (§12). `0003`'s
`downgrade()` drops `ix_chunks_fts_simple`.

---

## 7. JSON column shapes

The shapes below come from `backend/verdictum/ai/schemas/*`, `ai/verification.py`, `ai/context.py`,
`services/qa.py`, `services/drafting.py` and `services/templates.py`. Treat field names as **API surface**:
the frontend renders them, and its normalisers (`frontend/src/features/*/normalize.ts`) parse them defensively.

### 7.1 `analysis_runs.result`: verified analysis output

The step's output schema (`ai/schemas/analysis.py`: `FactsOutput`, `IssuesOutput`, `EvidenceOutput`)
after `ai/verification.annotate` has run. Annotation changes the raw output in three ways:

* every `sources` list is replaced by **verified sources** (shape below; duplicates dropped, at most 20 per
  item);
* the object that owns a `sources` list gets a server-computed `support`: `supported` (at least one quote
  verified), `unverified` (sources given, none verified) or `no_source`. A `support` value supplied by the
  model or the client is ignored;
* a top-level `review` summary is added: `{items_total, supported, unverified, no_source}`.

**Verified source** (`ai/verification.VerifiedSource.to_dict`):

```json
{
  "ref": "S12",
  "quote": "verbatim text the model quoted",
  "verified": true,
  "score": 100.0,
  "chunk_id": "uuid or null",
  "document_id": "uuid or null",
  "filename": "string or null",
  "page_no": 1,
  "label": "1. oldal"
}
```

`ref` is request-local (`S1`, `S2`, … are numbered per AI call) and means nothing after the request. The
frontend follows `chunk_id`. A ref the model invented resolves to nothing: `verified=false`, `score=0`, and
the location fields are `null`.

**Facts step** (example abbreviated, values elided):

```json
{
  "case_summary": "…",
  "parties":   [{"name": "…", "role": "megrendelő", "details": "…", "sources": [], "support": "no_source"}],
  "timeline":  [{"date": "YYYY-MM-DD", "date_precision": "day", "description": "…", "sources": [], "support": "…"}],
  "amounts":   [{"amount": "…", "currency": "HUF", "description": "…", "sources": [], "support": "…"}],
  "claims":    [{"description": "…", "claimant": "…", "sources": [], "support": "…"}],
  "documents": [{"document_ref": "D1", "doc_type": "vállalkozási szerződés", "summary": "…"}],
  "open_questions": ["…"],
  "review": {"items_total": 0, "supported": 0, "unverified": 0, "no_source": 0}
}
```

| Step | Top-level keys | Objects that carry `sources` + `support` | Enumerations |
|---|---|---|---|
| `facts` | `case_summary`, `parties[]`, `timeline[]`, `amounts[]`, `claims[]`, `documents[]`, `open_questions[]`, `review` | party, timeline event, amount, claim (`documents[]` entries have no sources) | `date_precision`: `day` · `month` · `year` · `unknown` |
| `issues` | `overall_assessment`, `issues[]`, `review` | each entry of `issues[].supporting_points[]` and `issues[].counter_arguments[]` (`{text, sources, support}`) | `position_strength`: `strong` · `moderate` · `weak` · `unclear` |
| `evidence` | `items[]`, `missing_evidence[]`, `contradictions[]`, `review` | evidence item, contradiction | `items[].status`: `supported` · `partially_supported` · `unsupported` · `contradicted`; `missing_evidence[].priority`: `high` · `medium` · `low` |

An issue also has `title`, `description`, `legal_basis[]` (strings such as `"Ptk. 6:238. §"`; provisions the
model is unsure of carry `" (ellenőrizendő)"`) and `evidence_needed[]`. An evidence item also has `claim`,
`gap` and `recommended_evidence`.

> `evidence.items[].status` is the model's legal assessment. `support` is the server's check that the quotes
> exist in the cited passages. They are separate fields.

### 7.2 `analysis_runs.context_info` (also `qa_exchanges.answer.context_info`)

`ai/context.PassageSelection.context_info()`:

```json
{"included_passages": 42, "total_passages": 57, "truncated": true, "estimated_tokens": 148500,
 "excluded_duplicates": 1}
```

`truncated: true` means not every passage fitted `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET` (default 150,000
estimated tokens). The UI must show this. Nothing is dropped silently. `excluded_duplicates` (since 2026-11-16;
missing, and read as 0, in older rows) is the number of documents left out as possible duplicates: copies with
the warning `duplicate_document` whose original is still in the case; `total_passages` does not count their
passages ([AI pipeline §6](ai-pipeline.md#6-context-selection-and-token-budget)).

### 7.3 `qa_exchanges.answer`

Built by `services/qa.resolve_answer` from the provider's native citations:

```json
{
  "blocks": [
    {
      "text": "answer text block",
      "citations": [
        {"chunk_id": "uuid", "document_id": "uuid", "filename": "…", "page_no": 3,
         "label": "3. oldal", "cited_text": "…"}
      ]
    }
  ],
  "context_info": {"included_passages": 0, "total_passages": 0, "truncated": false, "estimated_tokens": 0,
                   "excluded_duplicates": 0}
}
```

Each block has at most 20 citations, and `cited_text` is cut at 4,000 characters. Citations that point
outside the request are dropped and logged, with ids and indexes only.

### 7.4 `templates.sections`

An ordered list of 1–20 sections (`schemas/templates.py`, normalised by `services/templates.template_sections`):

```json
[
  {"key": "fejlec", "title": "Fejléc", "kind": "fixed", "instructions": "",
   "fixed_text": "{{firm.name}}\n\n…", "required": true},
  {"key": "tenyallas", "title": "Tényállás", "kind": "ai",
   "instructions": "…grounding rules…", "fixed_text": "", "required": true}
]
```

| Field | Rule |
|---|---|
| `key` | `^[a-z0-9_]{2,40}$`, unique within the template |
| `title` | 1–200 characters |
| `kind` | `ai` (written by the model) or `fixed` (firm boilerplate) |
| `instructions` | Up to 4,000 characters. Required for `ai` sections |
| `fixed_text` | Up to 8,000 characters. Required for `fixed` sections. Only the 18 allowlisted placeholders are replaced, by plain single-pass string replacement (no template engine): `{{case.title}}`, `{{case.reference_no}}`, `{{case.client_name}}`, `{{case.opposing_party}}`, `{{today}}` and `{{firm.name}}`; the court details of the case (`{{case.court_name}}`, `{{case.court_case_number}}`, `{{case.cnr_number}}`, `{{case.judge_name}}`, `{{case.filing_date}}`, `{{case.opposing_advocate}}`); and the drafting user's `users.advocate_profile` (`{{advocate.name}}`, falling back to `full_name`, `{{advocate.designation}}`, `{{advocate.enrolment_no}}`, `{{advocate.phone}}`, `{{advocate.email}}`, `{{advocate.office_address}}`), the last twelve since 2026-12-11. An unknown placeholder stays verbatim and flags its paragraph; a placeholder whose case field or advocate detail is empty becomes a flagged `[[HIÁNYZÓ: …]]` marker (`[[MISSING: …]]` in an English, Hindi or Marathi template) |
| `required` | Default `true`. When an AI call for an optional section (`false`) fails, the section gets one flagged `[[HIÁNYZÓ: …]]` paragraph (`[[MISSING: …]]` in an English, Hindi or Marathi draft) and generation continues |

### 7.5 `drafts.generation_progress`

The API exposes only `{done, total}`. Internally the column also holds the pending job request and partial
results. This lets a retried or resumed job continue after the last completed section, and keeps lawyer
feedback out of the 4 KB job payload.

```json
{
  "done": 3,
  "total": 10,
  "request": {"id": "32-hex", "kind": "generate", "user_id": "uuid", "batch": false,
              "ai_choice": {"model": "claude-opus-5-5", "effort": "high"}},
  "partial": {
    "fingerprint": {"template_version": 2},
    "sections": {"fejlec": {"key": "fejlec", "title": "…", "kind": "fixed", "paragraphs": [], "missing_information": []}},
    "usage_ids": ["uuid"],
    "truncated": true,
    "batch": {"section": "tenyallas", "batch_id": "msgbatch_…", "custom_id": "draft-<32 hex>-3",
              "provider": "anthropic", "model": "claude-opus-5-5", "submitted_at": "2026-11-03T09:00:00+00:00",
              "selection": {"passages": [["chunk uuid", "D1"], ["chunk uuid", "D1"]], "total": 40,
                            "truncated": false, "estimated_tokens": 11200}}
  }
}
```

* A **revision** request is `{"id", "kind": "revise", "user_id", "base_version_no", "section_keys": [...],
  "feedback": "…"}`, and its fingerprint is `{"base_version_no": n}`.
* `request.ai_choice` is the model and effort the job resolved when it first ran (`ai/model_choice.py`). An
  automatic retry or a stale-lock re-queue takes it up again while it is still allowed, so all sections of one
  draft come from one model; an administrator's retry of a failed job resolves the firm's current choice and
  overwrites it.
* `request.batch` (generation only, since 2026-11-03) says whether the draft is generated through the Message
  Batches API: set from the firm's `ai_batch_drafting` when the draft is created, kept through automatic
  retries, and resolved again on an administrator's retry (which drops `ai_choice` and `batch` before the job
  runs, [OB-7](open-bugs.md#ob-7-an-administrators-retry-of-a-failed-draft-job-kept-the-model-the-job-had-pinned)).
  `DraftSummary.generation_mode` is `batch` while it is `true`.
* `partial.batch` is the batch a generation job waits for: the section, the batch id and `custom_id`, the provider
  and model it was submitted to, the submission time, and the passage selection as chunk ids with their document
  refs (`ai/context.selection_record`), so the result's refs resolve to the passages the model saw
  (`restore_selection`), even if documents changed meanwhile. A re-run with a pending batch for the section
  checks that batch instead of submitting another; the key is removed when the result is collected or the
  request failed.
* A job whose `request_id` no longer matches `request.id` is obsolete (superseded) and does nothing.
* **On success** the column is reset to `{"done": total, "total": total}`.
* **On failure** the request and partial results are kept so an administrator can retry the job
  (`POST /api/admin/jobs/{job_id}/retry`).

### 7.6 `draft_versions.content`

Built by `services/drafting.build_content` (also documented in `schemas/drafts.py`):

```json
{
  "sections": [
    {
      "key": "tenyallas", "title": "Tényállás", "kind": "ai",
      "paragraphs": [
        {"id": "p-1a2b3c4d", "text": "…", "sources": [],
         "support": "unverified", "needs_review": true,
         "review_note": "…", "edited": false}
      ],
      "missing_information": ["…"]
    }
  ],
  "missing_information": ["…"],
  "review": {"paragraphs_total": 0, "supported": 0, "unverified": 0, "no_source": 0,
             "fixed": 0, "needs_review": 0, "flagged": 0},
  "context": {"included_passages": 0, "total_passages": 0, "truncated": false, "excluded_duplicates": 0},
  "generation": {"model": "…", "prompt_version": "draft_section@…", "template_version": 1}
}
```

| Field | Meaning |
|---|---|
| `paragraphs[].id` | `"p-"` + 8 hex characters, unique within the draft. Manual edits address paragraphs by this id |
| `paragraphs[].sources` | Verified sources (§7.1). Always empty for `fixed` sections |
| `paragraphs[].support` | Same rule as §7.1. Fixed paragraphs are always `no_source` |
| `paragraphs[].needs_review` | Forced to `true` while the text contains a `[[HIÁNYZÓ: …]]` or `[[MISSING: …]]` placeholder (a Hindi or Marathi keyword the model wrote is stored as `[[MISSING: …]]`) |
| `paragraphs[].review_note` | Why the paragraph is flagged, or `null`: the model's note (at most 1,000 characters), or a note the service writes (`ai/output_text.DRAFT_TEXTS`): a missing-data marker, a flag the lawyer set by hand, or for fixed paragraphs, in the template's language, the empty case fields by name ("Missing from the case data: reference number.") and unknown placeholders. A manual edit that removes a marker clears the flag when the marker was its only reason |
| `paragraphs[].edited` | `true` once a lawyer has changed the paragraph manually |
| `missing_information` | Per section: the items the model reported. At top level: every `[[HIÁNYZÓ: …]]` or `[[MISSING: …]]` marker in the paragraphs plus all per-section items, deduplicated case-insensitively (at most 200) |
| `review.flagged` | Paragraphs the UI highlights: AI paragraphs with `needs_review` or a `support` other than `supported`, and fixed paragraphs with `needs_review` |
| `review.supported` + `unverified` + `no_source` + `fixed` | Add up to `paragraphs_total` |
| `context` | Passage coverage of the generation (no `estimated_tokens`, unlike §7.2) |
| `generation` | `model`, `prompt_version`, `template_version`. After an AI revision it also has `revise_prompt_version`. Drafts in English, Hindi or Marathi also have `output_language` (`en`, `hi`, `mr`; a version without it is Hungarian, and a revision records the language it was written in), and drafts from a starter template `starter_template: true`; the DOCX export reads both |

Manual edits (`POST /api/drafts/{draft_id}/versions`) copy `context` and `generation` from the base version
unchanged.

### 7.7 `draft_versions.ai_usage_ids`

A list of `ai_usage.id` strings for every provider call made by the job that produced the version, failed
calls included. Manual edits store `[]`. There is no foreign key: deleting usage rows would not cascade here.

### 7.8 `jobs.payload`

| `kind` | Payload | Handler |
|---|---|---|
| `document.ingest` | `{"document_id": "uuid"}` | `services/ingestion/pipeline.handle_ingest_job` |
| `analysis.run` | `{"analysis_id": "uuid"}` | `services/analysis.run_analysis_job` |
| `draft.generate` | `{"draft_id": "uuid", "request_id": "32-hex"}`, plus `"batch_id"` while a batch is pending (so the job can cancel it once the draft is deleted) | `services/drafting.run_generation` |
| `draft.revise` | `{"draft_id": "uuid", "request_id": "32-hex"}` | `services/drafting.run_revision` |
| `budget_alert.email` | `{"alert_id": "uuid"}` | `services/budget_alerts.send_budget_alert` |
| `draft.email` | `{"draft_id": "uuid", "user_id": "uuid", "outcome": "ready" \| "failed"}` | `services/draft_emails.send_draft_email` |
| `email_change.notice` | `{"audit_event_id": "uuid", "to": "old" \| "new"}`: the `user.email_changed` event holds the two addresses, so none is in the queue (since 2026-11-16) | `services/email_change_notices.send_email_change_notice` |
| `hearing.reminder` | `{"reminder": "evening" \| "morning", "date": "YYYY-MM-DD", "user_id": "uuid", "queued_at": "ISO time", "hearing_ids": ["uuid", …]}`: one member's hearings of one day (of the cases in their own calendar), at most 50 ids per job; it sends only the hearings whose claim (`reminder_queued_at`, or `morning_reminder_queued_at` for the morning reminder) is still its `queued_at`. A payload without `reminder` (queued before 2026-11-16, FU-51) is an evening one | `services/hearing_reminders.send_hearing_reminder` |

`jobs.enqueue` rejects job kinds that do not match `^[a-z][a-z0-9_.]{0,63}$` and payloads larger than 4 KB.

### 7.9 `documents.warnings`

A list of machine-readable codes (`services/ingestion/__init__.py`). The frontend translates every code, with a
hint (`KNOWN_WARNINGS` in `frontend/src/features/documents/documentUtils.ts`; a test keeps it equal to the
backend's `WARNING_*` codes). Re-processing a document in another language clears the codes of the previous run
(`INGESTION_WARNINGS`); the two upload codes stay.

| Code | Meaning |
|---|---|
| `duplicate_document` | A file with the same SHA-256 already exists in this case. While that original is in the case, AI work leaves the copy out (`excluded_duplicates`, §7.2) |
| `pdf_active_content` | The PDF contains JavaScript or embedded files. Accepted, but flagged |
| `ocr_unavailable` | A page needed OCR, but Tesseract was missing (or its language data, or `VERDICTUM_OCR_ENGINE=none`) and the vision fallback could not be used (off through the deployment switch or the firm's switch, the AI budget is used up, or the call failed; the demo provider simulates it since 2026-11-12) |
| `ocr_low_confidence` | Mean Tesseract confidence below the language's threshold (60; 83 for Hindi and Marathi) on at least one page |
| `ocr_failed` | OCR failed on a page |
| `no_text` | No usable text could be extracted |
| `ocr_language_unavailable` | Scanned pages of a language whose main Tesseract model is not in `VERDICTUM_OCR_LANGUAGES` (no Tesseract for the document) |
| `language_mismatch` | The text looks like another language than the chosen content language (Hindi versus Marathi only on strong evidence; a bilingual page keeps no warning while the chosen language's script is at least 20% of its letters). The language is never changed automatically; `PATCH /api/documents/{id}` re-runs ingestion in another language |
| `text_layer_suspect` | A Hindi or Marathi PDF page has a broken text layer (words split by spaces, or a legacy Latin-mapped font such as Shree-Lipi or Kruti Dev) that a Tesseract-only re-read (never vision) could not replace |

### 7.10 `audit_events.details`

Free-form, but sanitised by `services/audit.sanitize_details`: at most 50 items per level, nesting depth 4,
strings cut at 500 characters. Keys that look sensitive are replaced by a redaction marker
(`verdictum.logging.is_sensitive_key`). The exact matches are `code`, `text`, `content`, `document_text`,
`recovery_codes` and `otpauth_uri`. A regular expression also catches name parts such as `password`,
`secret`, `token`, `api_key`, `authorization`, `cookie`, `otp`, `credentials` and `private_key`.
Examples of what is stored: `{"role": "admin", "via": "cli"}` (`user.created`), `{"filename": "…", "sha256":
"…"}` (`document.deleted`), `{"title": "…", "documents_purged": 3}` (`case.deleted`), `{"filename": "…", "from":
"en", "to": "mr"}` (`document.language_changed`), `{"from": "hu", "to": "in", "default_content_language": {"from":
"hu", "to": "en"}, "ocr_vision_fallback": {"from": true, "to": false}, "taxonomy_keys": ["case_type:…"],
"template_names": ["…"]}` (`firm.legal_profile_changed`; `default_content_language` and `ocr_vision_fallback`
appear only when the switch changed them) and `{"legal_profile": "in", "taxonomy_keys": […], "template_names":
[…], "via": "cli"}` (`firm.defaults_installed` from the CLI; the demo seed writes `"via": "seed"`) and
`{"feature": "qa", "previous_model": "claude-opus-5-5", "previous_effort": "medium", "previous_is_default": true,
"new_model": "claude-sonnet-5-5", "new_effort": "medium", "new_is_default": false}`
(`firm.ai_model_settings_changed`, one per changed feature) and `{"previous": false, "new": true}`
(`firm.ai_batch_drafting_changed`); `draft.created` also records `"batch"`.

### 7.11 `users.mfa_recovery_hashes`

A list of hex strings, one HMAC-SHA256 (HKDF-derived key) per unused recovery code. Codes are shown to the
user once and never stored in plaintext. Enabling MFA writes ten; making new recovery codes (since 2026-11-05)
replaces the list with ten new ones; disabling MFA or an administrator's reset clears it.

---

## 8. Enumerations (CHECK constraints)

| Table.column | Allowed values | Constraint |
|---|---|---|
| `users.role`, `invitations.role` | `admin`, `lawyer`, `assistant` | `ck_users_role`, `ck_invitations_role` |
| `users.locale` | `hu`, `en`, `hi`, `mr` | `ck_users_locale` |
| `firms.legal_profile` | `hu`, `in` | `ck_firms_legal_profile` |
| `firms.default_content_language`, `cases.content_language`, `documents.content_language`, `chunks.language`, `templates.language` | `hu`, `en`, `hi`, `mr` | `ck_firms_default_content_language`, `ck_cases_content_language`, `ck_documents_content_language`, `ck_chunks_language`, `ck_templates_language` |
| `taxonomy_items.kind` | `case_type`, `procedural_stage`, `objective` | `ck_taxonomy_items_kind` |
| `cases.status` | `open`, `closed`, `archived` | `ck_cases_status` |
| `case_members.role` | `owner`, `editor`, `viewer` | `ck_case_members_role` |
| `documents.status` | `uploaded`, `processing`, `ready`, `failed` | `ck_documents_status` |
| `document_pages.method` | `text`, `ocr`, `vision`, `docx` | `ck_document_pages_method` |
| `analysis_runs.step` | `facts`, `issues`, `evidence` | `ck_analysis_runs_step` |
| `analysis_runs.status` | `queued`, `running`, `succeeded`, `failed` | `ck_analysis_runs_status` |
| `drafts.status` | `draft`, `in_review`, `final` | `ck_drafts_status` |
| `drafts.generation_state` | `idle`, `running`, `failed` | `ck_drafts_generation_state` |
| `draft_versions.source` | `ai_generate`, `ai_revise`, `manual_edit` | `ck_draft_versions_source` |
| `jobs.status` | `queued`, `running`, `succeeded`, `failed` | `ck_jobs_status` |
| `ai_usage.status` | `ok`, `error`, `refusal`, `truncated` | `ck_ai_usage_status` |
| `firm_budget_alerts.threshold` | `90`, `100` | `ck_firm_budget_alerts_threshold` |
| `firm_budget_alerts.email_status` | `pending`, `sent`, `skipped_no_smtp`, `skipped_no_recipients`, `superseded`, `failed` | `ck_firm_budget_alerts_email_status` |

`jobs.kind` and `ai_usage.purpose` have no CHECK constraint. They are validated in code
(`jobs._CODE_RE`, `services/usage.AI_PURPOSES`).

The language codes mirror `verdictum/languages.py`: `CONTENT_LANGUAGES` (the five content-language CHECKs),
`LEGAL_PROFILES` and `UI_LOCALES` (exported by the models as `LOCALES`). What a code means (OCR models, page
labels, search configuration, allowed languages per profile) lives only in that module, never in the database.

Adding a value, for example a new analysis step or a new content language, therefore needs **both** a code change
and a new Alembic migration that replaces the constraint (for a content language: the five content-language CHECKs,
and `ck_users_locale` if it also becomes a UI language; see
[Building blocks §9](building-blocks.md#9-where-to-change-what)).

---

## 9. Sensitive data at rest

| Data | Where | Protection |
|---|---|---|
| Original uploaded files | Storage volume (`VERDICTUM_STORAGE_DIR`) | AES-256-GCM. The key is derived with HKDF purpose `file-encryption` from `VERDICTUM_MASTER_KEY`, and the AAD is `<firm_id>:<document_id>`. The blob header carries the key id, so keys can be rotated (`VERDICTUM_PREVIOUS_MASTER_KEYS`) |
| Passwords | `users.password_hash` | Argon2id |
| Session and invitation tokens | `auth_sessions.token_hash`, `invitations.token_hash` | SHA-256. The raw tokens are never stored |
| TOTP secrets | `users.mfa_secret_enc`, `mfa_pending_secret_enc` | AES-256-GCM (purpose `mfa-secrets`, AAD bound to the user) |
| Recovery codes | `users.mfa_recovery_hashes` | Keyed HMAC-SHA256 |
| **Extracted document text and AI output** | `document_pages.text`, `chunks.text`, `analysis_runs.result`, `qa_exchanges.question` and `answer`, `draft_versions.content` and `feedback`, `drafts.instructions` and `generation_progress` | **Plaintext in the database.** Protect them with database-level controls: disk or volume encryption, restricted access, encrypted backups. See [Security](security.md) |
| Personal data in operational tables | `users` (name, e-mail), `firm_budget_alerts.emailed_user_ids` (user ids only), `invitations.email`, `auth_sessions.ip` and `user_agent`, `audit_events.ip`, `user_agent` and `details` (for example the case title in `case.deleted`), `rate_limit_buckets.key` (may contain an IP address), `cases.title`, `client_name` and `opposing_party` | Plaintext. Retention is described in §10 |

---

## 10. Retention and deletion

What the code deletes, when, and what it keeps.

| Event | What is removed | What remains | Code |
|---|---|---|---|
| **Case deleted** (`DELETE /api/cases/{case_id}`, case owner only) | In one transaction: `chunks`, `document_pages`, `documents`, `qa_exchanges`, `analysis_runs`, `draft_versions`, `drafts`, `jobs` of the case, `case_members`, the case. Then, **after the commit**, the encrypted blobs. A blob that fails to delete is logged with its storage key and stays on the volume, still AES-256-GCM encrypted, until an operator removes it | `ai_usage` rows (`case_id` becomes `NULL` through the FK), `audit_events` (including the new `case.deleted` event, which stores the case title and the number of purged documents) | `services/cases.purge_case_rows`, `delete_case` |
| **Document deleted** (`DELETE /api/documents/{document_id}`, case owner only) | Its `chunks` and `document_pages`, its queued or failed `document.ingest` jobs, the row. The blob is removed after the commit | `audit_events` (`document.deleted` with file name and SHA-256). Stored analysis results, Q&A answers and draft versions are **not rewritten**: their sources keep the quote text and file name, but the `chunk_id` no longer resolves (`GET /api/chunks/{chunk_id}` returns 404); the source drawer then shows the stored quote and says that the document was deleted | `services/ingestion/pipeline.delete_document`, `api/documents.py` |
| **Document re-ingested** (admin retry of a failed `document.ingest` job) | The retry is refused for a `ready` document (409 `job_not_retryable`, reason `already_completed`). A failed document has pages and chunks only when an earlier ingestion succeeded and a later language change failed (next row). `replace_pages` is idempotent: every successful ingestion (also after a stale-lock re-queue) replaces the document's pages and chunks with new ids | Earlier AI results that cite the document then point to the old chunk ids, as above | `services/admin.retry_job`, `pipeline.replace_pages` |
| **Document language changed** (`PATCH /api/documents/{document_id}`, case editor or owner) | Nothing at once: the document goes back to `uploaded`, the warnings of its previous run are cleared (the upload warnings stay), its queued and failed ingest jobs are dropped and a new one is queued. Search and the AI context use only `ready` documents, so they skip it meanwhile. When the new ingestion succeeds, its `document_pages` and `chunks` are replaced with new ids | `document.language_changed` audit event. Stored analysis results, Q&A answers and draft versions keep their quote text, but after the replacement their `chunk_id` no longer resolves (`GET /api/chunks/{chunk_id}` returns 404). If the new ingestion fails, the `failed` document keeps the pages and chunks of the previous language until an ingestion succeeds or the document is deleted | `services/ingestion/pipeline.change_content_language`, `replace_pages`, `mark_document_failed` |
| **Draft deleted** (case owner) | All its versions, then the draft | `ai_usage`, the `draft.deleted` audit event. A queued or running job for the draft stays in `jobs` and does nothing when it runs | `services/drafting.delete_draft` |
| **Template deactivated** (`DELETE /api/templates/{template_id}`) | Nothing. `is_active` is set to false | Everything (`drafts.template_id` is NO ACTION) | `services/templates.deactivate_template` |
| **Template deleted permanently** (`DELETE /api/templates/{template_id}?permanent=true`, firm admin, since 2026-11-12) | The template row, only while no draft of the firm refers to it (`409 template_in_use` otherwise; the NO ACTION foreign key `drafts.template_id` refuses it in the database too) | The `template.deleted` audit event (name, language, starter flag, version). A default or starter template comes back with *Install missing defaults* as a new row | `services/templates.delete_template` |
| **User deactivated** (`PATCH /api/admin/users/{user_id}`) | Sessions are revoked | The user row and everything it created. Users are never hard-deleted (the `created_by_id` FKs are NO ACTION) | `services/admin.update_user` |
| **Session housekeeping** (worker, every 600 s) | `auth_sessions` that expired or were revoked more than 30 days ago | | `verdictum/worker.run_maintenance` |
| **Rate-limit housekeeping** (worker, every 600 s) | `rate_limit_buckets` whose window started more than 1 day ago | | `security/rate_limit.purge_expired` |

**Not implemented in v1 (decide before production):**

* No retention period for `audit_events`, `ai_usage`, `firm_budget_alerts` (at most two rows per firm and
  month), finished `jobs` or old `invitations`. They grow without limit. `audit_events` cannot be pruned
  through the application role at all. Even the table owner's
  `DELETE` is rejected while the append-only trigger exists, so pruning would need a deliberate, audited
  procedure with the schema-owner role or a superuser (temporarily removing the trigger).
* No firm deletion or offboarding. `audit_events.firm_id` is NO ACTION and the table is append-only, so a
  firm with audit history cannot be deleted through normal means.
* No erasure or anonymisation workflow for one person's data. A user's name and e-mail remain on the `users`
  row and in audit history. Case content that names a person is removed only by deleting the case or the
  document.
* Deleted data remains in database and volume backups until they rotate (see [Operations](operations.md)).

These are listed as considerations for the firm's data-protection assessment, not as legal advice. See
[Security](security.md) for GDPR considerations.

---

## 11. Known gaps and discrepancies

| Item | Detail |
|---|---|
| Trigger wording in `0001_initial.py` | The migration docstring says only a superuser could disable the audit triggers. In PostgreSQL the owner of a table may also drop or disable its (non-internal) triggers, and the schema-owner role owns `audit_events`. This document follows PostgreSQL semantics (§6). The application role is not affected either way |
| No default data unless installed | The demo seed (`python -m verdictum.seed`) creates taxonomy items and templates only for its three fictional demo firms (two Hungarian, one Indian). A firm created with `python -m verdictum.cli create-admin` starts with **no taxonomy items and no templates** unless `--install-defaults` is given, or an admin calls `POST /api/admin/settings/install-defaults` (a profile switch installs the new profile's defaults too). That installs the legal profile's taxonomy and default templates (`services/legal_profiles.py`): for `hu` 14 taxonomy items and the four default Hungarian templates of `services/template_library.DEFAULT_TEMPLATES` (fizetési felszólítás, keresetlevél, írásbeli ellenkérelem, munkajogi jogi vélemény), for `in` 37 taxonomy items and 25 starter templates (`legal_content/`). Without them an administrator must create taxonomy items (Admin → Settings) before cases can be created |
| Template snapshots | Drafts record `template_version` but do not copy the template's sections. A job uses the template as it is when the job runs, and a revision uses the current instructions for each section key |
| Taxonomy keys are not FKs | Deactivating a taxonomy item does not touch existing cases or templates. Validation happens only on write |
| Twelve migrations | The schema is revision `0001` plus `0002` (languages and legal profile), `0003` (a full-text index on PostgreSQL), `0004` (the firm's AI model settings), `0005` (the AI budget alerts), `0006` (batch drafting), `0007` (court details and hearings), `0008` (the users' hearing reminder choice), `0009` (the calendar subscription link), `0010` (each user's own calendar), `0011` (the hearing reminder times) and `0012` (the users' details for court papers), §12. Every later change must be a new revision. Do not edit a revision that may already be applied |
| Starter templates need review | The India starter templates are marked `is_starter`; their statutory references are hints marked "verify" and their Hindi and Marathi text is machine-written. An Indian advocate must review them before any non-demo use, and the UI and the DOCX export say so. The database cannot enforce that review |

---

## 12. Migrations

The revisions live in `backend/alembic/versions/`. On PostgreSQL all pending revisions run in one transaction
behind an advisory lock (§1), so a failed upgrade leaves the schema as it was. The decision behind `0002` is
[ADR 0015](adr/0015-legal-profiles-and-per-document-content-language.md).

| Revision | Created | Content |
|---|---|---|
| `0001_initial.py` (`0001`) | 2026-10-17 | The 19 tables, and on PostgreSQL the RLS policies, the append-only audit triggers, the grants and `ix_chunks_fts` (§5, §6) |
| `0002_languages_and_legal_profile.py` (`0002`, revises `0001`) | 2026-10-20 | Hindi and Marathi, per-document content languages and the legal profile (below). No new tables |
| `0003_prefix_search_index.py` (`0003`, revises `0002`) | 2026-10-27 | PostgreSQL only: the GIN index `ix_chunks_fts_simple` for the prefix match of Hungarian and English search (§6). Nothing else; its downgrade drops the index |
| `0004_firm_ai_model_settings.py` (`0004`, revises `0003`) | 2026-10-28 | The nullable column `firms.ai_model_settings` (JSON, JSONB on PostgreSQL); existing firms get `NULL`, so every feature keeps the deployment default. No table, policy or grant change (`firms` is RLS-exempt). Its downgrade drops the column, and with it every firm's choice |
| `0005_firm_budget_alerts.py` (`0005`, revises `0004`) | 2026-11-02 | The tenant table `firm_budget_alerts` (§4.5) with its unique key and CHECKs, and on PostgreSQL ENABLE and FORCE RLS, the `tenant_isolation` policy and SELECT, INSERT, UPDATE and DELETE for the application role. Existing firms get no rows: the first charged call above a threshold after the upgrade creates the alert. Its downgrade revokes the grants, drops the policy and the table (the alerts are lost; their audit events stay) |
| `0006_batch_drafting.py` (`0006`, revises `0005`) | 2026-11-03 | The boolean columns `firms.ai_batch_drafting` and `ai_usage.batch`, both `NOT NULL DEFAULT false`, so existing firms keep drafting the normal way and existing usage rows are no batch calls. No table, policy or grant change (`firms` stays RLS-exempt; the `tenant_isolation` policy of `ai_usage` covers the new column). Its downgrade drops both columns (the firms' setting is lost; usage rows keep their recorded cost) |
| `0007_court_details_and_hearings.py` (`0007`, revises `0006`) | 2026-11-16 | Seven nullable court columns of `cases` (§4) and the tenant table `hearings` with its indexes, and on PostgreSQL ENABLE and FORCE RLS, the `tenant_isolation` policy and SELECT, INSERT, UPDATE and DELETE for the application role. Existing cases get `NULL`. Its downgrade revokes the grants, drops the policy and the table, then the case columns (hearings and court details are lost; their audit events stay) |
| `0008_user_hearing_reminders.py` (`0008`, revises `0007`) | 2026-11-16 | The boolean column `users.hearing_reminders`, `NOT NULL DEFAULT true`, so every existing user is reminded as before ([FU-46](follow-ups.md#fu-46-let-each-user-choose-whether-and-when-they-get-hearing-reminders)). No table, policy or grant change (`users` stays RLS-exempt). Its downgrade drops the column (the choices are lost, and every member is reminded again) |
| `0009_user_calendar_feed.py` (`0009`, revises `0008`) | 2026-11-16 | The nullable columns `users.calendar_feed_token_hash` (with the unique constraint `uq_users_calendar_feed_token_hash`), `calendar_feed_created_at` and `calendar_feed_used_at` ([FU-48](follow-ups.md#fu-48-a-private-calendar-subscription-link-that-stays-up-to-date)); existing users get `NULL`, so nobody has a link. No table, policy or grant change (`users` stays RLS-exempt). Its downgrade drops the constraint and the columns (every subscription link stops working) |
| `0010_case_member_calendar.py` (`0010`, revises `0009`) | 2026-11-16 | The boolean column `case_members.in_calendar`, `NOT NULL DEFAULT false` (each user's own calendar, [FU-50](follow-ups.md#fu-50-each-user-keeps-their-own-calendar-of-hearings)), backfilled true for each membership whose user added a hearing of the case, so whoever kept a diary keeps seeing it; every other member adds the case themselves. On PostgreSQL the backfill runs one firm at a time under that firm's tenant in one `DO` block (`FORCE` RLS binds the schema owner too). No table, policy or grant change. Its downgrade drops the column (every user's calendar choices are lost, and the personal views hold every member case again) |
| `0011_hearing_reminder_times.py` (`0011`, revises `0010`) | 2026-11-16 | The morning reminder and each firm's reminder times ([FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)): the nullable integers `firms.hearing_reminder_hour` and `hearing_morning_reminder_hour` (`NULL`: the deployment defaults), the booleans `firms.hearing_morning_reminders` and `users.hearing_reminders_morning` (`NOT NULL DEFAULT true`, so every firm and user gets the morning reminder at 08:00) and the nullable `hearings.morning_reminder_queued_at`. No table, policy, grant or CHECK (the bounds of the hours are the application's). Its downgrade drops the five columns (the firms' hours and the morning choices are lost; the evening reminder stays, at the deployment's hour) |
| `0012_user_advocate_profile.py` (`0012`, revises `0011`) | 2026-12-11 | The nullable column `users.advocate_profile` (JSON, JSONB on PostgreSQL), the details the court-paper templates print; existing users get `NULL`. No table, policy or grant change (`users` stays RLS-exempt). Its downgrade drops the column (every user's details are lost; drafts already generated keep their text) |

### 12.1 What migration `0002` changes

In this order:

1. **PostgreSQL only, first statement:** a `DO` block that raises unless `current_setting('server_encoding')` is
   `UTF8`. Hindi and Marathi text and the `U&'…'` literals of the Devanagari index cannot work otherwise. Nothing
   has changed when it raises, and because the check is SQL rather than Python it is also part of the script that
   offline mode writes (`alembic upgrade --sql`). The message names the fix: dump the database, recreate it with `ENCODING 'UTF8'`
   and restore it (see "Database encoding" in [Deployment](deployment.md)).
2. **`firms`:** `legal_profile` varchar(8) `NOT NULL` default `'hu'` (`ck_firms_legal_profile`: `hu`, `in`);
   `default_content_language` varchar(5) `NOT NULL` default `'hu'` (`ck_firms_default_content_language`: the four
   content languages); `ocr_vision_fallback` boolean `NOT NULL`, server default `true`.
3. **`users`:** `ck_users_locale` widened from `hu`, `en` to `hu`, `en`, `hi`, `mr` (SQLite rebuilds the table).
4. **`taxonomy_items`:** `label_hi` and `label_mr`, varchar(200), nullable.
5. **`cases.content_language`, `documents.content_language`, `chunks.language`:** varchar(5) `NOT NULL` default
   `'hu'`, with `ck_cases_content_language`, `ck_documents_content_language` and `ck_chunks_language`.
6. **`templates`:** `is_starter` boolean `NOT NULL` default `false`, and `ck_templates_language` on the existing
   `language` column.
7. **PostgreSQL only:** the partial GIN indexes `ix_chunks_fts_en` and `ix_chunks_fts_deva` (DDL in §6).
   `ix_chunks_fts` is unchanged. `alembic/env.py` hides all three from autogenerate (`MIGRATION_ONLY_INDEXES`).
   `CREATE INDEX CONCURRENTLY` cannot run inside the migration transaction, so these are plain builds.

Locking: the whole migration runs in one transaction, so the `ALTER TABLE` statements of steps 2 to 6 hold
exclusive locks (reads included) on `firms`, `users`, `taxonomy_items`, `cases`, `documents`, `chunks` and
`templates` until it commits. On a large database the two index builds on `chunks` are the long part; plan a
maintenance window ([Operations §10](operations.md#10-upgrades-and-migrations)).

`documents.language` (varchar(10), nullable) already existed and keeps its meaning: the **detected** language.
The new `documents.content_language` is the **chosen** one (§4.2).

### 12.2 Backfill

Existing rows keep the behaviour they had before the migration:

* every firm becomes legal profile `hu`, default content language `hu`, with the per-firm vision OCR switch on
  (the deployment switch `VERDICTUM_OCR_VISION_FALLBACK` still decides, as before);
* every case, document and chunk gets content language `hu`: they were read with `hun+eng`, labelled `N. oldal`
  and searched with the `hungarian` configuration;
* no table was added, so no RLS policy or grant changed (§5).

New rows get their defaults from the code, not from these server defaults: a new firm takes its profile's default
language and vision switch (`en` and off for `in`), and a new case or upload takes its language from the request,
the case or the firm.

### 12.3 Downgrade and data loss

`alembic downgrade 0001` drops the two partial indexes, the new CHECK constraints and every new column. What is
lost:

* the legal profile, the default content language and the vision switch of every firm (an India-profile firm then
  gets the Hungarian behaviour of revision `0001`);
* the content language of every case, document and chunk: Hindi, Marathi and English documents stay stored with
  their text and page labels, but code at revision `0001` knows no content language, so it searches every chunk
  with the `hungarian` configuration and would read a re-processed scan with `hun+eng`;
* the Hindi and Marathi taxonomy labels and the starter flags of templates (a template's `language` value stays);
* the Hindi and Marathi UI locale: the old CHECK allows only `hu` and `en`, so before restoring it the downgrade
  runs `UPDATE users SET locale = 'en' WHERE locale IN ('hi', 'mr')`.

`tests/test_migrations.py` checks that a downgrade restores the exact `0001` schema, on SQLite and PostgreSQL.

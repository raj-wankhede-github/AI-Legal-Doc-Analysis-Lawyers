# Verdictum

**Secure, multi-tenant legal document analysis and drafting for law firms in Hungary and India.**

Verdictum gives each law firm its own isolated workspace. Lawyers upload case documents, including scanned
ones, and get three things back. First, a guided AI analysis: facts, then legal issues, then evidence and gaps.
Second, answers to their questions, each pointing to the page and passage it came from. Third, a first draft
built from the firm's own templates. Lawyers review, edit and revise the draft, then export it as an editable
Word document. The server checks the quote behind every AI statement against the source text. Anything it
cannot verify is flagged for the lawyer instead of being shown as fact. Besides the Hungarian legal profile, a
firm can use the **India legal profile**: English, Hindi and Marathi documents, with OCR, search, analysis and
drafting in those languages, and India starter templates that an advocate still has to review. The stack is a
Python/FastAPI backend with PostgreSQL, a React 19 frontend (English by default, with a full Hungarian
translation and machine-translated Hindi and Marathi), and Claude through a provider abstraction (Claude API,
Amazon Bedrock in an EU region, or an offline demo provider).

> **Status: v0.1.0 showcase build (as of 2026-10-28).** The features below are implemented and covered by
> automated tests. Three important things have **not** been done yet. No live Claude API call was made during
> development: all AI behaviour was exercised through the offline demo provider and fake SDK clients. There has
> been no independent security review or penetration test. No lawyer has reviewed the legal content: the
> Hungarian content has not been reviewed by a Hungarian lawyer, and the India content not by an Indian
> advocate. Smaller open items (browser journeys for more workflows, e-mail delivery of invitations, password
> reset, malware scanning, the native-speaker review of the Hindi and Marathi texts) are listed under
> [Status and roadmap](#status-and-roadmap).

| | |
|---|---|
| **API** | 78 HTTP operations under `/api` ([reference](docs/api.md)) |
| **Backend tests** | 3,312 pytest tests in 100 modules: on SQLite 3,217 passed and 95 skipped (environment-gated; see [Testing and quality](#testing-and-quality)) |
| **Frontend tests** | 1,187 Vitest tests in 69 files, all passing |
| **Quality gates** | ruff, mypy `--strict`, eslint, `tsc` strict, bandit, pip-audit, npm audit, Trivy (CI) |
| **Languages** | Interface: English (default), Hungarian (full translation), Hindi and Marathi (machine-translated, native review pending; [docs/translations.md](docs/translations.md)), chosen per user. Content: Hungarian, English, Hindi and Marathi, chosen per document at upload and changeable later; the firm's legal profile sets which ones it can use (Hungarian profile: Hungarian and English; India profile: English, Hindi and Marathi). OCR, search and page labels follow the document's language; analyses, answers, drafts and the Word export are written in the case's or the template's language (always Hungarian for a Hungarian firm). Exception in the offline demo mode: an India-profile firm's analyses are written in English whatever the case language ([Demo (offline) mode](#demo-offline-mode)) |
| **Legal profiles** | Hungary (`hu`) and India (`in`), one per firm, set in the firm settings. A profile brings its categories, default templates and prompts, the allowed document and output languages, and the timezone of the dates in drafts |
| **Decisions** | 17 Architecture Decision Records ([docs/adr](docs/adr/README.md)) |

---

## Contents

- [Screenshots](#screenshots)
- [What it does](#what-it-does)
- [Requirement coverage](#requirement-coverage)
- [Architecture](#architecture)
- [Security highlights](#security-highlights)
- [Testing and quality](#testing-and-quality), including the
  [functional browser journeys (Playwright)](#functional-browser-journeys-playwright)
- [Quickstart](#quickstart)
- [Demo (offline) mode](#demo-offline-mode)
- [Using the real Claude API or Amazon Bedrock](#using-the-real-claude-api-or-amazon-bedrock)
- [AI model and effort per feature (firm admins only)](#ai-model-and-effort-per-feature-firm-admins-only)
- [Batch drafting at half price (firm admins only)](#batch-drafting-at-half-price-firm-admins-only)
- [Switching between accounts](#switching-between-accounts)
- [Repository structure](#repository-structure)
- [Documentation](#documentation)
- [Status and roadmap](#status-and-roadmap)
- [License and third-party software](#license-and-third-party-software)

---

## Screenshots

These screenshots show Verdictum with the **English interface and English case content**. They were captured on
2026-11-17 from the **local Docker stack** (`docker compose`, the local evaluation profile of `.env.example`,
Caddy on a local port), freshly loaded with the demo seed. A browser signed in through the real login
form as the administrator of a fictional demo firm, *Deshpande & Associates, Advocates*.

- **Offline demo mode.** No live Claude API call was made. Every AI result shown is the deterministic output of
  the offline [demo provider](#demo-offline-mode) on the fictional sample case. The screenshots show how the
  product works, not the quality of Claude's answers.
- **Fictional data.** All firms, people, companies and cases are fictional. The data was loaded by the demo seed
  (`make stack-seed`; see [Demo data](#demo-data-evaluation-only)), which also dates the records over the past
  weeks.
- **All screenshots** are in [docs/screenshots.md](docs/screenshots.md), with a caption for each, including the
  other interface languages (Hungarian, Hindi and Marathi) and documents in other languages.

### Sign-in

Sign-in is by invitation only; there is no public registration. The interface opens in English, and each user
can pick another interface language from the dropdown at the top right.

![Verdictum sign-in page in English, with the language dropdown at the top right](docs/images/screenshots-en/01-login.png)

### Cases

The case list with a search across the documents of all the user's cases, a status filter and filters by case
type and procedural stage: each case with its number, client, case type, procedural stage, next hearing and
document count, and the user's role in it under its title; most columns sort.

![Case list with four open cases, their clients, case types, procedural stages and roles](docs/images/screenshots-in/en/01-cases-list.png)

The case overview: the case details, the content counts and the five workflow steps from the uploaded documents
to a draft submission, all done for the sample case, a fictional cheque-dishonour matter.

![Case overview with the case details, the content counts and the five completed workflow steps](docs/images/screenshots-in/en/02-case-overview.png)

### Guided analysis: facts, legal issues, evidence

Step 1, the facts, below the three-step stepper. The source verification confirms that all 20 statements are
backed by a quote that the server found in the cited passage. The case summary is followed by the parties, each
with source chips that open the cited page or paragraph.

![Facts step with the source verification, the case summary and the parties table with source chips](docs/images/screenshots-in/en/07-analysis-facts.png)

Step 3, the evidence and its gaps: missing evidence by priority, with the reason each item is needed, and the
contradictions between the documents, each backed by the passages that contradict each other.

![Evidence step with missing evidence by priority and contradictions between documents](docs/images/screenshots-in/en/08-analysis-evidence.png)

### Firm settings

The firm administrator's settings: the firm name, the legal profile with *Install missing defaults*, the default
document language, the switch for AI vision re-reading of low-confidence scans (greyed out here because the
deployment switch is off), the two-step verification policy and the monthly AI budget. The budget is shown in
rupees at a fixed rate (`VERDICTUM_USD_INR_RATE`, default 95.95, verify); costs are stored and billed in US$.

![Firm settings with the firm name, the legal profile, the default document language, the security policy and the monthly AI budget](docs/images/screenshots-in/en/12-firm-settings-profile.png)

### Hearing diary and calendar (India profile)

Each case of an Indian firm keeps its court details and a hearing diary: every hearing with its purpose and, once
held, its outcome. A lawyer adds a case to their own calendar (*Add to my calendar*; adding a hearing does it for
its author), and the other members of the case add it to theirs.

![Hearings tab of a bail application with the case in the user's calendar, the next hearing and the upcoming and past hearings](docs/images/screenshots-in/en/14-hearings.png)

The *Calendar* page shows the hearings of the cases in the user's own calendar by month, with a download for
Google Calendar, Outlook or a phone and a private subscription link. E-mail reminders go out the evening before
and on the morning of a hearing, at hours the firm's administrator sets; each user can switch either off.

![Calendar page with the month grid, the hearings of the month by day and the card to subscribe in a calendar app](docs/images/screenshots-in/en/15-calendar.png)

More in [docs/screenshots.md](docs/screenshots.md): documents with OCR, full-text search, questions and answers
with citations, the draft editor with review flags, version comparison, templates, users, usage and costs, the
audit log, the language menu and [switching between accounts](#switching-between-accounts).
[docs/vision.md §8](docs/vision.md#8-screen-by-screen-walkthrough) describes every screen in detail.

## What it does

```mermaid
flowchart LR
    up["Upload<br/>PDF, DOCX, scans"] --> ing["Validate, encrypt,<br/>extract text, OCR"]
    ing --> idx["Pages and passages<br/>search per language"]
    idx --> an["Guided analysis<br/>facts, issues, evidence"]
    idx --> qa["Questions and answers<br/>with citations"]
    an --> dr["Draft from a<br/>firm template"]
    idx --> dr
    dr --> rev["Lawyer review<br/>edit, AI revision, versions"]
    rev --> docx["Editable Word<br/>export"]
```

| Client need | What Verdictum delivers |
|---|---|
| **A secure, separate workspace for each firm** | Each firm is a tenant. Firm roles are *admin*, *lawyer* and *assistant*; each case also has its own team with the roles *owner*, *editor* and *viewer*. Onboarding is by invitation only. Firm admins manage case teams but **cannot read case content without being a member**. An admin can add themselves to a case, and that is audited. Isolation is enforced in the application and again by PostgreSQL Row-Level Security. One browser can be signed in to up to three accounts, also of different firms, and switch between them from the user menu without signing out; each account sees only its own firm. |
| **Take in case documents, including scans** | PDF and DOCX upload with strict validation. Each document has a content language (Hungarian, English, Hindi or Marathi), chosen at upload; changing it later processes the document again. Text is extracted per page; near-empty pages are OCR'd with Tesseract using the document's language (`hun+eng` for Hungarian; `eng`, `hin+eng` or `mar+eng` for English, Hindi or Marathi documents), with an optional Claude vision fallback. A Hindi or Marathi PDF whose text layer is unusable, because Devanagari words come apart or a legacy font stores no real Devanagari (Shree-Lipi is checked first, Kruti Dev second), is read again with Tesseract only, never with vision; if that does not help, the layer is kept and the document is flagged. Page labels are stored in the document's language (*3. oldal*, *Page 3*, *पृष्ठ 3*), and the interface shows them in its own language. Search uses PostgreSQL full-text search in each passage's language: `hungarian`, `english`, and for Hindi and Marathi a Devanagari-folded `simple` configuration with light stemming. Hungarian and English words also match by the prefix of their stem, so *kötbér* finds *kötbért* and the phrase *"műszaki átadás"* finds *műszaki átadás-átvételi*. A number typed in Devanagari digits (००४५१२) also finds it written in Latin digits (004512). The Cases page also searches the documents of all of a user's cases at once, with the hits grouped by case. |
| **Legal profiles for Hungary and India** | Each firm has a legal profile. The Hungarian profile works as before: Hungarian and English documents, Hungarian output, the Hungarian categories and templates. The India profile has English, Hindi and Marathi documents and output, India categories (10 case types, 10 procedural stages, 17 objectives), India prompts and starter templates, and AI vision OCR switched off for new firms. Analyses and answers are written in the case's language, drafts in the template's language (in the offline demo mode, analyses are written in English whatever the case language). Switching a firm's profile changes no existing case, category or template: it installs the missing defaults, resets a default document language the new profile does not allow, and for India switches vision OCR off. |
| **Case diary of hearings (India profile)** | Indian cases keep their court details (court or forum, case number and year, the 16-character CNR number of eCourts, judge or bench, court hall, filing date, opposing advocate; *Check on eCourts* next to the CNR number copies it and opens the official eCourts case status page in a small window; after the CAPTCHA, *Send to Verdictum* in the bookmarks bar, the clipboard or a paste brings the page back, and Verdictum proposes the court details and the next date for the lawyer to confirm: no API, no AI call, nothing sent to eCourts) and a hearing diary: the next hearing with its time and purpose, and past hearings with their outcome. *Record outcome* notes what happened and adds the next date in one step. The next hearing shows on the case, in the cases list and on the dashboard's case cards. Each user keeps their own calendar: *Add to my calendar* on a case's *Hearings* tab puts the case there (adding a hearing does it for its author; colleagues add the case themselves); a *Calendar* page shows the hearings of those cases by month, *Download for my calendar app* gets one hearing or all upcoming ones as an `.ics` file for Google Calendar, Outlook or a phone, and *Subscribe in your calendar app* gives the user a private link that their calendar follows by itself (shown once, revocable). The evening before a hearing, and again on its morning, every member who has the case in their calendar gets an e-mail reminder (when e-mail is configured), which names no case or party; the firm's administrator sets both hours and can switch the morning one off (*Admin › Settings*), and each user can switch each reminder off under *Account security*. Hungarian firms see none of it ([workflows §2.2.1](docs/workflows.md#221-keep-the-hearing-diary-india-profile)). |
| **Extract and organise the case** | Analysis step 1 (*tényállás*, the facts): parties, timeline, amounts, each side's claims, a document overview and open questions. Parties, timeline events, amounts and claims each cite the passages they come from. |
| **Guided AI analysis** | Three steps: facts, then legal issues (legal basis, strength of the client's position, arguments for and against, evidence needed), then evidence and gaps (support per assertion, missing evidence, contradictions). The lawyer can add guidance per run. Each run records its model, prompt version, author and cost. |
| **Answers with source references** | Q&A uses Claude's native citations, resolved to the stored page and passage. A source drawer shows the quoted text in context. Uncited content is flagged. |
| **Drafts from templates** chosen by case type, procedural stage and objective | Firm templates mix AI-written sections with fixed, firm-controlled text. Generation runs section by section, with sources. Missing facts become visible `[[HIÁNYZÓ: …]]` ("missing") markers instead of invented text (`[[MISSING: …]]` in English, Hindi and Marathi drafts). Four Hungarian default templates exist as data in `backend/verdictum/services/template_library.py`: a payment demand (*fizetési felszólítás*), a statement of claim (*keresetlevél*), a statement of defence (*ellenkérelem*) and an employment-law opinion. India-profile firms get 25 starter templates instead: nine general ones (`backend/verdictum/legal_content/in_templates.py`), the cheque-dishonour legal notice under section 138 of the Negotiable Instruments Act in English, Hindi and Marathi, the complaint under sections 138/142 in English and Marathi, a plaint, a written statement, a regular bail application and a consumer complaint; and, since 2026-12-11, sixteen English court papers for the Debts Recovery Tribunal (`legal_content/in_drt_templates.py`): a securitisation application under section 17 of the SARFAESI Act with its synopsis and list of dates, affidavit in support, memorandum of address and docket, a stay application and a general interim application with their affidavit, an amendment application, two praecipes, the Vakalatnama (Vakil Patra) for either side, two service affidavits and an advocate's undertaking. Their fixed text prints the case's court details and the drafting advocate's own details (name, designation, enrolment number, phone, e-mail, office address), which each user keeps on *Account security*. They are marked as starter templates that an advocate must review before use; their statutory references are hints marked "verify", and their Hindi and Marathi text is machine-written. |
| **Iterative lawyer review and revision** | Flagged paragraphs are highlighted and navigable, and the lawyer can flag any other paragraph by hand. Manual edits are saved as immutable versions with conflict detection. The AI can revise selected sections based on the lawyer's feedback. Versions can be compared with a word diff. Drafts move through the statuses draft → in review → final. |
| **Editable Word export** | A4 DOCX with an AI-review notice, citation markers and a sources list, Word comments on flagged paragraphs, and missing-data markers in bold red. A succeeded analysis run and the questions and answers of a case export to Word too, each statement with its support status and its sources ("file · location"), and each answer can be copied with its numbered sources. |
| **Filing copy and PDF** (India profile) | Since 2026-12-11 the draft editor of an India-profile firm has an *Export* menu: the review copy above or a clean **filing copy** for the court (A4 with the court's margins, Times New Roman 14 pt, cause title, signature, verification and docket laid out like filed papers, real paragraph numbering; no AI notice, comments or sources, missing data still in red), each as Word or **PDF**. A check lists the missing information and the paragraphs to review before a filing copy downloads. The PDF is made by LibreOffice inside the api image; without LibreOffice the PDF items are disabled. Hungarian firms keep the Word export unchanged. |
| **Hungarian user interface** | Every screen is fully translated into Hungarian. Each user picks Magyar or English in the language dropdown, and the choice is saved on their account and on the device. English is the default and fallback language. Translation keys in all four interface languages are kept identical by a test. Hindi and Marathi are selectable too, as machine translations awaiting native review. |
| **Cost control** | Every provider call is recorded and priced. Firms can set a monthly AI budget: once it is reached, lawyers can no longer ask questions, run analyses, generate drafts or revise with AI (`402 ai_budget_exceeded`, "The firm's monthly AI budget has been used up. Please contact your administrator."; the case screens say so before the click and disable the AI buttons), while everything that does not call Claude keeps working ([details](docs/ai-costs.md#when-the-firms-ai-budget-is-used-up)). From 90% of the budget administrators see a notice on every page; the moment 90% and 100% are first reached in a month goes into the audit log and, when the deployment has configured e-mail (SMTP), to every active administrator by e-mail. AI requests are limited to 30 per hour per user. Admins get a usage report by purpose, user and case. |
| **Model and effort per AI feature** | A firm administrator chooses the Claude model (Opus 5.5, Sonnet 5.5 or Haiku 5.5) and the effort for each AI feature, for the whole firm. Lawyers and assistants do not see the setting, and every change is audited with the previous and new model and effort ([below](#ai-model-and-effort-per-feature-firm-admins-only)). |
| **Evaluation without an API key** | The offline demo provider runs the whole product deterministically and labels it clearly ([below](#demo-offline-mode)). |

## Requirement coverage

Every client requirement (paraphrased) is traced to code, tests and an honest status in
[docs/requirements-traceability.md](docs/requirements-traceability.md):

| Area | Rows | Done | Partial | Planned |
|---|---:|---:|---:|---:|
| Functional requirements | 37 | 35 | 1 | 1 |
| AI integration | 6 | 4 | 1 | 1 |
| Non-functional requirements | 25 | 16 | 6 | 3 |
| Documentation and handover | 6 | 6 | 0 | 0 |
| **Total** | **74** | **61** | **8** | **5** |

The functional and non-functional rows include the product owner's extension for Hindi, Marathi and Indian
law firms (FR-33 to FR-37, NF-24 and NF-25). The *Planned* rows are listed under
[Status and roadmap](#status-and-roadmap).

## Architecture

```mermaid
flowchart LR
    user["Lawyer or admin<br/>web browser"]
    subgraph host["Docker host - docker compose"]
        web["web<br/>Caddy 2: TLS, SPA, /api proxy"]
        api["api<br/>FastAPI on uvicorn"]
        worker["worker<br/>ingestion, OCR, analysis, drafting"]
        migrate["migrate<br/>Alembic, one-shot"]
        db[("db: PostgreSQL 17<br/>data, job queue, search, RLS")]
        files[("storage volume<br/>AES-256-GCM encrypted originals")]
    end
    llm["Claude API or<br/>Amazon Bedrock EU"]
    user -->|"HTTPS, session cookie, CSRF header"| web
    web --> api
    api --> db
    worker --> db
    migrate --> db
    api --> files
    worker --> files
    api -->|"Q and A"| llm
    worker -->|"analysis, drafting, vision OCR"| llm
```

The backend is one Python package (`backend/verdictum`) and one container image. That image runs the API, the
background worker and the migrations. In demo mode no request leaves the host: the demo provider runs
in-process. In local development the same code runs without Docker, on SQLite with the Vite dev server.

**Why this architecture fits Verdictum** (full rationale, alternatives and trade-offs in
[docs/architecture.md §10](docs/architecture.md#10-why-this-architecture-fits-verdictum)):

- **Modular monolith, five containers.** A small firm or a small maintaining team can run it. A deploy is one
  `docker compose up`, and there are no internal service APIs to secure
  ([ADR 0001](docs/adr/0001-modular-monolith.md), [ADR 0013](docs/adr/0013-single-host-docker-compose-behind-caddy.md)).
- **PostgreSQL for all structured state.** It holds the system of record, the job queue (`FOR UPDATE SKIP LOCKED`),
  full-text search (in each document's language) and the rate-limit counters. Only the encrypted original files
  live outside it, on a volume. There is no Redis, Celery or Elasticsearch holding a second copy of privileged text
  ([ADR 0002](docs/adr/0002-postgresql-system-of-record-fts-and-job-queue.md)).
- **Tenant isolation in three independent layers.** Application filters on firm and case membership are the
  first. PostgreSQL RLS with `FORCE` on 13 tenant tables is the second. The third is encryption that binds each
  file to its firm and document
  ([ADR 0004](docs/adr/0004-tenant-isolation-app-level-and-rls.md), [ADR 0008](docs/adr/0008-aes-gcm-encryption-at-rest-hkdf-keys.md)).
- **Grounding is verified, not trusted.** The model must return verbatim quotes. The server checks each quote
  against the cited passage, with guards for numbers and negations, and labels its support. Q&A uses API-native
  citations ([ADR 0005](docs/adr/0005-grounding-structured-outputs-quote-verification-citations.md)).
- **Full context first, no vector database in v1.** A case's passages are sent in full up to the passage budget
  (`VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`, default 150,000 tokens; at most 80,000 on Claude Haiku 5.5). When a case
  does not fit, the truncation is recorded and shown to the lawyer
  ([ADR 0006](docs/adr/0006-full-context-first-passage-selection.md)).
- **One setting switches the AI provider.** `VERDICTUM_LLM_PROVIDER` selects the Claude API, Amazon Bedrock
  (EU region by default) or the offline demo provider, behind one protocol
  ([ADR 0011](docs/adr/0011-claude-provider-abstraction-bedrock-eu.md), [ADR 0012](docs/adr/0012-offline-demo-provider.md)).
- **Cookie sessions with CSRF protection, not JWTs in the browser.** Revocation is instant, idle timeouts are
  real, and no script-readable credential exists ([ADR 0003](docs/adr/0003-server-side-sessions-and-csrf.md)). A
  browser can hold up to three such sessions, of one active account for every tab and up to two background ones,
  with no schema change ([ADR 0017](docs/adr/0017-multiple-signed-in-accounts-per-browser.md)).
- **Hungarian-first document processing.** That covers Tesseract `hun`, Hungarian-aware sentence splitting and
  search, Hungarian negations in quote verification, Hungarian prompts and DOCX output, and a full Hungarian
  translation of the UI, whose default language is English
  ([ADR 0007](docs/adr/0007-tesseract-ocr-with-vision-fallback.md), [ADR 0009](docs/adr/0009-frontend-react-mantine-tanstack-i18next.md)).
- **Legal profiles and a language per document.** The India profile runs on the same pipeline: each document
  is read with its own language's Tesseract models and searched with its own configuration (two partial
  PostgreSQL indexes for English and Devanagari text, and one on the plain word forms for the stem-prefix match
  of Hungarian and English words), quote verification folds Devanagari and guards its
  negating prefixes, and India prompts sit next to the Hungarian ones, which stay byte for byte unchanged
  ([ADR 0015](docs/adr/0015-legal-profiles-and-per-document-content-language.md)).

More detail: [architecture.md](docs/architecture.md) (C4 views, sequence diagrams, deployment, risks) ·
[building-blocks.md](docs/building-blocks.md) (modules) · [data-model.md](docs/data-model.md) (ER diagram, RLS) ·
[ai-pipeline.md](docs/ai-pipeline.md) (the AI layer).

## Security highlights

Security was the client's top priority. The full threat model (STRIDE), the control catalogue with the code and
test for each control, the authorization matrix, OWASP LLM Top 10 mapping, GDPR considerations and the known
gaps are in [docs/security.md](docs/security.md). Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

| Area | Top controls |
|---|---|
| **Tenant isolation** | `firm_id` scoping and case-membership checks on every query, with `404` for anything outside the caller's reach. PostgreSQL RLS (`ENABLE` + `FORCE`) on 13 tenant tables. The API and worker connect as a role with `NOBYPASSRLS` and no DDL rights. RLS is tested as the real database roles in `backend/tests/test_postgres_rls.py`. |
| **Sign-in** | Argon2id password hashes; at least 12 characters and a common-password list. After 5 consecutive failures the account is locked for 15 minutes, doubling up to 4 hours, with IP and unknown-account limits. TOTP two-step verification with single-use recovery codes, which a user can replace with a new set (password and code; the other sessions stay signed in); firms can make MFA mandatory. |
| **Sessions and CSRF** | Opaque 256-bit session tokens, stored only as hashes. The session cookie is `HttpOnly` and `SameSite=Strict`, and `Secure` (mandatory in production). 30-minute idle and 12-hour absolute expiry. A session-bound CSRF token plus an Origin allow-list on unsafe methods. Users can list and revoke their sessions; admins can revoke a user's sessions. Up to three accounts per browser: the background accounts' tokens sit in a second `HttpOnly` cookie that the server never trusts, a tab that still shows a previous account gets `409 account_changed` instead of acting as the new one, and *Sign out of all accounts* ends them all ([ADR 0017](docs/adr/0017-multiple-signed-in-accounts-per-browser.md)). |
| **Encryption at rest** | Original files and MFA secrets are encrypted with AES-256-GCM, using purpose-specific keys derived with HKDF-SHA256 from `VERDICTUM_MASTER_KEY`. Key ids support rotation (`VERDICTUM_PREVIOUS_MASTER_KEYS`). Extracted text, analyses and drafts are plain database rows behind RLS, so the database volume and backups should be encrypted by the operator. In production the API refuses to start with the public development key, insecure cookies, `http://` origins or SQLite. |
| **Uploads** | PDF and DOCX only, checked by extension and magic bytes. Encrypted PDFs, macros, remote templates and zip bombs are rejected. Size and page caps (25 MB and 500 pages by default). Downloads are served as attachments with `nosniff`. |
| **LLM safety** | Documents are passed as escaped evidence with request-local references, and the system prompt treats document text as evidence only. The model has no tools. Output must match a JSON schema. Quotes are verified on the server, and unverified statements are flagged in the UI and in the exported Word file. |
| **Web and edge** | Strict CSP (`default-src 'self'`, `frame-ancestors 'none'`), Host validation in Caddy, body limits at the edge and in the app, and error envelopes that leak no internals. |
| **Accountability** | Append-only `audit_events`: database triggers reject `UPDATE`, `DELETE` and `TRUNCATE`. The audit log can be exported as CSV. JSON logs carry request ids and redact invitation tokens; document text never goes into logs or job payloads. |
| **Containers** | Only Caddy publishes ports, bound to `127.0.0.1` unless configured otherwise. The database sits on an internal network with no egress. All containers run non-root with a read-only root filesystem, `cap_drop: ALL` and `no-new-privileges`. |
| **Supply chain** | GitHub Actions pinned to commit SHAs, bandit, pip-audit, `npm audit`, a Trivy image scan and weekly Dependabot updates. |

**Not yet in place:** malware scanning of uploads, e-mail delivery of invitations, a password-reset flow, and an
independent penetration test. Before production use, work through the
[production hardening checklist](docs/security.md#production-hardening-checklist).

## Testing and quality

| Suite | Scope | Result (2026-10-17, updated 2026-10-28) |
|---|---|---|
| Backend, `backend/tests/` (100 test modules, 3,312 tests) | API, services, security, ingestion, AI layer (with fake SDK clients and the demo provider), jobs, CLI, demo seed, DOCX and PDF export, migrations, the language registry and India legal content | **3,217 passed, 95 skipped, 0 failed** on SQLite (2026-12-11, after the DRT court papers, the filing copy and the PDF export, run in parallel with `pytest -n 3` in 7 min 7 s; the first run had 1 failure, the real LibreOffice conversion of `test_pdf_export.py`: LibreOffice on Windows crashes when its profile folder lies deeper than about 147 characters, as pytest's temporary folders under xdist do; such a conversion is now refused above 130 characters and the tests convert in a short folder of their own; the 95 skips are 88 PostgreSQL and 7 Tesseract tests; the full suite on PostgreSQL 17 had 3,304 passed and 8 skipped). **3,022 passed, 94 skipped, 0 failed** on SQLite (2026-11-17, after OB-27, FU-50 and FU-51, run in parallel with `pytest -n 4` in 18 min 42 s while other work ran on the machine; the first run had 4 failures of `test_ai_available.py`, whose list of the firm fields of `/api/auth/me` lacked the new `hearing_reminder_times` (hours, no amount), added and the module re-run: 19 passed; the 94 skips are 87 PostgreSQL and 7 Tesseract tests). **2,956 passed, 91 skipped, 0 failed** on SQLite (2026-11-16, after the follow-ups FU-34 to FU-48, run in parallel with `pytest -n 4` in 17 min 13 s; the 91 skips are 84 PostgreSQL and 7 Tesseract tests). **2,799 passed, 84 skipped, 0 failed** of 2,883 on SQLite (2026-11-16, after the hearing diary of the India profile, run in parallel with `pytest -n 4` in 18 min 37 s; the 2,884th test passed in its module's run; in the CI `backend` job on `main`, with Tesseract, 2,807 passed and 77 skipped). **2,735 passed, 82 skipped, 0 failed** (2026-11-13, after the follow-ups FU-25 to FU-32, run in parallel with `pytest -n 4` in 12 min 20 s; the 82 skips are 75 PostgreSQL and 7 Tesseract tests, and the 75 PostgreSQL-only tests passed on PostgreSQL 17; 2,713 passed and 79 skipped on 2026-11-06, after the browser journeys of FU-23 with new recovery codes and `expire-invitation`, run in parallel with `pytest -n 4` in 12 min 44 s; the 79 skips are 72 PostgreSQL and 7 Tesseract tests, and the 72 PostgreSQL-only tests passed on PostgreSQL 17; on 2026-11-04 2,704 passed and 78 skipped after switching between signed-in accounts, one run in 34 min; the 78 skips are 71 PostgreSQL and 7 Tesseract tests, and the 71 PostgreSQL-only tests passed on PostgreSQL 17; in the CI `backend` job on `main` (commit 438a975, and the same counts at 25104c3 after FU-21 and FU-22), with Tesseract, 2,711 passed and 71 skipped, and in the full suite on PostgreSQL 17 2,774 passed and 8 skipped; on 2026-11-03 2,656 passed and 74 skipped after batch drafting, FU-8 and FU-20, and the fix of OB-7, run in parallel with pytest-xdist in 12.5 min; in the CI `backend` job on `main` (commit 86de6ed), with Tesseract, 2,663 passed and 67 skipped, and in the full suite on PostgreSQL 17 2,722 passed and 8 skipped; on 2026-11-02 2,548 passed and 73 skipped of 2,621 after the job lock heartbeat of FU-17, FU-19 and OB-6, in the CI `backend` job, with Tesseract, 2,555 passed and 66 skipped, and in the full suite on PostgreSQL 17 2,613 passed and 8 skipped; earlier that day 2,531 passed and 70 skipped of 2,601 after the AI cost follow-ups and the code structure follow-ups of FU-4 to FU-16, run in parallel with pytest-xdist; in the CI `backend` job the same day, with Tesseract, 2,538 passed and 63 skipped, and in the full suite on PostgreSQL 17 2,593 passed and 8 skipped; earlier that day 2,449 passed and 70 skipped of 2,519 after the AI budget notices and alerts of FU-1 and FU-2; on 2026-10-28 2,343 passed and 63 skipped in the gate of the AI model settings (model and effort per feature, separate efforts for revision and vision OCR, the 1-hour Q&A cache, corrected prices); earlier that day 2,217 passed and 62 skipped in the gate of the open-bug fixes and the rupee amounts; on 2026-10-27, after the fixes of the UI test campaign, 2,210 passed of 2,272; a first run of the campaign had 1 failure, `test_ai_context.py::test_output_texts_cover_every_language`, which counted the new punctuation field `full_stop` of the draft texts as a text that must contain Devanagari, while the Marathi sentence end is the plain full stop `.`; the test now checks the field's value instead). Of the skips, 67 need PostgreSQL (RLS, migration up/down, PostgreSQL full-text search, concurrency) and 7 need a local Tesseract binary, six of them with the `mar` model and four of those also with `hin` (all seven pass in the api image and in CI). |
| Backend on PostgreSQL 17 | The same suite in PostgreSQL mode, plus the `postgres`-marked RLS, role and migration tests | **3,108 passed, 8 skipped, 0 failed** (2026-11-17, after OB-27, FU-50 and FU-51, a local full run on a throwaway PostgreSQL 17 in one go, one test after another, in 1 h 17 min 15 s; slowed by the image builds, the browser journeys and the screenshots that ran on the machine at the same time). **3,039 passed, 8 skipped, 0 failed** (2026-11-16, after the follow-ups FU-34 to FU-48, a local full run on a throwaway PostgreSQL 17 in one go, one test after another, in 40 min 28 s; the first run had one failure, an order assumption of the new `test_admin_user_email.py` about two jobs queued in one transaction, fixed and the module re-run: 24 passed). **2,876 passed, 8 skipped** (2026-11-16, CI job `backend-postgres` on `main` after the hearing diary, in 12 min 53 s; the 77 PostgreSQL-only tests also passed locally with `deploy/scripts/test-pg.sh -m postgres`). **2,809 passed, 8 skipped** (2026-11-13, a local full `deploy/scripts/test-pg.sh` run after the follow-ups FU-25 to FU-32, in 25 min; 2,613 passed and 8 skipped on 2026-11-02, CI job `backend-postgres` on `main` after FU-17 to FU-19, in 12 min 12 s, and a local `deploy/scripts/test-pg.sh` run; 2,593 passed and 8 skipped earlier that day, after the AI cost and code structure follow-ups of FU-4 to FU-16; 2,511 passed and 8 skipped earlier that day, after the AI budget notices and alerts of FU-1 and FU-2; with the 66 `postgres`-marked tests passing in the `backend` job (63 before the job lock heartbeat tests); on 2026-10-27 2,264 passed and 8 skipped, local `deploy/scripts/test-pg.sh`, after the fixes of the UI test campaign; 7 skips need a local Tesseract binary, and the recorded SQLite search results are compared on SQLite only, their PostgreSQL statements are pinned instead). The 55 `postgres`-marked tests (RLS, roles, migrations including `0002` with its UTF-8 guard and `0003`, per-language search plans, concurrent profile and language changes) all pass. At the phase 4 close-out the same day (2,228 tests, 54 of them `postgres`-marked), 2,220 passed and 8 skipped. On 2026-10-28 (gate of the AI model settings) all 56 `postgres`-marked tests passed, now with the round trip of migration `0004`, and 459 tests of 17 modules (migrations, RLS, administration including the AI settings, Q&A, draft lifecycle, analysis job) passed on PostgreSQL; the full suite was not rerun on PostgreSQL then. |
| Frontend, `frontend/src/**/__tests__/` | Pages, features, API client, auth guards, i18n parity of the four languages, the language dropdown (Vitest and Testing Library) | **1,371 tests in 79 files**, all passing (2026-12-11, after the DRT court papers, the filing copy and the PDF export, one full run with `--maxWorkers=3` in 206 s); 1,355 in 78 files (2026-11-17, after OB-28 and FU-47, one full run with `--maxWorkers=3` in 513 s); 1,299 in 73 files (2026-11-17, after OB-27, FU-50 and FU-51, with `--maxWorkers=2` in 609 s while other work ran on the machine); 1,283 in 72 files (2026-11-16, after the follow-ups FU-34 to FU-48, with `--maxWorkers=2` in 375 s); 1,219 in 72 files (2026-11-16, after the hearing diary of the India profile, with `--maxWorkers=3` in 279 s; 1,187 in 69 files on 2026-11-13, after the follow-ups FU-25 to FU-32, with `--maxWorkers=3` in 227 s; 1,154 in 68 files on 2026-11-06, after the browser journeys of FU-23, with `--maxWorkers=3` in 235 s; 1,113 in 67 files on 2026-11-04, after the account switcher's firm line of FU-22, with the default number of workers, and in the CI `frontend` job on `main`, commit 25104c3; 1,110 in 66 files earlier that day, after switching between signed-in accounts, with the default number of workers in 298 s, and in the CI `frontend` job on `main`; 1,033 in 65 files on 2026-11-03, after batch drafting, FU-8, with the default number of workers in 217 s; 1,004 in 63 files on 2026-11-02, after the faster frontend tests of FU-18, in three full runs with the default number of workers in 229.7, 203.7 and 217.2 s, the slowest test 5.1, 4.8 and 5.2 s; earlier that day, after the code structure follow-ups of FU-11 to FU-16, locally and in CI, with the default number of workers; 1,000 in 63 files earlier that day, after the AI budget notices and alerts of FU-1 and FU-2; 968 in 61 files on 2026-10-28, gate of the AI model settings, with three workers; a first full run with the default number of workers had 967 passed, because one `TemplatePages.test.tsx` test hit the 15-second timeout on the loaded machine and passed when its file was run alone, 21 of 21; 952 in 60 files earlier that day, gate of the open-bug fixes and the rupee amounts; 919 in 58 files on 2026-10-27) |
| Sample documents, `samples/source/tests/` | Fiction markers, extraction facts and OCR ground truth of the five Hungarian sample files and the Indian set (English, Hindi, Marathi) with its OCR proof pages | 94 tests (39 + 55), passing |
| Static and security checks | ruff, mypy `--strict`, eslint, `tsc`, bandit, pip-audit | Clean; bandit has no findings and pip-audit reports no known vulnerabilities |
| Docker stack | Production-mode compose stack with Caddy, PostgreSQL 17 and Tesseract | Verified end to end locally: CLI admin, then sign-in, upload, OCR of the scanned invoice, search and demo analysis. A backup was taken and its database dump restored into a scratch database; restoring the document store has not been drilled yet. On 2026-10-19 the demo seed ran in the stack (local evaluation profile) on PostgreSQL 17: all five sample documents were processed, the scanned invoice by Tesseract OCR. On 2026-10-26 (phase 3) the stack with the `hin`/`mar` image seeded all three demo firms (a second run changed nothing, and an older Hungarian-only demo got the Indian firm added), read the scanned Marathi memo with `mar+eng`, passed the language smoke test (`deploy/scripts/smoke_languages.py`, 52 checks) and the new screens were checked in Chromium. On 2026-10-27 (phase 4) the stack with the calibrated image seeded both demo sets, showed the Marathi memo as OCR'd (confidence 91.9, no warning), found `धनादेश` and the Devanagari-digit `००४५१२` (also in the English documents), answered questions with citations, generated and exported a Marathi draft, and passed the language smoke test again (52 checks). On 2026-10-28 (gate of the AI model settings) a stack built from this code migrated to `0004` and was seeded; in Chromium the admin of the Indian demo firm changed Q&A to Sonnet 5.5 with effort Medium and Revise with AI to Haiku 5.5 with effort Low in the card *AI model and effort per feature* (one audit entry per feature with the previous and new model and effort, readable in English and Hindi), the lawyer of the firm had no administration menu, got 403 from `/api/admin/ai-settings` and could still ask questions, and with the budget at 0 or below the month's spend Q&A, an analysis step, a new draft and a revision were refused with 402 `ai_budget_exceeded` while viewing documents, search, manual edits and the Word export kept working; the Hungarian UI showed the card in Hungarian. |
| Browser, `frontend/e2e/screenshots.spec.ts` and `screenshots-in.spec.ts` | Playwright in Chromium against the seeded Docker stack: real sign-in, 23 screens in an English run (22 in a Hungarian run), soft checks of the seeded content; the Indian demo firm's set in English (13), Hindi (3) and Marathi (3) | **23 passed** for the English set and **13 + 3 + 3 passed** for the Indian set (2026-10-27, local run against a freshly built and seeded stack with the fixes of the UI test campaign); the Hungarian set is from 2026-10-19, before the language dropdown (22 passed). It produces the [screenshots](docs/screenshots.md); it is not a functional test suite and does not run in CI. |
| Browser, functional journeys, `frontend/e2e/functional/` | Playwright in Chromium (Firefox and WebKit by hand) against a running, freshly seeded stack with the demo provider: 51 user journeys, 53 tests in 20 files, through the real interface, API, worker and database, with axe-core for accessibility ([below](#functional-browser-journeys-playwright)) | See [docs/testing.md §6.1](docs/testing.md#61-functional-browser-journeys-playwright). In CI weekly and by hand (since 2026-11-05, workflow *Browser journeys*, Chromium), and on every pull request that changes code (since 2026-11-17, the owner's rule). |
| Browser, screenshot baselines, `frontend/e2e/visual/` | Playwright in Chromium against the journeys' stack: five key screens (the sign-in page, light and dark, the dashboard, the source drawer, the draft editor) compared with committed baselines through `toHaveScreenshot()`, dates and the greeting masked (since 2026-11-12, [FU-26](docs/follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines)) | **5 passed** twice in a row on the local development stack, and twice after a fresh reseed (2026-11-12); a deliberate theme or CSS change failed them with a diff image. By hand with the Windows baselines, and since 2026-11-13 in CI before the journeys with Linux baselines written on the runner ([FU-33](docs/follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)): 5 passed there in two runs, and the brand navy one shade lighter failed four of them with diff images ([docs/testing.md §6.2](docs/testing.md#62-screenshot-baselines-of-key-screens-playwright-visual)). |

The CI workflow (`.github/workflows/ci.yml`) has seven jobs:

- `changes`: decides whether a change touches only `docs/` or top-level `*.md` files; then only `docs` runs (the
  backend tests that read those files) and the jobs below are skipped;
- `backend`: lint, types, security scanners, database roles, `alembic upgrade/check/downgrade/upgrade`, pytest
  on SQLite in parallel with coverage, then the PostgreSQL-only tests;
- `backend-postgres`: the full suite on PostgreSQL 17, on pushes to `main` and manual runs (not on pull
  requests, to save GitHub Actions minutes);
- `samples`: the sample-document tests;
- `frontend`: lint, typecheck, tests, build, `npm audit`;
- `docker`: builds both images, scans them with Trivy, and runs a production-mode compose smoke test that checks
  the CSP and other security headers through Caddy.

A second workflow, `.github/workflows/browser-journeys.yml` (*Browser journeys*, since 2026-11-05), runs the
[functional browser journeys](#functional-browser-journeys-playwright) and, before them, the five key screens in
Chromium against the Docker Compose stack with the demo seed (since pull request #62 with
`VERDICTUM_RATE_LIMIT_ENABLED=false` and `E2E_CLI`): on every pull request that changes code (a change outside
`docs/` and top-level `*.md` files, the same rule as the `changes` job; since 2026-11-17, the product owner's rule
"every code change should trigger this test/playwright", [USER_DECISIONS.md](docs/design/indic/USER_DECISIONS.md)),
weekly on Monday on `main` and by hand (*Run workflow*); not on pushes to `main`, whose pull request ran them on the
same code. A run takes about 19 minutes. Until 2026-11-17 it ran only weekly, by hand and on a pull request that
changed the workflow itself (the product owner's choice of 2026-11-05).

The `backend` job installs Tesseract with the `hun`, `eng`, `hin` and `mar` models, so the real-OCR tests run
there (the fourth OCR proof page, which needs the Marathi cross-check model `mar_best`, only in the image so far:
[FU-66](docs/follow-ups.md#fu-66-the-marathi-cross-check-model-and-the-journey-count-in-ci)). The `docker` job also
checks that the api image lists the four Tesseract models of the allow-list (its build checks `mar_best` too) and runs
the Hindi and Marathi OCR self-test (`python -m verdictum.ocr_selftest`) in it.

The results above come from local runs. On GitHub Actions all five CI jobs pass (first on 2026-10-18; most
recently on 2026-10-26 on the phase 4 code, where the `backend` job reported 2,174 passed and 54 skipped on
SQLite and `backend-postgres` 2,220 passed and 8 skipped): `backend` (reporting 95% backend coverage,
statements and branches), `backend-postgres`, `frontend`, `samples` and `docker` (image builds, Trivy scan,
compose smoke test). The first runs there surfaced two issues, both fixed: day bucketing in the usage report on
the runner's SQLite version, and Trivy secret-scan false positives inside installed third-party Python packages
(allow-listed in `.github/trivy-secret.yaml`).

```bash
make test          # backend (SQLite) + frontend unit tests
make test-pg       # backend against a throwaway PostgreSQL 17 container (needs Docker)
make lint typecheck security
```

Details and run commands: [docs/testing.md](docs/testing.md) and [frontend/e2e/README.md](frontend/e2e/README.md).

### Functional browser journeys (Playwright)

Playwright drives 51 user journeys (53 tests, the phone journeys at two sizes) through the real interface in Chromium,
against a running stack with the demo seed and the offline demo provider (no Claude API call). Each journey also
checks the API's side, and at least one negative or boundary case of each feature. Journeys 01 to 10 (2026-11-04)
follow the product owner's list of that day; journeys 11 to 48 (2026-11-05) cover the rest of the application in four
groups, shaped by the owner's answers of that day, journey 49 (2026-11-12) AI output on a Hindi case, journey 50
(2026-11-12) the firm's AI vision switch, journey 51 (2026-11-16) the hearing diary and calendar, and journey 52
(2026-12-11) a Marathi scan with spread ink:

1. **The core workflows (01 to 10):** sign-in with two-step verification; uploading a PDF, a Word file and a scan
   until processed (with the text Tesseract read, on a stack without it the "Text recognition unavailable" warning
   and the explanation of the unreadable page, or, where the stack has AI vision on, the demo provider's simulated
   AI reading); search; the facts analysis step; Q&A with the source drawer; drafting
   with a hand-edited version and the Word download; the account switcher across two tabs with the stale tab refused
   (`409 account_changed`); the "AI budget used up" screens; an admin page refused to a lawyer; a language switch
   saved on the account.
2. **Accounts and sign-in (11 to 19):** invitation links (revoked, replaced, expired with a test-only CLI command,
   used) and the password rules; a password change that ends the other sessions; the sessions list; recovery codes,
   *Make new recovery codes* and turning two-step verification off; lockout after five wrong passwords and the admin's
   *Unlock sign-in*; roles and the last administrator; deactivation, reactivation and the two-step reset; *Continue
   as* and the three-account limit; the sign-in's return address (none after a sign-out) and the profile.
3. **Administration (20 to 29):** the legal profile switch and *Install missing defaults*; two-step verification
   required for every user; the AI model and effort per feature and batch drafting; the AI budget in rupees in English
   and US$ in Hungarian; the "nearly used" notice; the audit log's filters and CSV export; usage and costs per user,
   case and purpose; the job monitor with *Retry* of a failed job; another firm's case, document, draft and template
   staying hidden (`404`); categories.
4. **Cases, documents, analysis and drafting (30 to 38):** the case lifecycle and the case list's search and filters;
   the case team (viewer, editor, removed); a viewer of a draft and an administrator outside a case; a document's
   language with the mismatch warning and processing again; refused uploads, a duplicate, the download and deleted
   documents; analysis steps 2 and 3 with the run history and a re-run; a firm template offered for its case type and
   stage; draft review, *Revise with AI*, the word diff, the statuses and deletion; batch drafting in demo mode.
5. **India, languages and platforms (40 to 52):** the Indian demo firm's documents in English, Hindi and Marathi with
   Devanagari search (`धनादेश`, `००४५१२`); a Marathi question, the facts step and a draft in Marathi; the India
   starter templates and rupee amounts; the Hindi and Marathi interface loaded on demand; phone width at 390 × 844 and
   360 × 740; accessibility with axe-core in four languages, light and dark; on a Hindi case a Hindi question
   answered in Hindi (ending with the danda), the Hindi "no answer" also in the Marathi interface, and a draft from the
   Hindi s.138 legal notice in Hindi; the firm's *AI vision for low-confidence scans* switched on and off (audited),
   the upload hints that follow it, and Hindi and Marathi scans read by the demo provider's simulated AI vision (on a
   stack with `VERDICTUM_OCR_VISION_FALLBACK=true`; otherwise only the read-only switch); the hearing diary, the
   calendar and the reminder e-mails; a Marathi scan with spread ink whose व is read as व and whose real ब stays,
   found by a search for पावती (where the stack has Tesseract; otherwise the "Text recognition unavailable" warning).

```bash
cd frontend && npx playwright install chromium   # once
npm run e2e                                      # = npm run e2e:functional (default target http://localhost:5173)
npm run e2e -- --grep "07 switcher"              # one journey
npm run e2e:browsers                             # by hand: Chromium, Firefox and WebKit (npx playwright install firefox webkit)
npm run e2e:visual                               # five key screens compared with their screenshot baselines
```

The journeys change data (cases, questions, drafts, templates, fresh users, firm-wide settings for a while), so they
run against a freshly seeded stack of their own, never against the stack the screenshots are captured from, one run at
a time, with `VERDICTUM_RATE_LIMIT_ENABLED=false` (every journey makes its own fresh user; never on a production
stack) and, for journey 11's expired link and journey 15's doubled sign-in lock, `E2E_CLI` set to the stack's
`python -m verdictum.cli`; journey 38 also reads its batch-draft e-mails when `E2E_MAIL_API` names a mail catcher that
receives the stack's e-mail (Mailpit, the compose profile `mail`, a test stack only), and journey 50 switches firm C's
AI vision only on a stack with `VERDICTUM_OCR_VISION_FALLBACK=true`. They put back what they change,
also after a failure or a timeout. In CI they run in Chromium, in the workflow *Browser journeys* against the Docker
stack: weekly and by hand since 2026-11-05 (`gh workflow run browser-journeys.yml`; the product owner's choice of
2026-11-05, [FU-24](docs/follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)), and on every pull request
that changes code since 2026-11-17 (the owner's rule of 2026-11-17,
[USER_DECISIONS.md](docs/design/indic/USER_DECISIONS.md)). The same rule says that every new feature ships with unit
tests (pytest, Vitest) and a journey, or a step in an existing one, that drives it in the browser, and that every
code change runs the affected unit tests and the full journeys on a freshly seeded stack of its own before its push;
the pull request's CI then runs the journeys again. They found the defects [OB-8 to OB-21](docs/open-bugs.md),
most of them fixed in the same change; what they still leave out is in [docs/testing.md
§13](docs/testing.md#13-gaps-and-next-steps) and follow-up FU-28. Since 2026-11-12 the project `visual`
(`npm run e2e:visual`) also compares how five key screens look (the sign-in page, light and dark, the dashboard,
the source drawer and the draft editor) with screenshot baselines
([FU-26](docs/follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines), [docs/testing.md
§6.2](docs/testing.md#62-screenshot-baselines-of-key-screens-playwright-visual)): by hand with the Windows
baselines, and since 2026-11-13 in the same CI runs as the journeys, before them, with Linux baselines written on
the CI runner ([FU-33](docs/follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)). Each journey in
detail: [docs/testing.md §6.1](docs/testing.md#61-functional-browser-journeys-playwright); the stack they need, the
data policy, the defaults that can be changed and how to write one:
[frontend/e2e/README.md](frontend/e2e/README.md#functional-journeys); the decision: [ADR
0018](docs/adr/0018-functional-end-to-end-tests-with-playwright.md).

## Quickstart

### Prerequisites

- **Python ≥ 3.12** and **Node.js ≥ 22.12** for local development (the images and CI use Python 3.12 and
  Node 24);
- **Docker** with Compose v2 for the containerised stack;
- optional: **GNU make** (on Windows: `winget install ezwinports.make`; run the targets from Git Bash) and
  **Tesseract** with the `hun` language pack (and `hin` and `mar` for Hindi and Marathi scans), to OCR scanned
  PDFs outside Docker. Without Tesseract, scanned pages stay empty and the document gets an `ocr_unavailable`
  warning. The Docker image includes Tesseract with the `hun`, `eng`, `hin` and `mar` models, and `mar_best`, which
  corrects व read as ब on Marathi scans.

### Option A: local development (SQLite, demo AI, no Docker)

```bash
# 1. Backend virtualenv and dependencies (Windows Git Bash shown; on macOS/Linux use .venv/bin/python)
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"

# 2. Create a firm and its first administrator (the password is prompted twice, minimum 12 characters)
.venv/Scripts/python.exe -m verdictum.cli create-admin \
    --firm-name "Példa Ügyvédi Iroda" --firm-slug pelda-iroda \
    --email admin@example.com --full-name "Példa Admin"

# 3. API on http://localhost:8000 with the background worker embedded in the same process
VERDICTUM_WORKER_EMBEDDED=true .venv/Scripts/python.exe -m uvicorn verdictum.main:app --reload --port 8000

# 4. In a second terminal: the web app on http://localhost:5173 (proxies /api to :8000)
cd frontend
npm ci
npm run dev
```

With `make`, the equivalents are `make venv install`, then `make dev-api`, `make dev-worker` (the worker as a
separate process) and `make dev-web`. The defaults need no configuration. They are SQLite in
`backend/data/verdictum.db`, files in `backend/data/storage`, the `demo` AI provider, and a **public development
master key**, which the API warns about at startup: never store real documents with it. In development mode the
OpenAPI UI is served at `http://localhost:8000/api/docs`.

`create-admin` also accepts these flags:

- `--mfa-required`: every user of the new firm must set up MFA;
- `--use-existing-firm`: add another admin to an existing firm;
- `--legal-profile hu|in`: the legal profile of a new firm (default `hu`); an India-profile firm starts with AI
  vision OCR switched off;
- `--install-defaults`: install the legal profile's default categories and templates (audited);
- `--password-stdin`: read the password from the first line of standard input, for automation. The password is
  never accepted as a command-line argument.

### Option B: Docker Compose (PostgreSQL, Caddy, production-like)

```bash
cp .env.example .env
# Replace every CHANGE_ME value. The commands to generate the secrets are at the top of .env.example:
#   openssl rand -base64 32  -> VERDICTUM_MASTER_KEY
#   openssl rand -hex 32     -> POSTGRES_PASSWORD, POSTGRES_OWNER_PASSWORD, POSTGRES_APP_PASSWORD
docker compose up -d --build        # db -> migrate (one-shot) -> api, worker -> web

# Create the firm and its first administrator inside the stack (interactive password prompt)
docker compose run --rm api python -m verdictum.cli create-admin \
    --firm-name "Példa Ügyvédi Iroda" --firm-slug pelda-iroda \
    --email admin@example.com --full-name "Példa Admin"
```

Then open **http://localhost:8080**. Use `localhost`, not `127.0.0.1`: Caddy refuses unknown Host values. The
`.env.example` defaults are a **local evaluation profile**: plain HTTP, bound to `127.0.0.1`, development mode. For
a real server with a domain and automatic TLS, work through the *PRODUCTION CHECKLIST* at the top of
`.env.example` and follow [docs/deployment.md](docs/deployment.md). Useful commands: `make up`, `make logs`,
`make ps`, `make down` (data volumes are kept), and `make backup` (database dump plus the encrypted document store).
`docker compose down -v` **deletes all data**.

### After the first sign-in

1. **Settings** (*Beállítások*): create at least one case type (*ügytípus*) and one procedural stage (*eljárási
   szakasz*). A case cannot be created without them; `create-admin` seeds none unless `--install-defaults` is given.
   Objectives are optional. *Install missing defaults* in the settings installs the legal profile's default
   categories and templates (for a Hungarian firm the four default templates of
   `backend/verdictum/services/template_library.py`).
2. **Templates** (*Sablonok*): create or adapt the firm's drafting templates.
3. **Users** (*Felhasználók*): invite colleagues. Verdictum does not e-mail invitations (when SMTP is configured,
   it e-mails only the AI budget alert to administrators and the batch-draft e-mail to the lawyer who started a
   draft in batch mode); the admin copies the one-time invitation link, which is valid for 72 hours.
4. Create a case, upload the five files from `samples/`, and run the guided analysis.

### Demo data (evaluation only)

Instead of setting up a firm by hand, you can load the fictional demo data that the [screenshots](#screenshots)
show: two Hungarian firms with users, categories and the four default templates; six cases, among them the sample
case with its five documents; and, with the offline demo provider, the sample case's analyses, questions and drafts.
A third firm, *Deshpande & Associates, Advocates*, has the India legal profile, the India categories and starter
templates, and four cases, among them the Indian sample case (`samples/in`: English, Hindi and Marathi documents)
with its analyses, questions and complaint drafts in English and Marathi. `--only hu` or `--only in` loads one
set; an older Hungarian-only demo database gets the Indian firm added on the next run.

```bash
make stack-seed       # Docker stack: docker compose --profile demo run --rm seed
make seed             # local development: cd backend && .venv/Scripts/python.exe -m verdictum.seed
```

| Account | Role | Firm |
|---|---|---|
| `admin@kovacs-tarsai.example` | Administrator (Dr. Kovács Anna) | Kovács & Társai Ügyvédi Iroda |
| `lawyer@kovacs-tarsai.example` | Lawyer (Dr. Szabó Péter) | Kovács & Társai Ügyvédi Iroda |
| `assistant@kovacs-tarsai.example` | Assistant (Nagy Eszter) | Kovács & Társai Ügyvédi Iroda |
| `admin@horvath-legal.example` | Administrator (Dr. Horváth Gábor) | Horváth Legal Kft., a second firm for checking tenant isolation |
| `admin@deshpande-advocates.example` | Administrator (Adv. Meera Deshpande, English interface) | Deshpande & Associates, Advocates (India legal profile) |
| `advocate@deshpande-advocates.example` | Lawyer (Adv. Rohan Patil, Marathi interface) | Deshpande & Associates, Advocates |
| `clerk@deshpande-advocates.example` | Assistant (Sunita Jadhav, Hindi interface) | Deshpande & Associates, Advocates |

The seed also creates `toth.marton@kovacs-tarsai.example` (Dr. Tóth Márton, lawyer) with two-factor sign-in
switched on. Its TOTP secret is random, stored only encrypted and never shown, so that account cannot sign in; it
shows an MFA-protected colleague in the user list.

All accounts share the password from `--password-stdin` or `VERDICTUM_SEED_PASSWORD`. Without one, outside
production and only when `VERDICTUM_PUBLIC_URL` is a localhost address, they use the public demo password
`Verdictum-Demo-2026!`. The seed refuses production (`VERDICTUM_ENV=production`, and also a PostgreSQL database
without an explicit `VERDICTUM_ENV`) and never writes the public password into a production database. It changes
nothing when a previous run finished, and reports (exit 1) the data of an interrupted run instead of taking it
for finished. It generates AI content only with the offline demo provider, so it never makes a paid API call.
Outside production it adds an illustrative history (past dates, last sign-ins and labelled demo cost figures;
`--no-history` switches it off). Options, the Docker password hand-over and how to reset are in
[docs/development.md §7.1](docs/development.md#71-demo-data).

More: [docs/development.md](docs/development.md) (developer setup, conventions, adding features) ·
[docs/deployment.md](docs/deployment.md) (every environment variable, TLS, database roles, backup and restore) ·
[docs/operations.md](docs/operations.md) (runbook).

## Demo (offline) mode

`VERDICTUM_LLM_PROVIDER=demo` is the **default**, so the whole product works **without an API key and without
network access**:

- **Deterministic and grounded.** The demo provider receives the same passages the real model would see and
  produces **verbatim quotes** from them. Server-side verification, review flags, citations and the DOCX export
  therefore behave exactly as they would with Claude.
- **Sample case.** When the fictional documents from `samples/` are uploaded (they are recognised by signature
  sentences), the analysis returns hand-written Hungarian results (`backend/verdictum/ai/demo/fixtures/`). The
  Indian sample case (`samples/in/`) gets hand-written English results in a firm with the India profile. The
  quotes in them are located in the actual passages at runtime.
- **Other documents.** Any other documents get conservative heuristic output: dates, amounts and parties; keyword
  outlines marked as preliminary; keyword-overlap Q&A; and pattern-based draft sections. This output is
  deliberately simple. In a Hungarian-profile firm, the English words of a question (such as those of the
  English interface's example questions) are matched to Hungarian document words through a small glossary.
- **Language of the demo analyses.** In an India-profile firm the demo writes every analysis in English, whatever
  the case language: a Hindi or Marathi case gets English facts, issues and evidence, and only the quotes stay in
  the language and script of their document. Demo answers and drafts do follow the case's or the template's
  language (English, Hindi or Marathi). With the Claude API or Bedrock, analyses are written in the case language.
- **Clearly labelled.** `GET /api/meta` reports `demo_mode: true`, and the UI shows a **DEMO MODE** badge
  (*DEMÓ MÓD* in Hungarian). Its tooltip says that the AI responses come from an offline demo provider and the
  Claude API is not enabled. Usage rows record the model `demo-offline` at zero cost.
- **What it cannot show:** real model quality, latency, token usage and cost, prompt-cache behaviour or refusals.
  Those require the evaluation runs listed in the roadmap.

Details: [docs/ai-pipeline.md §15](docs/ai-pipeline.md#15-demo-mode) and
[ADR 0012](docs/adr/0012-offline-demo-provider.md).

## Using the real Claude API or Amazon Bedrock

| Provider | Settings | Notes |
|---|---|---|
| Claude API | `VERDICTUM_LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY=…` (or `VERDICTUM_ANTHROPIC_API_KEY`), `VERDICTUM_ANTHROPIC_MODEL` (default `claude-opus-5-5`) | Effort per task: `VERDICTUM_AI_EFFORT_ANALYSIS` / `_DRAFT` / `_REVISE` (`high`), `_QA` (`medium`) and `_OCR` (vision OCR, `low`); optional model per task `VERDICTUM_AI_MODEL_*` (default: `VERDICTUM_ANTHROPIC_MODEL`); a firm administrator can override both per feature ([AI costs §2](docs/ai-costs.md#2-model-and-effort-per-feature)). Prompt caching and the server-side refusal fallback (`VERDICTUM_AI_FALLBACKS`) are used. |
| Amazon Bedrock | `VERDICTUM_LLM_PROVIDER=bedrock`, `VERDICTUM_BEDROCK_REGION` (default `eu-central-1`), standard AWS credentials | An EU region option. Whether requests stay in the EU depends on the Bedrock endpoint type, so verify with AWS before relying on EU residency (see [docs/deployment.md §8](docs/deployment.md#8-choosing-the-ai-provider-claude-api-or-amazon-bedrock)). `boto3`/`botocore` (the `anthropic[bedrock]` extra) are **not** in the default install or the image, so requests signed with AWS credentials fail until they are added (see [docs/third-party.md §4](docs/third-party.md#4-optional-backend-dependencies)). There is no refusal fallback on Bedrock. This path is tested only with a fake client and **has not been run against AWS**. |
| Vision OCR fallback | `VERDICTUM_OCR_VISION_FALLBACK=true` (off by default) | Sends rendered page images of scanned pages that Tesseract cannot read, or reads with low confidence (below 60; below 83 for Hindi and Marathi), to the configured provider. Each firm also has its own switch: on for new Hungarian firms, off for new India-profile firms. With `demo` the reading is simulated (a fixed demo text per language, no image leaves the host, cost $0; a test aid). |

What each provider receives, and how costs are priced and budgeted:
[docs/ai-pipeline.md](docs/ai-pipeline.md), [docs/security.md](docs/security.md#what-leaves-the-host) and
[docs/third-party.md](docs/third-party.md#11-external-services).

## AI model and effort per feature (firm admins only)

If one Claude model does not give the expected output for a feature, or a firm wants to spend less on simpler work,
the **firm administrator** changes the model and the effort of that feature. From then on the choice applies to
every lawyer and assistant of the firm. No deployment change or restart is needed.

- **Where:** *Admin > Settings*, card *AI model and effort per feature* (`/admin/settings`). API: `GET` and
  `PATCH /api/admin/ai-settings` ([docs/api.md §2.11](docs/api.md#211-administration-apiadmin)).
- **Who:** firm administrators only. Lawyers and assistants do not see the *Administration* menu, the card or the
  values; the API answers them `403`, and the choice is not part of `/api/meta`, `/api/auth/me` or any other
  response they get.
- **The five features:** guided analysis (facts, issues, evidence), draft generation, *Revise with AI*, questions
  and answers, and the AI reading of scanned pages (vision OCR, used only when it is switched on).
- **The choice per feature:** Claude Opus 5.5, Claude Sonnet 5.5 or Claude Haiku 5.5, each with the effort `low`,
  `medium`, `high`, `xhigh` (*Extra high*) or `max`, or *Use the deployment default*. Before saving, a confirmation
  lists every change as previous → new.
- **Deployment default and firm override:** without a firm choice a feature runs on the deployment default, which
  the operator sets in `.env` for all firms: the model `VERDICTUM_AI_MODEL_ANALYSIS`, `_DRAFT`, `_REVISE`, `_QA` or
  `_OCR` (empty by default, which means `VERDICTUM_ANTHROPIC_MODEL`, default `claude-opus-5-5`) and the effort
  `VERDICTUM_AI_EFFORT_ANALYSIS` (`high`), `_DRAFT` (`high`), `_REVISE` (`high`), `_QA` (`medium`) or `_OCR`
  (`low`). The firm override replaces both, for that firm only. With the Claude API or Bedrock and nothing
  changed, every feature runs on Opus 5.5 with these usual efforts.
- **When it applies:** to new AI work of everyone in the firm. Work that has already started finishes with the
  model and effort it began with, so all sections of one draft come from one model.
- **Audit log:** each changed feature writes one entry *AI model or effort changed*
  (`firm.ai_model_settings_changed`) with the feature, the previous model and effort, the new model and effort,
  and whether a side is the deployment default. Saving the same values again writes nothing.
- **Claude Haiku 5.5:** much cheaper, but weaker at legal reasoning (the card shows a warning). It has no
  server-side refusal fallback, so Verdictum sends none for it, and a refused request fails (`ai_refused`) instead
  of being retried on another model; Opus 5.5 and Sonnet 5.5 keep the fallback on the Claude API
  (`VERDICTUM_AI_FALLBACKS`, on by default). A Haiku call
  whose prompt is above 100,000 tokens (cache reads and writes included) costs five times as much for every
  token, output included, so since 2026-11-02 a Haiku call gets at most 80,000 tokens of case passages instead of
  the default 150,000: on a large case it sees fewer passages than the other models.
- **Output cap per feature:** each call stops at its feature's output cap, thinking included
  (`VERDICTUM_AI_MAX_OUTPUT_TOKENS_ANALYSIS`, `_DRAFT`, `_REVISE`, `_QA`, `_OCR`; empty means
  `VERDICTUM_AI_MAX_OUTPUT_TOKENS`, 16,000). Analysis gets 32,000 by default, and a call above 21,333 output tokens
  is streamed. A cut-off answer fails with `ai_output_truncated` and is still charged; the card shows the cap next to
  the efforts `xhigh` and `max`, and *Admin > Usage and costs* shows the share of cut-off answers per feature.
- **Separate efforts for revision and vision OCR:** *Revise with AI* and the AI reading of scanned pages have their
  own deployment effort (`VERDICTUM_AI_EFFORT_REVISE`, `VERDICTUM_AI_EFFORT_OCR`) instead of sharing the draft
  effort or a fixed `low`; the defaults keep the earlier behaviour.
- **1-hour Q&A cache:** Q&A keeps a case's documents in Claude's prompt cache for an hour instead of 5 minutes
  (`VERDICTUM_AI_QA_CACHE_TTL=1h`, the default; `5m` goes back). A follow-up question asked 5 to 60 minutes after
  the previous one then reads the cache instead of paying a new cache write. Analysis, drafting and revision keep
  the 5-minute cache (batch drafting, below, uses the 1-hour one).
- **Cost:** each call is priced at the rates of the model that answered, so *Admin > Usage and costs* shows the
  cost of the mix the firm chose. The prices, the estimated cost of each option (for example drafting, revision
  and Q&A on Sonnet 5.5 and vision OCR on Haiku 5.5: about 44% below all Opus 5.5 for a sample workload) and the
  quality points to test first are in [docs/ai-costs.md](docs/ai-costs.md#2-model-and-effort-per-feature) (§2
  and §5.5). What lawyers can and cannot do once the firm's monthly budget is used up is in
  [docs/ai-costs.md](docs/ai-costs.md#when-the-firms-ai-budget-is-used-up).
- **Demo mode:** with the offline demo provider the setting is saved, but nothing calls Claude.

## Batch drafting at half price (firm admins only)

Since 2026-11-03 a firm administrator can let new drafts be generated through Anthropic's **Message Batches API**,
which costs **half the normal price** but returns results later (the product owner's decision: drafting only, set
by the administrator, an e-mail to the lawyer when the draft is ready). Background and costs:
[docs/ai-costs.md §5.6](docs/ai-costs.md#56-batch-drafting),
[ADR 0016](docs/adr/0016-batch-drafting-with-waiting-jobs.md).

- **Where:** *Admin > Settings*, card *Batch drafting (half price)*, below the model card. API: `batch_drafting`
  of `GET` and `PATCH /api/admin/ai-settings` ([docs/api.md §2.11](docs/api.md#211-administration-apiadmin)).
  Off by default. Lawyers and assistants do not see the card or the value.
- **What changes:** drafting costs half (input, output and cache); a draft is usually ready within an hour and at
  the latest within 24 hours, instead of within minutes (each AI section is one batch, submitted when the previous
  one has ended); the lawyer who started the draft gets an e-mail when it is ready or could not be finished (only
  where e-mail is configured, `VERDICTUM_SMTP_HOST`); the draft page and list show *Batch* with the progress.
- **What it costs besides money:** a batch has no server-side refusal fallback, so a section the model declines
  in its batch is written once more by a direct request with the fallback, at the normal price (Opus 5.5 and
  Sonnet 5.5; with Haiku 5.5 the refusal stands), and its review note says so; and the Batch API is not covered
  by zero data retention (Anthropic keeps batch requests and results for 29 days). The card says both before it
  is switched on.
- **Only drafting:** the guided analysis, *Revise with AI*, Q&A and the reading of scanned pages stay on the normal
  API. Drafts already started keep their mode; the result of a batch draft is the same as the normal mode's, and
  every check (verified quotes, flags, missing-data markers) runs the same way.
- **Where it is not available:** on Amazon Bedrock (its batch inference is a different API), and where the
  operator sets `VERDICTUM_AI_BATCH_ENABLED=false`; the card then shows why. With the offline demo provider the
  batches are simulated and free. `VERDICTUM_AI_BATCH_POLL_SECONDS` (default 60) sets how often a waiting draft
  checks its batch; a waiting draft holds no worker.
- **Audit and usage:** each change writes *Batch drafting switched on or off* (`firm.ai_batch_drafting_changed`);
  *Admin > Usage and costs* marks batch calls *Batch*, already at half price. The monthly budget is checked when a
  draft is started, as before.

## Switching between accounts

Since 2026-11-04 one browser can be **signed in to up to three accounts at once**, also of different firms (for
example the Hungarian and the Indian demo firm), and switch between them from the user menu at the top right without
signing out (the product owner's decisions of that day,
[USER_DECISIONS.md](docs/design/indic/USER_DECISIONS.md#switch-account-2026-11-04);
[ADR 0017](docs/adr/0017-multiple-signed-in-accounts-per-browser.md)).

![The open user menu of Dr. Kovács Anna with Switch account listing Adv. Meera Deshpande of the Indian demo firm, Add another account, Account security, Sign out and Sign out of all accounts](docs/images/screenshots-en/25-account-switcher.png)

- **Add an account:** *Add another account* in the user menu opens `/login/add`. The account already signed in stays
  signed in; the new one goes through the full sign-in, two-step verification included, and becomes the active
  account. With three accounts signed in the entry is disabled (*Up to 3 accounts*), and the server refuses a
  fourth (`409 account_limit_reached`).
- **Switch:** the other accounts are listed under *Switch account*, each with its name, firm and e-mail on lines of
  their own; a click makes one of them active. One account
  is active for the **whole browser**: every open tab follows the switch, goes to the dashboard and says which
  account is now signed in. Each account sees only its own firm, as before.
- **Sign out:** *Sign out* ends only the active account, and the next signed-in account takes over; *Sign out of all
  accounts* ends every account of the browser. When the active account has expired but others are still signed in,
  the sign-in page offers them under *Continue as*.
- **Kept alive by use:** working in the active account keeps the other signed-in accounts alive (their 30-minute
  idle timeout is refreshed with it); each still ends at its own 12-hour absolute limit.
- **Safety:** the background accounts' session tokens are in a second `HttpOnly` cookie that page scripts cannot
  read and the server never trusts. Every request names the account the tab shows (`X-Verdictum-User`); a tab
  that still shows the previous account gets `409 account_changed` instead of acting as the new one, so nothing,
  not even a queued upload, is ever done as the wrong account or in the wrong firm. Background processing (OCR,
  analyses, drafts) is not affected by a switch. Each switch is audited (*Account switched*,
  `auth.account.switched`) in the new account's own firm, without the other accounts' names or e-mails.
- **API:** `add_account` of `POST /api/auth/login`, `GET /api/auth/accounts`, `POST /api/auth/accounts/switch` and
  `POST /api/auth/logout-all` ([docs/api.md §2.2](docs/api.md#22-authentication-and-account-apiauth)); the security
  details are in [docs/security.md](docs/security.md). The *Add another account* page and the switch notice are
  screenshots 24 and 26 of the [English gallery](docs/screenshots.md#11-switching-between-accounts).

## Repository structure

```text
.
├── backend/                      Python 3.12 package "verdictum" (API, worker, CLI) + migrations + tests
│   ├── verdictum/
│   │   ├── api/                  thin FastAPI routers; deps.py = auth, tenancy, case roles, rate limits
│   │   ├── services/             domain logic: cases, ingestion/, search, analysis, qa, templates,
│   │   │                         drafting, docx_export, admin, usage, budget_alerts, mail, audit, storage,
│   │   │                         docx_filing (filing copy), pdf_export (PDF through LibreOffice)
│   │   ├── ai/                   provider protocol, Claude/Bedrock client, demo/ provider, context selection,
│   │   │                         quote verification, pricing, prompts/ (versioned .md), schemas/
│   │   ├── security/             passwords, sessions, CSRF, MFA, crypto, rate limiting, HTTP middleware
│   │   ├── models/               SQLAlchemy models (20 tables)
│   │   ├── schemas/              Pydantic request/response models
│   │   ├── text/                 Unicode and Devanagari text utilities (folding, scripts, word lists)
│   │   ├── legal_content/        legal-profile data: Hungarian and India taxonomy, India starter templates
│   │   ├── languages.py          registry of content languages, legal profiles and UI locales
│   │   ├── ocr_selftest.py       Hindi/Marathi OCR self-test (python -m verdictum.ocr_selftest)
│   │   ├── seed/                 demo data (python -m verdictum.seed)
│   │   └── main.py, worker.py, jobs.py, cli.py, config.py, db.py, errors.py, logging.py
│   ├── alembic/                  migrations: 0001_initial (schema, RLS policies, audit triggers, grants),
│   │                             0002 (legal profile, content languages, hi/mr locales, per-language FTS),
│   │                             0003 (search index for the stem-prefix match),
│   │                             0004 (the firm's AI model and effort per feature)
│   ├── tests/                    pytest suite (95 test modules plus shared helpers and fixtures)
│   ├── Dockerfile                one image for api, worker and migrate (Tesseract hun, eng, hin, mar, mar_best)
│   └── pyproject.toml
├── frontend/                     React 19 + TypeScript SPA (Vite, Mantine, TanStack Query, i18next)
│   ├── src/                      pages/, features/, api/, components/, auth/, i18n/ (en, hu, hi, mr), layout/
│   ├── e2e/                      Playwright: functional/ (51 user journeys), screenshot specs (Hungarian and
│   │                             Indian demo firm), visual/ (screenshot baselines of key screens), helpers
│   ├── Dockerfile                SPA build served by Caddy
│   └── package.json
├── deploy/
│   ├── Caddyfile                 TLS, Host validation, security headers, /api proxy, SPA, redacted access log
│   ├── postgres/init/01-roles.sh owner and application roles (NOSUPERUSER, NOBYPASSRLS)
│   └── scripts/                  backup.sh (pg_dump + document store), test-pg.sh, smoke_languages.py
├── samples/                      five fictional Hungarian case documents, manifest.json, generator and checks;
│                                 in/ and ocr-smoke/: fictional Indian documents (English, Hindi, Marathi)
├── docs/                         documentation (start at docs/README.md); screenshots in images/screenshots-en/
│                                 (English), images/screenshots/ (Hungarian) and images/screenshots-in/ (India)
├── .github/                      CI workflow and Dependabot configuration
├── docker-compose.yml            db, migrate, api, worker, web (+ seed in the "demo" profile)
├── .env.example                  every setting, with a production checklist
├── Makefile                      developer tasks (make help)
├── CLAUDE.md                     guidance for AI coding agents: layout, commands, invariants
└── SECURITY.md                   vulnerability reporting policy
```

## Documentation

The full index, with a reading order for each audience, is [docs/README.md](docs/README.md).

| Audience | Start with |
|---|---|
| **Client / product** | [Vision and product walkthrough](docs/vision.md) · [Requirements traceability](docs/requirements-traceability.md) · [Workflows](docs/workflows.md) · [Glossary](docs/glossary.md) |
| **Developers** | [Development](docs/development.md) · [Architecture](docs/architecture.md) · [Building blocks](docs/building-blocks.md) · [Data model](docs/data-model.md) · [API](docs/api.md) · [AI pipeline](docs/ai-pipeline.md) · [AI costs](docs/ai-costs.md) · [Prompts](docs/prompts.md) · [Testing](docs/testing.md) · [Open bugs](docs/open-bugs.md) · [Follow-ups](docs/follow-ups.md) · [ADRs](docs/adr/README.md) |
| **Operators** | [Deployment](docs/deployment.md) · [Operations runbook](docs/operations.md) · [AI costs](docs/ai-costs.md) · [Third-party components](docs/third-party.md) |
| **Security reviewers** | [Security](docs/security.md) · [SECURITY.md](SECURITY.md) · [Data model: RLS](docs/data-model.md#5-tenant-isolation-and-row-level-security) · [ADR 0004](docs/adr/0004-tenant-isolation-app-level-and-rls.md) · [ADR 0008](docs/adr/0008-aes-gcm-encryption-at-rest-hkdf-keys.md) |

## Status and roadmap

**Done (v0.1.0):**

- **Backend core.** Configuration with refuse-to-start production checks, the PostgreSQL job queue and worker,
  JSON logging and the error envelope.
- **Security and accounts.** Authentication, MFA and sessions; invitations; firm and case roles; the account security
  page, with new recovery codes since 2026-11-05. Switching accounts (2026-11-04): up to three accounts signed in in
  one browser, also of different firms, with *Switch account*, *Add another account* and *Sign out of all accounts* in
  the user menu ([ADR 0017](docs/adr/0017-multiple-signed-in-accounts-per-browser.md)), tried by hand in a browser
  with both demo firms and two tabs, and shown in [screenshots 24 to
  26](docs/screenshots.md#11-switching-between-accounts).
- **Cases and documents.** Cases and case teams; document upload and ingestion (PDF, DOCX, Tesseract OCR); search. For
  the India profile (2026-11-16, the owner's decision in [USER_DECISIONS.md](docs/design/indic/USER_DECISIONS.md)): the
  court details of a case, the hearing diary with outcomes and the next date, each user's own calendar of the cases
  they add with its *Calendar* page, `.ics` downloads, a private calendar subscription link and e-mail reminders the
  evening before a hearing and on its morning, at hours each firm's administrator sets, which each user can switch off
  ([FU-50](docs/follow-ups.md#fu-50-each-user-keeps-their-own-calendar-of-hearings),
  [FU-51](docs/follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm));
  driven by browser journey 51 and shown in the Indian screenshots 14 and 15
  ([FU-45](docs/follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar)).
- **AI features.** Guided analysis (facts, issues, evidence); Q&A with citations; templates, section-based
  drafting, revision, versions and DOCX export.
- **Administration.** Users, invitations, firm settings (including the Claude model and effort per AI feature,
  visible to administrators only) and taxonomy, usage and costs with a CSV export of the AI calls of a period (in
  US$, 2026-11-16), the audit log with CSV export, the job monitor with retry. When the firm's monthly AI budget is
  nearly or fully used, administrators see a notice on every page (2026-10-30), and the moment 90% and 100% are
  first reached in a month is audited and e-mailed to them (2026-11-02; e-mail over SMTP, off unless configured).
  Batch drafting at half price through the Message Batches API, switched on by the firm's administrator, with an
  e-mail to the lawyer when the draft is ready (2026-11-03).
- **Frontend.** All screens, in English (the default) and Hungarian, plus Hindi and Marathi as machine
  translations awaiting native review (marked *MT* in the language dropdown).
- **Delivery.** The Alembic migrations (`0001_initial` with PostgreSQL RLS, `0002` for legal profiles and
  content languages, `0003` for the search index of the stem-prefix match, `0004` for the firm's AI model and
  effort per feature, `0005` for the AI budget alerts, `0006` for batch drafting, `0007` for the court details and
  the hearing diary); Dockerfiles, Docker Compose and
  Caddy; the backup script; the CI workflow; Dependabot. The production-mode stack was brought up and exercised
  end to end locally. The automatic certificate (ACME) flow with a real public domain has not been tried yet.
- **Functional browser tests** (2026-11-04, extended 2026-11-05 and 2026-11-12). 49 Playwright journeys in
  `frontend/e2e/functional/`: the ten core workflows of the owner's list of 2026-11-04 (sign-in with two-step
  verification, upload until processed, search, the facts step, Q&A, drafting and the Word download, the account
  switcher, the "AI budget used up" screens, an admin page refused, the language switch), and since 2026-11-05
  accounts and sign-in, administration, cases and case teams, documents, analysis steps 2 and 3, templates, draft
  review and revision, batch drafting, the Indian demo firm with Hindi and Marathi documents, the Hindi and Marathi
  interface, phone widths and accessibility with axe-core, and since 2026-11-12 AI output on a Hindi case and the
  firm's AI vision switch with scans read by the demo provider's simulated AI vision; Firefox
  and WebKit by hand ([Functional browser journeys](#functional-browser-journeys-playwright),
  [ADR 0018](docs/adr/0018-functional-end-to-end-tests-with-playwright.md)). In CI weekly and by hand since
  2026-11-05 (`.github/workflows/browser-journeys.yml`); on every code pull request since 2026-11-17 (the owner's
  rule). The work fixed eight defects it found (OB-8 to OB-15) and added new recovery codes and the test-only CLI
  command `expire-invitation`. Since 2026-11-12 five key screens are also compared with screenshot baselines, by
  hand (`npm run e2e:visual`, FU-26), and since 2026-11-13 in CI with the journeys too (FU-33).
- **Demo data and screenshots** (2026-10-19). The demo seed (`python -m verdictum.seed`, `make seed`,
  `make stack-seed`) loads two fictional Hungarian firms (and, since phase 3, an Indian one), their users,
  categories, default templates and cases, and the sample case with its documents, analyses, questions and drafts,
  plus an illustrative history outside production. The Playwright spec `frontend/e2e/screenshots.spec.ts` captured the
  [screenshots](docs/screenshots.md) from the Docker stack: 23 of the English interface and 22 of the Hungarian
  interface. The English set was captured again on 2026-10-27, with the Indian set, after the fixes of the UI
  test campaign, and both again on 2026-10-28 with amounts in rupees and the new file-name wrapping (open bug
  OB-2), and again on 2026-11-17 with the screens added since (the hearing diary and calendar of the India profile among
  them).
- **Hindi, Marathi and the India legal profile, phases 1 and 2** (2026-10-20; design and status in
  [docs/design/indic/](docs/design/indic/README.md)). Built on the backend and API, tested with real English, Hindi
  and Marathi documents in the Docker stack:
  - a legal profile per firm (`hu` or `in`), and a content language per case and document (`hu`, `en`, `hi`, `mr`),
    with migration `0002`;
  - Tesseract OCR with the document's own models (`hin+eng`, `mar+eng`; `hun+eng` unchanged for Hungarian), page
    labels in the document language (*पृष्ठ 1*), a language-mismatch warning and re-processing in another
    language;
  - full-text search in Devanagari (in Hindi and Marathi passages Devanagari and Latin digits match each other)
    and quote verification that rejects a changed number, an added negation or an antonym with a negating prefix
    (वैध/अवैध, उचित/अनुचित);
  - India starter categories and templates, India prompts, and installation of a profile's defaults through
    `create-admin --install-defaults` or the admin API;
  - the Hindi and Marathi interface (machine-translated), and fictional Indian sample documents with OCR ground
    truth;
  - the code review of phase 2 (2026-10-26) and its fixes ([decisions](docs/design/indic/README.md)).
- **Hindi, Marathi and the India legal profile, phase 3** (2026-10-26):
  - the Tesseract `hin` and `mar` models in CI, and a Devanagari OCR self-test in the built api image
    (`python -m verdictum.ocr_selftest`, `make ocr-smoke`);
  - a seeded Indian demo firm with the Indian sample case, its analyses, questions and complaint drafts in English
    and Marathi;
  - the screens: the document language at upload, *Change language…* and *Re-run OCR as …* on a document, the
    firm's legal profile, default document language and vision-OCR switch, *Install missing defaults*, starter
    templates with *Mark as reviewed*, and examples and placeholders that follow the firm's profile.
- **Hindi, Marathi and the India legal profile, the product owner's answers after the phase 2 review**
  (2026-10-26):
  - digits are script-neutral in search: a query with Devanagari digits (`००४५१२`) also finds the Latin form
    (`004512`) in English and Hungarian passages; a query without Devanagari digits runs exactly as before;
  - legacy-font text layers: a Shree-Lipi check (the product owner's choice, as the target firms are mostly in
    Maharashtra) comes first, the Kruti Dev check second; a page flagged by either is read again with Tesseract
    only.
- **Hindi, Marathi and the India legal profile, phase 4** (2026-10-27):
  - OCR calibration on the Devanagari proof pages (character error rates of 0.15 % to 0.61 %, `max_cer` 0.03 for
    the clean pages, a low-confidence threshold of 83 for Hindi and Marathi, confirmed by the product owner on
    2026-10-27; the larger `tessdata_best` models were not better, so the image kept the Debian models; since
    2026-11-03 Hindi is read with the `tessdata_best` `script/Devanagari` model, open bug OB-1);
  - a functional run against the Docker stack (37 read-only API checks and the language smoke test), and the
    Indian screenshot set ([docs/images/screenshots-in/](docs/images/screenshots-in/): English, Hindi, Marathi).
- **Hindi, Marathi and the India legal profile, phase 5** (2026-10-27): the documentation pass over this README
  and `docs/`, [ADR 0015](docs/adr/0015-legal-profiles-and-per-document-content-language.md) on legal profiles
  and the per-document content language (with dated amendments to the earlier ADRs it changes), and the agent
  guide [CLAUDE.md](CLAUDE.md).
- **UI test campaign** (2026-10-27): a manual browser test of the seeded Docker stack in seven areas (sign-in
  and sessions; cases, documents and OCR; search and Q&A; analysis; templates and drafting; administration and
  tenant isolation; languages, layout and accessibility) confirmed 61 bug reports. All were fixed in the code,
  each with a test that fails without its fix; one was a documentation error (the language of the demo
  analyses in India-profile firms). Among the fixes: "signed out" is confirmed only once the server has ended
  the session; Hungarian search finds inflected forms and the first half of hyphenated words; document
  warnings and audit-log targets are translated; the viewer's OCR badge uses the Hindi and Marathi threshold;
  on phones the account menu stays in reach; and the close buttons, password toggles, pagination arrows and
  text colours pass the axe accessibility checks that failed before. A follow-up pass the same day drove the
  category manager, draft deletion, the manual paragraph flag and the real AI-budget stop through the browser and
  fixed seven more defects, among them deactivated categories shown as their key on existing cases, a deleted
  document's source still marked "Verified quote", and the remaining contrast failures (light badges, dark-mode
  buttons and links, red and teal fills): the axe colour-contrast check now passes on 15 pages of both demo firms
  in the light and the dark scheme.

The five phases were built one after another and merged into `main` through pull requests; the design and the
status of each phase are in [docs/design/indic/README.md](docs/design/indic/README.md).

**Still open for Hindi, Marathi and the India profile:**

- **Native-speaker review** of the Hindi and Marathi interface texts ([docs/translations.md](docs/translations.md))
  and of the Hindi and Marathi word lists used by search and quote verification.
- **Advocate review** of the India content: categories, starter templates, India prompts and demo fixtures.
  The statutory references in the categories and templates are hints marked "verify".
- **Name check** of the fictional company and bank names of the Indian sample case against the MCA company
  register and the RBI bank lists, by hand ([samples/in/README.md](samples/in/README.md)).
- **A real Shree-Lipi PDF** from a Maharashtra firm, to add as a test fixture next to the synthetic ones that
  encode the sample sentences in Shree-Dev glyph codes.
- **Token calibration** for Devanagari: the context budget counts one token per Devanagari code point, an
  estimate still to be measured with the token-counting API.
- **OCR measurements on real scans.** The Hindi and Marathi threshold of 83 (confirmed by the product owner on
  2026-10-27) was calibrated on generated proof pages. The Hindi model of the image since 2026-11-03, the
  `tessdata_best` `script/Devanagari` model (it reads the cheque number of the Hindi proof page that the Debian
  model misread; open bug [OB-1](docs/open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number), fixed),
  was checked on that page and 16 degraded renders of it only. Marathi OCR was measured locally on 2026-12-11 on 15
  real court scans of a pilot user (not in the repository): the Debian model read 13 of 152 व as ब on the lines
  corrected by hand, and since then a second reading with the `tessdata_best` `mar` model corrects them
  ([OB-33](docs/open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans): 10 of the 13 corrected,
  no real ब changed).

**Next steps** (proposed order; the itemised list is in
[requirements-traceability.md §10](docs/requirements-traceability.md#10-not-yet-implemented-consolidated-list)):

1. **Evaluate with the real Claude API** on representative Hungarian and Indian cases, and verify the Bedrock
   path against AWS (EU region).
2. **Close the gaps of the functional Playwright journeys.** 47 journeys exist since 2026-11-05
   ([FU-23](docs/follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite)), 49 since
   2026-11-12 ([FU-32](docs/follow-ups.md#fu-32-ai-output-on-a-hindi-case),
   [FU-30](docs/follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)), and run
   in CI weekly and by hand ([FU-24](docs/follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)), and on
   every code pull request since 2026-11-17 (the owner's rule); since
   2026-11-12 they allow-list no accessibility defect (OB-16 to OB-19 were fixed) and five key screens are compared
   with screenshot baselines
   ([FU-26](docs/follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines)), since 2026-11-13 also
   in CI ([FU-33](docs/follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)); what they leave out
   is in [docs/testing.md §13](docs/testing.md#13-gaps-and-next-steps) and follow-up FU-28 (Safari on macOS).
3. **Independent security review and penetration test.**
4. **Malware scanning of uploads**, e.g. ClamAV in the ingestion job.
5. **E-mail delivery of invitations, and a password-reset flow.** The SMTP delivery exists since 2026-11-02, used
   so far only for the AI budget alerts and the batch-draft e-mail (`backend/verdictum/services/mail.py`);
   invitations are still copied by hand.
6. **Review of the legal content** (templates, prompts, demo fixtures): the Hungarian content by a Hungarian
   lawyer, the India content by an Indian advocate.
7. **Operational hardening.** A hashed Python lock file for reproducible images, egress filtering, monitoring and
   alerting, configurable retention.

**Follow-ups of finished work** are in [docs/follow-ups.md](docs/follow-ups.md), each with an id (FU-n), what
happens today, a proposal and how to check it. They include:

- comparing Sonnet 5.5 and Haiku 5.5 with Opus 5.5 per feature before a firm moves off Opus;
- the native-speaker review of the newer Hindi and Marathi texts (skipped for now by the product owner);
- the gap the Playwright journeys leave in Safari on macOS (FU-28).

The longer-term product roadmap is in [docs/vision.md §9](docs/vision.md#9-v1-this-repository-compared-with-the-full-product).
It covers SSO, large-case retrieval, firm letterhead in DOCX, linked legal sources, streaming answers and
document-management integrations.

## License and third-party software

Verdictum is **proprietary**: `backend/pyproject.toml` declares `Proprietary`, and `frontend/package.json` declares
`UNLICENSED`. No open-source licence is granted. A `LICENSE` file is to be agreed with the client.

**No Python or npm runtime dependency is GPL- or AGPL-licensed.** `pypdfium2` (Apache-2.0 / BSD-3-Clause) was
chosen over the AGPL-licensed PyMuPDF ([ADR 0010](docs/adr/0010-pypdfium2-instead-of-pymupdf.md)). The
copyleft components that do appear are disclosed:

- `psycopg` (LGPL-3.0), used unmodified as a separately installed library;
- MPL-2.0 packages, used only in development and build tooling;
- in the backend image, unmodified Debian libraries installed with Tesseract (some LGPL, and `libgomp` under
  GPL-3+ with the GCC Runtime Library Exception). They are used by the separate `tesseract` process, not linked
  into Verdictum's code.

The Inter and Noto Sans Devanagari fonts are self-hosted under the SIL Open Font License. Every dependency, with its version, licence, the
system packages in the Docker images and the external services, is listed in
[docs/third-party.md](docs/third-party.md).

"Claude" and "Anthropic" are trademarks of Anthropic; "Amazon Bedrock" and "AWS" are trademarks of Amazon.com, Inc.
or its affiliates. Their use here only describes compatibility.

The sample documents in `samples/` are entirely fictional. Any resemblance to real persons or companies is
coincidental.

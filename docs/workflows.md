# Workflows

This document explains how people work with Verdictum, end to end, and how the system's objects change state along the way:

- the lawyer's path through a case;
- the state machines behind documents, analyses, drafts, jobs, invitations and sign-in;
- who may do what;
- the administrator's routine tasks.

Every rule here was taken from the code. The main sources are:

- authorization: `backend/verdictum/api/deps.py`;
- the routers in `backend/verdictum/api/`;
- the services in `backend/verdictum/services/`;
- the job runner: `backend/verdictum/jobs.py`;
- the screens: `frontend/src/pages/` and `frontend/src/features/`.

The endpoints mentioned below are documented in detail in the [API reference](api.md). For the security reasoning behind the rules, see [Security](security.md). Hungarian UI terms are explained in the [Glossary](glossary.md).

> **Status (2026-10-17).** Every workflow in sections 2–6 is implemented in the backend and the frontend (unless it is marked as not available), and is covered by backend API tests and frontend component tests. They are **not** yet covered by end-to-end browser tests: the Playwright configuration exists, but no specs have been written. Gaps that affect workflows are listed in [section 8](#8-not-yet-implemented).

---

## Contents

1. [Actors and roles](#1-actors-and-roles)
2. [The case workflow, end to end](#2-the-case-workflow-end-to-end)
3. [State machines](#3-state-machines)
4. [Roles and permissions per action](#4-roles-and-permissions-per-action)
5. [Account workflows](#5-account-workflows)
6. [Administration workflows](#6-administration-workflows)
7. [Conflicts and failure rules (cheat sheet)](#7-conflicts-and-failure-rules-cheat-sheet)
8. [Not yet implemented](#8-not-yet-implemented)

---

## 1. Actors and roles

Verdictum has two independent layers of roles. Both are enforced by the API; the UI only mirrors them.

**Firm role.** Every user has exactly one, stored in `users.role`.

| Firm role | Typical person | Extra rights |
|---|---|---|
| `admin` | Managing partner, office manager | Administration pages, template management, case creation; sees every case's metadata and can manage members of any case |
| `lawyer` (ügyvéd) | Attorney | Case creation |
| `assistant` | Trainee, paralegal, secretary | None beyond case membership |

**Case role.** This is per case, stored in `case_members.role`. Any firm role can hold any case role.

| Case role | Can |
|---|---|
| `viewer` | Read everything in the case: documents, search, analyses, Q&A history, drafts, versions; download original files |
| `editor` | Everything a viewer can, plus upload, run analyses, ask questions, create, edit and revise drafts, export to Word |
| `owner` | Everything an editor can, plus edit or delete the case, manage members, delete documents and drafts, finalise or reopen drafts |

Two rules matter in practice:

1. **The case creator becomes its `owner`.** A case must always keep at least one owner (`409 last_owner`).
2. **Firm admins are not automatically case members.** An admin sees every case in the list and can open its overview and members, but gets `404` on the case's documents, analyses, Q&A and drafts until they add themselves as a member. That action is audited.

---

## 2. The case workflow, end to end

```mermaid
flowchart LR
    A["Create case<br/>firm admin or lawyer"] --> B["Add team<br/>owner or firm admin"]
    B --> C["Upload PDF or DOCX<br/>editor or owner"]
    C --> D["Background processing<br/>extract, OCR, chunk"]
    D --> E["Guided analysis<br/>facts, issues, evidence"]
    D --> F["Questions and answers<br/>with citations"]
    E --> G["Draft from template<br/>one AI call per section"]
    G --> H["Review, edit, revise<br/>every save is a new version"]
    H --> I["In review, then final<br/>owner finalises"]
    H --> J["Export to Word"]
    I --> J
```

The case page (`/cases/:caseId/:tab`) has six tabs: Áttekintés (Overview), Dokumentumok (Documents), Elemzés (Analysis), Kérdések és válaszok (Q&A), Tervezetek (Drafts) and Tagok (Members).

For case members, the Overview tab shows a five-step progress strip: documents → facts → issues → evidence → draft. It highlights the next step and links to it (`frontend/src/features/cases/WorkflowProgress.tsx`). Analysis is recommended before drafting but not required: a draft can be generated as soon as a document is ready.

### 2.1 Create a case

| | |
|---|---|
| **Who** | Firm `admin` or `lawyer`. Assistants do not see the button, and the API returns `403`. |
| **Where** | Irányítópult (Dashboard) or Ügyek (Cases) → "new case" dialog (`frontend/src/features/cases/CreateCaseModal.tsx`) |
| **API** | `POST /api/cases` |
| **Input** | Title (required), case type and procedural stage (required, from the firm's taxonomy), reference number (ügyszám), client, opposing party, description |
| **Result** | The case exists with status `open`, and the creator is its `owner`. Audited as `case.created`. |

The case type and procedural stage must be **active taxonomy items** of the firm. A freshly bootstrapped firm has none, so an administrator must create them first (see [6.1](#61-first-time-setup)).

### 2.2 Build the case team

| | |
|---|---|
| **Who** | The case `owner`, or a firm `admin` (even without membership; admins may add themselves) |
| **Where** | Tagok (Members) tab (`frontend/src/features/cases/MembersTab.tsx`). The picker lists the firm's active users from `GET /api/users/directory`. |
| **API** | `POST /api/cases/{id}/members`, `PATCH /api/cases/{id}/members/{userId}`, `DELETE /api/cases/{id}/members/{userId}` |
| **Rules** | Deactivated users cannot be added (`409 user_inactive`). Duplicates are refused (`409 already_member`). The last owner cannot be removed or demoted (`409 last_owner`). Any member may remove themselves. |

### 2.3 Upload documents

| | |
|---|---|
| **Who** | Case `editor` or `owner` |
| **Where** | Dokumentumok (Documents) tab → drop zone with an upload queue and progress bars (`frontend/src/features/documents/UploadPanel.tsx`, `useUploadQueue.ts`) |
| **API** | `POST /api/cases/{id}/documents`, one file per request (multipart field `file`); rate limited to 100 uploads per hour per user |
| **Accepted** | PDF and DOCX up to `VERDICTUM_MAX_UPLOAD_MB` (default 25 MB) and `VERDICTUM_MAX_PAGES` (default 500 pages) |
| **Rejected immediately** | Wrong type or content mismatch (`415`), too large (`413`), password-protected PDF, too many pages, macros, suspicious DOCX archive (`422`). See the [error catalogue](api.md#34-upload-validation). |
| **Result** | Document `uploaded`. The encrypted original is stored, a `document.ingest` job is queued and `document.uploaded` is audited. A file byte-identical to one already in the case is accepted with the warning `duplicate_document`. |

### 2.4 Background processing (ingestion)

Nothing happens to an uploaded document until a **worker** picks up its job. That worker is `python -m verdictum.worker`, the `worker` service in Docker Compose, or the embedded worker when `VERDICTUM_WORKER_EMBEDDED=true`. The Documents tab polls every 2 seconds while any document is `uploaded` or `processing`.

The worker (`backend/verdictum/services/ingestion/pipeline.py`) does the following:

1. Marks the document `processing`.
2. Decrypts the file and re-validates it.
3. Extracts text page by page:
   - PDF text layer with pypdfium2;
   - pages without a usable text layer through Tesseract OCR with the document language's models (`hun+eng` for Hungarian; allow-list `VERDICTUM_OCR_LANGUAGES`, default `hun+eng+hin+mar`), with an optional Claude vision fallback for pages Tesseract cannot read or reads with low confidence (`VERDICTUM_OCR_VISION_FALLBACK`, off by default, never used with the demo provider, skipped when the AI budget is used up);
   - DOCX paragraphs and tables.
4. Normalises the text and splits it into page-local chunks with exact character offsets.
5. Marks the document `ready`, and records `page_count`, `ocr_used`, the detected language and any warnings.

| Outcome | What the user sees |
|---|---|
| `ready` | Pages are viewable and searchable; AI features can use the text |
| `ready` with warnings | E.g. `ocr_unavailable`, `ocr_low_confidence` or `no_text`. The document is usable, but parts may lack text. A document with `no_text` gives the AI features nothing to cite. |
| `failed` with `error_code` | E.g. `pdf_unreadable`, `file_corrupted`. The owner can delete the document, and a firm admin can retry the job ([6.11](#611-monitor-and-retry-background-jobs)). |

The full state machine is in [3.1](#31-document).

### 2.5 Read and search the documents

| | |
|---|---|
| **Who** | Any case member (`viewer`+) |
| **Where** | Documents tab (list, search box) and the document viewer `/cases/:caseId/documents/:documentId` (`frontend/src/pages/DocumentPage.tsx`) |
| **API** | `GET /api/cases/{id}/documents`, `GET /api/documents/{id}`, `GET /api/documents/{id}/pages/{n}`, `GET /api/cases/{id}/search?q=`, `GET /api/documents/{id}/file` |
| **Notes** | Search is case-scoped full-text search, each passage in its own language (Hungarian, English or Devanagari FTS on PostgreSQL), with a Python fallback on SQLite. It supports `"phrases"`, `-exclusions` and `or`. Downloading an original file is audited (`document.downloaded`). |

AI-generated statements that cite the documents carry **source chips**, and statements whose source could not be verified, or that have none, are flagged for review. Clicking a chip opens a drawer with the exact cited passage, its file name and page label, fetched with `GET /api/chunks/{id}` (`frontend/src/components/SourceDrawer.tsx`).

### 2.6 Guided analysis

The analysis has three steps, each a separate AI run whose output is verified on the server:

| Step | UI label (hu) | Output |
|---|---|---|
| `facts` | 1. Tények és felek | Case summary, parties, chronology, amounts, each side's claims, a per-document overview, open questions |
| `issues` | 2. Jogi kérdések | Overall assessment; per legal issue: legal basis (e.g. Ptk. provisions), strength of the client's position, supporting points, counter-arguments, evidence needed |
| `evidence` | 3. Bizonyítékok és hiányok | Support status of each material assertion with its gap and recommended evidence, missing evidence with priority, contradictions |

| | |
|---|---|
| **Who** | `editor`+ runs a step; any member reads results |
| **Where** | Elemzés (Analysis) tab. The active step is in `?step=` (`frontend/src/features/analysis/AnalysisTab.tsx`). |
| **API** | `POST /api/cases/{id}/analyses` `{step, instructions?}` → `202`; poll `GET /api/cases/{id}/analyses` and `GET /api/analyses/{id}` (every 2 s while active) |
| **Guidance** | Optional free-text instructions from the lawyer for the step (≤ 4000 characters) |
| **Order** | Soft. The UI recommends running facts → issues → evidence and shows a "go to step" hint for a missing prerequisite. The API does not enforce the order, but a later step includes the latest *succeeded* results of the earlier steps in its prompt. |
| **Preconditions** | At least one `ready` document with text (`409 no_documents_ready`); no run of the same step created in the last 2 hours still queued or running (`409 analysis_in_progress`); monthly AI budget not exhausted (`402 ai_budget_exceeded`); at most 30 AI requests per hour per user |
| **Result** | The run becomes `succeeded` with a verified `result`. Every quoted source is checked against the cited passage on the server: exact match, or fuzzy match with number and negation guards. Each item is marked `supported`, `unverified` or `no_source`; unverified and unsourced items are flagged for review. See [AI pipeline](ai-pipeline.md). |
| **History** | Every run is kept. The step panel has a run-history selector. Running a step again creates a new run and does not overwrite the old one. |

### 2.7 Questions and answers

| | |
|---|---|
| **Who** | `editor`+ asks; any member reads the history |
| **Where** | Kérdések és válaszok (Q&A) tab: a chat-like history with numbered, clickable citations (`frontend/src/features/qa/QATab.tsx`) |
| **API** | `POST /api/cases/{id}/qa` `{question}`. This is **synchronous**: the answer comes back in the response. `GET /api/cases/{id}/qa` returns the history. |
| **Preconditions** | Same as analysis: ready text, AI budget, the shared rate limit of 30 per hour |
| **Result** | Answer blocks with citations produced by the Claude citations feature and mapped back to document chunks on the server. If a block states facts without a citation, `has_uncited_content` is set and the UI warns the reader. |
| **Failure** | AI errors are returned directly: `ai_unavailable` (503), `ai_refused` (422), `ai_output_truncated` (502), and so on. A usage row is recorded either way. |

### 2.8 Generate a draft from a template

| | |
|---|---|
| **Who** | `editor`+ |
| **Where** | Tervezetek (Drafts) tab → "Új tervezet" (new draft) dialog. The template picker is filtered by the case's taxonomy (`frontend/src/features/drafts/NewDraftModal.tsx`). |
| **API** | `POST /api/cases/{id}/drafts` `{template_id, title?, instructions?}` → `202` |
| **Preconditions** | An **active** template (`409 template_inactive`), at least one `ready` document (`409 no_documents_ready`), AI budget, the shared rate limit. Analysis results are optional. The API only checks that a document is `ready`; if no ready document has text, the job fails later with `no_documents_ready`. |
| **What happens** | The `draft.generate` job walks the template's sections in order. **Fixed** sections are rendered from the template with allowlisted placeholders only (case title, reference number, client, opposing party, today, firm name); an empty case field becomes a `[[HIÁNYZÓ: …]]` marker and an unknown placeholder is kept verbatim and flagged. Each **AI** section is written by one Claude call that sees selected case passages, the latest succeeded analysis results (if any) and the sections written so far. The prompt (`backend/verdictum/ai/prompts/draft_section.md`) requires sources with verbatim quotes for every paragraph that states facts, and a `[[HIÁNYZÓ: …]]` marker instead of invented data. Sources are verified on the server. |
| **Progress** | `generation_progress {done, total}` is committed after every section. The editor polls every 2 s and shows a progress indicator. A retried job resumes after the last finished section, unless the template was replaced in the meantime (then it starts over). |
| **Result** | Version 1 (`source: ai_generate`). The draft's `generation_state` returns to `idle`. |

### 2.9 Review, edit and revise

The draft editor (`/cases/:caseId/drafts/:draftId`, `frontend/src/features/drafts/DraftEditor.tsx`) is where the lawyer turns the AI draft into a document they stand behind.

**Review aids:**

- **Review panel.** Counters for supported, unverified and unsourced paragraphs; navigation between flagged paragraphs; and the list of missing information.
- **Flags.** A paragraph is flagged when it is marked `needs_review` (it contains a `[[HIÁNYZÓ: …]]` marker, an unknown template placeholder, a failed optional AI section, or a lawyer flagged it), or when it is an AI paragraph whose support is not `supported`. Fixed template paragraphs are never flagged for missing sources (`drafting.is_flagged`).
- **Version history and diff.** A word-level comparison of any two versions, section by section ("Összehasonlítás").

| Action | Who | API | Result |
|---|---|---|---|
| Manual edit (change, remove, mark reviewed or flag) | `editor`+ | `POST /api/drafts/{id}/versions` `{base_version_no, sections[...]}` | New version (`manual_edit`) |
| AI revision with feedback ("Átdolgozás MI-vel") | `editor`+ | `POST /api/drafts/{id}/revise` `{feedback, section_keys?}` → `202` | Job `draft.revise`. Only the selected AI sections are rewritten (all AI sections when none are selected) and everything else is copied verbatim. Result: new version (`ai_revise`). The revision uses the section's *current* template instructions. |
| Rename | `editor`+ | `PATCH /api/drafts/{id}` `{title}` | Title changed (audited). Also allowed on a `final` draft. |

Rules that protect the lawyer's work:

- **Optimistic concurrency.** A manual edit names the version it was based on. If someone else saved in the meantime, the API answers `409 version_conflict` with the current version number, and the editor asks the user to reload. Unsaved changes are guarded when leaving the page (`useUnsavedChangesGuard.ts`).
- **No edits while generating.** Edits and revisions are refused while a generation or revision runs (`409 generation_in_progress`).
- **Final is frozen.** A `final` draft cannot be edited or revised (`409 draft_final`). An owner must reopen it first.
- **Nothing is overwritten.** Every save creates a new numbered version, and old versions stay readable.
- **Marker flags stay on.** Marking a paragraph as reviewed has no effect while it still contains a `[[HIÁNYZÓ: …]]` marker. When the lawyer replaces the marker and the marker was the only reason for the flag, the flag is cleared automatically.

### 2.10 Send for review and finalise

| Transition | Who | Precondition |
|---|---|---|
| `draft` ↔ `in_review` (Felülvizsgálat alatt) | `editor`+ | Moving to `in_review` requires at least one version and no running generation |
| → `final` | `owner` only (confirmation dialog in the UI) | At least one version, no running generation |
| `final` → `draft` / `in_review` (reopen) | `owner` only | none |

API: `PATCH /api/drafts/{id}` `{status}`. Audited as `draft.status_changed`. See [3.4](#34-draft-review-status).

### 2.11 Export to Word

| | |
|---|---|
| **Who** | `editor`+. Viewers cannot export. |
| **API** | `GET /api/drafts/{id}/versions/{n}/export.docx`. Any version can be exported, whatever the draft's status. |
| **Document** | An editable A4 DOCX (`backend/verdictum/services/docx_export.py`) |
| **Audit** | `draft.exported` |

The exported document contains:

- the firm name in the page header;
- a highlighted notice "MI által támogatott tervezet – ügyvédi felülvizsgálat szükséges" (AI-assisted draft, review by a lawyer required);
- superscript citation markers, with a closing "Források" (sources) list showing each quote and whether it was verified;
- flagged paragraphs highlighted yellow, each with a Word comment explaining the flag;
- missing-information markers in bold red.

### 2.12 Close, delete and clean up

| Action | Who | Effect |
|---|---|---|
| Change case status (`open` / `closed` / `archived`) | case `owner` | Informational in v1: it filters the case list but does not block any action |
| Delete a document | case `owner` | Removes its pages, chunks, any queued or failed ingest job, and the encrypted file |
| Delete a draft | case `owner` | Removes the draft and all of its versions |
| Delete a case | case `owner` | Permanently purges all case content (members, documents, files, analyses, Q&A, drafts, jobs). The audit trail and the AI-usage records are kept. |

There is no "undo" and no soft delete for case content. See [Data model](data-model.md) for retention and deletion details.

---

## 3. State machines

Status values are fixed by `CHECK` constraints in `backend/verdictum/models/*.py`. The transitions below are the ones the services actually perform.

### 3.1 Document

`documents.status` ∈ `uploaded`, `processing`, `ready`, `failed` (`backend/verdictum/models/documents.py`, `backend/verdictum/services/ingestion/pipeline.py`).

```mermaid
stateDiagram-v2
    [*] --> uploaded : upload accepted, ingest job queued
    uploaded --> processing : worker starts the job
    processing --> ready : text extracted, pages and chunks stored
    processing --> processing : transient storage or database error, job retried
    processing --> failed : permanent error, or retries exhausted
    failed --> processing : firm admin retries the failed job
    ready --> [*] : owner deletes the document
    failed --> [*] : owner deletes the document
```

- Files rejected at upload never become a document. The request fails synchronously.
- `failed` documents carry an `error_code` (see [background codes](api.md#4-background-error-and-warning-codes)).
- While a retryable error waits for its next attempt, the document stays `processing` and its job is back in `queued`.
- Re-processing is idempotent: it replaces the document's pages and chunks.
- A `ready` document cannot be re-processed through job retry (`already_completed`).
- The diagram shows the usual deletion points; an owner can in fact delete a document in any state. A queued or failed ingest job for it is deleted with it.

### 3.2 Analysis run

`analysis_runs.status` ∈ `queued`, `running`, `succeeded`, `failed` (`backend/verdictum/models/analysis.py`, transitions in `backend/verdictum/services/analysis.py`).

```mermaid
stateDiagram-v2
    [*] --> queued : editor requests a step
    queued --> running : worker starts the job
    running --> succeeded : output verified and stored
    running --> queued : AI temporarily unavailable, retry with backoff
    running --> failed : permanent AI error, no text, unusable output, or stale lock with no attempts left
    queued --> failed : AI still unavailable after the last attempt
    failed --> queued : firm admin retries the failed job
```

- A new request for a step is refused (`409 analysis_in_progress`) while a run of that step created in the last 2 hours is still `queued` or `running`. Older stuck runs do not block a new request.
- A `succeeded` run is never re-run. To refresh a result, request the step again; this creates a new run.
- Failed runs store a safe `error_code` and a fixed English `error_message`. Codes outside the known list (for example `stale_lock`) become `internal_error`.

### 3.3 Draft generation

`drafts.generation_state` ∈ `idle`, `running`, `failed`, with `drafts.current_version_no` (`backend/verdictum/services/drafting.py`).

```mermaid
stateDiagram-v2
    [*] --> running : draft created, generate job queued
    running --> idle : all sections done, new version stored
    running --> failed : permanent error or retries exhausted
    idle --> running : editor requests an AI revision
    failed --> running : AI revision requested, or admin retries the job
```

- **Failed initial generation.** If the first generation fails, the draft has no version (`current_version_no = 0`) and cannot be revised (`409 conflict`). Recover by retrying the job from Admin → Jobs (it resumes after the last finished section), or create a new draft.
- **Failed revision.** The current version stays untouched, and `generation_error_code` says why.
- **Manual edits** do not change `generation_state`. They are refused while it is `running`.
- **Stale jobs.** Each job carries a request id. A job whose request was superseded, or whose draft was deleted, finishes as a no-op.

### 3.4 Draft review status

`drafts.status` ∈ `draft`, `in_review`, `final` (`drafting.change_status`).

```mermaid
stateDiagram-v2
    state "draft" as S_draft
    state "in_review" as S_review
    state "final" as S_final
    [*] --> S_draft
    S_draft --> S_review : editor or owner, needs a version
    S_review --> S_draft : editor or owner
    S_draft --> S_final : owner only, needs a version
    S_review --> S_final : owner only
    S_final --> S_draft : owner reopens
    S_final --> S_review : owner reopens
```

- Moving to `in_review` or `final` is refused while generation is running (`409 invalid_status_transition`).
- A `final` draft refuses manual edits and revisions (`409 draft_final`). It can still be renamed, exported and, by an owner, deleted.

### 3.5 Background job

`jobs.status` ∈ `queued`, `running`, `succeeded`, `failed` (`backend/verdictum/jobs.py`). The job kinds are `document.ingest`, `analysis.run`, `draft.generate` and `draft.revise`.

```mermaid
stateDiagram-v2
    [*] --> queued : enqueued in the same transaction as its domain row
    queued --> running : claimed by a worker, SKIP LOCKED on PostgreSQL
    running --> succeeded : handler finished
    running --> queued : retryable error or stale lock, attempts left
    running --> failed : permanent error, or attempts exhausted
    failed --> queued : firm admin retries, attempts reset to 0
```

| Parameter | Value |
|---|---|
| Attempts per job | 3 (`max_attempts`) |
| Retry backoff | `30 s × 2^attempts`, i.e. 60 s after the first attempt and 120 s after the second |
| Stale lock | A `running` job whose lock is older than 15 minutes is re-queued, or failed with `stale_lock` if it has no attempts left. Long OCR runs refresh their lock. |
| Retryable errors | `RetryableJobError` (storage or database unavailable) and AI transient errors (`ai_unavailable`) |
| On permanent failure | The handler's failure hook marks the domain row `failed` with an error code, in a fresh transaction |
| Payload | Ids only, at most 4 KB. Document text, questions and feedback never enter the queue. |

### 3.6 Invitation

Invitations have no status column: the state is derived from `accepted_at`, `revoked_at` and `expires_at` on the `invitations` row (`backend/verdictum/api/invitations.py`, `backend/verdictum/services/admin.py`).

```mermaid
stateDiagram-v2
    [*] --> pending : admin creates the invitation
    pending --> accepted : invitee sets name and password
    pending --> revoked : admin revokes, or re-invites the same address
    pending --> expired : 72 hours pass
```

- Tokens are single use. Only their hash is stored, and the link is shown once to the admin.
- Accepted, revoked and expired invitations all answer `404` on the public endpoints.

### 3.7 Sign-in session

```mermaid
stateDiagram-v2
    [*] --> anonymous
    anonymous --> mfa_pending : correct password, user has MFA
    anonymous --> enrolment_required : correct password, firm requires MFA, user not enrolled
    anonymous --> signed_in : correct password, no MFA needed
    mfa_pending --> signed_in : valid TOTP or recovery code, session rotated
    enrolment_required --> signed_in : user enables MFA, session rotated
    signed_in --> enrolment_required : admin turns on the firm MFA requirement
    signed_in --> anonymous : logout, timeout or revocation
    mfa_pending --> anonymous : logout or timeout
    enrolment_required --> anonymous : logout or timeout
```

**What each state allows:**

| State | Allowed |
|---|---|
| `mfa_pending` | Only `GET /auth/me`, `POST /auth/mfa/verify` and `POST /auth/logout`. Other endpoints answer `403 mfa_required`. The SPA shows `/login/mfa`. |
| `enrolment_required` | Additionally MFA setup and enable. Other endpoints answer `403 mfa_enrollment_required`. The SPA allows only `/account/security`. |

The state names in the diagram are descriptive labels, not values stored in the database: the server derives them
from `auth_sessions.mfa_verified`, `users.mfa_enabled` and `firms.mfa_required` (`backend/verdictum/api/deps.py`).

**Timeouts:** 30 minutes idle and 12 hours absolute by default (`VERDICTUM_SESSION_IDLE_MINUTES`, `VERDICTUM_SESSION_ABSOLUTE_HOURS`).

**Revocation** happens when:

- the user logs out;
- the user revokes one of their own sessions;
- an admin uses "revoke sessions";
- the user is deactivated;
- an admin resets the user's MFA;
- the user changes their password or enables MFA (this revokes their *other* sessions).

### 3.8 Case status

`cases.status` ∈ `open`, `closed`, `archived`. The owner may set any value at any time. In v1 the status is a label and a list filter; it does not restrict any action.

---

## 4. Roles and permissions per action

The case role is the minimum role needed; higher roles inherit. "Any" means admin, lawyer or assistant. The last column says whether a firm admin who is **not** a member of the case can perform the action.

| Action | Endpoint | Firm role | Case role | Admin without membership |
|---|---|---|---|---|
| List cases | `GET /api/cases` | any | member (own cases) | yes, sees all firm cases |
| Create a case | `POST /api/cases` | admin, lawyer | none (becomes owner) | n/a |
| View case overview and members | `GET /api/cases/{id}` | any | viewer | yes |
| Edit case details or status | `PATCH /api/cases/{id}` | any | owner | no (403) |
| Delete a case | `DELETE /api/cases/{id}` | any | owner | no (403) |
| Add or change a member | `POST`, `PATCH /api/cases/{id}/members…` | any | owner | yes |
| Remove a member | `DELETE /api/cases/{id}/members/{userId}` | any | owner, or the member themselves | yes |
| List and read documents, pages, sources | `GET /api/cases/{id}/documents`, `/documents/{id}…`, `/chunks/{id}` | any | viewer | no (404) |
| Search the case | `GET /api/cases/{id}/search` | any | viewer | no (404) |
| Download an original file | `GET /api/documents/{id}/file` | any | viewer | no (404) |
| Upload a document | `POST /api/cases/{id}/documents` | any | editor | no (404) |
| Delete a document | `DELETE /api/documents/{id}` | any | owner | no (404) |
| Run an analysis step | `POST /api/cases/{id}/analyses` | any | editor | no (404) |
| Read analyses | `GET /api/cases/{id}/analyses`, `/analyses/{id}` | any | viewer | no (404) |
| Ask a question | `POST /api/cases/{id}/qa` | any | editor | no (404) |
| Read the Q&A history | `GET /api/cases/{id}/qa` | any | viewer | no (404) |
| Browse templates | `GET /api/templates…` | any (the list shows inactive templates to admins only; a single template is readable by id whatever its state) | n/a | n/a |
| Create, replace or deactivate templates | `POST`, `PUT`, `DELETE /api/templates…` | admin | n/a | n/a |
| Create a draft | `POST /api/cases/{id}/drafts` | any | editor | no (404) |
| Read drafts and versions | `GET /api/cases/{id}/drafts`, `/drafts/{id}…` | any | viewer | no (404) |
| Edit, revise or rename a draft | `POST /drafts/{id}/versions`, `/revise`, `PATCH` | any | editor | no (404) |
| Move a draft between `draft` and `in_review` | `PATCH /api/drafts/{id}` | any | editor | no (404) |
| Finalise or reopen a final draft | `PATCH /api/drafts/{id}` | any | owner | no (404) |
| Export a draft version to Word | `GET …/export.docx` | any | editor | no (404) |
| Delete a draft | `DELETE /api/drafts/{id}` | any | owner | no (404) |
| Firm directory, taxonomy, instance info | `GET /api/users/directory`, `/taxonomy`, `/meta` | any | n/a | n/a |
| Own profile, password, MFA, sessions | `/api/auth/*` | any | n/a | n/a |
| All administration | `/api/admin/*` | admin | n/a | n/a |

The authorization matrix in [Security](security.md) gives the same rules from the threat-model side. The tests that pin them down are listed in [api.md §6](api.md#6-where-the-api-is-tested).

---

## 5. Account workflows

All of these live on Fiók biztonsága (Account security, `/account/security`, `frontend/src/pages/AccountSecurityPage.tsx`) unless noted.

| Workflow | Steps | API |
|---|---|---|
| **Sign in** | E-mail and password on `/login`. If MFA is enabled, a TOTP or recovery code follows on `/login/mfa`. | `POST /auth/login`, `POST /auth/mfa/verify` |
| **Enrol MFA** | Start setup (QR code and secret) → scan with an authenticator app → enter a code → save the 10 recovery codes, which are shown once | `POST /auth/mfa/setup`, `POST /auth/mfa/enable` |
| **Disable MFA** | Password and a current TOTP or an unused recovery code. Not possible when the firm requires MFA (`400 mfa_required_by_firm`). | `POST /auth/mfa/disable` |
| **Change password** | Current and new password. The policy: 12–128 characters, not equal to the e-mail or containing its local part, not a common password, not one repeated character, and different from the current one. Other sessions are signed out. | `POST /auth/password` |
| **Forgotten password** | Not available: there is no self-service reset and an admin cannot set a password (see [section 8](#8-not-yet-implemented)). | none |
| **Review sessions** | See active sessions (time, IP, browser) and revoke any of them | `GET /auth/sessions`, `DELETE /auth/sessions/{id}` |
| **Profile and language** | Full name and UI language, `en`, `hu`, `hi` or `mr`, in the profile or the header's language dropdown. English is the default for new accounts; Hindi and Marathi are machine translations awaiting native review (marked *MT*). After sign-in the account's language applies, except that a language picked on the sign-in page (or the MFA page) in the same browser tab is kept and saved to the account | `PATCH /auth/me` |
| **Accept an invitation** | Open the link `/invite/:token`, see firm and role, set name and password. The account is created in the language the page was shown in (English, or Magyar if picked there). You are signed in; if the firm requires MFA you are taken to enrolment. | `GET /invitations/{token}`, `POST /invitations/{token}/accept` |

Brute-force protection:

- 5 consecutive wrong passwords lock the account for 15 minutes. Each further failure doubles the lock, up to 4 hours.
- Failed logins are also limited per IP address (20 per 15 minutes) and, for addresses without an active account, per e-mail (5 per 15 minutes). MFA codes are limited per session and per user (see [api.md §1.7](api.md#17-rate-limits)).
- A locked user can wait, or ask an admin to unlock the account.

---

## 6. Administration workflows

The administration area (Adminisztráció) is visible to firm admins only. The SPA guard is `<RequireRole roles={['admin']} />` in `frontend/src/router.tsx`; the API guard is a router-level `require_firm_role("admin")` in `backend/verdictum/api/admin.py`.

| Page | Route | Content |
|---|---|---|
| Felhasználók (Users) | `/admin/users` | Users table and actions, invitations |
| Használat és költségek (Usage and costs) | `/admin/usage` | AI cost charts and tables |
| Naplózás (Audit log) | `/admin/audit` | Filterable audit log and CSV export |
| Feladatok (Jobs) | `/admin/jobs` | Background jobs, retry |
| Beállítások (Settings) | `/admin/settings` | Firm settings, taxonomy |
| Sablonok (Templates) | `/templates` | Visible to everyone, editable by admins |

### 6.1 First-time setup

There is no sign-up page. A new firm is bootstrapped from the command line. (For evaluation only, the demo seed
creates two fictional firms with everything already set up; see [Development §7.1](development.md#71-demo-data).
It is not a way to set up a real firm.)

1. **Create the firm and its first admin**:

   ```bash
   cd backend
   python -m verdictum.cli create-admin --firm-name "Példa Ügyvédi Iroda" --firm-slug pelda-iroda \
       --email admin@example.com --full-name "Admin Név" --mfa-required
   ```

   - `--mfa-required` is optional: it makes the new firm require MFA for every user.
   - The password is prompted twice. For automation, pass `--password-stdin` and send it on the first line of standard input. It is never accepted as an argument, and it must meet the password policy.
   - `--firm-slug` must be unique (lowercase letters, digits and hyphens). `--use-existing-firm` adds another admin to the firm with that slug; `--mfa-required` only takes effect when a new firm is created.
   - The command is audited as `user.created`. The admin's interface language is `en` (English), the default for new accounts; it can be switched to Magyar after sign-in.
   - Outside production the CLI creates missing tables itself; in production run the Alembic migrations first. For the Docker variant, see [Deployment](deployment.md).
2. **Sign in** at the web UI. With `--mfa-required`, MFA enrolment comes first.
3. **Create the taxonomy** under Beállítások (Settings):
   - At least one *case type* (ügytípus) and one *procedural stage* (eljárási szakasz) are required. Cases cannot be created without them, and the CLI does not seed any.
   - *Objectives* are optional and are used to tag templates.
4. **Create drafting templates** under Sablonok (Templates). A library of default Hungarian templates exists in code (`backend/verdictum/services/template_library.py`, installed by `services.templates.install_default_templates`, which needs the matching taxonomy keys to exist first). Only the demo seed calls it, for its demo firms; no UI button, API endpoint or CLI command installs it in a real firm yet (see [section 8](#8-not-yet-implemented)).
5. **Set the firm policies** under Beállítások: require MFA for everyone, and set a monthly AI budget.
6. **Invite colleagues** ([6.2](#62-invite-a-user)).

### 6.2 Invite a user

```mermaid
sequenceDiagram
    actor Admin
    participant SPA as Verdictum SPA
    participant API
    actor Invitee
    Admin->>SPA: Users page, invite e-mail and role
    SPA->>API: POST /api/admin/invitations
    API-->>SPA: 201 with invite_url, shown once
    Admin->>Invitee: sends the link through the firm's own channel
    Invitee->>SPA: opens /invite/token
    SPA->>API: GET /api/invitations/token
    API-->>SPA: firm name, role, expiry
    Invitee->>SPA: full name and password
    SPA->>API: POST /api/invitations/token/accept (with the page's language)
    API-->>SPA: 200, user created and signed in
```

- **The link.** It is shown once and expires after 72 hours. Verdictum does **not** send e-mail; the admin copies the link.
- **Re-inviting.** Inviting the same address again revokes the earlier pending invitation.
- **Existing accounts.** An address that already has an account (in any firm) cannot be invited (`409 email_in_use`).
- **Pending list.** Pending invitations are listed and can be revoked (`DELETE /api/admin/invitations/{id}`).

### 6.3 Change a role, deactivate or reactivate

`PATCH /api/admin/users/{id}` `{role?, is_active?}`

- **Deactivation** signs the user out everywhere immediately. Users are never deleted, so authorship in cases, drafts and the audit log stays intact.
- **Self-protection.** An admin cannot deactivate themselves (`409 cannot_modify_self`), and the firm must keep at least one active admin (`409 last_admin`).

### 6.4 Reset a user's MFA

Use this when a user has lost both their authenticator and their recovery codes.

- `POST /api/admin/users/{id}/reset-mfa` clears the enrolment and signs the user out.
- On the next sign-in, the user enrols again if the firm requires MFA.
- Admins cannot reset their own MFA this way (`409 cannot_modify_self`).

### 6.5 Unlock a locked account

`POST /api/admin/users/{id}/unlock` clears the login lockout and the failed-attempt counter. The Users table offers "Unlock" for users whose `locked_until` is in the future. Lockouts can be triggered deliberately by someone guessing a known e-mail address, which is why admins have this lever.

### 6.6 Sign a user out everywhere

`POST /api/admin/users/{id}/revoke-sessions` signs the user out everywhere. For the admin's own account, the current session is kept.

### 6.7 Firm settings and AI budget

`PATCH /api/admin/settings` changes these settings. Every change is audited as `settings.updated` with before and after values, except a switch of the legal profile, which is audited as `firm.legal_profile_changed`.

| Setting | Effect |
|---|---|
| `name` | Firm name shown in the UI and in exported Word headers |
| `mfa_required` | Every user without MFA is limited to enrolment from their next request on. No session is ended. |
| `legal_profile` | `hu` or `in`: the jurisdiction pack (taxonomy, starter templates, prompts, document and output languages). A switch is non-destructive: the new profile's missing categories and starter templates are installed (`POST /api/admin/settings/install-defaults` installs missing ones at any time), a default language the new profile does not allow is corrected, and a switch to `in` turns vision OCR off unless the same request sets it. |
| `default_content_language` | The default language of new cases and uploads; one of the profile's languages (`hu`; or `en`, `hi`, `mr`). |
| `ocr_vision_fallback` | The firm's switch for vision OCR of scanned pages (it also needs the deployment switch `VERDICTUM_OCR_VISION_FALLBACK`); off by default for new India-profile firms. |
| `monthly_ai_budget_usd` | `null` means unlimited and `0` disables AI (0–100,000 USD, two decimals). Once the month-to-date spend (UTC calendar month) reaches the budget, new analysis, Q&A, draft and revision requests get `402 ai_budget_exceeded`. Raising the budget unblocks them immediately. The check runs when a request is made: jobs that are already queued still run, so the spend can overshoot the budget slightly. Vision OCR checks the budget page by page and is skipped once it is used up. |

### 6.8 Taxonomy

Beállítások → taxonomy manager (`frontend/src/features/admin/TaxonomyManager.tsx`).

**Kinds:**

| Kind | Used for |
|---|---|
| `case_type` | Classifying cases |
| `procedural_stage` | Classifying cases |
| `objective` | Classifying templates |

**Rules:**

- Each item has a stable `key` (2–40 characters: lowercase letters, digits and `_`, starting with a letter or digit), a Hungarian and an English label (1–100 characters each), and a sort order (0–100,000).
- Kind and key cannot be changed once created; a duplicate key of the same kind is refused (`409 taxonomy_key_exists`). There is no delete, only deactivation.
- Deactivating an item hides it from pickers and prevents its use in new cases and templates. Existing cases keep their key. A template that still uses the key must switch to an active one the next time it is saved.

### 6.9 Templates

Sablonok (`/templates`, `/templates/:templateId`).

- **Viewing.** Lawyers and assistants see templates read-only.
- **Editing.** Admins create, replace and deactivate templates (`POST`, `PUT`, `DELETE /api/templates`).
- **Structure.** A template has 1–20 sections. Each section is either:
  - `fixed`: firm boilerplate with allowlisted placeholders;
  - `ai`: instructions for Claude, with an optional `required: false` that lets the draft continue with a flagged placeholder if the section cannot be written.
- **Placeholders.** Fixed text may use `{{case.title}}`, `{{case.reference_no}}`, `{{case.client_name}}`, `{{case.opposing_party}}`, `{{today}}` and `{{firm.name}}`. Any other `{{…}}` is accepted when saving but stays verbatim in drafts and flags the paragraph.
- **Versioning.** Replacing a template increments its `version`. Draft versions already generated never change, and each draft records the template version it was generated from. An AI revision of an existing draft uses the section's current template instructions.
- **Deactivating** is a soft delete: the template disappears from the new-draft picker and cannot start new drafts (`409 template_inactive`).

### 6.10 Usage, costs and the audit log

| Task | Where | API |
|---|---|---|
| See AI spend by day, user, case and purpose, plus the last 50 calls | Usage and costs (default: current month, at most 366 days) | `GET /api/admin/usage?from=&to=` |
| Search the audit log by action prefix, actor and date range | Audit log | `GET /api/admin/audit` |
| Export the audit log for an auditor or a GDPR request | Audit log → CSV | `GET /api/admin/audit/export.csv` (max 100,000 rows; formula-injection safe; audited as `audit.exported`; 30 per hour) |

### 6.11 Monitor and retry background jobs

Feladatok (`/admin/jobs`) lists the firm's jobs, newest first, with a status filter (the API also accepts a `kind` filter, which the page does not offer). The page refreshes every 5 seconds while the visible page contains queued or running jobs. Each row shows the attempts and `last_error` (a code and a short message, never document text).

To retry a `failed` job, use `POST /api/admin/jobs/{id}/retry`. It re-queues the job with its attempts reset, and puts the affected object back into a pending state:

| Job kind | Object reset to |
|---|---|
| `document.ingest` | Document `processing` |
| `analysis.run` | Run `queued` |
| `draft.generate` / `draft.revise` | Draft `generation_state: running`; generation resumes after the last finished section |

A retry is refused with `409 job_not_retryable` when:

| Reason | Meaning |
|---|---|
| `not_failed` | The job has not failed |
| `target_missing` | The object was deleted |
| `already_completed` | The object has already been processed |
| `busy` | Another job is already working on the object |
| `stale` | The draft request was superseded, or a newer version exists |

Retries are audited as `job.retried`. Typical causes of failed jobs and their fixes are in [Operations](operations.md).

---

## 7. Conflicts and failure rules (cheat sheet)

| Situation | Response | What the user should do |
|---|---|---|
| Upload, AI or other actions on a case where you lack the role | `403 forbidden` (visible case) or `404 not_found` (no membership) | Ask the case owner for the right role |
| AI action before any document is processed | `409 no_documents_ready` | Wait until a document is `ready`, or upload one with text |
| Same analysis step requested twice | `409 analysis_in_progress` | Wait for the running step (a run stuck for more than 2 hours no longer blocks a new request) |
| Draft action while generating or revising | `409 generation_in_progress` | Wait; the editor polls the progress |
| Saving an edit on top of an outdated version | `409 version_conflict` | Reload the draft and re-apply the change |
| Editing or revising a final draft | `409 draft_final` | An owner reopens the draft |
| Draft requested with an inactive template | `409 template_inactive` | Pick an active template, or an admin reactivates it |
| Draft job fails although a document is `ready` | Draft `generation_state: failed`, `generation_error_code: no_documents_ready` | Upload a document with extractable text (the API only checks that some document is `ready`) |
| Monthly AI budget reached | `402 ai_budget_exceeded` | A firm admin raises the budget |
| Too many AI requests | `429 rate_limited` (30 per hour per user, shared) | Wait for the `Retry-After` period |
| Removing or demoting the last case owner | `409 last_owner` | Make someone else owner first |
| Deactivating or demoting the last active admin | `409 last_admin` | Promote another admin first |
| Too many wrong passwords | `429 too_many_attempts` with `Retry-After` | Wait for the lock to expire, or ask a firm admin to unlock the account ([6.5](#65-unlock-a-locked-account)) |
| Session idle for 30 minutes | `401 session_expired` | Sign in again; the SPA returns to the same page |

---

## 8. Not yet implemented

These gaps are deliberate omissions in this version, stated plainly. Each one affects how the workflows above are carried out.

| Gap | Impact on workflows | Planned direction |
|---|---|---|
| **E-mail delivery** (invitations, notifications) | The admin copies the invitation link and sends it. Users get no e-mail when a job finishes. | SMTP or transactional e-mail integration |
| **Password reset ("forgot password")** | No self-service reset. Admins can reset MFA, unlock and deactivate, but cannot set a password, and re-inviting the address fails with `409 email_in_use`. There is no supported tool for operators either, so a forgotten password currently needs a manual database intervention. | E-mail based reset flow (depends on e-mail delivery), or an admin/CLI reset command |
| **Installing the default taxonomy and template library in a real firm** | They exist in code, and the demo seed (`python -m verdictum.seed`) installs them for its fictional demo firms. For a real firm they are not exposed through the UI, API or CLI, so new firms start with no taxonomy and no templates (see [6.1](#61-first-time-setup)). | An admin action or a CLI command |
| **End-to-end browser tests** of these workflows | Workflows are verified by API and component tests. The only browser spec (`frontend/e2e/screenshots.spec.ts`) signs in and captures screenshots of seeded data; it does not carry out the workflows | Functional Playwright specs for the workflows above, run in CI |
| **Case status enforcement** | `closed` and `archived` do not block changes | Optional read-only mode for closed cases |
| **Malware scanning of uploads** | Uploads are validated structurally (type, macros, ZIP safety), not scanned by an antivirus engine | AV scanning hook before ingestion |
| **Real-model evaluation** | All AI workflows were exercised with the offline demo provider and fake clients. No Claude API key was used during development. | Evaluation runs with the Anthropic API or Bedrock before production use (see [AI pipeline](ai-pipeline.md)) |
| **Legal review of the bundled Hungarian content** | The default template texts and the demo fixtures have not yet been reviewed by a Hungarian lawyer | Review by the client's lawyers before the templates are used for real matters |

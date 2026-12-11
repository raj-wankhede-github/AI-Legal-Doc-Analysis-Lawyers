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

> **Status (2026-10-27).** Every workflow in sections 2–6 is implemented in the backend and the frontend (unless it is
> marked as not available), and is covered by backend API tests and frontend component tests. This includes the language
> workflows of the India legal profile, which was built and merged into `main` in phases. On 2026-10-27 they were
> tested by hand in a browser against the seeded Docker stack; the 61 confirmed bug reports of that campaign were
> fixed, a follow-up pass the same day covered the category manager (§6.8), draft deletion (§2.12), manual paragraph
> flags (§2.9) and the AI-budget stop (§6.7) and fixed seven more defects, and this document describes the behaviour
> after those fixes. Since 2026-11-04 the workflows are also covered by functional end-to-end browser tests
> ([testing.md §6.1](testing.md#61-functional-browser-journeys-playwright)): ten of the core workflows first, and
> since 2026-11-05 47 journeys (49 since 2026-11-12) that cover most workflows of this document (accounts,
> administration, cases, documents, analysis, Q&A, templates and drafting, the India profile and the Hindi and
> Marathi interface). Switching between several signed-in accounts (2026-11-04, [section 5](#5-account-workflows))
> is covered by backend and component tests and, in Chromium, by journeys 07 (two tabs, a stale tab and *Sign out of
> all accounts*), 18 (*Continue as* and the three-account limit) and 46 (the phone drawer). Gaps that affect
> workflows are listed in [section 8](#8-not-yet-implemented).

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
| `lawyer` (ügyvéd) | Attorney (in India-profile firms: advocate) | Case creation |
| `assistant` | Trainee, paralegal, secretary | None beyond case membership |

**Case role.** This is per case, stored in `case_members.role`. Any firm role can hold any case role.

| Case role | Can |
|---|---|
| `viewer` | Read everything in the case: documents, search, analyses, Q&A history, drafts, versions; download original files; export analysis results and the Q&A history to Word |
| `editor` | Everything a viewer can, plus upload, run analyses, ask questions, create, edit and revise drafts, export drafts to Word |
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
    H --> J["Export to Word or PDF"]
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
| **Input** | Title (required), case type and procedural stage (required, from the firm's taxonomy), reference number (ügyszám), client, opposing party, description. Firms whose legal profile offers several case languages (India: English, Hindi, Marathi) also pick the **case language**, which defaults to the firm's default language. It is the default language of the case's uploads and, in India-profile firms, the language of AI analysis and answers. Hungarian cases are always `hu`. India-profile firms also see the optional **court details** (court or forum, case number and year, CNR number, judge or bench, court hall, filing date, opposing advocate; [2.2.1](#221-keep-the-hearing-diary-india-profile)). |
| **Result** | The case exists with status `open`, and the creator is its `owner`. Audited as `case.created`. A case language the profile does not allow gives 422 `validation_error` (field code `invalid_language`). |

The case type and procedural stage must be **active taxonomy items** of the firm. A freshly bootstrapped firm has none, so an administrator must create them first (see [6.1](#61-first-time-setup)).

### 2.2 Build the case team

| | |
|---|---|
| **Who** | The case `owner`, or a firm `admin` (even without membership; admins may add themselves) |
| **Where** | Tagok (Members) tab (`frontend/src/features/cases/MembersTab.tsx`). The picker lists the firm's active users from `GET /api/users/directory`. |
| **API** | `POST /api/cases/{id}/members`, `PATCH /api/cases/{id}/members/{userId}`, `DELETE /api/cases/{id}/members/{userId}` |
| **Rules** | Deactivated users cannot be added (`409 user_inactive`). Duplicates are refused (`409 already_member`). The last owner cannot be removed or demoted (`409 last_owner`): the tab offers the only owner no lower role and a disabled *Remove*, with the hint "Make another member owner first." Any member may remove themselves. |

### 2.2.1 Keep the hearing diary (India profile)

Since 2026-11-16 (the owner's decision in [USER_DECISIONS.md](design/indic/USER_DECISIONS.md)), firms of the India
legal profile keep a case diary of hearings; Hungarian firms see none of it.

| | |
|---|---|
| **Who** | Case members read the diary, add the case to their own calendar or take it out, and download hearings for their calendar app; editors and owners add, change and delete hearings and record outcomes; the owner edits the court details (with the other case details) |
| **Where** | The case's *Hearings* tab (`frontend/src/features/hearings/HearingsTab.tsx`), the court details card on the overview, the *Next hearing* column of the cases list and the dashboard's case cards, and the *Calendar* page (`/calendar`, `frontend/src/pages/CalendarPage.tsx`) in the main menu |
| **API** | `GET`, `POST /api/cases/{id}/hearings`, `PATCH`, `DELETE /api/cases/{id}/hearings/{hearingId}`, `GET …/{hearingId}/calendar.ics`, `PUT`, `DELETE /api/cases/{id}/calendar`, `GET /api/hearings`, `GET /api/hearings/upcoming.ics`, `GET`, `POST`, `DELETE /api/hearings/feed` and the public `GET /api/calendar/{token}.ics` ([API §2.5.1](api.md#251-hearing-diary-and-calendar-india-profile)) |
| **Flow** | 1. Add the next hearing: day (required), time (the court's local time, optional), purpose. Adding it puts the case into your own calendar. 2. The next hearing appears on the case and in the cases list for every member, and in the calendar of each member who has the case there; *Download for my calendar app* downloads it as an `.ics` file (Google Calendar, Outlook, phone). 3. The evening before (from the firm's evening hour, by default 18:00 in Kolkata, `VERDICTUM_HEARING_REMINDER_HOUR`), every active member of the open case who has it in their calendar gets one e-mail listing their hearings of the next day, without the case title (when e-mail is configured), and on the morning of the day (from the firm's morning hour, by default 08:00, `VERDICTUM_HEARING_MORNING_REMINDER_HOUR`; since 2026-11-16, [FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)) a second one with that day's hearings that have not started yet; the firm's administrator sets both hours and can switch the morning one off (*Admin › Settings*, *Hearing reminders*), and a member who does not want one switches it off under *Account security* (*Hearing reminders*, one switch each). 4. After the hearing, *Record outcome* stores what happened and can add the next date in the same step. Earlier hearings can be added with their outcomes to complete the diary. |
| **Own calendar** | Each user keeps their own calendar ([FU-50](follow-ups.md#fu-50-each-user-keeps-their-own-calendar-of-hearings); the owner: "individual login should store in its own calendar. if another lawyer needs same case, he/she has to add it."). *Add to my calendar* on a case's *Hearings* tab puts the case there for you alone; it then shows *In my calendar* with *Remove*. The Calendar page, *Download upcoming hearings for my calendar app*, the subscription link and the reminder e-mails hold the hearings of the cases in your calendar; a calendar without any case says how to add one. Adding a hearing puts its case into your calendar; colleagues on the case add it themselves. Leaving a case takes it out. Audited as `hearing.calendar_added` and `hearing.calendar_removed`. |
| **Subscription link** | *Subscribe in your calendar app* at the foot of the *Calendar* page ([FU-48](follow-ups.md#fu-48-a-private-calendar-subscription-link-that-stays-up-to-date)): *Create subscription link* shows the user's private link once, with a copy button, a warning that anyone with the link sees the case titles of their upcoming hearings (of the cases in their calendar), and where to paste it (Google Calendar: *Other calendars › From URL*; Outlook: *Subscribe from web*; iPhone: *Add subscribed calendar*). The calendar then fetches it by itself (every few hours; the feed asks for six), so hearings added, moved or deleted reach it without a new download. Afterwards the card says since when the link exists and when a calendar last fetched it; *Replace link* makes a new one (the old one stops working) and *Revoke link* ends it, each after a confirmation. A password change, an administrator's *Revoke sessions* and deactivation revoke it too. |
| **eCourts** | *Check on eCourts* next to the CNR number on the court details card (shown once a CNR number is saved) offers the official case status pages of the district and taluka courts (`services.ecourts.gov.in`) and of the High Courts (`hcservices.ecourts.gov.in`). Either one copies the CNR number to the clipboard and opens the page in a small window over Verdictum, where the lawyer pastes the number and answers the site's CAPTCHA. Case editors and owners then see *Details from eCourts*: once eCourts shows the case, *Send to Verdictum* in the bookmarks bar (set up once per browser by dragging it from the dialog) sends the page's text back and closes the window; without the bookmark, *Read copied text* (after Ctrl+A, Ctrl+C in the eCourts window) or the paste box does the same. Verdictum reads the text in the browser and proposes what differs: the court details (owners) and the next date as a new hearing with the case stage as its purpose (editors and owners); the lawyer ticks what to apply. A page of another CNR number applies nothing. *Fill in from an eCourts page* in the same menu opens the dialog without a new window. Verdictum sends nothing to eCourts and makes no AI call; an automatic lookup would need a paid provider ([FU-47](follow-ups.md#fu-47-fill-in-the-court-details-and-the-next-date-from-ecourts-by-cnr-number), [FU-52](follow-ups.md#fu-52-an-automatic-ecourts-lookup-through-a-paid-provider)). |
| **Rules** | A day from 1950 to 2999; the purpose one line of ≤ 300 characters, the outcome ≤ 5,000. A hearing from today on (the firm's timezone) is upcoming. Moving a hearing to another day or time reminds it again. A closed or archived case gets no reminders. Audited as `case.hearing.added`, `case.hearing.updated`, `case.hearing.deleted`, `hearing.calendar_added`, `hearing.calendar_removed`, `hearing.calendar_downloaded` (days and counts only), `hearing.feed_created` and `hearing.feed_revoked` (never the link). |

### 2.3 Upload documents

| | |
|---|---|
| **Who** | Case `editor` or `owner` |
| **Where** | Dokumentumok (Documents) tab → drop zone with an upload queue and progress bars (`frontend/src/features/documents/UploadPanel.tsx`, `useUploadQueue.ts`) |
| **API** | `POST /api/cases/{id}/documents`, one file per request (multipart field `file`, and `language`: the document language chosen in the panel, by default the case's, then the firm's); rate limited to 100 uploads per hour per user |
| **Document language** | One of the profile's document languages: Hungarian firms `hu` or `en`, India-profile firms `en`, `hi` or `mr`. It decides the OCR models, the page labels and the search configuration of the document. The language is never set automatically: it is chosen at upload. Ingestion detects the text's language and script and flags a disagreement as `language_mismatch`. A language the profile does not allow gives 422 `validation_error` (field code `invalid_language`). Hints under the select say when this deployment cannot OCR scans in the chosen language, and, for Hindi and Marathi, whether low-confidence scans are re-read by AI vision. |
| **Accepted** | PDF and DOCX up to `VERDICTUM_MAX_UPLOAD_MB` (default 25 MB) and `VERDICTUM_MAX_PAGES` (default 500 pages) |
| **Rejected immediately** | Wrong type or content mismatch (`415`), an empty file (`415`, reason `empty_file`; the browser already says "The file is empty"), too large (`413`), password-protected PDF, too many pages, macros, suspicious DOCX archive (`422`). See the [error catalogue](api.md#34-upload-validation). |
| **Result** | Document `uploaded`. The encrypted original is stored, a `document.ingest` job is queued and `document.uploaded` is audited. A file byte-identical to one already in the case is accepted with the warning `duplicate_document` (*Possible duplicate*); while the original is in the case, analyses, answers and drafts leave the copy out of the AI context and say so ("Documents left out as possible duplicates: 1"), and once the original is deleted the copy counts again. |

### 2.4 Background processing (ingestion)

Nothing happens to an uploaded document until a **worker** picks up its job. That worker is `python -m verdictum.worker`, the `worker` service in Docker Compose, or the embedded worker when `VERDICTUM_WORKER_EMBEDDED=true`. The Documents tab polls every 2 seconds while any document is `uploaded` or `processing`.

The worker (`backend/verdictum/services/ingestion/pipeline.py`) does the following:

1. Marks the document `processing`.
2. Decrypts the file and re-validates it.
3. Extracts text page by page:
   - PDF text layer with pypdfium2;
   - pages without a usable text layer through Tesseract OCR with the document language's models (`hun+eng` for Hungarian, `eng` for English, `hin+eng` for Hindi, `mar+eng` for Marathi; allow-list `VERDICTUM_OCR_LANGUAGES`, default `hun+eng+hin+mar`), with an optional Claude vision fallback for pages Tesseract cannot read or reads with low confidence (below 60, or 83 for Hindi and Marathi). The fallback needs the deployment switch `VERDICTUM_OCR_VISION_FALLBACK` (off by default) and the firm's own switch (off for new India-profile firms). It is never used with the demo provider and is skipped when the AI budget is used up;
   - a Hindi or Marathi text layer that looks broken (words split apart, or a legacy Shree-Lipi or Kruti Dev font) is read again with Tesseract only, never with vision. The OCR text replaces the layer only when its confidence reaches the language's threshold (83) and it reads better than the layer. Otherwise the layer is kept and the document gets `text_layer_suspect`;
   - DOCX paragraphs and tables.
4. Normalises the text and splits it into page-local chunks with exact character offsets.
5. Marks the document `ready`, and records `page_count`, `ocr_used`, the detected language and any warnings.

| Outcome | What the user sees |
|---|---|
| `ready` | Pages are viewable and searchable; AI features can use the text |
| `ready` with warnings | E.g. `ocr_unavailable`, `ocr_low_confidence` or `no_text`. The document is usable, but parts may lack text. A document with `no_text` gives the AI features nothing to cite. Language warnings: `ocr_language_unavailable` (no OCR model for the document's language in this deployment), `language_mismatch` (the text is in another script or language than the chosen one; the viewer offers "Re-run OCR as …") and `text_layer_suspect`. |
| `failed` with `error_code` | E.g. `pdf_unreadable`, `file_corrupted`. The owner can delete the document, and a firm admin can retry the job ([6.11](#611-monitor-and-retry-background-jobs)). |

The full state machine is in [3.1](#31-document).

**Change a document's language and process it again.** If a document was uploaded with the wrong language, an editor fixes it in the document viewer. Nothing changes the language by itself.

| | |
|---|---|
| **Who** | Case `editor` or `owner` |
| **Where** | Document viewer → "Change language…" (shown when the firm's profile has more than one document language), or the one-click "Re-run OCR as …" on a document with the `language_mismatch` warning. Both ask for confirmation (`frontend/src/features/documents/ChangeLanguage.tsx`). The file name in the documents list opens the viewer of every document; one still `uploaded` or `processing` shows a notice there and refreshes itself when it is ready. If the document turns out to be in processing already (another tab or user), the dialog stays open and says so. |
| **API** | `PATCH /api/documents/{id}` `{content_language}`. It shares the upload rate limit (100 per hour per user), because every change runs OCR again. |
| **Rules** | Only a `ready` or `failed` document can be changed: while it is `uploaded` or `processing`, or when a concurrent request got there first, the answer is `409 conflict`, so a double click queues one job. For a `ready` or `failed` document, the stored language gives `200` without any change. A language the profile does not allow gives 422 `validation_error` (field code `invalid_language`). |
| **Result** | The document goes back to `uploaded` without the warnings of its previous run (the upload warnings `duplicate_document` and `pdf_active_content` stay), its queued or failed ingest jobs are dropped, and one new `document.ingest` job processes it with the new language's OCR models, page labels and search configuration. The pages and passages are replaced; the viewer then shows the new text, also in another open tab (page text is cached per processing run, `processed_at`). Audited as `document.language_changed` with the file name and the old and new language. Sources in existing analyses, answers and drafts keep their stored quote and page, and their links still open the document. |

### 2.5 Read and search the documents

| | |
|---|---|
| **Who** | Any case member (`viewer`+) |
| **Where** | Documents tab (list, search box), the card *Search the documents of your cases* on the Cases page (`frontend/src/features/documents/SearchAllCases.tsx`), and the document viewer `/cases/:caseId/documents/:documentId` (`frontend/src/pages/DocumentPage.tsx`) |
| **API** | `GET /api/cases/{id}/documents`, `GET /api/documents/{id}`, `GET /api/documents/{id}/pages/{n}`, `GET /api/cases/{id}/search?q=`, `GET /api/search?q=`, `GET /api/documents/{id}/file` |
| **Across cases** | The card on the Cases page searches the documents of every case the user is a member of at once (any case role, open, closed and archived cases), with the same matching and ranking as a case search; a firm administrator's search leaves out the cases they are not a member of, as their documents do (the card says so to administrators). It shows the best 30 hits overall, grouped by case (title, case number, status), says "First 30 results" when more passages match, and each hit opens the viewer as a case search hit does. The case list's own search box above the table still matches case details only (title, number, client, opposing party). |
| **Viewer** | A PDF page (text layer, OCR or AI transcription) is shown as running text by default (*Flow text*, remembered on the device): a layout line break becomes a space unless a blank line, a numbered point or list item, or a heading in capitals is next to it. Switched off, the page shows its original lines; Word paragraphs are never joined. Display only: stored text, quotes, verification, the highlighted passage and search offsets are unchanged. |
| **Notes** | Search is case-scoped full-text search, each passage in its own language (Hungarian, English or Devanagari FTS on PostgreSQL), with a Python fallback on SQLite. It supports `"phrases"`, `-exclusions` and `or`; Hungarian and English words also find their inflected forms by stem prefix (`kötbér` finds `kötbért`). The list shows 20 hits and says "First 20 results" when more passages match; a query of very common words only (`mint`, `the`) says that they are too common instead of only "No results". The query and its results stay when the user opens a hit and comes back (Back, the back link or another tab). A hit opens the viewer with the query (`?page=&chunk=&from=search&q=`): the passage is highlighted and announced as a search hit, and the words the search matched are marked in every passage of the page, also on the other pages the user turns to; the server computes them with the search's own matching (stems, Devanagari folding), so a stem match is marked although it is not the typed word. Devanagari and Latin digits match each other in Hindi and Marathi passages, and a query typed with Devanagari digits (`००४५१२`) also finds `004512` in English and Hungarian passages. A query with Latin digits does not find Devanagari digits in an English or Hungarian passage. Downloading an original file is audited (`document.downloaded`). |

AI-generated statements that cite the documents carry **source chips**, and statements whose source could not be verified, or that have none, are flagged for review. Clicking a chip opens a drawer with the exact cited passage, its file name and page label, fetched with `GET /api/chunks/{id}` (`frontend/src/components/SourceDrawer.tsx`). For an answer to a question, the drawer shows and highlights the sentence the answer quotes, or says that the whole passage is cited. A chip whose document was deleted from the case is grey; its drawer shows the stored file name, page and quote without a request.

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
| **Result** | The run becomes `succeeded` with a verified `result`. Every quoted source is checked against the cited passage on the server: exact match, or fuzzy match with number and negation guards. Each item is marked `supported`, `unverified` or `no_source`; unverified and unsourced items are flagged for review. See [AI pipeline](ai-pipeline.md). If a cited document is deleted later, its source chips turn grey and open the stored quote, and the review banner counts the statements concerned; the run's own counts do not change. |
| **History** | Every run is kept. The step panel has a run-history selector. Running a step again creates a new run and does not overwrite the old one. |
| **Export** | *Export to Word* in the footer of a succeeded result (any member, viewers too): `GET /api/analyses/{id}/export.docx`, audited `analysis.exported`. The A4 DOCX has the step's name, the case, who ran it and when, the model and prompt version, the AI-review notice, then every section of the result; each statement is followed by its support status and its sources ("file · location", the quote, verified or not, and *Document deleted* for a document removed since the run). It is written in the language of the result. See [api.md §2.7](api.md#27-guided-analysis). |
| **Language** | Hungarian firms get the results in Hungarian. India-profile firms get them in the case language (English, Hindi or Marathi), whatever the documents are written in. Exception: the offline demo provider (`VERDICTUM_LLM_PROVIDER=demo`, the default) writes an India-profile firm's analyses in English whatever the case language, so a Hindi or Marathi case gets English results in the demo. Quotes always stay in the language and script of their document. The user's interface language does not change the output. |

### 2.7 Questions and answers

| | |
|---|---|
| **Who** | `editor`+ asks; any member reads the history |
| **Where** | Kérdések és válaszok (Q&A) tab: a chat-like history with numbered, clickable citations (`frontend/src/features/qa/QATab.tsx`) |
| **API** | `POST /api/cases/{id}/qa` `{question}`. This is **synchronous**: the answer comes back in the response. `GET /api/cases/{id}/qa` returns the history. |
| **Preconditions** | Same as analysis: ready text, AI budget, the shared rate limit of 30 per hour |
| **Result** | Answer blocks with citations produced by the Claude citations feature and mapped back to document chunks on the server. If a block states facts without a citation, `has_uncited_content` is set and the UI warns the reader. Each numbered chip is named after its file and page for screen readers, and a chip whose document was deleted later is grey and opens the stored quote. |
| **Failure** | AI errors are returned directly: `ai_unavailable` (503), `ai_refused` (422), `ai_output_truncated` (502), and so on. A usage row is recorded either way. |
| **Copy and export** | Each answer has a *Copy* button: the answer with its citation numbers and its numbered sources ("1. file · location"). Once the case has an answer, *Export to Word* next to the tab's title downloads every exchange, oldest first (any member, viewers too): `GET /api/cases/{id}/qa/export.docx`, audited `qa.exported`, with each question, who asked it and when, the answer with its citation numbers and its numbered sources. |
| **Language** | As for analysis: Hungarian for Hungarian firms, and the case language for India-profile firms, also when the question is asked in another language. Unlike analyses, demo answers follow the case language too. |

### 2.8 Generate a draft from a template

| | |
|---|---|
| **Who** | `editor`+ |
| **Where** | Tervezetek (Drafts) tab → "Új tervezet" (new draft) dialog. The template picker is filtered by the case's taxonomy (`frontend/src/features/drafts/NewDraftModal.tsx`). |
| **API** | `POST /api/cases/{id}/drafts` `{template_id, title?, instructions?}` → `202` |
| **Preconditions** | An **active** template (`409 template_inactive`), at least one `ready` document (`409 no_documents_ready`), AI budget, the shared rate limit. Analysis results are optional. The API only checks that a document is `ready`; if no ready document has text, the job fails later with `no_documents_ready`. |
| **What happens** | The `draft.generate` job walks the template's sections in order. **Fixed** sections are rendered from the template with allowlisted placeholders only (case title, reference number, client, opposing party, today, firm name); an empty case field becomes a `[[HIÁNYZÓ: …]]` marker (`[[MISSING: …]]` in English, Hindi and Marathi templates) and an unknown placeholder is kept verbatim and flagged. Each **AI** section is written by one Claude call that sees selected case passages, the latest succeeded analysis results (if any) and the sections written so far. The prompt (`backend/verdictum/ai/prompts/draft_section.md`, or `draft_section_in.md` for India-profile firms) requires sources with verbatim quotes for every paragraph that states facts, and a missing-data marker instead of invented data. Sources are verified on the server. |
| **Language** | Hungarian firms draft in Hungarian. India-profile firms draft in the template's language (the general India starter templates are in English, Hindi or Marathi, the sixteen court papers for the Debts Recovery Tribunal in English), or in the case language if the profile does not allow the template's language. A revision keeps the draft's language. When the profile offers several languages, the template picker shows each template's language. |
| **Progress** | `generation_progress {done, total}` is committed after every section. The editor polls every 2 s and shows a progress indicator. A retried job resumes after the last finished section, unless the template was replaced in the meantime (then it starts over). |
| **Batch mode** | Where the firm's administrator switched batch drafting on ([6.7](#67-firm-settings-and-ai-budget)), the draft is created with `generation_mode: "batch"`: each AI section is submitted to the Message Batches API as a batch of one request (half price), and the job waits without a worker or a lock, checks the batch every `VERDICTUM_AI_BATCH_POLL_SECONDS` (default 60 s) and goes on with the next section once it has ended. The result goes through the same verification. The draft page and list show *Batch* with the progress ("Prepared at half price: usually ready within an hour, at the latest within 24 hours"), and poll every 30 s instead of 2 s. The lawyer who started the draft gets an e-mail when it is ready or could not be finished (`draft.email`, only where e-mail is configured). An expired request (24 hours) or a server error is submitted again within the job's attempts. A batch has no refusal fallback: a section the model declines in its batch is written once more by a direct request with the fallback, at the normal price, when the model has one (Opus 5.5 and Sonnet 5.5), and its review note says so; otherwise the refusal fails a required section as a direct one would. Deleting the draft cancels its pending batch. Revisions always run the normal way. |
| **Result** | Version 1 (`source: ai_generate`). The draft's `generation_state` returns to `idle`. |

### 2.9 Review, edit and revise

The draft editor (`/cases/:caseId/drafts/:draftId`, `frontend/src/features/drafts/DraftEditor.tsx`) is where the lawyer turns the AI draft into a document they stand behind.

**Review aids:**

- **Review panel.** Counters for supported, unverified and unsourced paragraphs; navigation between flagged paragraphs; and the list of missing information.
- **Flags.** A paragraph is flagged when it is marked `needs_review` (it contains a `[[HIÁNYZÓ: …]]` or `[[MISSING: …]]` marker, an unknown template placeholder, a failed optional AI section, or a lawyer flagged it), or when it is an AI paragraph whose support is not `supported`. Fixed template paragraphs are never flagged for missing sources (`drafting.is_flagged`).
- **Version history and diff.** A word-level comparison of any two versions, section by section ("Összehasonlítás").
- **Language of the text.** The paragraphs and their edit fields carry the draft's language (`lang="hu"` for a Hungarian draft, else its recorded output language), whatever the interface language, so screen readers pronounce and browsers spell-check the draft in its own language.

| Action | Who | API | Result |
|---|---|---|---|
| Manual edit (change, remove, mark reviewed or flag) | `editor`+ | `POST /api/drafts/{id}/versions` `{base_version_no, sections[...]}` | New version (`manual_edit`) |
| AI revision with feedback ("Átdolgozás MI-vel") | `editor`+ | `POST /api/drafts/{id}/revise` `{feedback, section_keys?}` → `202` | Job `draft.revise`. Only the selected AI sections are rewritten (all AI sections when none are selected) and everything else is copied verbatim. Result: new version (`ai_revise`). The revision uses the section's *current* template instructions. |
| Rename | `editor`+ | `PATCH /api/drafts/{id}` `{title}` | Title changed (audited). Also allowed on a `final` draft. |

In edit mode every paragraph has one review checkbox: *I checked this, the flag can be cleared* on a paragraph
marked `needs_review`, and *Flag this paragraph for review* on any other, also to take back a *reviewed* given by
mistake in an earlier version (`needs_review: true`, with the note "Flagged for review by the advocate" in the draft
language).

Rules that protect the lawyer's work:

- **Optimistic concurrency.** A manual edit names the version it was based on. If someone else saved in the meantime, the API answers `409 version_conflict` with the current version number, and the editor asks the user to reload. Unsaved changes are guarded when leaving the page (`useUnsavedChangesGuard.ts`).
- **No edits while generating.** Edits and revisions are refused while a generation or revision runs (`409 generation_in_progress`).
- **Final is frozen.** A `final` draft cannot be edited or revised (`409 draft_final`). An owner must reopen it first.
- **Nothing is overwritten.** Every save creates a new numbered version, and old versions stay readable.
- **Marker flags stay on.** Marking a paragraph as reviewed has no effect while it still contains a `[[HIÁNYZÓ: …]]` or `[[MISSING: …]]` marker. When the lawyer replaces the marker and the marker was the only reason for the flag, the flag is cleared automatically. That includes a marker that template text got for an empty case field: its review note names the field in the draft language (*Az ügy adataiból hiányzik: ügyszám.*, *Missing from the case data: reference number.*), never the placeholder.

### 2.10 Send for review and finalise

| Transition | Who | Precondition |
|---|---|---|
| `draft` ↔ `in_review` (Felülvizsgálat alatt) | `editor`+ | Moving to `in_review` requires at least one version and no running generation |
| → `final` | `owner` only (confirmation dialog in the UI) | At least one version, no running generation |
| `final` → `draft` / `in_review` (reopen) | `owner` only | none |

API: `PATCH /api/drafts/{id}` `{status}`. Audited as `draft.status_changed`. See [3.4](#34-draft-review-status).

### 2.11 Export to Word and PDF

| | |
|---|---|
| **Who** | `editor`+. Viewers cannot export. |
| **API** | `GET /api/drafts/{id}/versions/{n}/export.docx` and, since 2026-12-11, `GET /api/drafts/{id}/versions/{n}/export.pdf`; both take `mode=review` (the default) or `mode=filing`. Any version can be exported, whatever the draft's status. |
| **Document** | An editable A4 DOCX: the review copy (`backend/verdictum/services/docx_export.py`) or the filing copy (`services/docx_filing.py`, [2.11.1](#2111-the-filing-copy-india-profile)); the PDF is that Word file converted by LibreOffice (`services/pdf_export.py`) |
| **Audit** | `draft.exported` (version, format, mode and size) |

The review copy contains:

- the firm name in the page header;
- a highlighted notice "MI által támogatott tervezet – ügyvédi felülvizsgálat szükséges" (AI-assisted draft, review by a lawyer required);
- superscript citation markers, with a closing "Források" (sources) list showing each quote and whether it was verified;
- flagged paragraphs highlighted yellow, each with a Word comment explaining the flag;
- missing-information markers in bold red.

Drafts in English, Hindi or Marathi are exported with these texts in their own language (in English: "AI-assisted draft – must be reviewed by an advocate" and "Sources"). A draft generated from a starter template carries an extra notice that an advocate must review it.

Hungarian firms keep the single Word button (*Exportálás Word-be*) and the review copy, unchanged. India-profile firms
get an *Export* menu instead (since 2026-12-11, `frontend/src/features/drafts/DraftExportMenu.tsx`):

- *Review copy (Word)*, *Review copy (PDF)*, *Filing copy (Word)* and *Filing copy (PDF)*, under a line that explains
  the difference: the review copy has the AI notice, the review comments and the sources; the filing copy is the clean
  copy for the court.
- Before a filing copy downloads, the dialog *Before you download the filing copy* lists the version's missing
  information and the paragraphs flagged for review (the section and the start of each paragraph): the filing copy
  prints missing information in red and has no review comments. *Download anyway* goes on; with nothing to list the
  file downloads at once (`filingCheck.ts`). It warns, it does not block.
- Where the server has no LibreOffice (`pdf_export: false` in `GET /api/meta`), both PDF items are disabled, with the
  tooltip "PDF export is not available on this server (LibreOffice is not installed)." The Word items still work.
- The files are named `<title>_v<n>.docx` or `.pdf`, with `_filing` before the extension for the filing copy.

### 2.11.1 The filing copy (India profile)

The filing copy (`backend/verdictum/services/docx_filing.py`, since 2026-12-11) follows the house style measured on the
filed papers of one practice before the Debts Recovery Tribunal. The interface offers it to India-profile firms; the
API makes it for any version (`mode=filing`).

- **Left out:** the title block, the AI notice, header and footer text, page numbers, the sources list, the
  missing-information list, Word comments and highlights. `[[MISSING: …]]` markers stay, in bold red. The registry's
  blanks of a paper filed with a new case ("SECURITISATION APPLICATION NO. ______ OF 20__") are ordinary text, not
  markers, and are printed as they are.
- **Page and text:** A4 portrait; margins 3.81 cm at the top and bottom, 4.44 cm on the left (binding) and 2.54 cm on
  the right; header and footer distance 1.27 cm. The Normal style is Times New Roman 14 pt with Nirmala UI in the
  complex-script slot (Devanagari), justified, 1.5 lines, 0 pt before and 8 pt after; paragraphs are separated by
  spacing, never by empty paragraphs. The Word language is `en-IN`, plus `hi-IN` or `mr-IN` as the complex-script
  language of Hindi and Marathi drafts.
- **Section titles** are printed only when they are written in capitals ("FACTS OF THE CASE", "5. FACTS OF THE
  CASE"): bold and underlined, centred, or left-aligned when the title starts with a number. A mixed-case title
  ("Cause title") is an internal label and is not printed, which is why the DRT starter templates write their
  signature and jurat titles in mixed case ([AI pipeline §12](ai-pipeline.md#12-drafting-and-revision)).
- **Layout by section key:**
  - `cause_title…`: the court lines centred and bold; party lines with the role pushed to the right margin by a right
    tab stop ("…Applicant", "…Respondent No. 1"); "V/s" centred; the document title centred, bold and underlined;
  - a key containing `signature`: the Place and Date lines at the margin, the rest in the right half;
  - a key containing `verification` or `jurat`: justified, lines in capitals centred, bold and underlined;
  - `docket…`: a new page (unless nothing comes before it), in the right half, lines in capitals bold;
  - a key containing `list_of_dates`: paragraphs "<date> – <event>" (or "<date>: <event>") become a bordered table
    *Sr. No.* | *Date* | *Particulars of events*;
  - any other key: a justified body.
- **Headings inside a section:** a paragraph of at most 120 characters in capitals is centred, bold and underlined.
  Devanagari has no capital letters, so a Hindi or Marathi paragraph is never taken for a heading.
- **Numbering:** a paragraph of a body or verification section that starts with a typed marker ("1." "1)" "(1)",
  "A." "(A)", "a." "a)" "(a)", "i." "(i)") gets real Word list numbering, and the typed marker is removed. A list
  starts at its typed first value and restarts in every section; a value that does not follow the previous one starts
  a new list, so the printed number is always the typed one. The number sits at the margin and the text at 1.0 cm; a
  letter or roman list inside a decimal one is indented one level further.
- **Untrusted text:** the text of the version (model output, lawyer edits) is written as plain runs; the document
  properties carry the title and the firm name, no e-mail address and no AI notice.

The PDF is this Word file laid out by LibreOffice. In the api image Liberation Serif stands in for Times New Roman (the
same metrics) and Noto Sans Devanagari for Nirmala UI (not metric-compatible), so line breaks stay close to Word's
([Deployment §5.11](deployment.md#511-pdf-export-of-drafts-libreoffice)). Tests: `test_docx_filing.py`,
`test_pdf_export.py`, `test_drafts_export_api.py`, `features/drafts/__tests__/DraftExportMenu.test.tsx`; in a browser,
journey 42.

A succeeded analysis run and the questions and answers of a case have Word exports of their own, open to viewers too ([2.6](#26-guided-analysis), [2.7](#27-questions-and-answers)).

### 2.12 Close, delete and clean up

| Action | Who | Effect |
|---|---|---|
| Change case status (`open` / `closed` / `archived`) | case `owner` | Informational in v1: it filters the case list but does not block any action |
| Delete a document | case `owner` | Removes its pages, chunks, any queued or failed ingest job, and the encrypted file |
| Delete a draft | case `owner` | Removes the draft and all of its versions |
| Delete a case | case `owner` | Permanently purges all case content (members, documents, files, analyses, Q&A, drafts, hearings, jobs). The audit trail and the AI-usage records are kept. |

There is no "undo" and no soft delete for case content. See [Data model](data-model.md) for retention and deletion details.

### 2.13 Walkthrough: the India demo case

The demo seed ([Development §7.1](development.md#71-demo-data)) creates an India-profile firm, *Deshpande & Associates, Advocates*, with a complete cheque dishonour case. The case shows the workflows above in English, Hindi and Marathi. Everything in it is fictional, and the AI output comes from the offline demo provider (no API key, no cost). The [Screenshots](screenshots.md#indian-demo-firm-india-legal-profile) page shows these screens.

1. **Sign in** as `admin@deshpande-advocates.example` (Adv. Meera Deshpande, English interface). The shared demo password is given in Development §7.1. The advocate's account opens in Marathi and the clerk's in Hindi. The language menu in the header switches any account to English, Magyar, Hindi or Marathi, and Hindi and Marathi carry the *MT* badge (machine translation, native review pending).
2. **Open the case.** The case list shows four cases. Open *DA/2026/0138, Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)*. The cheque for ₹ 4,50,000/- that the buyer gave the supplier came back unpaid, the legal notice under s.138 NI Act was served, and the drawer replied in Marathi. The case language is English. The clerk is only a viewer of this case: she can read everything, but cannot run the AI.
3. **Documents.** The five documents were each uploaded with their own language: the English legal notice (PDF), the Hindi goods receipt (DOCX), the bank's return memo (a scanned bilingual Marathi and English PDF), the Marathi reply (DOCX) and the English statement of account (DOCX). Each row shows its language. The upload panel offers English, Hindi and Marathi and preselects the case language ([2.3](#23-upload-documents)).
4. **Document viewer.** The Marathi reply shows its Word paragraphs as blocks (`¶ 1–12` and so on). Tesseract read the scanned memo with the Marathi and English models (`mar+eng`). Its page label is stored as `पृष्ठ 1` and shown in the interface language, and its mean confidence of 91.9 (measured on 2026-10-27) is above the Marathi threshold of 83, so it has no warning. The OCR text still has small recognition errors, for example in the IFSC code, and the evidence step asks for the original memo because the file holds only a scan. If a document had been uploaded with the wrong language, "Change language…" would process it again ([2.4](#24-background-processing-ingestion)).
5. **Search.** The search box takes words in any of the three languages and both digit forms. On the Docker demo stack (checked on 2026-10-27):
   - `धनादेश` ("cheque" in Marathi) finds the memo and the reply (03, 04);
   - `cheque` finds 01, 03 and 05;
   - `004512` and `००४५१२` both find 01, 03, 04 and 05;
   - `पावती` ("receipt") finds 02 and 04;
   - `४,५०,०००` finds all five.
6. **Analysis.** The advocate ran the three steps; the issues step had the guidance "Focus on the security-cheque defence and the alleged cash payment." The results are in English, the case language. Quotes from the Hindi and Marathi documents stay in Devanagari and are verified on the server like any other quote. The evidence step marks the alleged cash payment of ₹ 50,000/- as contradicted by the statement of account. It marks the service of the notice as only partially supported: the postal tracking report is missing, but the reply admits receipt. Statutory references and judgments are tagged "to be verified".
7. **Questions and answers.** The case has four questions with citations. The last one is asked in Marathi ("उत्तर नोटिशीत रोख रकमेबद्दल काय म्हटले आहे?", "what does the reply notice say about the cash amount?"). It is answered in English and cites the paragraph of the Marathi reply on the alleged cash payment ([2.7](#27-questions-and-answers)).
8. **Drafts.** The draft *Complaint u/s 138 NI Act – Mulshi Valley v. Kulkarni* was made from the English starter template and has three versions:
   - version 1, generated by the AI;
   - version 2, an AI revision with the feedback "Add that the drawer's reply admits receipt of the notice on 14.09.2026.";
   - version 3, a manual edit that fills in the India Post tracking report.

   The court stays a `[[MISSING: …]]` marker in the template's fixed text, so the current version still has flagged paragraphs. A second draft, *फिर्याद – मुळशी व्हॅली विरुद्ध कुलकर्णी* (version 1), was made from the Marathi template: the same case, written in Marathi, with `[[MISSING: …]]` markers described in Marathi. Version history and the Word export work as in [2.9](#29-review-edit-and-revise) and [2.11](#211-export-to-word).
9. **Templates and settings.** The template list shows the 25 India starter templates with their language and the *Starter template* badge. The firm settings show the legal profile India, English as the default document language, AI vision for low-confidence scans switched off, and a monthly AI budget of USD 30.00, shown as ₹2,879 in the English, Hindi and Marathi interface at the default rate ([6.12](#612-switch-the-legal-profile-and-install-defaults)).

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
    ready --> uploaded : editor changes the document language
    failed --> uploaded : editor changes the document language
    ready --> [*] : owner deletes the document
    failed --> [*] : owner deletes the document
```

- Files rejected at upload never become a document. The request fails synchronously.
- `failed` documents carry an `error_code` (see [background codes](api.md#4-background-error-and-warning-codes)).
- While a retryable error waits for its next attempt, the document stays `processing` and its job is back in `queued`.
- Re-processing is idempotent: it replaces the document's pages and chunks.
- A `ready` document cannot be re-processed through job retry (`already_completed`). Changing its language is the way to process it again ([2.4](#24-background-processing-ingestion)): the document goes back to `uploaded` and gets a new `document.ingest` job.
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
- **Stale jobs.** Each job carries a request id. A job whose request was superseded, or whose draft was deleted, finishes as a no-op (a pending batch of a deleted draft is canceled first).
- **Batch mode.** While a batch draft waits for a section's batch, `generation_state` stays `running` and the job is `queued` with a later `run_after` ([3.5](#35-background-job)).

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

`jobs.status` ∈ `queued`, `running`, `succeeded`, `failed` (`backend/verdictum/jobs.py`). The job kinds are `document.ingest`, `analysis.run`, `draft.generate`, `draft.revise`, `budget_alert.email`, `draft.email` (the e-mail about a batch draft) and `email_change.notice` (the notice of a changed sign-in address), `hearing.reminder`.

```mermaid
stateDiagram-v2
    [*] --> queued : enqueued in the same transaction as its domain row
    queued --> running : claimed by a worker, SKIP LOCKED on PostgreSQL
    running --> succeeded : handler finished
    running --> queued : retryable error or stale lock, attempts left
    running --> queued : waits for a batch result (JobDeferred), attempt not counted
    running --> failed : permanent error, or attempts exhausted
    failed --> queued : firm admin retries, attempts reset to 0
```

| Parameter | Value |
|---|---|
| Attempts per job | 3 (`max_attempts`) |
| Retry backoff | `30 s × 2^attempts`, i.e. 60 s after the first attempt and 120 s after the second |
| Stale lock | A `running` job whose lock is older than 15 minutes is re-queued, or failed with `stale_lock` if it has no attempts left. Long jobs refresh their lock while they make progress: OCR runs during OCR, analysis jobs before and after their AI call, draft and revision jobs after every section, and every AI call of a job (vision OCR included) every minute while it runs, from a heartbeat thread that stops as soon as the job is no longer this run's. A run whose job another worker took over leaves the job's state to that run when it ends. |
| Retryable errors | `RetryableJobError` (storage or database unavailable) and AI transient errors (`ai_unavailable`, and `ai_batch_expired` for a batch request that expired) |
| Waiting | A handler that waits for something outside Verdictum (a draft job waiting for its Message Batches result) raises `JobDeferred`: its work is committed, the job goes back to `queued` with `run_after` that far ahead (`VERDICTUM_AI_BATCH_POLL_SECONDS`), its lock is cleared and the attempt does not count |
| On permanent failure | The handler's failure hook marks the domain row `failed` with an error code, in a fresh transaction |
| Payload | Ids only, at most 4 KB. Document text, questions and feedback never enter the queue. |

### 3.6 Invitation

Invitations have no status column: the state is derived from `accepted_at`, `revoked_at` and `expires_at` on the `invitations` row (`backend/verdictum/api/invitations.py`, `backend/verdictum/services/admin/invitations.py`).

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

For a user with MFA, the correct password alone is audited as `auth.login.mfa_pending` and does not change the
user's last sign-in. `auth.login.success` and `users.last_login_at` follow the second factor, so the Users page's
*Last sign-in* always means a completed sign-in.

**Timeouts:** 30 minutes idle and 12 hours absolute by default (`VERDICTUM_SESSION_IDLE_MINUTES`, `VERDICTUM_SESSION_ABSOLUTE_HOURS`).

**Revocation** happens when:

- the user signs out (of the current account, or of all accounts of the browser);
- the user revokes one of their own sessions;
- an admin uses "revoke sessions";
- the user is deactivated;
- an admin resets the user's MFA;
- the user changes their password or enables MFA (this revokes their *other* sessions).

**Several accounts in one browser** (since 2026-11-04, [ADR 0017](adr/0017-multiple-signed-in-accounts-per-browser.md)).
A browser can hold up to three sign-in sessions of different users at once, each with the states above. One of them
is the browser's **active** account, used by every tab; the others wait in the background:

- *Add another account* signs in a further user and keeps the previous account in the background (only once its
  second factor is done; a sign-in still waiting for its second factor is revoked instead).
- *Switch account* makes a background account active; the previous one goes to the background. A previous account
  still waiting for its second factor is revoked instead.
- *Sign out* ends the active account; the next background account, if any, becomes active. *Sign out of all
  accounts* ends every account of the browser.
- A background account keeps its own 12-hour absolute limit, but does not idle out while any account of the
  browser is used (kept alive by use, the product owner's choice); it is refreshed whenever the active account is.
  Revocation (a password change elsewhere, deactivation, an admin's *revoke sessions*) ends it as any other session.

### 3.8 Case status

`cases.status` ∈ `open`, `closed`, `archived`. The owner may set any value at any time. In v1 the status is a label and a list filter; it does not restrict any action.

---

## 4. Roles and permissions per action

The case role is the minimum role needed; higher roles inherit. "Any" means admin, lawyer or assistant. The last column says whether a firm admin who is **not** a member of the case can perform the action.

| Action | Endpoint | Firm role | Case role | Admin without membership |
|---|---|---|---|---|
| List cases | `GET /api/cases` | any | member (own cases) | yes, sees all firm cases (`mine=true` limits the list to the admin's own cases, as on the dashboard) |
| Create a case | `POST /api/cases` | admin, lawyer | none (becomes owner) | n/a |
| View case overview and members | `GET /api/cases/{id}` | any | viewer | yes |
| Edit case details or status | `PATCH /api/cases/{id}` | any | owner | no (403) |
| Delete a case | `DELETE /api/cases/{id}` | any | owner | no (403) |
| Add or change a member | `POST`, `PATCH /api/cases/{id}/members…` | any | owner | yes |
| Remove a member | `DELETE /api/cases/{id}/members/{userId}` | any | owner, or the member themselves | yes |
| List and read documents, pages, sources | `GET /api/cases/{id}/documents`, `/documents/{id}…`, `/chunks/{id}` | any | viewer | no (404) |
| Search the case | `GET /api/cases/{id}/search` | any | viewer | no (404) |
| Read the hearing diary, download a hearing (`.ics`) (India profile; 404 elsewhere) | `GET /api/cases/{id}/hearings`, `…/calendar.ics` | any | viewer | no (404) |
| Add, change or delete a hearing, record its outcome (India profile) | `POST`, `PATCH`, `DELETE /api/cases/{id}/hearings…` | any | editor | no (404) |
| See the calendar, download upcoming hearings (India profile) | `GET /api/hearings`, `/api/hearings/upcoming.ics` | any | member (own cases) | own cases only |
| Search the documents of all one's cases | `GET /api/search` | any | viewer (each case searched) | no (the case is left out) |
| Download an original file | `GET /api/documents/{id}/file` | any | viewer | no (404) |
| Upload a document | `POST /api/cases/{id}/documents` | any | editor | no (404) |
| Change a document's language (it is processed again) | `PATCH /api/documents/{id}` | any | editor | no (404) |
| Delete a document | `DELETE /api/documents/{id}` | any | owner | no (404) |
| Run an analysis step | `POST /api/cases/{id}/analyses` | any | editor | no (404) |
| Read analyses | `GET /api/cases/{id}/analyses`, `/analyses/{id}` | any | viewer | no (404) |
| Export a succeeded analysis run to Word | `GET /api/analyses/{id}/export.docx` | any | viewer | no (404) |
| Ask a question | `POST /api/cases/{id}/qa` | any | editor | no (404) |
| Read the Q&A history | `GET /api/cases/{id}/qa` | any | viewer | no (404) |
| Export the Q&A history to Word | `GET /api/cases/{id}/qa/export.docx` | any | viewer | no (404) |
| Browse templates | `GET /api/templates…` | any (the list shows inactive templates to admins only; a single template is readable by id whatever its state) | n/a | n/a |
| Create, copy, replace, deactivate or permanently delete templates | `POST`, `PUT`, `DELETE /api/templates…`, `POST /api/templates/{id}/copy` | admin | n/a | n/a |
| Create a draft | `POST /api/cases/{id}/drafts` | any | editor | no (404) |
| Read drafts and versions | `GET /api/cases/{id}/drafts`, `/drafts/{id}…` | any | viewer | no (404) |
| Edit, revise or rename a draft | `POST /drafts/{id}/versions`, `/revise`, `PATCH` | any | editor | no (404) |
| Move a draft between `draft` and `in_review` | `PATCH /api/drafts/{id}` | any | editor | no (404) |
| Finalise or reopen a final draft | `PATCH /api/drafts/{id}` | any | owner | no (404) |
| Export a draft version to Word or PDF (review or filing copy) | `GET /api/drafts/{id}/versions/{n}/export.docx`, `…/export.pdf` | any | editor | no (404) |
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
| **Sign in** | E-mail and password on `/login`. If MFA is enabled, a TOTP or recovery code follows on `/login/mfa`. When other accounts are still signed in in this browser (the active one was signed out, revoked or reached its 12-hour limit), the sign-in page lists them under "Continue as": one click switches to that account without a password. | `POST /auth/login`, `POST /auth/mfa/verify`; `GET /auth/accounts`, `POST /auth/accounts/switch` |
| **Add another account** | User menu → *Add another account* (on a phone, in the menu drawer) opens `/login/add`, the sign-in page with "You stay signed in as {name}." and a Cancel link. Signing in there keeps the current account signed in in the background, and the new account becomes the active one; with MFA, the code page follows, and *Cancel* there returns to the previous account. At most three accounts per browser: once three are signed in, the entry is disabled ("Up to 3 accounts"), and the server answers `409 account_limit_reached` before it checks the password. | `POST /auth/login` with `add_account: true` |
| **Switch account** | User menu → *Switch account* → one of the other accounts (name, firm and e-mail, each on its own line; on a phone, in the menu drawer). The whole browser switches: this tab moves to the dashboard of that account and says "You are now signed in as {name} ({firm})", and every other open tab does the same (at once where the browser supports `BroadcastChannel`, otherwise with its next request). Accounts of different firms can be signed in together, e.g. the Hungarian and the Indian demo firm; each one sees only its own firm's data. | `POST /auth/accounts/switch`; `GET /auth/accounts` for the list |
| **Sign out** | User menu → Sign out (on a phone, in the menu drawer). It ends the current account only. If another account is still signed in in the browser, it takes over and the message says "Signed out of {old}. You are now signed in as {new}."; otherwise "You have been signed out" and the sign-in page. Either message appears only once the server has ended the session. If that fails (offline, a server error), the user stays signed in on the same page and is told to try again; a `403 csrf_failed` is repaired once on its own (`GET /auth/me` issues a fresh CSRF cookie) and the sign-out is repeated. A tab that still showed an account the browser had switched away from signs nothing out (`409 account_changed`) and says so. | `POST /auth/logout` |
| **Sign out of all accounts** | User menu → *Sign out of all accounts*, shown when more than one account is signed in. Ends every account of this browser (not the same users' sessions in other browsers) and goes to the sign-in page ("Signed out of all accounts."). Use it on a shared computer. | `POST /auth/logout-all` |
| **Enrol MFA** | Start setup (QR code and secret) → scan with an authenticator app → enter a code → save the 10 recovery codes, which are shown once | `POST /auth/mfa/setup`, `POST /auth/mfa/enable` |
| **Disable MFA** | Password and a current TOTP or an unused recovery code. Not possible when the firm requires MFA (`400 mfa_required_by_firm`). | `POST /auth/mfa/disable` |
| **Make new recovery codes** (since 2026-11-05) | *Make new recovery codes* on *Account security* → password and a current TOTP or an unused recovery code → ten new codes, shown once (copy, download), that replace every earlier code; the notice says the previous ones no longer work. The other sessions stay signed in. Also when the firm requires MFA. | `POST /auth/mfa/recovery-codes` |
| **Change password** | Current and new password. The policy: 12–128 characters, not equal to the e-mail or containing its local part, not a common password, not one repeated character, and different from the current one. Other sessions are signed out. | `POST /auth/password` |
| **Forgotten password** | Not available: there is no self-service reset and an admin cannot set a password (see [section 8](#8-not-yet-implemented)). | none |
| **Review sessions** | See active sessions (time, IP, browser) and revoke any of them | `GET /auth/sessions`, `DELETE /auth/sessions/{id}` |
| **Profile and language** | Full name and UI language, `en`, `hu`, `hi` or `mr`, in the profile or the header's language dropdown. English is the default for new accounts; Hindi and Marathi are machine translations awaiting native review (marked *MT*). After sign-in the account's language applies, except that a language picked on the sign-in page (or the MFA page) in the same browser tab is kept and saved to the account | `PATCH /auth/me` |
| **Hearing reminders** (India profile, since 2026-11-16) | The *Hearing reminders* card: two switches, each on by default, for the e-mail the evening before a hearing of the cases in the user's own calendar and for the one on its morning (FU-51); their help texts name the firm's times. The morning switch is disabled while the firm's administrator has switched the morning reminder off. Saved at once. While the server sends no e-mail, the card says no reminder arrives. Not shown in Hungarian firms (no hearing diary there). | `PATCH /auth/me` (`hearing_reminders`, `hearing_reminders_morning`) |
| **Accept an invitation** | Open the link `/invite/:token`, see firm and role, set name and password. The account is created in the language the page was shown in (English, or the language picked there: Magyar, Hindi or Marathi). You are signed in; if the firm requires MFA you are taken to enrolment. | `GET /invitations/{token}`, `POST /invitations/{token}/accept` |

Brute-force protection:

- 5 consecutive wrong passwords lock the account for 15 minutes. Each further failure doubles the lock, up to 4 hours.
- Failed logins are also limited per IP address (20 per 15 minutes) and, for addresses without an active account, per e-mail (5 per 15 minutes). MFA codes are limited per session and per user (see [api.md §1.7](api.md#17-rate-limits)).
- Only sign-in and MFA verification answer `429 too_many_attempts`, shown as a temporarily locked account. The limits on password changes, MFA setup, enable and disable, and invitation acceptance answer `429 rate_limited`, which does not claim a lock. Both messages give the `Retry-After` wait as a rounded-up duration ("Please try again in 15 minutes."), not in raw seconds.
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
creates three fictional firms with everything already set up; see [Development §7.1](development.md#71-demo-data).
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
   - `--legal-profile in` creates an India-profile firm (default `hu`). The new firm gets the profile's default document language (English) and starts with AI vision OCR off. The option applies to new firms only; an existing firm changes its profile in the settings ([6.12](#612-switch-the-legal-profile-and-install-defaults)).
   - `--install-defaults` installs the profile's default categories and templates right away (audited as `firm.defaults_installed` with `via: "cli"` when it added something).
   - The command is audited as `user.created`. The admin's interface language is `en` (English), the default for new accounts; it can be switched to Magyar, Hindi or Marathi after sign-in.
   - Outside production the CLI creates missing tables itself; in production run the Alembic migrations first. For the Docker variant, see [Deployment](deployment.md).
2. **Sign in** at the web UI. With `--mfa-required`, MFA enrolment comes first.
3. **Create the taxonomy** under Beállítások (Settings):
   - At least one *case type* (ügytípus) and one *procedural stage* (eljárási szakasz) are required. Cases cannot be created without them; the CLI seeds none unless `--install-defaults` is given, and *Install missing defaults* in the settings installs the legal profile's default categories and templates.
   - *Objectives* are optional and are used to tag templates.
4. **Create drafting templates** under Sablonok (Templates). The legal profile's default templates (for a Hungarian firm the four of `backend/verdictum/services/template_library.py`, for an India-profile firm the 25 starter templates of `backend/verdictum/legal_content/in_templates.py` and `in_drt_templates.py`) are installed with the categories by *Install missing defaults* (`POST /api/admin/settings/install-defaults`) or `create-admin --install-defaults`.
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

### 6.3 Change a role, the e-mail address, deactivate or reactivate

`PATCH /api/admin/users/{id}` `{role?, is_active?, email?}`

- **Deactivation** signs the user out everywhere immediately. Users are never deleted, so authorship in cases, drafts and the audit log stays intact.
- **E-mail address** (since 2026-11-16): *Change email address* in the user's actions menu asks for the new address, which becomes the address the user signs in with; their password, two-step verification, cases and work stay. The address must not belong to another account in any firm (`409 email_in_use`, shown in the dialog). The user is signed out everywhere; an admin may change their own address and stays signed in in the current session. Audited as `user.email_changed` with both addresses; when Verdictum is set up to send e-mail, the previous and the new address each get a notice in the user's language. The profile on *Account security* says who changes the address: the firm administrator for lawyers and assistants, *Administration › Users* for administrators.
- **Self-protection.** An admin cannot deactivate themselves (`409 cannot_modify_self`), and the firm must keep at least one active admin (`409 last_admin`).

### 6.4 Reset a user's MFA

Use this when a user has lost both their authenticator and their recovery codes. A user who still has the
authenticator but used up or lost the recovery codes makes new ones on *Account security* instead
([section 5](#5-account-workflows)).

- `POST /api/admin/users/{id}/reset-mfa` clears the enrolment and signs the user out.
- On the next sign-in, the user enrols again if the firm requires MFA.
- Admins cannot reset their own MFA this way (`409 cannot_modify_self`).

### 6.5 Unlock a locked account

`POST /api/admin/users/{id}/unlock` clears the login lockout and the failed-attempt counter. The Users table offers "Unlock" for users whose `locked_until` is in the future. Lockouts can be triggered deliberately by someone guessing a known e-mail address, which is why admins have this lever.

### 6.6 Sign a user out everywhere

`POST /api/admin/users/{id}/revoke-sessions` signs the user out everywhere. For the admin's own account, the current session is kept.

### 6.7 Firm settings and AI budget

`PATCH /api/admin/settings` changes these settings. Every change is audited as `settings.updated` with before and after values, except a switch of the legal profile, which is audited as `firm.legal_profile_changed`. The AI model and effort per feature have their own endpoint and audit action (row below).

| Setting | Effect |
|---|---|
| `name` | Firm name shown in the UI and in exported Word headers |
| `mfa_required` | Every user without MFA is limited to enrolment from their next request on. No session is ended. |
| `legal_profile` | `hu` or `in`: the jurisdiction pack (taxonomy, starter templates, prompts, document and output languages). A switch is non-destructive: the new profile's missing categories and starter templates are installed (`POST /api/admin/settings/install-defaults` installs missing ones at any time), a default language the new profile does not allow is corrected, and a switch to `in` turns vision OCR off unless the same request sets it. See [6.12](#612-switch-the-legal-profile-and-install-defaults). |
| `default_content_language` | The default language of new cases and uploads; one of the profile's languages (`hu`; or `en`, `hi`, `mr`). |
| `ocr_vision_fallback` | The firm's switch for vision OCR of scanned pages (it also needs the deployment switch `VERDICTUM_OCR_VISION_FALLBACK`); off by default for new India-profile firms. |
| AI model and effort per feature | A separate card on the same page, `GET`/`PATCH /api/admin/ai-settings` (`frontend/src/features/admin/AiModelSettingsCard.tsx`). For each feature (guided analysis, draft generation, *Revise with AI*, questions and answers, AI reading of scanned pages) the administrator keeps the deployment default or picks Claude Opus 5.5, Sonnet 5.5 or Haiku 5.5 and an effort (`low` to `max`). A Haiku choice shows a warning (cheaper, weaker legal reasoning, no fallback on refusal, five times the price above 100,000 prompt tokens, so at most 80,000 tokens of case passages per call); at the efforts `xhigh` and `max` a hint says that an answer can be cut off at the feature's output cap and shows that cap; with the demo provider a note says that nothing calls Claude. Saving asks for confirmation and lists every change as previous → new. From then on new AI work of every lawyer and assistant of the firm uses the choice; a running job keeps its model. Each changed feature is audited as `firm.ai_model_settings_changed` with the previous and new model and effort. Lawyers and assistants never see the card or the values. |
| Batch drafting | A separate card below it (`frontend/src/features/admin/BatchDraftingCard.tsx`), `batch_drafting` of `GET`/`PATCH /api/admin/ai-settings`. Off by default. When on, new drafts of the firm are generated through the Message Batches API at half price, usually within an hour and at the latest within 24 hours, and the lawyer gets an e-mail when the draft is ready ([2.8](#28-generate-a-draft-from-a-template)). The card lists the trade-offs (no refusal fallback in a batch, not covered by zero data retention) and asks for a confirmation; it is disabled with the reason on Amazon Bedrock or with `VERDICTUM_AI_BATCH_ENABLED=false`. Each change is audited as `firm.ai_batch_drafting_changed`. Administrators only. |
| Hearing reminders (India profile) | A card below it (`frontend/src/features/admin/HearingReminderSettingsCard.tsx`), `GET`/`PATCH /api/admin/hearing-reminders` (since 2026-11-16, [FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)). The hour of the e-mail the evening before a hearing (14:00 to 22:00, or the installation's default, 18:00), whether the e-mail on the morning of the day is sent (on by default) and its hour (05:00 to 11:00, or the default, 08:00), whole hours in India time. Each change is saved at once and audited as `firm.hearing_reminders_changed`; the next reminder pass uses it. The card says when the installation sends no e-mail or has the reminders switched off. Administrators of India-profile firms only (404 elsewhere). |
| `monthly_ai_budget_usd` | `null` means unlimited and `0` disables AI (0–100,000 USD, two decimals; stored in US$). The Hungarian interface takes it in US$; the English, Hindi and Marathi interface in whole rupees at the fixed rate `VERDICTUM_USD_INR_RATE` (saved as `round(rupees / rate, 2)` US$, shown back in whole rupees), with a hint naming the rate and that AI costs are billed in US$. Once the month-to-date spend (UTC calendar month) reaches the budget, new analysis, Q&A, draft and revision requests get `402 ai_budget_exceeded`. Raising the budget unblocks them immediately. The check runs when a request is made: jobs that are already queued still run, so the spend can overshoot the budget slightly. Vision OCR checks the budget page by page and is skipped once it is used up. What a lawyer sees then and what keeps working: [AI costs, "When the firm's AI budget is used up"](ai-costs.md#when-the-firms-ai-budget-is-used-up). |

### 6.8 Taxonomy

Beállítások → taxonomy manager (`frontend/src/features/admin/TaxonomyManager.tsx`).

**Kinds:**

| Kind | Used for |
|---|---|
| `case_type` | Classifying cases |
| `procedural_stage` | Classifying cases |
| `objective` | Classifying templates |

**Rules:**

- Each item has a stable `key` (2–40 characters: lowercase letters, digits and `_`, starting with a letter or digit), labels (1–100 characters each) and a sort order (0–100,000). Hungarian-profile firms give a Hungarian and an English label. India-profile firms give an English label (the server copies it into the Hungarian one) and optional Hindi and Marathi labels. Pickers show the label in the user's interface language, else English, else Hungarian.
- Kind and key cannot be changed once created; a duplicate key of the same kind is refused (`409 taxonomy_key_exists`). There is no delete, only deactivation.
- Deactivating an item hides it from pickers and prevents its use in new cases and templates. Existing cases and templates keep their key and still show its label; their edit forms show it marked "(inactive)". A template that still uses the key must switch to an active one the next time it is saved.

### 6.9 Templates

Sablonok (`/templates`, `/templates/:templateId`).

- **Viewing.** Lawyers and assistants see templates read-only.
- **Editing.** Admins create, replace, deactivate and permanently delete templates (`POST`, `PUT`, `DELETE /api/templates`, `DELETE …?permanent=true`).
- **Copying.** *Copy template* in the editor (since 2026-11-16; disabled while the form has unsaved changes) makes a copy of the stored template, named after it with "(copy)" in the interface language, and opens it: the same sections, filters, language and description, version 1, inactive. A variant (another court, a shorter demand) starts from it; it is offered for new drafts once the admin switches on *Active* and saves it (`POST /api/templates/{id}/copy`, audited as `template.created` with the source template's id).
- **Structure.** A template has 1–20 sections. Each section is either:
  - `fixed`: firm boilerplate with allowlisted placeholders;
  - `ai`: instructions for Claude, with an optional `required: false` that lets the draft continue with a flagged placeholder if the section cannot be written.
- **Placeholders.** Fixed text may use `{{case.title}}`, `{{case.reference_no}}`, `{{case.client_name}}`, `{{case.opposing_party}}`, `{{today}}` and `{{firm.name}}`; since 2026-12-11 also the court details of the case, `{{case.court_name}}`, `{{case.court_case_number}}`, `{{case.cnr_number}}`, `{{case.judge_name}}`, `{{case.filing_date}}` and `{{case.opposing_advocate}}`, and the details of the advocate who generates the draft, `{{advocate.name}}`, `{{advocate.designation}}`, `{{advocate.enrolment_no}}`, `{{advocate.phone}}`, `{{advocate.email}}` and `{{advocate.office_address}}`. Each user keeps those details on *Account security* (India profile); an empty one becomes a missing-data marker, except the name, which falls back to the user's full name. Any other `{{…}}` is accepted when saving but stays verbatim in drafts and flags the paragraph.
- **Versioning.** Replacing a template increments its `version`. Draft versions already generated never change, and each draft records the template version it was generated from. An AI revision of an existing draft uses the section's current template instructions.
- **Deactivating** is a soft delete: the template disappears from the new-draft picker and cannot start new drafts (`409 template_inactive`). It can be undone: switch on *Active* in the editor and save. The confirmation dialog says so and carries no "cannot be undone" warning. A new-draft dialog that still offered the template when it was deactivated says so on *Generate draft* and reloads its template list.
- **Deleting permanently** (since 2026-11-12, [FU-25](follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)): the editor offers *Delete permanently* only for a template that no draft of the firm was made from, active or inactive, and not while the form has unsaved changes. Its confirmation says that a default or starter template of the legal profile can be installed again with *Install missing defaults*, and carries the "cannot be undone" warning. The editor then returns to the template list. For a template that drafts were made from, a note gives their number and says that it can only be deactivated; should a draft be made from it in the meantime, the delete is refused (`409 template_in_use`), a notification says why and the note replaces the button.
- **Language.** Each template has a language, one of the profile's output languages (Hungarian firms: `hu`). In an India-profile firm it is the language of the drafts made from it.
- **Starter templates.** The 25 India templates are flagged `is_starter` and carry a *Starter template* badge: an advocate must review them before they are used. Their description starts with that notice, and a Word export of a draft made from one carries a notice that an advocate must review it. After the review, an admin clears the flag in the template editor with *Mark as reviewed* (a `PUT` with `is_starter: false`, which creates a new template version and drops the starter notice from the start of the description).

### 6.10 Usage, costs and the audit log

| Task | Where | API |
|---|---|---|
| See AI spend by day, user, case and purpose, the share of cut-off answers per AI feature, plus the last 50 calls | Usage and costs (default: current month, at most 366 days) | `GET /api/admin/usage?from=&to=` |
| Export the AI calls of a period for billing per case (one row per call with the case, the user, the tokens and the cost in US$) | Usage and costs → Export CSV (the period shown) | `GET /api/admin/usage/export.csv?from=&to=` (max 100,000 rows; formula-injection safe; audited as `usage.exported`; 30 per hour) |
| Search the audit log by action prefix, actor and date range | Audit log | `GET /api/admin/audit` |
| Export the audit log for an auditor or a GDPR request | Audit log → CSV | `GET /api/admin/audit/export.csv` (max 100,000 rows; formula-injection safe; audited as `audit.exported`; 30 per hour) |

### 6.11 Monitor and retry background jobs

Feladatok (`/admin/jobs`) lists the firm's jobs, newest first, with a status filter (the API also accepts a `kind` filter, which the page does not offer). The page refreshes every 5 seconds while the visible page contains queued or running jobs. Each row shows the attempts and `last_error` (a code and a short message, never document text). Since 2026-11-16 a row also says what the job works on, under its type ("Document: contract.pdf", "Draft: …", "Analysis step: 1. Facts and parties", or "Document (deleted)" once it is gone), links the case by its title, and names the user who started it (the uploader, the requester of the analysis or draft, the reviser), so a failed *Document processing* job is recognised before it is retried.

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

### 6.12 Switch the legal profile and install defaults

The legal profile is the firm's jurisdiction pack: `hu` (Hungary) or `in` (India). It sets the document and output languages, the default categories and starter templates, the AI prompts and the default for vision OCR. A firm admin changes it under Beállítások (Settings) → *Legal profile* (`frontend/src/features/admin/FirmSettingsCard.tsx`).

```mermaid
sequenceDiagram
    actor Admin
    participant SPA as Verdictum SPA
    participant API
    Admin->>SPA: Settings, pick the new legal profile, save
    SPA-->>Admin: confirmation dialog, defaults are added and nothing is removed
    Admin->>SPA: confirm
    SPA->>API: PATCH /api/admin/settings with legal_profile
    API->>API: lock the firm, switch the profile, install missing defaults
    API-->>SPA: 200 with the new settings, audited as firm.legal_profile_changed
```

What a switch does (`services/admin/settings.py`, `services/legal_profiles.py`):

- **Adds, never removes.** The new profile's missing categories and starter templates are installed (India: 37 categories and 25 starter templates; Hungary: 14 categories and the 4 default templates). Existing cases, categories, templates, documents and drafts stay as they are. Categories are matched by kind and key and templates by name, so nothing is installed twice. A deactivated category stays deactivated.
- **Fixes the default language.** A firm default language the new profile does not allow becomes the profile's default (India: English; Hungary: Hungarian), unless the same request sets one.
- **Switches vision OCR off for India.** A switch to `in` turns the firm's vision OCR switch off, unless the same request sets it, and the confirmation dialog says so. No switch ever turns it on.
- **Leaves old content readable.** Existing cases keep their language, and an edit that resends the stored language is still accepted. A case language the new profile does not allow makes the AI write in English. A Hungarian template kept after a switch to India drafts in the case language, with its fixed sections still in Hungarian.
- **Audits it.** The event is `firm.legal_profile_changed`, with the old and new profile, the installed category keys and template names, and any side effect on the default language or vision OCR. Other fields changed in the same request still go into `settings.updated`.

**Install missing defaults** (`POST /api/admin/settings/install-defaults`, the button of the same name in the settings) installs the current profile's missing categories and templates at any time, for example for a firm created without `--install-defaults`. It is idempotent and returns what it added (`{taxonomy_keys, template_names}`; empty lists when everything was already there). When it added something, it is audited as `firm.defaults_installed`. Two concurrent installs or switches run one after the other, and the second adds nothing.

The India starter templates and categories are flagged for review: every statutory reference in them is a "verify" hint, and their Hindi and Marathi text is machine-written. An Indian advocate must review them before they are used for real matters.

---

## 7. Conflicts and failure rules (cheat sheet)

| Situation | Response | What the user should do |
|---|---|---|
| Upload, AI or other actions on a case where you lack the role | `403 forbidden` (visible case) or `404 not_found` (no membership) | Ask the case owner for the right role |
| AI action before any document is processed | `409 no_documents_ready` | Wait until a document is `ready`, or upload one with text |
| Same analysis step requested twice | `409 analysis_in_progress` | Wait for the running step (a run stuck for more than 2 hours no longer blocks a new request); the message disappears once the run has finished |
| Draft action while generating or revising | `409 generation_in_progress` | Wait; the editor polls the progress |
| Saving an edit on top of an outdated version | `409 version_conflict` | Reload the draft and re-apply the change |
| Editing or revising a final draft | `409 draft_final` | An owner reopens the draft |
| Draft requested with an inactive template | `409 template_inactive` | Pick an active template, or an admin reactivates it |
| Permanent delete of a template that drafts were made from | `409 template_in_use` | Deactivate it instead; a template can be deleted only while no draft of the firm uses it |
| Draft job fails although a document is `ready` | Draft `generation_state: failed`, `generation_error_code: no_documents_ready` | Upload a document with extractable text (the API only checks that some document is `ready`) |
| Changing a document's language while it is uploaded or processing | `409 conflict` | Wait until the document is `ready` or `failed`, then try again |
| A case, upload or document language the firm's legal profile does not allow | `422 validation_error` with `fields.<field> = ["invalid_language"]` | Pick one of the profile's languages |
| Monthly AI budget reached | `402 ai_budget_exceeded`; the case screens show a notice and disable the AI buttons beforehand (`firm.ai_available` of `GET /auth/me`) | A firm admin raises the budget |
| Too many AI requests | `429 rate_limited` (30 per hour per user, shared) | Wait for the `Retry-After` period |
| Removing or demoting the last case owner | `409 last_owner` | Make someone else owner first |
| Deactivating or demoting the last active admin | `409 last_admin` | Promote another admin first |
| Too many wrong passwords | `429 too_many_attempts` with `Retry-After` | Wait for the lock to expire, or ask a firm admin to unlock the account ([6.5](#65-unlock-a-locked-account)) |
| Too many password changes or MFA setup attempts | `429 rate_limited` with `Retry-After` (the account is not locked) | Wait for the period the message names |
| The CSRF cookie is missing or does not match the session (deleted, damaged, or the master key was rotated) | `403 csrf_failed` | Reload the page: `GET /auth/me` issues a fresh CSRF cookie. Sign-out repairs it on its own and tries once more |
| Sign-out fails (offline, server error) | The session stays valid | The user stays signed in and is told so; sign out again |
| Session idle for 30 minutes | `401 session_expired` | Sign in again; the SPA returns to the same page |
| A tab still shows an account after the browser switched to another one (in another tab) | `409 account_changed`; nothing is done | None: the tab reloads as the account now signed in, moves to the dashboard and says so |
| Adding a fourth account in one browser | `409 account_limit_reached` (checked before the password) | Sign out of one of the three accounts first |

---

## 8. Not yet implemented

These gaps are deliberate omissions in this version, stated plainly. Each one affects how the workflows above are carried out.

| Gap | Impact on workflows | Planned direction |
|---|---|---|
| **E-mail delivery** (invitations, notifications) | The admin copies the invitation link and sends it. Users get no e-mail when a job finishes, except the lawyer who started a draft in batch mode, who gets one when it is ready or could not be finished (since 2026-11-03, [2.8](#28-generate-a-draft-from-a-template)). The only other e-mail is the AI budget alert to administrators (90% and 100% of the monthly budget). Both only when SMTP is configured | Send invitations and other notifications through the same SMTP delivery (`backend/verdictum/services/mail.py`) |
| **Password reset ("forgot password")** | No self-service reset. Admins can reset MFA, unlock and deactivate, but cannot set a password, and re-inviting the address fails with `409 email_in_use`. There is no supported tool for operators either, so a forgotten password currently needs a manual database intervention. | E-mail based reset flow (depends on e-mail delivery), or an admin/CLI reset command |
| **End-to-end browser tests** of the remaining workflows | Most workflows are driven in a browser by the 51 functional Playwright journeys (`frontend/e2e/functional/`, since 2026-11-04, 2026-11-05, 2026-11-12, 2026-11-16 and 2026-12-11; in CI in Chromium, weekly and by hand, [FU-24](follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci), and since 2026-11-17 on every pull request that changes code). A new workflow ships with unit tests and a journey or a journey step (the owner's rule of 2026-11-17, [USER_DECISIONS.md](design/indic/USER_DECISIONS.md)). Not driven: the server's own upload size limit, the retry of analysis and draft jobs, and Safari; the batch-draft e-mail is read only on a stack with a mail catcher (journey 38 with `E2E_MAIL_API`, since 2026-11-12), and the firm's AI vision switch with scans read by the demo provider's simulated AI vision only on a stack with `VERDICTUM_OCR_VISION_FALLBACK=true` (journey 50, since 2026-11-12), neither in CI. Five key screens are compared with screenshot baselines by hand (since 2026-11-12, [FU-26](follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines)) and in the same CI runs, with Linux baselines (since 2026-11-13, [FU-33](follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)) | Follow-up FU-28 ([testing.md §13](testing.md#13-gaps-and-next-steps)) |
| **Case status enforcement** | `closed` and `archived` do not block changes | Optional read-only mode for closed cases |
| **Malware scanning of uploads** | Uploads are validated structurally (type, macros, ZIP safety), not scanned by an antivirus engine | AV scanning hook before ingestion |
| **Real-model evaluation** | All AI workflows were exercised with the offline demo provider and fake clients. No Claude API key was used during development. | Evaluation runs with the Anthropic API or Bedrock before production use (see [AI pipeline](ai-pipeline.md)) |
| **Legal review of the bundled Hungarian content** | The default template texts and the demo fixtures have not yet been reviewed by a Hungarian lawyer | Review by the client's lawyers before the templates are used for real matters |
| **Review of the India content and the Hindi and Marathi texts** | The India starter templates, categories, prompts and demo fixtures carry "verify" tags and have not been reviewed by an Indian advocate. The Hindi and Marathi interface and legal terms are machine translations (marked *MT*) | Review by an Indian advocate and by Hindi and Marathi native speakers before any client demo in India ([Translations](translations.md)) |

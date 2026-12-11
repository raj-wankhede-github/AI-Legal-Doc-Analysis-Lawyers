# Verdictum: product vision and the finished product

Verdictum is a secure, multi-tenant workspace where law firms in Hungary and India turn case documents
into a grounded legal assessment and a reviewable first draft. AI statements point to the page and passage
they came from, and the server checks the quotes. Anything without a verified source is flagged for the
lawyer. Indian firms use the same workspace with the India legal profile: English, Hindi and Marathi
documents, with India categories, prompts and starter templates ([§8.15](#815-the-india-legal-profile-built)).

This document describes:

- who the product is for and why it exists;
- the principles behind it;
- how the finished product looks and behaves, screen by screen, as built in this repository;
- what this first release (v1) delivers compared with the full product roadmap;
- how success could be measured, and what the product deliberately does not do.

> **How to read the status labels**
>
> - **[Built]**: implemented in this repository and covered by automated tests.
> - **[Partial]**: implemented, with a stated limitation.
> - **[Roadmap]**: not implemented. It is a proposal to agree with the client.
>
> The wireframes are drawn from the real React components and the Hungarian UI strings in
> `frontend/src/i18n/locales/hu/*.json`, so they show the interface after choosing *Magyar*. The interface
> opens in English by default; the layout is the same in both languages. The numbers, names and dates in
> them are illustrative. The case shown is the fictional sample case in [`samples/`](../samples/README.md).
> No real person or firm is depicted.

Related documents: [requirements traceability](requirements-traceability.md) ·
[workflows](workflows.md) · [architecture](architecture.md) · [security](security.md) ·
[AI pipeline](ai-pipeline.md) · [glossary](glossary.md) (Hungarian terms used below).

---

## 1. Vision statement

> Give every Hungarian law firm a confidential AI colleague. It reads the whole case file in
> Hungarian and shows its sources for every claim. It drafts in the firm's own templates. It never
> has the last word: the lawyer does.

Verdictum is built around one workflow. The lawyer creates a case (*ügy*), uploads the documents,
lets the system extract and organise them, and runs a guided three-step analysis. The lawyer then
asks follow-up questions with citations, generates a template-based draft (*tervezet*), reviews and
revises it, and exports an editable Word document.

## 2. The problem

Hungarian commercial and civil practice is document-heavy. A typical dispute file contains:

- contracts (*vállalkozási szerződés*);
- handover minutes (*átadás-átvételi jegyzőkönyv*);
- e-mail exports;
- scanned invoices (*végszámla*);
- prior demand letters (*fizetési felszólítás*).

Lawyers face recurring problems with these files:

| Problem | What it costs the firm |
|---|---|
| Facts, dates and amounts are scattered across many files and formats, some of them scanned. | Hours of manual extraction before any legal thinking starts; the risk of missing a date or an amount. |
| Generic AI chat tools invent quotes and citations, and they run on infrastructure the firm cannot vet. | The output cannot be relied on. Using such tools is hard to reconcile with attorney confidentiality (*ügyvédi titoktartás*) and the firm's data-protection duties. |
| Most legal-AI products are English-first. | Hungarian legal terminology, page references (*3. oldal*) and drafting conventions are poorly supported. |
| First drafts of standard submissions (payment demand, statement of claim, defence) are repetitive. | Senior time spent on boilerplate instead of strategy. |
| AI usage costs are opaque. | Partners cannot budget or attribute AI spend per case. |

## 3. Personas

Every persona maps to a real role in the product. There are two kinds of role:

- **Firm roles**: `admin`, `lawyer` and `assistant`.
- **Case roles**: `owner`, `editor` and `viewer`.

The access rules are in `backend/verdictum/api/deps.py` and [workflows.md](workflows.md).

| Persona | Firm role / case role | Goals | What Verdictum gives them |
|---|---|---|---|
| **Partner / responsible lawyer** (*felelős ügyvéd*) | `lawyer` or `admin` / `owner` | Get a defensible view of the case quickly, own the final submission, control who sees the file. | A guided analysis with source chips, case membership control, the right to finalise a draft (*Végleges*), and Word export. |
| **Associate lawyer** (*ügyvéd, ügyvédjelölt*) | `lawyer` / `editor` | Turn the file into facts, issues, an evidence map and a first draft. | The three analysis steps with lawyer guidance, Q&A with citations, drafting from templates, AI revision, manual edits saved as versions. |
| **Legal assistant** (*asszisztens*) | `assistant` / `editor` or `viewer` | Upload and organise documents and prepare the file. | Upload with progress, OCR status, search, and a read-only view where appropriate. An assistant cannot create cases and works only in cases they were added to. |
| **Firm administrator / office manager** | `admin` | Onboard staff, enforce security policy, control AI spend, answer "who did what". | Invitations, roles, MFA enforcement, account unlock and MFA reset, monthly AI budget, usage and costs, the audit log with CSV export, and the job monitor. **No access to case content without membership.** An administrator who adds themselves to a case is audited. |
| **IT / security reviewer, DPO** | not a product user | Assess the hosting, data flows, residency and logging. | A Docker deployment the firm can host itself. The uploaded original files are encrypted at rest (AES-256-GCM); the extracted text, analyses and drafts are stored in PostgreSQL without application-level encryption, behind row-level security, so encrypting the database volume is advisable. The audit log is append-only. The firm can choose between the Anthropic API and AWS Bedrock in an EU region (the Bedrock path is unit-tested but has not yet been run against AWS). See [security.md](security.md). |

## 4. Value proposition

1. **Grounded, or flagged.** In analyses and drafts, the server checks every quote the model cites
   against the passage it claims to come from. The result appears as one of three badges:
   - *Forrással alátámasztva* (supported);
   - *Ellenőrizendő idézet* (quote to check);
   - *Nincs forrás* (no source).

   In Q&A, Claude's native citations are mapped back to the stored passages, and factual-looking
   text without a citation is flagged. The lawyer does not have to guess which statements have a
   checked source. Whether a source really *supports* a statement remains the lawyer's call.
2. **Hungarian first for the legal work.** Every screen is fully translated into Hungarian, and each
   user can choose *Magyar* (saved on the account); the interface opens in English by default. Hindi and
   Marathi interfaces are selectable as machine translations awaiting native review. For a Hungarian firm,
   prompts instruct the model to answer in Hungarian. Page labels follow Hungarian usage (*3. oldal*,
   *¶ 12–18*; the English interface shows *Page 3*). Drafts, and the Hungarian interface, use Hungarian date
   and amount formats (*2026. július 14.*, *43 116 500 Ft*). OCR reads Hungarian documents with Hungarian and
   English language data (`hun+eng`).
3. **India as a second legal profile.** A firm with the India profile works with English, Hindi and
   Marathi documents. Each document is read with its own language's Tesseract models (`eng`, `hin+eng`,
   `mar+eng`) and searched in its own language; the AI writes analyses and answers in the case's language and
   drafts in the template's language. The firm gets India categories, prompts and 25 starter templates. The
   Hindi and Marathi texts are machine-written, and the India legal content awaits review by an advocate
   ([§8.15](#815-the-india-legal-profile-built)).
4. **The firm's templates, the firm's voice.** The administrator maintains the firm's templates, and
   each template can be restricted by:
   - case type (*ügytípus*);
   - procedural stage (*eljárási szakasz*);
   - objective (*cél*).

   Each template mixes AI-written sections with fixed text. Facts the AI cannot find in the documents
   are left as visible `[[HIÁNYZÓ: …]]` (missing) markers instead of being invented (`[[MISSING: …]]` in
   English, Hindi and Marathi drafts).
5. **Confidential by construction.** Each firm is isolated twice: by application-level scoping and, in
   a PostgreSQL deployment, by row-level security. Uploaded files and MFA secrets are encrypted with
   AES-256-GCM; extracted text and AI results are database rows protected by RLS and access control.
   The model has no tools and no agency, and the prompts treat document text as evidence, never as
   instructions.
6. **Predictable cost.** Every AI call is metered with tokens, cache reads, cost, latency and status. It
   is attributed to a user, a case and a purpose, and checked against an optional monthly budget.

## 5. Product principles

| Principle | How it shows up in the product |
|---|---|
| **The lawyer is always in the loop.** | The UI repeats "Minden MI által generált tartalom ügyvédi felülvizsgálatot igényel." (all AI-generated content needs lawyer review). Only a case owner can finalise a draft. The Word export carries a highlighted review notice. |
| **Show the source, not just the answer.** | Each statement has its own source chips. A chip opens the passage in a drawer with the quote highlighted, and from there the lawyer can jump to the exact page. |
| **Never silently degrade.** | When documents exceed the AI context budget, the screen says so (*Részleges elemzés*, partial analysis). Pages without OCR text are marked. Uncited parts of a Q&A answer get a dotted underline. |
| **Explicit gaps beat plausible fiction.** | `[[HIÁNYZÓ: …]]` markers. Missing-evidence lists. In demo content, uncertain provisions are tagged "(ellenőrizendő)" (to be verified). |
| **Least privilege everywhere.** | Case roles gate every content endpoint. Requests for another firm's objects return `404`, so the response does not reveal that they exist. The database app role cannot bypass RLS or modify the audit log. |
| **Reproducibility.** | Every analysis run stores its model, prompt version (e.g. `analysis_facts@2026-10-17.1`), context size (`context_info`), author and a link to its `ai_usage` row with tokens and cost. Draft versions are immutable, and their history can be compared word by word. |
| **Honest status.** | Demo mode is labelled in the header (*DEMÓ MÓD*). This documentation separates what is built from what is planned. |

## 6. The finished product at a glance

```mermaid
flowchart LR
  subgraph V1["Built in v1 - this repository"]
    direction TB
    W["Secure firm workspaces<br/>roles, MFA, audit log"]
    C["Cases and documents<br/>PDF, DOCX, OCR, search"]
    A["Guided analysis<br/>facts, issues, evidence"]
    Q["Questions and answers<br/>with native citations"]
    D["Template drafting<br/>review, revise, versions"]
    X["Editable Word export"]
    U["Usage, costs and budgets"]
    L["Legal profiles HU and IN<br/>hu, en, hi, mr documents"]
  end
  subgraph RM["Roadmap - proposed"]
    direction TB
    R1["Browser E2E tests in CI<br/>and for more workflows"]
    R2["E-mail invitations, malware scanning"]
    R3["Large-case retrieval<br/>embeddings or hybrid search"]
    R4["Firm letterhead and tables in DOCX"]
    R5["Linked legal sources<br/>statutes and case law"]
    R6["SSO and document-management integrations"]
  end
  W --> C
  L --> C
  C --> A
  C --> Q
  C --> D
  A --> D
  D --> X
  A --> U
  Q --> U
  D --> U
```

Drafting reads the case documents and, when they exist, the latest successful analysis results
(`analysis_context` in `backend/verdictum/services/drafting.py`). Every AI call is metered in the usage
report.

## 7. A lawyer's day with Verdictum

The journey below follows one working day on the sample dispute: a contractor claims its unpaid
final invoice, and the customer sets off a delay penalty. In the scores, 5 means effortless and 1
means painful. They reflect the intended experience, not measured user research.

```mermaid
journey
  title One working day of a litigation lawyer with Verdictum
  section Morning
    Sign in with password and authenticator code: 4: Lawyer
    Check open cases on the dashboard: 4: Lawyer
    Create the case and add the assistant as editor: 4: Lawyer
    Upload the client documents: 4: Lawyer, Assistant
    Scanned invoice is read by OCR in the background: 3: System
  section Late morning
    Run step 1 facts and parties: 5: Lawyer
    Run step 2 legal issues with own guidance: 4: Lawyer
    Run step 3 evidence and gaps: 5: Lawyer
  section Afternoon
    Ask follow-up questions and open the cited passages: 5: Lawyer
    Generate a payment demand from the firm template: 4: Lawyer
    Review flagged paragraphs and fill missing data: 3: Lawyer
    Ask the AI to revise one section with feedback: 4: Lawyer
  section End of day
    Compare versions and send the draft to review: 4: Lawyer
    Partner finalises the draft and exports it to Word: 5: Partner
    Administrator checks AI costs and the audit log: 4: Admin
```

---

## 8. Screen-by-screen walkthrough

The application is a single-page React app (`frontend/src/router.tsx`). Every screen below exists in
this build, unless a part of it is marked **[Roadmap]**. Screenshots of the running product, captured in
offline demo mode with fictional data, are in [screenshots.md](screenshots.md).

### 8.1 Sign-in, two-step verification and invitations **[Built]**

**Routes:**

- `/login` (`frontend/src/pages/LoginPage.tsx`)
- `/login/add` (the same page in *Add another account* mode while signed in)
- `/login/mfa` (`MfaPage.tsx`)
- `/invite/:token` (`InviteAcceptPage.tsx`)

The login page is split in two:

- **Left: a deep-navy brand panel** with the wordmark, the tagline and three value statements:
  - sources (*Forrásokkal alátámasztott elemzés*);
  - templates (*Sablonalapú beadványtervezés*);
  - isolation and encryption (*Irodai szintű adatelkülönítés és titkosítás*).
- **Right: the sign-in card**, with the language dropdown in the corner (English by default, Magyar,
  Hindi and Marathi; the last two marked *MT* as machine translations).

On small screens the brand panel is hidden, and the tagline appears above the sign-in card instead.

```text
+---------------------------------------------+---------------------------------------------+
| VERDICTUM                                   |                                [ Magyar v ] |
|                                             |                                             |
| Jogi dokumentumelemzés és beadvány-         |   +-------------------------------------+   |
| tervezés ügyvédi irodák számára             |   | Bejelentkezés                       |   |
|                                             |   | Jelentkezzen be irodai fiókjával.   |   |
| ["] Forrásokkal alátámasztott elemzés       |   |                                     |   |
|     Minden megállapítás az iratok pontos    |   | E-mail-cím                          |   |
|     oldalára és szövegrészére hivatkozik;   |   | [ nev@iroda.hu                    ] |   |
|     az alátámasztatlan állításokat a        |   | Jelszó                              |   |
|     rendszer megjelöli.                     |   | [ ****************            (o) ] |   |
|                                             |   |                                     |   |
| [#] Sablonalapú beadványtervezés            |   | [          Bejelentkezés          ] |   |
|     Ügytípus, eljárási szakasz és cél ...   |   |                                     |   |
|                                             |   | Fiókot az irodája adminisztrátora   |   |
| [L] Irodai szintű adatelkülönítés és        |   | hoz létre meghívóval; nyilvános     |   |
|     titkosítás                              |   | regisztráció nincs.                 |   |
|                                             |   +-------------------------------------+   |
| (shield) Minden MI által készített jogi     |   (lock) Védett munkamenet · kétlépcsős     |
| munkaterméket ügyvéd vizsgál felül.         |          azonosítás támogatott              |
+---------------------------------------------+---------------------------------------------+
```

**Behaviour**

- **No public registration.** Users join only through a one-time invitation link that an
  administrator creates. The link is valid for 72 hours. On the invitation page the user sets a full
  name and a password; the password rules are shown as a live checklist (*Jelszókövetelmények*).
- **Second step.** If the user has two-step verification (*Kétlépcsős azonosítás*), the next screen
  asks for the 6-digit code from the authenticator app. Instead, the user can choose *Helyreállítási
  kód használata* and enter a one-time recovery code in the `xxxx-xxxx` format.
- **Wrong code.** A wrong code shows "A megadott kód érvénytelen vagy lejárt. Próbálja újra." and the
  user stays on the page. Code attempts are rate-limited per session and per user.
- **Lockout.** After five failed sign-ins the account is locked for 15 minutes. Each further failure
  doubles the lock, up to 4 hours. An administrator can unlock the account. Unknown e-mail addresses get
  the same treatment, so the response does not reveal whether an account exists. The message says how long
  to wait, rounded up, e.g. "Próbálja újra 15 perc múlva." (try again in 15 minutes).
- **Session expiry.** By default a session ends after 30 minutes of inactivity or 12 hours in total
  (`VERDICTUM_SESSION_IDLE_MINUTES`, `VERDICTUM_SESSION_ABSOLUTE_HOURS`). The user then returns to the
  login page with the notice "A munkamenete lejárt. Kérjük, jelentkezzen be újra."
- **Several accounts** (since 2026-11-04). *Másik fiók hozzáadása* (add another account, `/login/add`) signs in
  one more account while the current one stays signed in, up to three accounts per browser, also of different
  firms. When the browser still holds accounts but none is active (the active one was signed out or ended), the
  login page lists them under *Folytatás ezzel a fiókkal* (continue as), one click each, above the form.

### 8.2 Application shell **[Built]**

The shell is `frontend/src/layout/AppLayout.tsx`, built on a Mantine AppShell.

**Header**

- the Verdictum wordmark;
- a gold **DEMÓ MÓD** badge whenever the offline demo AI provider is active. Its tooltip explains that
  the Claude API is not switched on;
- the language dropdown: English (the default), Magyar, Hindi and Marathi; Hindi and Marathi carry an
  *MT* badge (machine translation, native review pending). The choice is saved to the user's profile and on
  the device;
- a light/dark mode toggle;
- the user menu, showing name, firm and role, with *Fiókváltás* (switch account: the other accounts signed in
  in this browser, with name, firm and e-mail, each on its own line), *Másik fiók hozzáadása* (add another
  account; disabled with *Legfeljebb 3 fiók* once three are signed in), *Fiók biztonsága* (account security),
  *Kijelentkezés* (sign out) and, with more than one account, *Kijelentkezés minden fiókból* (sign out of all
  accounts). Switching moves every
  tab of the browser to the other account's dashboard. *Kijelentkezés* ends the current account only; when another
  account takes over, the notice names both, otherwise *Sikeresen kijelentkezett.* (signed out) appears. Either
  appears only once the server has ended the session; when that fails, the user stays signed in and a red notice
  says to try again.

On a phone (below 768 px) the header keeps only the menu button, the wordmark, the language dropdown and the
user menu (as an avatar). The demo badge and the light/dark switch move into a *Fiók* (account) section of the
menu drawer, which also offers the account switcher, *Másik fiók hozzáadása*, account security, sign-out and, with
several accounts, sign-out of all accounts, so they stay in reach.

Each page sets its own browser tab title in the interface language, e.g. *Ügyek – Verdictum*. Pages about
one case, document or draft use a generic name (*Ügy részletei*, *Dokumentum*), so client names do not end up in
the browser history.

**Left navigation**

- *Irányítópult* (dashboard), *Ügyek* (cases) and *Sablonok* (templates). Every firm user can read the
  templates; only administrators can edit them.
- For administrators, an **ADMINISZTRÁCIÓ** group with:
  - *Felhasználók* (users);
  - *Használat és költségek* (usage and costs);
  - *Naplózás* (audit log);
  - *Feladatok* (jobs);
  - *Beállítások* (settings).
- At the foot of the menu, the permanent reminder "Minden MI által generált tartalom ügyvédi
  felülvizsgálatot igényel." and the version (`Verdictum v0.1.0`).

### 8.3 Dashboard **[Built]**

The dashboard is `frontend/src/pages/DashboardPage.tsx`.

```text
+--------------------------------------------------------------------------------------------+
| = VERDICTUM                      [DEMÓ MÓD] [Magyar v] (moon)  (MM) Dr. Minta Mária      v |
+----------------------+---------------------------------------------------------------------+
| > Irányítópult       | Irányítópult                                            [+ Új ügy]  |
|   Ügyek              | Jó napot, Dr. Minta Mária!                                          |
|   Sablonok           |                                                                     |
|                      | +---------------------+ +---------------------+ +-----------------+ |
| ADMINISZTRÁCIÓ       | | Nyitott ügyeim      | | Dokumentumok a      | | MI-költség ebben| |
|   Felhasználók       | |                  4  | | nyitott ügyeimben   | | a hónapban      | |
|   Használat és       | |                     | |                 23  | |       12,40 USD | |
|     költségek        | +---------------------+ +---------------------+ | [====-------]   | |
|   Naplózás           |                                                 | Havi keret:     | |
|   Feladatok          | Nyitott ügyeim                     Összes ügy ->| 50,00 USD · ... | |
|   Beállítások        |                                                 +-----------------+ |
|                      | +-------------------------+ +-------------------------+ +---------+ |
|                      | | Építő-Mester Kft. kontra| | ...                     | | ...     | |
|                      | | Lakóház Beruházó Zrt. — | |                         | |         | |
|                      | | vállalkozási díj ...    | |                         | |         | |
|                      | | KT/2026/0412 · Építő-   | |                         | |         | |
|                      | | Mester Kft.             | |                         | |         | |
|                      | | [Gazdasági jog]         | |                         | |         | |
|                      | | [Peren kívüli szakasz]  | |                         | |         | |
|                      | | 5 dokumentum            | |                         | |         | |
|                      | |            [Tulajdonos] | |                         | |         | |
|----------------------| | Módosítva: 2026. okt.   | |                         | |         | |
| Minden MI által      | | 17. 10:42               | |                         | |         | |
| generált tartalom .. | +-------------------------+ +-------------------------+ +---------+ |
| Verdictum v0.1.0     |                                                                     |
+----------------------+---------------------------------------------------------------------+
```

- **Greeting.** The greeting depends on the time of day (*Jó reggelt / Jó napot / Jó estét*).
- **Tiles.** Two tiles count the user's open cases and the documents in them, all of them however many
  there are (an administrator's own cases only, not every case of the firm).
- **AI-cost tile (administrators only).** It shows this month's spend. When a monthly budget is set,
  it also shows a progress bar.
- **Case cards.** Up to nine of the user's open cases are shown as cards. Each card has the reference
  number, the client, case-type and stage badges, the document count, the user's case role and the
  last change.
- **New case.** *Új ügy* opens the create-case dialog. It is available to the `admin` and `lawyer`
  firm roles. With no open case, an assistant, who cannot create cases, is asked to have a colleague add
  them to one instead.

### 8.4 Cases list and case creation **[Built]**

The cases list is `CasesPage.tsx`, with `CasesTable.tsx` and `CreateCaseModal.tsx`.

**The list**

- A searchable, paginated table with the columns *Ügy megnevezése*, *Ügyszám*, *Ügyfél*, *Ügytípus*, *Eljárási szakasz*,
  *Dokumentumok* and *Utoljára módosítva* (and *Következő tárgyalás* in an India-profile firm). Under each title, badges
  show the user's role in the case (*Tulajdonos*, *Szerkesztő*, *Megtekintő*; read out as *Saját szerepkör: Tulajdonos*)
  and a closed or archived status. The role had a column of its own until 2026-11-17; under the title it lets an Indian
  firm's list fit its card from a 1366 px wide window and a Hungarian one from 1280 px
  ([OB-28](open-bugs.md#ob-28-at-1440-px-the-case-list-of-an-indian-firm-runs-past-its-card)); narrower windows scroll
  the table sideways.
- The column headers *Ügy megnevezése*, *Ügyszám*, *Ügyfél*, *Ügytípus*, *Eljárási szakasz*, *Utoljára módosítva*
  (and *Következő tárgyalás* in an India-profile firm) sort the list; a second click turns the order around, and
  the sorted header carries `aria-sort`. Next to the status filter, a case type and a procedural stage filter
  offer the firm's categories in the interface language (deactivated ones marked as such).
- The status filter defaults to *Nyitott*; *Összes* shows every status. Filters and the sort live in the URL. A page
  number past the last page (an old link, or cases closed in the meantime) moves to the last page that
  exists.
- Members see their own cases. Administrators see every case of the firm; where they are not a member,
  *Nem tag* stands under the title.

**The create dialog** (*Új ügy létrehozása*) asks for:

- the case name;
- the reference number;
- the client;
- the opposing party (*ellenérdekű fél*);
- the case type and procedural stage, chosen from the firm's own categories;
- a description.

The name, case type and procedural stage are required; the other fields are optional. Because the
type and stage must be active categories of the firm, a new firm has to create its categories before
the first case can be opened (see 8.12). The creator becomes the case **owner** (*Tulajdonos*).

### 8.5 Case page: header, overview and members **[Built]**

The case page is `CaseDetailPage.tsx`. The header (`CaseHeader.tsx`) shows:

- breadcrumbs;
- the case title with a status badge;
- the reference number, client and opposing party on one line;
- the case-type and stage badges;
- member avatars;
- a role badge, e.g. *Saját szerepkör: Tulajdonos*, or the orange *Nem tag – adminisztrátor* for an
  administrator who is not a member.

The tabs, which are bound to the URL, are:

- *Áttekintés* (overview);
- *Dokumentumok* (documents);
- *Elemzés* (analysis);
- *Kérdések és válaszok* (questions and answers);
- *Tervezetek* (drafts);
- *Tagok* (members).

The documents, Q&A, drafts and members tabs carry count badges; the analysis tab does not.

- **Overview** (`OverviewTab.tsx`) shows:
  - the case data, which the owner can edit;
  - content counters;
  - a five-step **workflow progress** (*Munkafolyamat*): *Dokumentumok feltöltése → Tényállás feltárása
    → Jogi kérdések → Bizonyítékok értékelése → Beadványtervezet*. Each step is marked *Kész*,
    *Folyamatban*, *Következő lépés* or *Hátravan*, and a "continue" button leads to the next step;
  - for owners, a red-bordered danger zone for deleting the case.
- **Members** (`MembersTab.tsx`) is where owners and administrators add users and assign case roles:
  - *Megtekintő* (viewer): can read the case content;
  - *Szerkesztő* (editor): can upload, run AI analysis and create drafts;
  - *Tulajdonos* (owner): can also manage members and edit or delete the case.

  Beyond this summary, only owners can delete documents and drafts and finalise a draft, and only
  editors and owners can export to Word; the full matrix is in [workflows.md](workflows.md). Any
  member can leave a case, but the last owner cannot be removed or demoted.
- **Administrators without membership** see the case data and the members tab. The documents,
  analysis, Q&A and drafts tabs show a locked panel: "Ez a tartalom csak az ügy tagjai számára érhető
  el." (this content is available to case members only), with a link to the members tab. There, a
  "Hozzáadom magam az ügyhöz" (add me to the case) form lets the administrator join with a chosen case
  role (default: viewer). The action is audited (`case.member.added` with `self_added: true`), and the
  other members can see the new member.

### 8.6 Documents tab and document viewer **[Built]**

The documents tab is `features/documents/DocumentsTab.tsx`. The viewer is
`pages/DocumentPage.tsx` with `DocumentViewer.tsx`.

```text
Ügyek / Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — vállalkozási díj megfizetése
Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — vállalkozási díj megfizetése      [Nyitott]
Ügyszám: KT/2026/0412 · Ügyfél: Építő-Mester Kft. · Ellenérdekű fél: Lakóház Beruházó Zrt.
[Gazdasági jog] [Peren kívüli szakasz]                   (MM)(SP) [Saját szerepkör: Tulajdonos]
+------------+------------------+---------+----------------------+------------+--------------+
| Áttekintés | Dokumentumok (5) | Elemzés | Kérdések és válaszok | Tervezetek | Tagok (2)    |
+------------+==================+---------+----------------------+------------+--------------+
+-- Dokumentum feltöltése -------------------------------------------------------------------+
|  A dokumentum nyelve  [ Magyar v ]                                                         |
|  : - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -  :    |
|  :  Húzza ide a fájlokat, vagy kattintson a tallózáshoz                               :    |
|  :  PDF vagy DOCX, fájlonként legfeljebb 25 MB. A szkennelt dokumentumokat a rendszer :    |
|  :  szövegfelismeréssel dolgozza fel.                                                 :    |
|  : - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -  :    |
|  Feltöltések                                                                               |
|  04_levelezes.docx              [##########------]  Feltöltés… 64%        [Megszakítás]    |
|  05_fizetesi_felszolitas.pdf    Feltöltve, a feldolgozás elindult                          |
+--------------------------------------------------------------------------------------------+
+-- Keresés a dokumentumokban ---------------------------------------------------------------+
|  [ késedelmi kötbér                                                     ]  [ Keresés ]     |
|  Találatok: 3                                                                              |
|  01_vallalkozasi_szerzodes.pdf · 3. oldal                                                  |
|    "… A [késedelmi kötbér] mértéke a nettó Vállalkozói Díj 0,5%-a minden késedelmes        |
|    naptári nap után, legfeljebb azonban …"                                                 |
+--------------------------------------------------------------------------------------------+
+-- Az ügy dokumentumai  [5 dokumentum]  (o) A feldolgozás állapota automatikusan frissül. --+
| Fájlnév                 Állapot             Nyelv   OCR    Oldalak     Méret  Feltöltötte  |
| 01_vallalkozasi_szerz…  [Kész]              Magyar  –      4           …      Dr. Minta M. |
| 02_atadas_atveteli_j…   [Kész]              Magyar  –      Blokkok: …  …      Dr. Minta M. |
| 03_vegszamla_szkenn…    [Kész]              Magyar  [OCR]  1           …      Dr. Minta M. |
| 04_levelezes.docx       [Feldolgozás alatt] Magyar  –      –           …      Dr. Minta M. |
| 05_fizetesi_felszo…     [Feldolgozásra vár] Magyar  –      –           …      Dr. Minta M. |
|                                        (download) (Törlés: owners only)                    |
+--------------------------------------------------------------------------------------------+
```

**Upload**

- Editors and owners can upload. Files are dropped onto a dropzone, or picked with the file browser.
- *A dokumentum nyelve* (the document language) is chosen above the dropzone: Hungarian or English in a
  Hungarian firm, English, Hindi or Marathi in an India-profile firm. It defaults to the case's language,
  then the firm's default, and selects the OCR models, the search configuration and the page labels. Hints
  under it say when the deployment has no OCR model for the language and, for Hindi and Marathi, whether AI
  vision re-reads uncertain scans.
- Uploads run one after another. Each file shows its own progress bar and can be cancelled.
- The browser checks the extension and the size first; the server then validates the file again in
  depth. The defaults are 25 MB per file (`VERDICTUM_MAX_UPLOAD_MB`), 500 pages per document
  (`VERDICTUM_MAX_PAGES`) and 100 uploads per user per hour.
- Downloading the original file is audited (`document.downloaded`).

**Processing**

- The list refreshes automatically while a document is in the *Feldolgozásra vár* or *Feldolgozás
  alatt* state.
- Scanned pages are OCR-processed and get an **OCR** badge.
- Warnings are shown under the file name:
  - *Szövegfelismerés nem érhető el*: OCR is not installed. This happens on a developer machine
    without Tesseract; the Docker image includes Tesseract (`hun`, `eng`, `hin`, `mar`, and `mar_best`, which
    corrects व read as ब on Marathi scans).
  - *Bizonytalan szövegfelismerés*: OCR confidence is low (below 60; for Hindi and Marathi below 83).
  - *Az OCR-nyelv nem érhető el* (OCR language not available): the deployment has no Tesseract model for the
    document's language, so scanned pages have no text.
  - *Lehet, hogy hibás a nyelv* (the language may be wrong): the text looks like another script or language
    than the chosen one (Latin against Devanagari, Hungarian against English, or Hindi against Marathi on
    strong evidence). When the detected language is allowed for the firm, the viewer offers editors and owners
    a one-click *Szövegfelismerés újra, ezzel a nyelvvel: …* (re-run OCR as …), which processes the document
    again in it.
  - *A szövegréteg olvashatatlan lehet* (the text layer may be unreadable): a Hindi or Marathi PDF whose text
    layer has split words or a legacy font (Shree-Lipi, Kruti Dev), which a Tesseract re-read could not
    replace.
  - *Lehetséges másolat*: the same file already exists in the case.
  - *Sikertelen szövegfelismerés* (text recognition failed): OCR stopped with an error on some scanned pages,
    which therefore have no text.
  - *Nincs kinyerhető szöveg* (no text found): nothing could be extracted, so search and the AI features
    cannot use the document.
  - *Aktív tartalom a PDF-ben* (active content in the PDF): the PDF contains JavaScript or embedded files,
    which Verdictum never runs or extracts.

  Each warning has a translated label and a tooltip that explains it.
- A rejected or failed file shows a translated error, e.g. an encrypted PDF, macros in a Word file, a
  suspicious archive, or an empty file (*A fájl üres.*).

**Search**

- The search runs across all ready documents of the case, each passage in its own language. On PostgreSQL it
  uses full-text search with the `hungarian` configuration for Hungarian passages (word-stem matching),
  `english` for English ones and a Devanagari-folded `simple` configuration with stem prefixes for Hindi and
  Marathi ones; Hungarian and English words also match by stem prefix, which the SQLite development database
  uses alone. It also supports `"exact phrases"`, `-exclusions` and identifiers such as
  `EM-2026/0147`. The Cases page searches the documents of all of a user's cases at once, with the hits grouped
  by case.
- Digits are script-neutral: a query with Devanagari digits (`००४५१२`) also finds the number written in Latin
  digits (`004512`) in every language, and in Hindi and Marathi passages the two digit forms always match.
- The list shows the first 20 hits and says so when more passages match (*Az első 20 találat. További
  szavakkal szűkítheti a keresést.*). A query of very common words only (such as *mint*) is answered with a
  hint that they are too common to be searched on their own.
- Each hit links straight to the right page, with the passage highlighted. Snippets are plain text, so
  markup in a document is shown literally. The query and its results are kept when the lawyer opens a hit
  and comes back, until *Keresés törlése* (clear search) or sign-out.

**Viewer**

- A page list on the left. Each page shows its method (*Szövegréteg* for a text layer, *OCR*,
  *AI-átírás* for vision OCR, *Word-bekezdések* for Word paragraphs) and, for OCR pages, an *OCR NN%*
  confidence badge. The badge turns orange below the document language's low-confidence threshold (60; 83 for
  Hindi and Marathi), the same threshold that gives the document its warning.
- A Word file has no fixed pages: the page list shows its paragraph blocks (up to 12 paragraphs each,
  e.g. *¶ 1–12*), the documents list counts them as *Blokkok: N* and the viewer's header as
  *Bekezdésblokkok: N*.
- The page text on the right, with previous and next navigation and *Eredeti letöltése* (download the
  original). Devanagari text is drawn with the bundled Noto Sans Devanagari font.
- *Folyó szöveg* (flow text, on by default, remembered on the device) joins the layout line breaks of a PDF
  page (text layer, OCR or AI transcription) into running text for reading: a line break becomes a space unless
  the line before or after it is blank, the next line starts a numbered point or list item (`1.`, `6.2.`, `a)`,
  `(iv)`, `-`, `•`, `§`, also `१.` and `क)`), or either line is a heading in capitals. Switched off, the page
  shows its original lines; Word paragraphs are never joined. It changes only the display, one character for
  one: the stored text, the quotes and their verification, the highlighted passage and search offsets stay as
  they are.
- A link from a source chip scrolls to the cited passage and highlights it. A link from a search hit is
  announced to screen readers as a search hit, not as a cited passage, and carries the query: the words the
  search matched are marked in the page's passages (the server's matching, so *kötbért* is marked for
  *kötbér*, and `००४५१२` for `004512`), also on the next pages the lawyer turns to.
- Every document in the list opens the viewer. A failed one shows its error, and one still waiting or being
  processed shows a notice and refreshes itself when it is ready.
- The document's language as a badge and, for editors and owners of a processed or failed document, *Nyelv
  módosítása…* (change the language): the document is processed again in the new language, and source links
  in earlier analyses, answers and drafts then open the page instead of the exact passage. The warnings of the
  previous run are dropped, and the viewer shows the new text once processing ends, also in another open tab.
  If a colleague started processing in the meantime, the dialog stays open and says so.

**[Roadmap]**

- A rendered page image or PDF preview. Today the viewer shows extracted text; the original file can
  be downloaded.
- More input formats: legacy `.doc`, images and e-mail files.

### 8.7 Guided analysis: facts, legal issues, evidence **[Built]**

The analysis tab is `features/analysis/AnalysisTab.tsx`, with the result views in
`features/analysis/results/*.tsx`.

The analysis has three steps, shown in a Mantine stepper:

1. *Tények és felek* (facts and parties)
2. *Jogi kérdések* (legal issues)
3. *Bizonyítékok és hiányok* (evidence and gaps)

The icon of each step shows its live state: *Még nem futott* (not yet run), *Folyamatban…* (running),
*Elkészült* (done) or *Sikertelen* (failed). Each step runs as a background job and can be re-run.
Every run is stored and can be picked from the run history (*Futtatási előzmények*).

```text
MI-elemzés
Irányított, háromlépéses elemzés az ügy feldolgozott iratai alapján. Minden megállapításhoz
ellenőrzött forrásidézet tartozik.
(i) Az MI által generált tartalom ügyvédi felülvizsgálatot igényel.

  [x]----------------------------[x]----------------------------[ 3 ]
  1. Tények és felek             2. Jogi kérdések               3. Bizonyítékok és hiányok
  Elkészült                      Elkészült                      Még nem futott

+--------------------------------------------------------------------------------------------+
| Az MI az ügy irataiból összegyűjti a feleket, az események időrendjét, a releváns          |
| összegeket és a felek állításait, valamint jelzi a nyitott kérdéseket. ...                 |
| Ügyvédi iránymutatás                                                                       |
| [ Pl. Vizsgálja kiemelten a kötbérigény jogalapját és a beszámítás lehetőségét.          ] |
|                                                                  0 / 4000 karakter         |
| [ Újrafuttatás ]   Minden futtatás új, külön elmentett eredményt hoz létre, és             |
|                    MI-költséggel jár.                                                      |
+--------------------------------------------------------------------------------------------+
Futtatási előzmények  [ 2026. okt. 17. 10:42 · Sikeres · Dr. Minta Mária                  v ]

+-- Forrásellenőrzés ------------------------------------------------------------------------+
| 52 állításból 52 forrással alátámasztva, 0 ellenőrizendő, 0 forrás nélkül                  |
| Az elemzés az ügy összes (41) iratszakaszát figyelembe vette.                              |
+--------------------------------------------------------------------------------------------+

Az ügy összefoglalása
  Az Építő-Mester Kft. (Vállalkozó, az iroda ügyfele) és a Lakóház Beruházó Zrt.
  (Megrendelő) 2026. február 10-én LB-VSZ-2026/004 számon vállalkozási szerződést kötött ...

Felek és érintettek
  Név                     Szerep                            Források
  Építő-Mester Kft.       vállalkozó – az iroda ügyfele     [v Forrással alátámasztva]
                                                            [02_atadas_atveteli_jeg….docx · ¶ 1–6]
                                                            [01_vallalkozasi_szerzodes.pdf · 1. oldal]
Események időrendje
  o  2026. február 10.
  |  A felek Budapesten megkötötték az LB-VSZ-2026/004 számú vállalkozási szerződést ...
  |  [v Forrással alátámasztva] [01_vallalkozasi_szerzodes.pdf · 4. oldal]
  o  2026. február 26.
  |  A Megrendelő állítása szerint ezen a napon személyesen átadta a jóváhagyott kiviteli
  |  terveket ... Az állítást irat nem igazolja, a Vállalkozó vitatja.
  |  [v Forrással alátámasztva] [04_levelezes.docx · ¶ 8–14]
Releváns összegek
  48 500 000 Ft   A Szerződés szerinti nettó átalánydíj ...         [v ...] [01_… · 2. oldal]
A felek állításai és követelései   (A felek előadása – nem megállapított tény.)
Iratok áttekintése · Nyitott kérdések

Modell: … · Prompt: analysis_facts@2026-10-17.1 · Költség: … · Tokenek: … · Futtatta: …
```

**What the lawyer sees in each step**

1. **Facts and parties**:
   - a case summary;
   - a parties table (name, role, identifiers);
   - a dated timeline, in which each date is shown only as precisely as the document gives it;
   - the relevant amounts;
   - each side's claims, marked as assertions, not established facts;
   - a short overview of each document;
   - open questions.
2. **Legal issues** (accordion, fully expanded by default). Each issue has:
   - a title;
   - a position-strength badge: *Erős pozíció* (strong), *Közepes pozíció* (moderate), *Gyenge
     pozíció* (weak) or *Bizonytalan* (unclear);
   - the legal basis (*Jogszabályi háttér*), with the standing hint "A megjelölt jogszabályhelyeket
     minden esetben ellenőrizze." (always check the cited provisions);
   - supporting points and counter-arguments, each with sources;
   - the evidence needed.
3. **Evidence and gaps**:
   - an orange-bordered *Hiányzó bizonyítékok* (missing evidence) panel, sorted by priority;
   - a purple-bordered *Ellentmondások* (contradictions) panel;
   - a claim table with status badges: *Alátámasztott* (supported), *Részben alátámasztott* (partly
     supported), *Nem alátámasztott* (unsupported) and *Ellentmondásos* (contradicted).

```text
2. Jogi kérdések                                                     [ Összes becsukása ]
v A végszámla szerinti vállalkozói díj esedékessége                   [Erős pozíció]
    Jogszabályi háttér: Ptk. 6:238. § · Szerződés 4.4–4.5. pont · Ptk. 6:247. § (ellenőrizendő)
    A megjelölt jogszabályhelyeket minden esetben ellenőrizze.
    Az ügyfél pozícióját erősítő érvek
      - A Megrendelő a Munkát 2026. július 14-én átvette ...   [v Forrással ...] [02_… · ¶ 1–6]
    Lehetséges ellenérvek
      - ...                                                    [! Ellenőrizendő idézet] [04_…]
    Szükséges bizonyítékok
      - A végszámla kézbesítésének igazolása
> Pótmunka ellenértéke írásbeli megrendelés hiányában                  [Gyenge pozíció]

3. Bizonyítékok és hiányok
+== Hiányzó bizonyítékok  (Prioritás szerint rendezve) ========================= orange ====+
| [Magas prioritás] A kiviteli tervek átadás-átvételi elismervénye és az e-napló bejegyzése |
|                   Miért szükséges: ...                                                    |
| [Magas prioritás] Közös helyszíni bejárási jegyzőkönyv a hiánypótlás elvégzéséről         |
+===========================================================================================+
+== Ellentmondások  (Egymásnak ellentmondó iratrészek) ========================= purple ====+
| A kiviteli tervek átadásának időpontja: a Vállalkozó szerint 2026. március 18., a         |
| Megrendelő szerint 2026. február 26.        [04_levelezes.docx · ¶ …] [05_… · 1. oldal]   |
+===========================================================================================+
Állítások és bizonyítottságuk
  Állítás                                                Értékelés                Források
  A Vállalkozó 14 napos késedelemmel teljesített ...     [Ellentmondásos]         [...]
  A pótmunkát (nettó 2 400 000 Ft) a Megrendelő ...      [Nem alátámasztott]      [...]
  A késedelmi kamat 2026. augusztus 15-től jár.          [Részben alátámasztott]  [...]
```

**Source chips and grounding**

- **Badge and chips.** Every sourced statement carries a support badge, followed by one chip per
  source. A chip reads "shortened file name · page label".
- **Hover and click.** Hovering a chip shows the quote and whether it was verified. A click opens the
  source drawer (see 8.8).
- **Chip colours.**
  - Navy: a verified quote.
  - Orange: a quote that could not be matched exactly (*Nem ellenőrzött idézet*).
  - Red and disabled: a reference to a passage that was not part of the request (*Ismeretlen forrás*).
  - Grey: the cited document was deleted from the case after the run (*Dokumentum törölve*). The drawer
    then shows the stored quote, without an error.
- **Review banner.** Above each result, a *Forrásellenőrzés* (source check) banner counts how many
  statements are supported, need checking, or have no source. When a cited document was deleted since the
  run, a further line counts the statements that cite it; the run's own counts stay as they were.
- **Partial analysis.** If the documents did not fit the context budget, the banner says *Részleges
  elemzés* and gives the number of passages that were included.

**Steering and reproducibility**

- **Who can run.** Editors and owners start runs. Every AI request counts against a shared limit of
  30 AI calls per user per hour and is checked against the firm's monthly budget before it is queued.
- **Lawyer guidance.** Each step accepts optional guidance (*Ügyvédi iránymutatás*, up to 4,000
  characters). The UI and the prompts state that guidance sets the focus but does not override what
  the documents say.
- **Building on earlier steps.** Steps 2 and 3 receive the latest successful results of the earlier
  steps as compact JSON in which only the verified quotes are kept as sources (`prompt_view` in
  `backend/verdictum/ai/verification.py`).
- **Recommended order.** Steps 2 and 3 show a "Javasolt sorrend" (recommended order) notice when the
  earlier steps have not run. They also show "Frissült az előző lépés" (the previous step was updated)
  when a re-run made a later result outdated.
- **Run footer.** The footer of each result records the model, the prompt version, the cost, the
  tokens, and who ran it and when.
- **Viewers.** A user with the viewer role sees the results read-only.

### 8.8 Questions and answers with citations, and the source drawer **[Built]**

The Q&A tab is `features/qa/QATab.tsx`. The drawer is `components/SourceDrawer.tsx`.

```text
+--------------------------------------------------------+-----------------------------------+
| Kérdések és válaszok                                   | (doc) Forrásszakasz           [x] |
| Kérdezzen az ügy irataiból – a válaszok forrás-        |                                   |
| megjelöléssel érkeznek, minden hivatkozás megnyitható. | DOKUMENTUM                        |
|                                                        | 02_atadas_atveteli_jegyzokonyv.   |
|            +-----------------------------------------+ | docx                              |
|            | Mikor történt a műszaki átadás-átvétel? | | [¶ 1–6] [v Ellenőrzött idézet]    |
|            |               Dr. Minta Mária, 10:58    | |                                   |
|            +-----------------------------------------+ | HIVATKOZOTT IDÉZET                |
| +----------------------------------------------------+ | | „… a Munkát a mai napon …       |
| | (*) Válasz                                         | | |  átveszi …”                     |
| | A műszaki átadás-átvétel 2026. július 14-én        | |                                   |
| | történt [1]. A Megrendelő a Munkát három           | | A SZAKASZ SZÖVEGE                 |
| | hiányosság kijavításának feltételével vette át [2].| | +-------------------------------+ |
| |                                                    | | | … Megrendelő [a Munkát a mai  | |
| | FORRÁSOK                                           | | | napon … átveszi] …            | |
| | 1. 02_atadas_atveteli_jegyzokonyv.docx · ¶ 1–6     | | +-------------------------------+ |
| | 2. 02_atadas_atveteli_jegyzokonyv.docx · ¶ 7–9     | |                                   |
| | Modell: …                                          | | -> Megnyitás a dokumentumban      |
| +----------------------------------------------------+ |                                   |
| [ Tegyen fel kérdést az ügy irataival kapcsolatban…  ] |                                   |
| 0 / 2000 karakter     Küldés: Ctrl + Enter             |                                   |
|                                    [ Kérdés küldése ]  |                                   |
+--------------------------------------------------------+-----------------------------------+
```

**Behaviour**

- **Chat layout.** The conversation reads top-down: questions on the right, answers on the left.
- **Numbered citations.** Citations are numbered chips (`[1]`, `[2]`) placed right after the part of
  the answer they support. A numbered source list follows each answer.
- **Native citations.** On the Claude API the citations come from Anthropic's citations feature. Each
  passage is sent as its own citable block, and the server maps every returned citation back to the
  stored passage; citations that point outside the request are dropped. The cited text is taken from
  the supplied passages, so these chips show as verified. The model never sees database ids.
- **Uncited content.** When part of an answer looks factual (it contains digits, dates or amounts, or
  is longer than 60 characters) but has no citation, a yellow notice says
  "A válasz egyes részei nem hivatkoznak forrásra — ellenőrizze." (parts of the answer do not cite a
  source, check them). The uncited text gets a dotted orange underline.
- **No answer.** When nothing in the documents answers the question, the prompt tells the model to say
  so. In demo mode
  it reads "A feltöltött dokumentumok alapján erre nem található válasz." (no answer can be found in
  the uploaded documents).
- **Empty case.** An empty Q&A history offers clickable example questions, e.g. "Mit tartalmaz a
  szerződés a késedelmi kötbérről?" (what does the contract say about the delay penalty?).

**The source drawer** is shared by the analysis, Q&A and drafting screens. It opens from the right and
shows:

- the file name;
- the page label;
- a verified or not-verified badge;
- the quoted text, in a gold blockquote;
- the full passage, with the quote highlighted;
- a link, *Megnyitás a dokumentumban*, that opens the document viewer at that page and scrolls to the
  passage.

If the quote cannot be found exactly, the drawer warns the lawyer to check by hand. For an answer, the quote
is the sentence the answer itself quotes from the passage; when the answer quotes nothing, the drawer says
*A hivatkozás a teljes szakaszra vonatkozik.* (the whole passage is cited) instead of repeating and
highlighting the whole passage. When the cited document has been deleted from the case, its chip is grey and
the drawer shows the stored file name, page and quote, with no error and nothing to retry. Each numbered chip
is named for screen readers with its file and page (*1. forrás megnyitása: 01_vallalkozasi_szerzodes.pdf,
3. oldal*).

**Permissions.** Editors and owners can ask questions. Viewers see the history read-only.

**[Partial]** The question is answered synchronously, inside the HTTP request, and the answer arrives in
one piece; it is not streamed. While it waits, the UI shows "Az MI az ügy iratai alapján válaszol…" (the
AI is answering from the case documents) and warns that this can take a minute or two. No live Claude
call has been timed yet (see section 12). Streaming answers are **[Roadmap]**.

### 8.9 Drafts tab and the new-draft dialog **[Built]**

The drafts tab is `features/drafts/DraftsTab.tsx`, with `NewDraftModal.tsx` and
`TemplatePicker.tsx`.

**The list** has the columns:

- title;
- template;
- status: *Tervezet* (draft), *Felülvizsgálat alatt* (in review) or *Végleges* (final);
- version (`v3`, or *Még nincs* while there is none);
- generation state;
- last change.

While a draft is being generated, its row shows a progress bar, e.g. "3 / 10 szakasz" (3 of 10
sections).

**The new-draft dialog** (*Új tervezet készítése*):

1. **Filters.** The template filters are pre-filled from the case's type and stage. General
   (unrestricted) templates are always offered and labelled *Általános*.
2. **Template cards.** Each template shows its section count, e.g. "Szakaszok: 10 (ebből MI által
   írt: 7)" (10 sections, 7 written by the AI).
3. **Title and guidance.** The lawyer can give an optional title and drafting guidance, e.g. "a
   késedelmi kamatot és a behajtási költségátalányt is érvényesítsük" (also claim default interest and
   the fixed collection-cost compensation).
4. **AI notice.** The dialog states that the AI works only from the case documents and leaves missing
   facts as `[[HIÁNYZÓ: …]]`.
5. **Generate.** *Tervezet generálása* (editors and owners) starts a background job after the rate
   limit and budget checks. The job writes the AI sections one by one in template order, saves progress
   after each one and resumes from there if the job is retried. Only active templates can be used: if an
   administrator deactivated the chosen template while the dialog was open, the dialog says so, drops the
   choice and reloads the template list.

### 8.10 Draft editor: review flags, manual editing, AI revision, versions and diff **[Built]**

The editor is `pages/DraftEditorPage.tsx` and `features/drafts/DraftEditor.tsx`.

```text
Ügyek / Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — … / Tervezetek
Fizetési felszólítás (ügyvédi)  (edit title)                 Sablon: Fizetési felszólítás (ügyvédi)
[ Megjelenített verzió: v3 · MI-átdolgozás · 2026. okt. 17. (aktuális) v ]
[ Állapot: Felülvizsgálat alatt v ]   [ Exportálás Word-be ]   [ Tervezet törlése ]
+------------------------------------------------------------+-------------------------------+
| (i) Az MI által írt szöveg tervezet: minden bekezdést      | Felülvizsgálat                |
|     ügyvédnek kell ellenőriznie a források alapján.        |  Megjelölt bekezdések      3  |
|                                         [ Szerkesztés ]    |  Forrással alátámasztva   14  |
|                                                            |  Ellenőrizendő idézet      1  |
| Fejléc                                   [Sablonszöveg]    |  Forrás nélkül             1  |
| |  Minta Ügyvédi Iroda · …                                 |  Sablonszöveg              5  |
|                                                            |  Összes bekezdés          21  |
| Tényállás                                [MI által írt]    | [ Következő megjelölt         |
| |  A felek 2026. február 10-én LB-VSZ-2026/004 számon      |   bekezdés ]           1 / 3  |
| |  vállalkozási szerződést kötöttek …                      | Sárga: ellenőrizendő …        |
| |  [v Forrással alátámasztva] [01_… · 1. oldal]            | Piros: MI által írt bekezdés  |
|                                                            |        forrás nélkül          |
| #  (amber border)                                          | Hiányzó információk           |
| #  A végszámla kézhezvételének napja:                      |  - a végszámla kézhezvétele   |
| #  [[HIÁNYZÓ: a végszámla kézhezvételének napja]]          +-------------------------------+
| #  [! Ellenőrizendő idézet] [Felülvizsgálandó]             | Átdolgozás MI-vel             |
| #  Felülvizsgálati megjegyzés: …                           | Visszajelzés az MI-nek        |
|                                                            | [ Pl. a tényállásban hangsú-  |
| X  (red border)                                            |   lyosabban szerepeljen … ]   |
| X  … [x Nincs forrás]                                      | Átdolgozandó szakaszok        |
|                                                            | (Tárgy) (Tényállás) (…)       |
| Jogkövetkezmények                        [Sablonszöveg]    | [ Átdolgozás indítása ]       |
| |  …                                                       +-------------------------------+
|                                                            | Verziótörténet [Összehasonl.] |
|                                                            |  v3 MI-átdolgozás  [Aktuális] |
|                                                            |     Visszajelzés: …           |
|                                                            |  v2 Kézi szerkesztés          |
|                                                            |  v1 MI-generálás              |
+------------------------------------------------------------+-------------------------------+
```

**Review flags.** Each paragraph is a card:

- a **yellow (amber) left border** means "check this": the paragraph needs review (e.g. it contains a
  `[[HIÁNYZÓ: …]]` marker or a review note), or the quote of an AI paragraph is unverified;
- a **red left border** marks an AI paragraph with no source at all;
- fixed template text is flagged only when it needs review, e.g. when a placeholder is unknown or a
  case field it refers to is empty.

The rules are in `paragraphFlag` (`frontend/src/features/drafts/draftUtils.ts`) and mirror the
server's rules in `backend/verdictum/services/drafting.py`.

The card badges are:

- the support badge (AI paragraphs only);
- *Felülvizsgálandó* (needs review);
- *Kézzel módosítva* (manually edited).

Missing-data markers are highlighted inline as marked text, never as HTML. *Következő megjelölt
bekezdés* (next flagged paragraph) steps through the flagged paragraphs and shows "1 / 3".

**Manual editing** (*Szerkesztés*):

- **Saving.** The lawyer edits paragraphs in place. *Mentés új verzióként* (save as a new version)
  creates an immutable version, and older versions are kept.
- **Clearing a flag.** For a paragraph marked *Felülvizsgálandó* (needs review), "Ellenőriztem, a jelölés
  törölhető" (I checked it, the flag can be cleared) removes the mark, unless a missing-data marker remains.
- **Flagging a paragraph.** Any other paragraph offers "Felülvizsgálatra jelölöm a bekezdést" (flag this
  paragraph for review): for a doubtful paragraph, or one marked reviewed by mistake in an earlier version.
- **Concurrent changes.** If a colleague saved a newer version in the meantime, a conflict panel keeps
  the lawyer's text and offers *Legfrissebb verzió betöltése* (load the latest version).
- **Leaving the page.** Leaving with unsaved edits asks for confirmation.

**AI revision** (*Átdolgozás MI-vel*):

- The lawyer writes feedback (up to 4,000 characters) and can pick the sections to revise; by default
  all AI sections are revised.
- Untouched sections and fixed text are copied unchanged.
- The result is a new version labelled *MI-átdolgozás*, and the feedback is stored with it.

**Versions and diff**

- A version selector shows any earlier version read-only.
- *Összehasonlítás* (compare) opens a word-level diff between any two versions:

```text
+-- Verziók összehasonlítása --------------------------------------------------------------[x]-+
| Régebbi verzió [ v2 · Kézi szerkesztés  v ]           Újabb verzió [ v3 · MI-átdolgozás  v ] |
| [x] Csak a módosult szakaszok                                 12 szó beszúrva, 4 szó törölve |
| Beszúrt szöveg: green background    Törölt szöveg: red background, struck through            |
|                                                                                              |
| Tényállás                                                                         [Módosult] |
|   A Megrendelő a végszámlát [-a mai napig-] {+a 2026. augusztus 14-i esedékesség óta+}       |
|   nem fizette meg, …                                                                         |
| Felszólítás és a követelés összetétele                                         [Változatlan] |
+----------------------------------------------------------------------------------------------+
```

**Status workflow**

- Editors move a draft between *Tervezet* and *Felülvizsgálat alatt*.
- Only a case **owner** can set *Végleges*, and only after a confirmation. A final draft is locked
  against edits and revisions until an owner reopens it.
- Export stays available for final drafts.

### 8.11 The exported Word document **[Built]**

*Exportálás Word-be* downloads the **displayed** version as an editable `.docx`. The file is built by
`backend/verdictum/services/docx_export.py`.

```text
+-----------------------------------------------------------------+
|                           Minta Ügyvédi Iroda   (header, right) |
|                                                                 |
| Fizetési felszólítás (ügyvédi)                          (Title) |
| Ügy: Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — …         |
| Ügyszám: KT/2026/0412                                           |
| Verzió: v3 (MI-átdolgozás) · Exportálva: 2026. október 17.      |
| [ ⚠ MI által támogatott tervezet – ügyvédi felülvizsgálat       |
|   szükséges ]                                (shaded, bold red) |
|                                                                 |
| Tényállás                                           (Heading 1) |
| A felek 2026. február 10-én … [1]   ([1] = superscript)         |
| [yellow highlight + Word comment "Verdictum": review reason]    |
| … [[HIÁNYZÓ: a végszámla kézhezvételének napja]]  (bold red)    |
|                                                                 |
| Hiányzó adatok                                      (Heading 1) |
|   • a végszámla kézhezvételének napja                           |
| Források                                            (Heading 1) |
| [1] 01_vallalkozasi_szerzodes.pdf, 1. oldal – „…” ✓ ellenőrzött |
|                                                                 |
| MI által támogatott tervezet – … · Oldal N             (footer) |
+-----------------------------------------------------------------+
```

- **Layout.** A4, Calibri body text, Cambria headings, Hungarian proofing language.
- **Citations.** Citation markers are superscript `[n]` numbers after the paragraph text, and a closing
  *Források* list gives each source's file name, page label and quote with its verification status
  (✓ ellenőrzött or ⚠ nem ellenőrzött).
- **Flags.** Flagged paragraphs are highlighted in yellow and carry a Word comment explaining why.
- **Missing data.** `[[HIÁNYZÓ: …]]` markers are bold red, and a *Hiányzó adatok* list follows the
  sections.
- **Privacy.** The document properties carry the title and the firm name, never e-mail addresses.
- **Permissions.** Editors and owners can export; viewers cannot. Every export is audited
  (`draft.exported`).

**[Roadmap]**

- the firm's own letterhead and style template;
- tables in the export;
- PDF export.

### 8.12 Templates **[Built]**

The templates pages are `pages/TemplatesPage.tsx` and `TemplateEditorPage.tsx`.

**The list** (*Sablonok*) can be filtered by case type, procedural stage and objective. Every firm user
can open a template read-only. Administrators can also:

- show inactive templates (*Inaktív sablonok is*);
- create a template (*Új sablon*);
- edit a template.

**The editor** holds:

- the name, description and taxonomy restrictions (an empty restriction means "any case");
- an *Aktív* switch;
- up to 20 sections.

Each section is one of two kinds:

- **MI által írt** (AI-written): it has instructions for the AI, which may take facts only from the
  case documents.
- **Rögzített szöveg** (fixed text): it is copied word for word. Only allow-listed placeholders
  are replaced, e.g. `{{case.reference_no}}`, `{{today}}` and `{{firm.name}}` (six until 2026-12-11; since then 18,
  with the case's court details and the drafting advocate's own details for the India court papers); anything
  else stays literal and is flagged for review.

Saving bumps the template version. Each draft records the template version it was generated from. Deactivating
a template keeps it for its drafts but offers it for no new one; a template that no draft was made from can also
be deleted permanently (*Végleges törlés*, since 2026-11-12).

The repository ships four Hungarian default templates as data in
`backend/verdictum/services/template_library.py`:

- *Fizetési felszólítás (ügyvédi)* (attorney's payment demand);
- *Keresetlevél vállalkozói díj megfizetése iránt* (statement of claim for a contractor's fee). Its
  structure follows Pp. 170. §, the content rules of a statement of claim;
- *Írásbeli ellenkérelem* (written statement of defence);
- *Munkajogi jogi vélemény* (employment-law legal opinion).

The payment-demand template has 10 sections (7 written by the AI); the statement of claim has 12, the
defence 11 and the employment-law opinion 9.

An India-profile firm gets 25 starter templates instead. Nine are for six documents
(`backend/verdictum/legal_content/in_templates.py`): the cheque-dishonour legal notice under section 138 of the
Negotiable Instruments Act in English, Hindi and Marathi; the complaint under sections 138 and 142 in English and
Marathi; and, in English, a plaint, a written statement, a regular bail application and a consumer complaint. Sixteen
more, in English, are the court papers of a practice before the Debts Recovery Tribunal (since 2026-12-11,
`legal_content/in_drt_templates.py`): the securitisation application under section 17 of the SARFAESI Act with its
companions, interim and stay applications, praecipes, the Vakalatnama (Vakil Patra), service affidavits and an
advocate's undertaking; their fixed text prints the case's court details and the drafting advocate's own details. Each
carries a *Starter template* badge and the notice that an advocate must review it before use (English interface); an
administrator removes the flag, and that notice, with *Mark as reviewed* in the editor. Their statutory references are
hints marked "verify", and their Hindi and Marathi text is machine-written. Because the India profile has three output
languages, the template list then also shows each template's language, with a language filter.

**[Built]** A new firm created with `python -m verdictum.cli create-admin` starts with **no
categories and no templates** unless `--install-defaults` is given. In the UI, *Install missing defaults*
(*Beállítások*, admin only) installs the legal profile's default categories and templates (for a Hungarian firm
the four of `template_library.py`); the administrator can also create categories (*Beállítások → Kategóriák*) and
build templates by hand (*Sablonok → Új sablon*). The one-command demo seed (`python -m verdictum.seed`, `make seed`,
`make stack-seed`; **[Built]** on 2026-10-19) installs them for its fictional demo firms.

### 8.13 Administration **[Built]**

Administration is visible to the `admin` firm role only. Every endpoint also enforces this on the
server.

- **Felhasználók** (`AdminUsersPage.tsx`): the users table shows:
  - name, with "Ön" (you) and *Zárolva* (locked) badges;
  - e-mail;
  - role, changed with a confirmation;
  - status;
  - two-step verification;
  - last sign-in (for a user with two-step verification, only a sign-in that passed the second step).

  The row actions are deactivate or reactivate, reset MFA, revoke sessions and unlock. The page also
  has the **invitations** panel: create an invitation (e-mail address and firm role), then copy the
  **one-time link**, which is valid for 72 hours. The link is shown once, in a read-only field with a
  copy button, never as a clickable link. Pending invitations are listed and can be revoked.
  **[Roadmap]** E-mail delivery of invitations.
- **Használat és költségek**: see the wireframe below.
- **Naplózás** (`AdminAuditPage.tsx`): the security and activity log, filtered by action group,
  actor and day range. The day fields write the date in the interface language (*2026. okt. 1.*) and open
  a calendar. The action and the affected item's type (*Tervezet*, *Felhasználó*, …) are translated; the
  details are shown as plain JSON. *CSV exportálás* exports up to 100,000
  rows; formulas are neutralised against CSV injection, and the export itself is audited.
- **Feladatok** (`AdminJobsPage.tsx`): the background jobs (document processing, analysis, draft
  generation and revision), with status tabs, attempts, errors and *Újraindítás* (retry) for failed
  jobs.
- **Beállítások** (`AdminSettingsPage.tsx`):
  - the firm name;
  - "Kétlépcsős azonosítás kötelező minden felhasználónak" (two-step verification is mandatory for
    every user). Users without MFA must enrol before they can do anything else;
  - the monthly AI budget in USD. Empty means unlimited, and `0` turns AI off;
  - **MI-modell és alaposság funkciónként** (AI model and effort per feature, `AiModelSettingsCard.tsx`): for
    each AI feature (analysis, draft generation, revision, Q&A, AI reading of scans) Claude Opus 5.5, Sonnet 5.5
    or Haiku 5.5 and an effort, or the deployment default. A change applies to new AI work of the whole firm,
    is confirmed before saving and audited with the previous and new values; lawyers and assistants never see
    it ([AI costs §2](ai-costs.md#2-model-and-effort-per-feature));
  - the **Jogi profil** (legal profile, Hungarian or India) with *Hiányzó alapértelmezések telepítése*
    (install missing defaults), the default document language, and the switch for AI vision re-reading of
    uncertain scans (charged per page; off for new India-profile firms, and only available when the deployment
    allows vision). Switching the profile adds the new profile's missing categories and templates and
    changes no existing case, category or template;
  - the **Kategóriák** manager for case types, procedural stages and objectives, in Hungarian and
    English (in an India-profile firm: English, with optional Hindi and Marathi labels).

```text
Használat és költségek                                        Időszak [ Ez a hónap         v ]
AI-használat, tokenek és költségek áttekintése
2026-10-01 – 2026-10-31 (UTC)
+-- Havi MI-keret – aktuális hónap --------------------------------------------- [Rendben] --+
| 12,40 USD / 50,00 USD    [==========------------------------------]          A keret 25%-a |
| Hátralévő keret: 37,60 USD                                                    felhasználva |
+--------------------------------------------------------------------------------------------+
+-- Összköltség -------------+ +-- MI-hívások ---------------+ +-- Bemeneti tokenek ---------+
|                  12,40 USD | |                          86 | |                   2 310 000 |
+----------------------------+ +-----------------------------+ +-----------------------------+
+-- Kimeneti tokenek --------+ +-- Gyorsítótár-tokenek ------+ +-- Hibás hívások ------------+
|                    190 000 | |                   1 640 000 | |                           2 |
+----------------------------+ +-----------------------------+ +-----------------------------+
+-- Napi bontás  ( Költség | Hívások ) ---------------+ +-- Felhasználás célja szerint ------+
| ▂ ▅ ▃ ▇ ▁ ▆ ▂ …  (bar chart, one bar per day)       | | (donut)  Elemzés – tények …        |
|                                                     | |          Kérdés-válasz …           |
|                                                     | |          Tervezet generálása …     |
+-----------------------------------------------------+ +------------------------------------+
+-- Felhasználók szerint --------------------+ +-- Ügyek szerint ----------------------------+
| Felhasználó       Hívások  Költség  Arány  | | Ügy               Hívások  Költség  Arány   |
+--------------------------------------------+ +---------------------------------------------+
+-- Legutóbbi MI-hívások  (Az időszak legutóbbi 50 hívása, a legújabb elöl) -----------------+
| Időpont | Cél | Felhasználó | Ügy | Modell | Állapot | Tokenek (be / ki) | Gyorsítótár | … |
+--------------------------------------------------------------------------------------------+
```

The usage page has:

- **Periods**: this month, last month, the last 30 or 90 days, this year, or a custom range of up to
  366 days. All dates are UTC.
- **Budget bar**: teal below 75%, orange from 75%, red from 90%.
- **Budget notice**: from 90% of the budget, and once it is used up, administrators also see a notice above
  every page, with links to this page and to the budget setting (lawyers do not).
- **Budget alert**: the first time a month's spend reaches 90% and 100% of the budget is written to the audit
  log once per threshold, and, when the deployment has configured e-mail (SMTP), every active administrator gets
  one e-mail per threshold and month in their interface language.
- **Charts**: a daily chart that switches between cost and number of calls, and a purpose breakdown
  donut. In demo mode every cost is zero, so the donut is split by call counts instead.
- **Tables**: the top 10 users and the top 10 cases, each with "show all".
- **Recent calls**: the 50 most recent calls, with translated status and error codes.

### 8.14 Account security **[Built]**

The page is `pages/AccountSecurityPage.tsx`, titled *Fiók biztonsága*. It has four cards:

- **Profile.** Name and UI language; Hindi and Marathi are marked *MT* (machine translation) here too.
- **Password change.** After a change, all other devices are signed out.
- **Two-step verification.** Setup works like this:
  1. The user scans a QR code, which is generated locally in the browser, or types in the key.
  2. The user confirms with a 6-digit code.
  3. The page shows **10 one-time recovery codes** once. The user can copy them or download them as
     `.txt` (`verdictum-helyreallitasi-kodok.txt` in Hungarian, `verdictum-recovery-codes.txt` in the other
     interface languages).

  Turning MFA off requires the password plus a code, and it is not possible while the firm makes MFA
  mandatory. *Make new recovery codes* (since 2026-11-05) takes the password plus a code too and shows ten new
  codes once, which replace every earlier one; the user's other devices stay signed in. It is offered also while
  the firm makes MFA mandatory.
- **Active sessions** (*Aktív munkamenetek*). Each session shows the device, IP address and last
  activity. Single sessions can be revoked, or *Kijelentkeztetés minden más eszközről* signs out every
  other device.

When the firm enforces MFA and the user has not enrolled, this page is the only place the user can
reach. The page then shows only the setup card.

### 8.15 The India legal profile **[Built]**

The India profile is a firm setting (§8.13), not a separate product: the screens above stay the same, and
what changes is the content they work with. The Indian demo firm's screenshots are in
[screenshots.md](screenshots.md#indian-demo-firm-india-legal-profile), with captions, and in
[`images/screenshots-in/`](images/screenshots-in/).

- **Languages.** Documents are in English, Hindi or Marathi, chosen per document (§8.6). Tesseract reads
  scans with `eng`, `hin+eng` or `mar+eng` (Marathi scans also with `mar_best`, which only decides ब against व),
  and Hindi and Marathi PDF pages are labelled *पृष्ठ 3*. Analyses and
  answers are written in the case's language, drafts in the template's language, and the Word export follows
  the draft's language. The offline demo provider writes analyses in English whatever the case language.
- **Hindi and Marathi text.** Search folds Devanagari spelling variants and digits and matches light word
  stems. Quote verification folds the same variants and rejects a quote whose number changed or whose word
  gained a negating prefix (वैध/अवैध). Marathi sentences end with the full stop, Hindi ones with the danda
  (`।`). A PDF whose Devanagari text layer is unusable (split words, or a Shree-Lipi or Kruti Dev legacy font)
  is read again with Tesseract only, never with AI vision.
- **Legal content.** 37 India categories (10 case types, among them cheque dishonour, consumer disputes,
  criminal cases and the Debts Recovery Tribunal; 10 procedural stages; 17 objectives), the 25 starter templates of
  §8.12, and India prompts
  that ask the model to mark a provision it is not sure of "(to be verified)", in the output language.
- **Vision OCR off by default.** New India-profile firms start with AI vision OCR switched off: it sends page
  images to the AI provider and is charged per page. A switch from the Hungarian to the India profile turns it
  off as well; only an administrator turns it on again.
- **Interface.** The Hindi and Marathi interfaces are machine translations marked *MT*
  ([translations.md](translations.md)).
- **Demo.** The demo seed adds *Deshpande & Associates, Advocates* with four cases, among them the
  cheque-dishonour sample case DA/2026/0138: five documents in English, Hindi and Marathi (one a scanned memo),
  three analysis steps, four questions and complaint drafts in English and Marathi
  ([`samples/in/`](../samples/in/README.md)).

**Not yet done:** a native-speaker review of the Hindi and Marathi texts and word lists; an advocate's review
of the categories, templates, prompts and demo content; a manual check of the fictional company and bank names
against the MCA company register and the RBI bank lists; a real Shree-Lipi PDF from a Maharashtra firm as a
test fixture next to the synthetic Shree-Dev ones; a measured token estimate for Devanagari (today one token per
code point); and OCR measurements on real Hindi and Marathi scans (the threshold of 83, confirmed by the
product owner on 2026-10-27, rests on generated proof pages).

---

## 9. v1 (this repository) compared with the full product

| Capability | v1, built in this repository | Full product, proposed roadmap |
|---|---|---|
| Tenancy and access | Firm workspaces; firm roles and case roles; app-level scoping plus PostgreSQL RLS; invite-only onboarding; MFA (TOTP) and recovery codes; sessions, lockout, audit log. | SSO (e.g. Microsoft Entra ID or SAML) and SCIM provisioning; IP allow-lists; e-mail delivery of invitations; a password-reset flow; WebAuthn/passkeys. |
| Documents | PDF and DOCX; validation hardening; Tesseract OCR with the document's language (`hun+eng`, `eng`, `hin+eng`, `mar+eng`); optional Claude vision OCR; page and paragraph labels; search in each passage's language; changing a document's language processes it again. | Malware scanning; `.doc`, images, `.eml`/`.msg`; rendered page previews; re-processing a document in the same language from the UI; integration with a document-management system. |
| Languages and legal profiles | Interface in English, Hungarian, Hindi and Marathi (the last two machine-translated); content in Hungarian, English, Hindi and Marathi; legal profiles for Hungary and India, each with its categories, prompts and default or starter templates. | Native-speaker review of the Hindi and Marathi texts; advocate review of the India content; OCR measurements on real Indian scans; a measured token estimate for Devanagari; further legal profiles. |
| Case diary (India profile) | Court details of a case typed by hand (court, case number, CNR number, judge, court hall, filing date, opposing advocate), with *Check on eCourts* opening the official case status page in a small window and the lawyer's *Send to Verdictum* (a bookmark), clipboard or paste bringing its details back for review (since 2026-11-17, FU-47); a hearing diary with the next date and past outcomes; each user's own calendar of the cases they add (since 2026-11-16, FU-50); `.ics` downloads for Google Calendar, Outlook or a phone and a private subscription link that the calendar follows by itself; e-mail reminders the evening before a hearing and on its morning, at hours each firm's administrator sets (since 2026-11-16), which each user can switch off. | Next dates and status read from eCourts automatically by CNR number, through a paid provider ([FU-52](follow-ups.md#fu-52-an-automatic-ecourts-lookup-through-a-paid-provider)); cause-list import. |
| Analysis | Three guided steps; structured outputs; server-side quote verification; lawyer guidance; run history; truncation is disclosed. | Retrieval for very large files (embeddings or hybrid), when full-context selection is no longer enough; legal-source linking (statutes, case law), so that the legal basis is grounded too; cross-case insights. |
| Q&A | Native Claude citations resolved to passages; uncited-content flag; answer history. | Streaming answers; saving answers into analyses or drafts; firm-wide search. |
| Drafting | Firm templates (AI and fixed sections); section-by-section generation; review flags; manual versions with optimistic locking; AI revision; word diff; status workflow; DOCX export. | Firm letterhead DOCX styles; tables; clause library; collaborative comments and real-time co-editing; a "regenerate" action for failed drafts; PDF export. |
| AI platform | A provider abstraction with three options: Anthropic API, AWS Bedrock (EU region `eu-central-1` by default; unit-tested, not yet run against AWS) and an offline demo. Effort settings, prompt caching, refusal fallback (Anthropic API only), cost tracking, monthly budget. | Live evaluation suite on representative Hungarian and Indian cases; price configuration without code; streaming answers to the screen (long outputs are streamed on the server since 2026-11-02); per-case budgets. |
| Operations | Docker Compose stack (PostgreSQL 17, Caddy TLS, API, worker, migrations), backup script, CI with security scanners, Dependabot. A one-command demo seed (compose `seed` service, `make seed`) with fictional firms, users and the sample case. | Managed-cloud reference deployment; monitoring dashboards and alerting; configurable data retention; data-subject export tooling. |
| Assurance | About 2,270 backend tests, about 900 frontend tests, PostgreSQL RLS and migration tests, sample-document tests, a Hindi and Marathi OCR self-test in the built image, 51 functional Playwright journeys in a browser (in CI on every code pull request and weekly), with axe-core accessibility checks and phone widths. | The Playwright journeys in Safari, visual comparison of key screens; an independent penetration test; review of templates and prompts by a Hungarian lawyer and by an Indian advocate. |

Section 10 of [requirements-traceability.md](requirements-traceability.md) gives the full,
itemised list of what is not yet implemented.

## 10. Success metrics (proposed)

These metrics are proposals to agree with the firm before a pilot. Most can be computed from data the
product already stores: the review counters in analysis results and draft versions, the `ai_usage`
rows, the `audit_events` rows, and the version history. **No analytics or telemetry module exists**;
each metric is a database query.

| Goal | Metric | Where the data already lives | Pilot target (proposal) |
|---|---|---|---|
| Trustworthy output | Share of AI statements that are *Forrással alátámasztva* | `review` counters in `analysis_runs.result` and `draft_versions.content` | ≥ 90% on real cases |
| No silent fabrication | Exported drafts in which an AI paragraph without a source is not flagged | Flag rules in `backend/verdictum/services/drafting.py` (`is_flagged`) and `frontend/src/features/drafts/draftUtils.ts` (`paragraphFlag`) | 0. This holds by construction and should be confirmed by sampling. |
| Lawyer time saved | Time from case creation to the first draft version | `cases.created_at` → first `draft_versions.created_at` | Measure the baseline in the pilot |
| Draft quality | Words changed between the AI's v1 and the final version | Version diff (`diff` library in the editor) | Falls over the pilot |
| Cost control | AI cost per case and per month; budget overruns | `ai_usage`; usage report by case | Within the firm's monthly budget |
| Adoption | Weekly active users; cases with completed analysis steps | `audit_events` (`auth.login.success`); `analysis_runs` with status `succeeded` | Agreed with the firm |
| Security hygiene | MFA enrolment rate; cross-tenant access incidents | `users.mfa_enabled`; audit log | 100% MFA once enforced; 0 incidents |

## 11. Non-goals

Verdictum deliberately does **not**:

- **give legal advice or decide anything autonomously.** Every output is a draft for lawyer review.
  The model has no tools and cannot act.
- **act as a legal research database.** v1 has no statute or case-law corpus. A legal basis named in
  an analysis comes from the model and must be checked; the UI says so.
- **file anything with courts or authorities.** There is no e-filing, court-portal or company-registry
  integration.
- **replace the firm's document-management, billing or time-tracking systems.**
- **send any e-mail.** Invitation links are copied by the administrator.
- **train AI models on firm data.** The product calls the provider's API per request. The provider's
  data-retention terms must be reviewed by the firm; see [security.md](security.md) and
  [third-party.md](third-party.md).
- **promise a specific legal-quality level for the bundled Hungarian or India content.** The default
  templates, prompts and demo fixtures were written carefully but **have not yet been reviewed by a Hungarian
  lawyer**, and the India categories, starter templates, prompts and demo fixtures **not by an Indian
  advocate**. Their Hindi and Marathi texts are machine-written.

## 12. Honest status of this build (as of 2026-10-27)

**Verified**

- 78 API operations in the OpenAPI schema (since 2026-10-28 including `GET` and `PATCH /api/admin/ai-settings`, since
  2026-11-04 `GET /api/auth/accounts`, `POST /api/auth/accounts/switch` and `POST /api/auth/logout-all`).
- About 3,300 backend tests (3,341 collected): on SQLite 3,245 passed and 96 skipped on 2026-12-11, after the Marathi
  OCR cross-check of OB-33; earlier that day 3,217 passed and 95 skipped, after the DRT court papers, the filing copy
  and the PDF export (88 PostgreSQL-only tests; the full suite on PostgreSQL 17 had 3,304 passed and 8 skipped);
  on SQLite 3,022 passed and 94 skipped on 2026-11-17, after OB-27,
  FU-50 and FU-51 (87 PostgreSQL-only tests; the full suite on PostgreSQL 17 had 3,108 passed and 8
  skipped); on SQLite 2,956 passed and 91 skipped on 2026-11-16, after the
  follow-ups FU-34 to FU-48 (84 PostgreSQL-only tests; the full suite on PostgreSQL 17 had 3,039 passed and 8
  skipped); on SQLite 2,799 passed and 84 skipped the same day, after the hearing diary of the India profile (77 PostgreSQL-only tests; the full suite on PostgreSQL 17 had 2,876 passed and
  8 skipped in CI that day); on SQLite 2,735 passed and 82 skipped on 2026-11-13, after the
  follow-ups FU-25 to FU-32 (75 PostgreSQL-only tests; the full suite on PostgreSQL 17 had 2,809 passed and 8
  skipped that day); on 2026-11-06 2,713 passed and 79 skipped, after the browser journeys of FU-23 (72
  PostgreSQL-only tests, all passing on PostgreSQL 17 that day); on 2026-11-04,
  after switching between signed-in accounts, 2,704 passed and 78 skipped (the full suite on PostgreSQL 17 had
  2,774 passed and 8 skipped in CI); on 2026-11-03, after batch drafting (FU-8), 2,656 passed and 74
  skipped. The skipped tests need PostgreSQL (RLS policies, migrations, PostgreSQL full-text search,
  concurrency, budget alerts, the job lock heartbeat; 67 tests, all passing on PostgreSQL 17 that day, where the
  full suite had 2,722 passed and 8 skipped in CI) or a
  local Tesseract binary (7 tests; six of them need the Marathi model, four of those also the Hindi one).
  They run when a PostgreSQL database or Tesseract is available, as in CI: on 2026-11-02 the full suite on
  PostgreSQL 17 had 2,613 passed and 8 skipped, and the `backend` job, with Tesseract, 2,555 passed and 66
  skipped, then the 66 PostgreSQL-only tests passed.
- 1,371 frontend tests in 79 files (all passing on 2026-12-11, after the DRT court papers and the PDF export), and 94
  sample-document tests.
- Clean results from ruff, mypy (strict), eslint, tsc, bandit and pip-audit.
- On GitHub Actions all five CI jobs pass (most recently on 2026-10-26, on the phase 4 code): backend
  (SQLite, 95% coverage), backend on PostgreSQL, frontend, sample documents, and container images (builds,
  the Hindi and Marathi OCR self-test, Trivy scan, compose smoke test).
- A production-mode Docker stack brought up locally, including Tesseract OCR of the scanned sample
  invoice (89.6% confidence). On 2026-10-27 the local Docker stack with the Hindi and Marathi models read the
  scanned memo of the Indian sample case with 91.9% confidence.
- A manual browser test of the seeded Docker stack in seven areas on 2026-10-27, from sign-in to
  accessibility. Its 61 confirmed bug reports were fixed, each with a test that fails without the fix. A
  follow-up pass the same day (category manager, draft deletion, manual paragraph flags, the AI-budget stop,
  colour contrast in both schemes) fixed seven more defects the same way, and the English and Indian screenshot
  sets were captured again afterwards.
- Functional Playwright journeys that drive the application in Chromium against a seeded stack: ten of the core
  workflows since 2026-11-04 (sign-in with two-step verification, uploading a PDF, a Word file and a scan until
  processed, search, the facts step, Q&A with the source drawer, drafting with a hand-edited version and the Word
  download, the account switcher across tabs with a stale tab, the "AI budget used up" screens, an admin page
  refused to a lawyer and a language switch), and since 2026-11-05 47 in all: accounts and sign-in (invitations,
  password, sessions, recovery codes, lockout, user management, the three-account limit), administration (legal
  profile, two-step policy, AI model, budget, audit log, usage, job monitor, tenant isolation, categories), cases and
  case teams, documents, analysis steps 2 and 3, templates, draft review and revision, batch drafting, the Indian
  demo firm with Hindi and Marathi documents, the Hindi and Marathi interface, phone widths and accessibility with
  axe-core. They run in CI weekly and by hand, and since 2026-11-17 on every pull request that changes code
  ([testing.md §6.1](testing.md#61-functional-browser-journeys-playwright)).
  The work on them fixed eight defects (OB-8 to OB-15) and added new recovery codes for users.

**Not yet done**

- AI behaviour was exercised only through the offline demo provider and fake SDK clients. **No live
  Claude API call was made during development.**
- The functional Playwright journeys run in CI in Chromium only (on every pull request that changes code since
  2026-11-17, weekly and by hand; about 19 GitHub Actions minutes a run); Firefox and WebKit by hand only, Safari on
  macOS not at all; a few workflows have no journey yet, and only five key screens are compared with screenshot
  baselines (by hand, and in the same CI runs since 2026-11-13)
  ([testing.md §13](testing.md#13-gaps-and-next-steps), FU-28).
- The AWS Bedrock path has not been run against AWS.
- The automatic TLS certificate flow (ACME / Let's Encrypt) has not been run with a real public domain.
- E-mail is sent only for the AI budget alerts to administrators and for batch drafts to the lawyer who started
  them (when SMTP is configured): invitation links are still copied by hand. No password-reset flow and no malware
  scanning.
- No independent security review or penetration test.
- No lawyer review of the Hungarian legal content, and no advocate review of the India content.
- No native-speaker review of the Hindi and Marathi interface texts and word lists, and the other open items
  of the India profile listed at the end of [§8.15](#815-the-india-legal-profile-built).

[testing.md](testing.md) and [requirements-traceability.md](requirements-traceability.md) have the
details.

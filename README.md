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
> advocate. Smaller open items (functional browser end-to-end tests, e-mail delivery of invitations, password
> reset, malware scanning, the native-speaker review of the Hindi and Marathi texts) are listed under
> [Status and roadmap](#status-and-roadmap).

| | |
|---|---|
| **API** | 75 HTTP operations under `/api` ([reference](docs/api.md)) |
| **Backend tests** | 2,519 pytest tests in 76 modules: on SQLite 2,449 passed and 70 skipped (environment-gated; see [Testing and quality](#testing-and-quality)) |
| **Frontend tests** | 968 Vitest tests in 61 files, all passing |
| **Quality gates** | ruff, mypy `--strict`, eslint, `tsc` strict, bandit, pip-audit, npm audit, Trivy (CI) |
| **Languages** | Interface: English (default), Hungarian (full translation), Hindi and Marathi (machine-translated, native review pending; [docs/translations.md](docs/translations.md)), chosen per user. Content: Hungarian, English, Hindi and Marathi, chosen per document at upload and changeable later; the firm's legal profile sets which ones it can use (Hungarian profile: Hungarian and English; India profile: English, Hindi and Marathi). OCR, search and page labels follow the document's language; analyses, answers, drafts and the Word export are written in the case's or the template's language (always Hungarian for a Hungarian firm). Exception in the offline demo mode: an India-profile firm's analyses are written in English whatever the case language ([Demo (offline) mode](#demo-offline-mode)) |
| **Legal profiles** | Hungary (`hu`) and India (`in`), one per firm, set in the firm settings. A profile brings its categories, default templates and prompts, the allowed document and output languages, and the timezone of the dates in drafts |
| **Decisions** | 15 Architecture Decision Records ([docs/adr](docs/adr/README.md)) |

---

## Contents

- [Screenshots](#screenshots)
- [What it does](#what-it-does)
- [Requirement coverage](#requirement-coverage)
- [Architecture](#architecture)
- [Security highlights](#security-highlights)
- [Testing and quality](#testing-and-quality)
- [Quickstart](#quickstart)
- [Demo (offline) mode](#demo-offline-mode)
- [Using the real Claude API or Amazon Bedrock](#using-the-real-claude-api-or-amazon-bedrock)
- [AI model and effort per feature (firm admins only)](#ai-model-and-effort-per-feature-firm-admins-only)
- [Repository structure](#repository-structure)
- [Documentation](#documentation)
- [Status and roadmap](#status-and-roadmap)
- [License and third-party software](#license-and-third-party-software)

---

## Screenshots

These screenshots show the **English interface**, the default. They were captured on 2026-10-28 from the
**local Docker stack** (`docker compose`, the local evaluation profile of `.env.example`, Caddy on
`http://localhost:8080`), freshly loaded with the demo seed. A browser signed in through the real login form as the
administrator of a demo firm: Dr. Kovács Anna of the Hungarian firm, and Adv. Meera Deshpande of the Indian firm
([below](#india-legal-profile-english-hindi-and-marathi)).

- **Offline demo mode.** No live Claude API call was made. Every AI result shown is the deterministic output of
  the offline [demo provider](#demo-offline-mode) on the fictional sample cases. The screenshots show how the
  product works, not the quality of Claude's answers.
- **Fictional data.** All firms, people, companies and cases are fictional. The data was loaded by the demo seed
  (`make stack-seed`; see [Demo data](#demo-data-evaluation-only)). The seed also gives the demo an
  **illustrative history**: the records are dated over the past weeks, and the AI usage and cost figures in the
  usage report and on the dashboard are illustrative demo figures (rows labelled *illustrative*), not real
  Claude bills.
- **Only the interface is translated.** The Hungarian sample case is Hungarian, so its documents, the AI output
  and the template texts stay Hungarian in the English interface; the Indian case keeps its English, Hindi and
  Marathi documents. Page references are interface text: the English interface shows *Page 1* where the
  Hungarian one shows *1. oldal* (the label stored with each passage, which the prompts and citations use, stays
  in the document's language).
- **All screenshots** are in [docs/screenshots.md](docs/screenshots.md), with a caption for each: 23 of the
  English interface and a second gallery of 22 of the
  [Hungarian interface](docs/screenshots.md#hungarian-interface-magyar). The Hungarian set was captured on
  2026-10-19, before the language dropdown replaced the HU/EN switch. A third gallery of 19 shows the
  [Indian demo firm](docs/screenshots.md#indian-demo-firm-india-legal-profile) (a selection in the English
  interface [below](#india-legal-profile-english-hindi-and-marathi)).

### Sign-in

Sign-in is by invitation only; there is no public registration. The interface opens in English; the language
dropdown at the top right switches it to Magyar (Hungarian).

![Verdictum sign-in page in English, with the language dropdown at the top right](docs/images/screenshots-en/01-login.png)

### Dashboard

The lawyer's open cases, the documents in them, and this month's AI cost against the firm's monthly budget
(illustrative demo figures, ₹2,780.35 of ₹4,797.50 in this screenshot: US$28.98 of US$50.00 at the default rate
of ₹95.95 per US$). The *DEMO MODE* badge marks the offline demo provider.

![Dashboard with open cases, document count and AI cost against the monthly budget](docs/images/screenshots-en/02-dashboard.png)

### Cases

The case list with search and a status filter. A firm administrator sees every case of the firm and manages
its team, but cannot open a case's content without joining it (*Not a member*), and joining is audited.

![Case list with four open cases, one of which the administrator is not a member of](docs/images/screenshots-en/03-cases.png)

The case overview: the case details, the content counts and the five workflow steps from the uploaded documents
to a draft submission, all done for the sample case.

![Case overview with the case details, the content counts and the five completed workflow steps](docs/images/screenshots-en/04-case-overview.png)

### Documents with OCR

Every upload has a document language (here Hungarian), which selects the OCR models, the search configuration
and the page labels. The five sample documents of the case are all processed, each with its language badge. The
scanned final invoice has no text layer, so Tesseract recognised its text (*OCR* badge). Word files have no
fixed pages, so their *Pages* cell counts paragraph blocks.

![Documents tab with the document language select and five processed Hungarian documents, one marked OCR](docs/images/screenshots-en/05-documents.png)

The document viewer shows the text Tesseract recognised on the scanned invoice: raw OCR output, with the
occasional recognition error a real scan produces. A source reference opens the document at the cited passage,
highlighted (here the totals).

![Document viewer with the OCR text of the scanned invoice and the totals passage highlighted](docs/images/screenshots-en/06-document-viewer.png)

### Full-text search

A search for *kötbér* (penalty for late performance) across the case's documents: eight hits in the contract,
the e-mail export and the payment demand, each with its page or paragraph and the matches highlighted,
including inflected and compound forms such as *kötbért* and *kötbérigényét*.

![Search results for "kötbér" with eight highlighted hits in three documents, below the case header and tabs](docs/images/screenshots-en/07-search.png)

### Guided analysis: facts, legal issues, evidence

Step 1, the facts, below the three-step stepper. The source verification confirms that all 38 statements are
backed by a quote that the server found in the cited passage. Each party, date and amount carries source chips.

![Facts step with the source verification and the parties table with source chips](docs/images/screenshots-en/08-analysis-facts.png)

Step 2, the legal issues, run with the lawyer's guidance ("look especially at the penalty and the set-off"). The
demo generator moved the issues that match the guidance's keywords to the front and says so in the assessment;
a real model weighs the guidance itself. Two statements have no verified source and are flagged in red.

![Legal issues step with the lawyer's guidance, the source verification and the preliminary assessment](docs/images/screenshots-en/09-analysis-issues.png)

Step 3, the evidence and its gaps: missing evidence by priority, and contradictions between the documents.

![Evidence step with missing evidence by priority and contradictions between documents](docs/images/screenshots-en/10-analysis-evidence.png)

### Source drawer

Every source chip opens the cited passage: the document, the page or paragraph, the verification result, the
quote, and the full passage with the quoted text highlighted. For an answer to a question, that is the sentence
the answer quotes; when the answer cites a passage without quoting it, the drawer says that the whole passage is
cited. A source whose document was deleted shows its stored file name and quote.

![Source drawer with the cited passage of the handover protocol highlighted](docs/images/screenshots-en/11-source-drawer.png)

### Questions and answers with citations

Each answer quotes the documents; the numbered chip after a quote opens its source, and the sources are listed
below. In demo mode the answers come from keyword matching, and the model is shown as `demo-offline`. The
question box at the bottom holds a typed, not yet sent, follow-up question.

![Question and answer history with cited answers and source lists](docs/images/screenshots-en/12-qa.png)

### Draft editor with review flags

A statement of claim (*keresetlevél*) generated from a firm template, at its current version (v3). A
`[[HIÁNYZÓ: …]]` marker stands in for a fact the documents do not give (the competent court) instead of an
invented one, and the paragraph carries a review note. The review panel counts the flagged paragraphs and lists
the missing information.

![Draft editor with a missing-data marker, a review note, source chips and the review panel](docs/images/screenshots-en/14-draft-editor.png)

### Version comparison

A word diff from version 1 (AI generation) to version 3. Version 2 was an AI revision: on the lawyer's feedback
the facts section gained a paragraph quoting clause 7.3 of the contract (minor defects are no ground to refuse
acceptance), named as exhibit A/2. In version 3 the lawyer filled in the fee-payment exhibit by hand.

![Version comparison from version 1 to version 3 with inserted and deleted words](docs/images/screenshots-en/15-version-diff.png)

### Templates

Drafts are built from the firm's templates, which are filtered by case type, procedural stage and objective. The
template editor holds the basic data, the placeholders that fixed text may use and the sections, each either
written by the AI from the case documents or inserted as fixed text. The template language (Hungarian here) is
the language of the drafts, not of the interface. Saving a template increases its version, and each draft
records the version it was made from.

![Template editor with basic data, the list of placeholders and the first section](docs/images/screenshots-en/17-template-editor.png)

### Administration: users, costs and audit

Firm administrators manage the users and invitations: role, status, two-step verification and last sign-in of
each user, and the pending invitations. An invitation link is valid for 72 hours and can be used once.

![Users table with four users, one with two-step verification on, and the invitations section with one pending invitation](docs/images/screenshots-en/18-admin-users.png)

The administrator's usage report: the monthly budget, AI calls, tokens, the daily cost and a breakdown by
purpose. The English, Hindi and Marathi interface show amounts in rupees at a fixed rate
(`VERDICTUM_USD_INR_RATE`, default 95.95, verify) with Indian digit grouping and two decimals (₹2,780.35 /
₹4,797.50 in the screenshot below, with the rate named above the budget card); the Hungarian interface keeps US$
(*50,00 USD*) with two decimals for totals and budgets and four for per-purpose and per-call costs. Costs are
stored, billed and exported in US$. The cost
figures are **illustrative demo data** written by the seed (Claude token counts priced with the app's price
table, rows labelled *illustrative*); the demo provider's own calls cost nothing.

![Usage and costs page with the monthly budget, usage tiles, a daily chart and a breakdown by purpose](docs/images/screenshots-en/19-admin-usage.png)

The audit log with filters for action type, actor and day range, and a CSV export, here filtered to the lawyer
who uploaded the sample documents, ran the analyses, asked questions and drafted. Each entry has the time, the
action with its machine name, the actor, the affected item and the IP address.

![Audit log filtered to one lawyer, with his draft, question and analysis entries](docs/images/screenshots-en/20-admin-audit.png)

### Language menu

English is the default and Magyar is a full Hungarian translation of every screen; each user's choice is saved
on their account and on the device. Hindi (हिन्दी) and Marathi (मराठी) are selectable as well: their texts are
machine translations awaiting review by a native speaker, so the dropdown marks them with an *MT* badge (see
[docs/translations.md](docs/translations.md)). The interface language never changes the language of documents, OCR
or AI output.

![The language dropdown with English selected, and Magyar, Hindi and Marathi selectable, Hindi and Marathi with the MT badge](docs/images/screenshots-en/23-language-menu.png)

More in [docs/screenshots.md](docs/screenshots.md): the drafts list, the template list, account security with
MFA, the dashboard switched to Magyar, and the complete
[Hungarian interface gallery](docs/screenshots.md#hungarian-interface-magyar).
[docs/vision.md §8](docs/vision.md#8-screen-by-screen-walkthrough) describes every screen in detail. The sample
case is the fictional Hungarian commercial dispute in [`samples/`](samples/README.md). Its five documents are a
contract, handover minutes, a **scanned** final invoice, correspondence and a payment demand, with deliberate
evidence gaps and contradictions.

### India legal profile: English, Hindi and Marathi

The fictional Indian demo firm *Deshpande & Associates, Advocates* uses the India legal profile. Its sample
case, *Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)* (DA/2026/0138), is a
cheque-dishonour matter with five documents in English, Hindi and Marathi, one of them a scanned cheque return
memo ([`samples/in/`](samples/in/README.md)). These shots were captured on 2026-10-28 from the local Docker stack
in offline demo mode, signed in as the firm's administrator, Adv. Meera Deshpande, with the English interface.
The case content (documents, AI output, drafts) keeps its own language whatever the interface language.

Every upload has a document language, which selects the OCR models, the search configuration and the page
labels. A search for धनादेश (cheque) finds the Marathi reply notice and the scanned memo. The memo's text is
real Tesseract output (`mar+eng`) on the generated scan, with the small recognition errors OCR makes
(`FICTONUCG2?` for the IFSC code `FICT0NUC021`, `रे` for `₹`).

![Documents tab of the Indian sample case: the document language at upload, and a search for a Marathi word with hits in the scanned memo and the Marathi reply](docs/images/screenshots-in/en/06-search-devanagari.png)

Questions and answers on the Indian case. The case language is English, so the answers are in English, also
for the question asked in Marathi. Each quote keeps the language of its source (the Marathi reply, the scanned
memo, the English notice), and the numbered chip after it opens the cited passage. In demo mode the answers come
from keyword matching.

![Two answered questions, one asked in Marathi, with English answers quoting the Marathi reply, the scanned memo and the English notice](docs/images/screenshots-in/en/09-qa.png)

The complaint under sections 138 and 142 of the Negotiable Instruments Act, generated in Marathi from a
starter template; the interface around it stays English. A `[[MISSING: …]]` marker stands in for the
magistrate's court and its place, which the documents do not give, and the review panel lists the missing
information.

![Marathi complaint draft in the English interface, with a missing-data marker and the review panel](docs/images/screenshots-in/en/11-draft-marathi.png)

The nine India starter templates: the section 138 legal notice in English, Hindi and Marathi, the complaint
in English and Marathi, a plaint, a written statement, a regular bail application and a consumer complaint.
Each is marked *Starter template – must be reviewed by an advocate* until an administrator marks it as
reviewed; their statutory references are hints to verify.

![Template list with the nine India starter templates in English, Hindi and Marathi](docs/images/screenshots-in/en/10-templates-starter.png)

The firm settings: the legal profile with *Install missing defaults*, the default document language, and the
switch for AI vision re-reading of low-confidence scans, which is off for new India-profile firms (greyed out
here because the deployment switch is off too).

![Firm settings with the India legal profile, the default document language and the vision switch](docs/images/screenshots-in/en/12-firm-settings-profile.png)

The full India set (13 shots in the English interface, and three each in the Hindi and the Marathi interface)
is in
[`docs/images/screenshots-in/`](docs/images/screenshots-in/), with captions in
[docs/screenshots.md](docs/screenshots.md#indian-demo-firm-india-legal-profile).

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
| **A secure, separate workspace for each firm** | Each firm is a tenant. Firm roles are *admin*, *lawyer* and *assistant*; each case also has its own team with the roles *owner*, *editor* and *viewer*. Onboarding is by invitation only. Firm admins manage case teams but **cannot read case content without being a member**. An admin can add themselves to a case, and that is audited. Isolation is enforced in the application and again by PostgreSQL Row-Level Security. |
| **Take in case documents, including scans** | PDF and DOCX upload with strict validation. Each document has a content language (Hungarian, English, Hindi or Marathi), chosen at upload; changing it later processes the document again. Text is extracted per page; near-empty pages are OCR'd with Tesseract using the document's language (`hun+eng` for Hungarian; `eng`, `hin+eng` or `mar+eng` for English, Hindi or Marathi documents), with an optional Claude vision fallback. A Hindi or Marathi PDF whose text layer is unusable, because Devanagari words come apart or a legacy font stores no real Devanagari (Shree-Lipi is checked first, Kruti Dev second), is read again with Tesseract only, never with vision; if that does not help, the layer is kept and the document is flagged. Page labels are stored in the document's language (*3. oldal*, *Page 3*, *पृष्ठ 3*), and the interface shows them in its own language. Search uses PostgreSQL full-text search in each passage's language: `hungarian`, `english`, and for Hindi and Marathi a Devanagari-folded `simple` configuration with light stemming. Hungarian and English words also match by the prefix of their stem, so *kötbér* finds *kötbért* and the phrase *"műszaki átadás"* finds *műszaki átadás-átvételi*. A number typed in Devanagari digits (००४५१२) also finds it written in Latin digits (004512). |
| **Legal profiles for Hungary and India** | Each firm has a legal profile. The Hungarian profile works as before: Hungarian and English documents, Hungarian output, the Hungarian categories and templates. The India profile has English, Hindi and Marathi documents and output, India categories (8 case types, 9 procedural stages, 7 objectives), India prompts and starter templates, and AI vision OCR switched off for new firms. Analyses and answers are written in the case's language, drafts in the template's language (in the offline demo mode, analyses are written in English whatever the case language). Switching a firm's profile changes no existing case, category or template: it installs the missing defaults, resets a default document language the new profile does not allow, and for India switches vision OCR off. |
| **Extract and organise the case** | Analysis step 1 (*tényállás*, the facts): parties, timeline, amounts, each side's claims, a document overview and open questions. Parties, timeline events, amounts and claims each cite the passages they come from. |
| **Guided AI analysis** | Three steps: facts, then legal issues (legal basis, strength of the client's position, arguments for and against, evidence needed), then evidence and gaps (support per assertion, missing evidence, contradictions). The lawyer can add guidance per run. Each run records its model, prompt version, author and cost. |
| **Answers with source references** | Q&A uses Claude's native citations, resolved to the stored page and passage. A source drawer shows the quoted text in context. Uncited content is flagged. |
| **Drafts from templates** chosen by case type, procedural stage and objective | Firm templates mix AI-written sections with fixed, firm-controlled text. Generation runs section by section, with sources. Missing facts become visible `[[HIÁNYZÓ: …]]` ("missing") markers instead of invented text (`[[MISSING: …]]` in English, Hindi and Marathi drafts). Four Hungarian default templates exist as data in `backend/verdictum/services/template_library.py`: a payment demand (*fizetési felszólítás*), a statement of claim (*keresetlevél*), a statement of defence (*ellenkérelem*) and an employment-law opinion. India-profile firms get nine starter templates instead (`backend/verdictum/legal_content/in_templates.py`): the cheque-dishonour legal notice under section 138 of the Negotiable Instruments Act in English, Hindi and Marathi, the complaint under sections 138/142 in English and Marathi, a plaint, a written statement, a regular bail application and a consumer complaint. They are marked as starter templates that an advocate must review before use; their statutory references are hints marked "verify", and their Hindi and Marathi text is machine-written. |
| **Iterative lawyer review and revision** | Flagged paragraphs are highlighted and navigable, and the lawyer can flag any other paragraph by hand. Manual edits are saved as immutable versions with conflict detection. The AI can revise selected sections based on the lawyer's feedback. Versions can be compared with a word diff. Drafts move through the statuses draft → in review → final. |
| **Editable Word export** | A4 DOCX with an AI-review notice, citation markers and a sources list, Word comments on flagged paragraphs, and missing-data markers in bold red. |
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
  (`VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`, default 150,000 tokens). When a case does not fit, the truncation is
  recorded and shown to the lawyer
  ([ADR 0006](docs/adr/0006-full-context-first-passage-selection.md)).
- **One setting switches the AI provider.** `VERDICTUM_LLM_PROVIDER` selects the Claude API, Amazon Bedrock
  (EU region by default) or the offline demo provider, behind one protocol
  ([ADR 0011](docs/adr/0011-claude-provider-abstraction-bedrock-eu.md), [ADR 0012](docs/adr/0012-offline-demo-provider.md)).
- **Cookie sessions with CSRF protection, not JWTs in the browser.** Revocation is instant, idle timeouts are
  real, and no script-readable credential exists ([ADR 0003](docs/adr/0003-server-side-sessions-and-csrf.md)).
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
| **Sign-in** | Argon2id password hashes; at least 12 characters and a common-password list. After 5 consecutive failures the account is locked for 15 minutes, doubling up to 4 hours, with IP and unknown-account limits. TOTP two-step verification with single-use recovery codes; firms can make MFA mandatory. |
| **Sessions and CSRF** | Opaque 256-bit session tokens, stored only as hashes. The session cookie is `HttpOnly` and `SameSite=Strict`, and `Secure` (mandatory in production). 30-minute idle and 12-hour absolute expiry. A session-bound CSRF token plus an Origin allow-list on unsafe methods. Users can list and revoke their sessions; admins can revoke a user's sessions. |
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
| Backend, `backend/tests/` (76 test modules, 2,519 tests) | API, services, security, ingestion, AI layer (with fake SDK clients and the demo provider), jobs, CLI, demo seed, DOCX export, migrations, the language registry and India legal content | **2,449 passed, 70 skipped, 0 failed** on SQLite (2026-11-02, after the AI budget notices and alerts of FU-1 and FU-2, run in parallel with pytest-xdist; in the CI `backend` job the same day, with Tesseract, 2,456 passed and 63 skipped; on 2026-10-28 2,343 passed and 63 skipped in the gate of the AI model settings (model and effort per feature, separate efforts for revision and vision OCR, the 1-hour Q&A cache, corrected prices); earlier that day 2,217 passed and 62 skipped in the gate of the open-bug fixes and the rupee amounts; on 2026-10-27, after the fixes of the UI test campaign, 2,210 passed of 2,272; a first run of the campaign had 1 failure, `test_ai_context.py::test_output_texts_cover_every_language`, which counted the new punctuation field `full_stop` of the draft texts as a text that must contain Devanagari, while the Marathi sentence end is the plain full stop `.`; the test now checks the field's value instead). Of the skips, 56 need PostgreSQL (RLS, migration up/down, PostgreSQL full-text search, concurrency) and 7 need a local Tesseract binary, six of them with the `mar` model and four of those also with `hin` (all seven pass in the api image and in CI). |
| Backend on PostgreSQL 17 | The same suite in PostgreSQL mode, plus the `postgres`-marked RLS, role and migration tests | **2,511 passed, 8 skipped** (2026-11-02, CI job `backend-postgres` on `main` after the AI budget notices and alerts of FU-1 and FU-2, with the 63 `postgres`-marked tests passing in the `backend` job; on 2026-10-27 2,264 passed and 8 skipped, local `deploy/scripts/test-pg.sh`, after the fixes of the UI test campaign; 7 skips need a local Tesseract binary, and the recorded SQLite search results are compared on SQLite only, their PostgreSQL statements are pinned instead). The 55 `postgres`-marked tests (RLS, roles, migrations including `0002` with its UTF-8 guard and `0003`, per-language search plans, concurrent profile and language changes) all pass. At the phase 4 close-out the same day (2,228 tests, 54 of them `postgres`-marked), 2,220 passed and 8 skipped. On 2026-10-28 (gate of the AI model settings) all 56 `postgres`-marked tests passed, now with the round trip of migration `0004`, and 459 tests of 17 modules (migrations, RLS, administration including the AI settings, Q&A, draft lifecycle, analysis job) passed on PostgreSQL; the full suite was not rerun on PostgreSQL then. |
| Frontend, `frontend/src/**/__tests__/` | Pages, features, API client, auth guards, i18n parity of the four languages, the language dropdown (Vitest and Testing Library) | **1,000 tests in 63 files**, all passing (2026-11-02, after the AI budget notices and alerts of FU-1 and FU-2, locally and in CI; 968 in 61 files on 2026-10-28, gate of the AI model settings, with three workers; a first full run with the default number of workers had 967 passed, because one `TemplatePages.test.tsx` test hit the 15-second timeout on the loaded machine and passed when its file was run alone, 21 of 21; 952 in 60 files earlier that day, gate of the open-bug fixes and the rupee amounts; 919 in 58 files on 2026-10-27) |
| Sample documents, `samples/source/tests/` | Fiction markers, extraction facts and OCR ground truth of the five Hungarian sample files and the Indian set (English, Hindi, Marathi) with its OCR proof pages | 94 tests (39 + 55), passing |
| Static and security checks | ruff, mypy `--strict`, eslint, `tsc`, bandit, pip-audit | Clean; bandit has no findings and pip-audit reports no known vulnerabilities |
| Docker stack | Production-mode compose stack with Caddy, PostgreSQL 17 and Tesseract | Verified end to end locally: CLI admin, then sign-in, upload, OCR of the scanned invoice, search and demo analysis. A backup was taken and its database dump restored into a scratch database; restoring the document store has not been drilled yet. On 2026-10-19 the demo seed ran in the stack (local evaluation profile) on PostgreSQL 17: all five sample documents were processed, the scanned invoice by Tesseract OCR. On 2026-10-26 (phase 3) the stack with the `hin`/`mar` image seeded all three demo firms (a second run changed nothing, and an older Hungarian-only demo got the Indian firm added), read the scanned Marathi memo with `mar+eng`, passed the language smoke test (`deploy/scripts/smoke_languages.py`, 52 checks) and the new screens were checked in Chromium. On 2026-10-27 (phase 4) the stack with the calibrated image seeded both demo sets, showed the Marathi memo as OCR'd (confidence 91.9, no warning), found `धनादेश` and the Devanagari-digit `००४५१२` (also in the English documents), answered questions with citations, generated and exported a Marathi draft, and passed the language smoke test again (52 checks). On 2026-10-28 (gate of the AI model settings) a stack built from this code migrated to `0004` and was seeded; in Chromium the admin of the Indian demo firm changed Q&A to Sonnet 5.5 with effort Medium and Revise with AI to Haiku 5.5 with effort Low in the card *AI model and effort per feature* (one audit entry per feature with the previous and new model and effort, readable in English and Hindi), the lawyer of the firm had no administration menu, got 403 from `/api/admin/ai-settings` and could still ask questions, and with the budget at 0 or below the month's spend Q&A, an analysis step, a new draft and a revision were refused with 402 `ai_budget_exceeded` while viewing documents, search, manual edits and the Word export kept working; the Hungarian UI showed the card in Hungarian. |
| Browser, `frontend/e2e/screenshots.spec.ts` and `screenshots-in.spec.ts` | Playwright in Chromium against the seeded Docker stack: real sign-in, 23 screens in an English run (22 in a Hungarian run), soft checks of the seeded content; the Indian demo firm's set in English (13), Hindi (3) and Marathi (3) | **23 passed** for the English set and **13 + 3 + 3 passed** for the Indian set (2026-10-27, local run against a freshly built and seeded stack with the fixes of the UI test campaign); the Hungarian set is from 2026-10-19, before the language dropdown (22 passed). It produces the [screenshots](docs/screenshots.md); it is not a functional test suite and does not run in CI. |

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

The `backend` job installs Tesseract with the `hun`, `eng`, `hin` and `mar` models, so the real-OCR tests run
there. The `docker` job also checks that the api image lists all four Tesseract models and runs the Hindi and
Marathi OCR self-test (`python -m verdictum.ocr_selftest`) in it.

The results above come from local runs. On GitHub Actions all five CI jobs pass (first on 2026-10-18; most
recently on 2026-10-26 on the phase 4 code, where the `backend` job reported 2,174 passed and 54 skipped on
SQLite and `backend-postgres` 2,220 passed and 8 skipped): `backend` (reporting 95% backend coverage,
statements and branches), `backend-postgres`, `frontend`, `samples` and `docker` (image builds, Trivy scan,
compose smoke test). The first runs there surfaced two issues, both fixed: day bucketing in the usage report on
the runner's SQLite version, and Trivy secret-scan false positives inside installed third-party Python packages
(allow-listed in `.github/trivy-secret.yaml`).

**Gap:** functional browser end-to-end tests are not written yet. The two Playwright specs,
`frontend/e2e/screenshots.spec.ts` and `screenshots-in.spec.ts`, capture the screenshots; they do not drive
uploads, analyses, questions, drafting or the Word export through the browser, and Playwright does not run in
CI. Details and run commands:
[docs/testing.md](docs/testing.md) and [frontend/e2e/README.md](frontend/e2e/README.md).

```bash
make test          # backend (SQLite) + frontend unit tests
make test-pg       # backend against a throwaway PostgreSQL 17 container (needs Docker)
make lint typecheck security
```

## Quickstart

### Prerequisites

- **Python ≥ 3.12** and **Node.js ≥ 22.12** for local development (the images and CI use Python 3.12 and
  Node 24);
- **Docker** with Compose v2 for the containerised stack;
- optional: **GNU make** (on Windows: `winget install ezwinports.make`; run the targets from Git Bash) and
  **Tesseract** with the `hun` language pack (and `hin` and `mar` for Hindi and Marathi scans), to OCR scanned
  PDFs outside Docker. Without Tesseract, scanned pages stay empty and the document gets an `ocr_unavailable`
  warning. The Docker image includes Tesseract with the `hun`, `eng`, `hin` and `mar` models.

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
3. **Users** (*Felhasználók*): invite colleagues. Verdictum does not e-mail invitations (the only e-mail it sends
   is the AI budget alert to administrators, when SMTP is configured); the admin copies the one-time invitation
   link, which is valid for 72 hours.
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
| Vision OCR fallback | `VERDICTUM_OCR_VISION_FALLBACK=true` (off by default) | Sends rendered page images of scanned pages that Tesseract cannot read, or reads with low confidence (below 60; below 83 for Hindi and Marathi), to the configured provider. Each firm also has its own switch: on for new Hungarian firms, off for new India-profile firms. Never used with `demo`. |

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
  token, output included; large cases reach that with the default 150,000-token context budget.
- **Separate efforts for revision and vision OCR:** *Revise with AI* and the AI reading of scanned pages have their
  own deployment effort (`VERDICTUM_AI_EFFORT_REVISE`, `VERDICTUM_AI_EFFORT_OCR`) instead of sharing the draft
  effort or a fixed `low`; the defaults keep the earlier behaviour.
- **1-hour Q&A cache:** Q&A keeps a case's documents in Claude's prompt cache for an hour instead of 5 minutes
  (`VERDICTUM_AI_QA_CACHE_TTL=1h`, the default; `5m` goes back). A follow-up question asked 5 to 60 minutes after
  the previous one then reads the cache instead of paying a new cache write. Analysis, drafting and revision keep
  the 5-minute cache.
- **Cost:** each call is priced at the rates of the model that answered, so *Admin > Usage and costs* shows the
  cost of the mix the firm chose. The prices, the estimated cost of each option (for example drafting, revision
  and Q&A on Sonnet 5.5 and vision OCR on Haiku 5.5: about 44% below all Opus 5.5 for a sample workload) and the
  quality points to test first are in [docs/ai-costs.md](docs/ai-costs.md#2-model-and-effort-per-feature) (§2
  and §5.5). What lawyers can and cannot do once the firm's monthly budget is used up is in
  [docs/ai-costs.md](docs/ai-costs.md#when-the-firms-ai-budget-is-used-up).
- **Demo mode:** with the offline demo provider the setting is saved, but nothing calls Claude.

## Repository structure

```text
.
├── backend/                      Python 3.12 package "verdictum" (API, worker, CLI) + migrations + tests
│   ├── verdictum/
│   │   ├── api/                  thin FastAPI routers; deps.py = auth, tenancy, case roles, rate limits
│   │   ├── services/             domain logic: cases, ingestion/, search, analysis, qa, templates,
│   │   │                         drafting, docx_export, admin, usage, budget_alerts, mail, audit, storage
│   │   ├── ai/                   provider protocol, Claude/Bedrock client, demo/ provider, context selection,
│   │   │                         quote verification, pricing, prompts/ (versioned .md), schemas/
│   │   ├── security/             passwords, sessions, CSRF, MFA, crypto, rate limiting, HTTP middleware
│   │   ├── models/               SQLAlchemy models (20 tables)
│   │   ├── schemas/              Pydantic request/response models
│   │   ├── text/                 Unicode and Devanagari text utilities (folding, scripts, word lists)
│   │   ├── legal_content/        legal-profile data: Hungarian and India taxonomy, India starter templates
│   │   ├── languages.py          registry of content languages, legal profiles and UI locales
│   │   ├── ocr_selftest.py       Hindi/Marathi OCR self-test (python -m verdictum.ocr_selftest)
│   │   └── main.py, worker.py, jobs.py, cli.py, seed.py (demo data), config.py, db.py, errors.py, logging.py
│   ├── alembic/                  migrations: 0001_initial (schema, RLS policies, audit triggers, grants),
│   │                             0002 (legal profile, content languages, hi/mr locales, per-language FTS),
│   │                             0003 (search index for the stem-prefix match),
│   │                             0004 (the firm's AI model and effort per feature)
│   ├── tests/                    pytest suite (76 test modules plus shared helpers and fixtures)
│   ├── Dockerfile                one image for api, worker and migrate (includes Tesseract hun, eng, hin, mar)
│   └── pyproject.toml
├── frontend/                     React 19 + TypeScript SPA (Vite, Mantine, TanStack Query, i18next)
│   ├── src/                      pages/, features/, api/, components/, auth/, i18n/ (en, hu, hi, mr), layout/
│   ├── e2e/                      Playwright screenshot specs (Hungarian demo firm, Indian demo firm), helpers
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
- **Security and accounts.** Authentication, MFA and sessions; invitations; firm and case roles; the account
  security page.
- **Cases and documents.** Cases and case teams; document upload and ingestion (PDF, DOCX, Tesseract OCR); search.
- **AI features.** Guided analysis (facts, issues, evidence); Q&A with citations; templates, section-based
  drafting, revision, versions and DOCX export.
- **Administration.** Users, invitations, firm settings (including the Claude model and effort per AI feature,
  visible to administrators only) and taxonomy, usage and costs, the audit log with CSV export, the job monitor
  with retry. When the firm's monthly AI budget is nearly or fully used, administrators see a notice on every
  page (2026-10-30), and the moment 90% and 100% are first reached in a month is audited and e-mailed to them
  (2026-11-02; e-mail over SMTP, off unless configured).
- **Frontend.** All screens, in English (the default) and Hungarian, plus Hindi and Marathi as machine
  translations awaiting native review (marked *MT* in the language dropdown).
- **Delivery.** The Alembic migrations (`0001_initial` with PostgreSQL RLS, `0002` for legal profiles and
  content languages, `0003` for the search index of the stem-prefix match, `0004` for the firm's AI model and
  effort per feature, `0005` for the AI budget alerts); Dockerfiles, Docker Compose and
  Caddy; the backup script; the CI workflow; Dependabot. The production-mode stack was brought up and exercised
  end to end locally. The automatic certificate (ACME) flow with a real public domain has not been tried yet.
- **Demo data and screenshots** (2026-10-19). The demo seed (`python -m verdictum.seed`, `make seed`,
  `make stack-seed`) loads two fictional Hungarian firms (and, since phase 3, an Indian one), their users,
  categories, default templates and cases, and the sample case with its documents, analyses, questions and drafts,
  plus an illustrative history outside production. The Playwright spec `frontend/e2e/screenshots.spec.ts` captured the
  [screenshots](docs/screenshots.md) from the Docker stack: 23 of the English interface and 22 of the Hungarian
  interface. The English set was captured again on 2026-10-27, with the Indian set, after the fixes of the UI
  test campaign, and both again on 2026-10-28 with amounts in rupees and the new file-name wrapping (open bug
  OB-2).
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
    2026-10-27; the larger `tessdata_best` models were not better, so the image keeps the Debian models);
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
  2026-10-27) was calibrated on generated proof pages.
- **Open bug [OB-1](docs/open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number):** the Hindi OCR
  proof page reads its cheque number `004512` as `004542`, so the OCR self-test does not enforce that page's
  tokens (deferred by the product owner on 2026-10-27).

**Next steps** (proposed order; the itemised list is in
[requirements-traceability.md §10](docs/requirements-traceability.md#10-not-yet-implemented-consolidated-list)):

1. **Evaluate with the real Claude API** on representative Hungarian and Indian cases, and verify the Bedrock
   path against AWS (EU region).
2. **Functional Playwright end-to-end tests** of the core workflows (sign-in with MFA, upload, analysis, Q&A,
   drafting, Word export), run in CI.
3. **Independent security review and penetration test.**
4. **Malware scanning of uploads**, e.g. ClamAV in the ingestion job.
5. **E-mail delivery of invitations, and a password-reset flow.** The SMTP delivery exists since 2026-11-02, used
   so far only for the AI budget alerts (`backend/verdictum/services/mail.py`); invitations are still copied by
   hand.
6. **Review of the legal content** (templates, prompts, demo fixtures): the Hungarian content by a Hungarian
   lawyer, the India content by an Indian advocate.
7. **Operational hardening.** A hashed Python lock file for reproducible images, egress filtering, monitoring and
   alerting, configurable retention.

**Follow-ups of finished work** are in [docs/follow-ups.md](docs/follow-ups.md), each with an id (FU-n), what
happens today, a proposal and how to check it. They include:

- comparing Sonnet 5.5 and Haiku 5.5 with Opus 5.5 per feature before a firm moves off Opus;
- a higher output cap;
- a smaller passage budget for Haiku 5.5;
- a fresh job lock for long drafts;
- the Batch API.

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

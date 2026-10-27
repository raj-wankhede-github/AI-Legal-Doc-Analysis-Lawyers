# Screenshots

This page has two screenshot galleries of Verdictum v0.1.0, one for each interface language:

- **[English interface (default)](#english-interface-default)**: 23 screenshots in `docs/images/screenshots-en/`.
  English is the default language of the sign-in page and of new user accounts.
- **[Hungarian interface (Magyar)](#hungarian-interface-magyar)**: 22 screenshots in `docs/images/screenshots/`.
  Every screen is fully translated into Hungarian. A user switches with the language dropdown, and the choice
  is saved on the user's account and on the device. **This set was captured before the language dropdown
  replaced the HU/EN switch**, when Hungarian was still the default, so it shows the old two-button switch.

Since 2026-10-20, Hindi and Marathi can be selected in the language dropdown as machine translations awaiting
native review, marked *MT* ([translations.md](translations.md)). Both galleries were captured before that,
except the English set's [screenshot 23](#language-menu) and [screenshot 17](#template-editor), retaken on
2026-10-27. The screenshots of the Indian demo firm (English, Hindi and Marathi interface) are in
`docs/images/screenshots-in/`.

Both galleries follow the order a lawyer works through a case: sign in, open a case, add documents, run the
guided analysis, ask questions, draft, then the templates, administration and account pages. The
[project README](../README.md#screenshots) shows the most important English ones.

**How they were made.** Both sets were captured on 2026-10-19 from the local Docker Compose stack
(PostgreSQL 17, the API and worker with Tesseract OCR, Caddy on `http://localhost:8080`, the local evaluation
profile of `.env.example`). Playwright signed in through the real login form in Chromium at 1440 px wide and
captured each screen with `frontend/e2e/screenshots.spec.ts`; some images are taller than 900 px to show a whole
page or section, and the language menu (23) is a 576 × 196 px crop of the header captured at twice the
resolution (1152 × 392 px image). The English set was captured after the language dropdown was added, from a
freshly rebuilt and reseeded stack. The Hungarian set was captured earlier the same day. English shots 17 and 23
were retaken on 2026-10-27 from a freshly seeded stack of the same kind. The data comes from the demo seed
(`python -m verdictum.seed`, see [Development §7.1](development.md#71-demo-data)). The signed-in user is
**Dr. Kovács Anna** (`admin@kovacs-tarsai.example`), the firm's administrator and an owner of the sample case.

**Only the interface is translated.** In both sets the case content stays Hungarian, because it is the content
of a Hungarian case. That includes:

- the sample documents;
- case titles and descriptions;
- the AI analyses, answers and drafts, including page references written inside their text;
- the template texts.

Case types, procedural stages and objectives are firm categories with a Hungarian and an English label, so they
follow the interface language. So do the page references in the interface (page list, search results, source
chips and source lists): the label stored with each PDF passage is Hungarian (*1. oldal*), and the English
interface shows it as *Page 1*. Paragraph ranges of Word documents (*¶ 1–12*) look the same in both.

> **Read these screenshots with three facts in mind.**
>
> - **Offline demo mode.** No live Claude API call was made. The stack ran with
>   `VERDICTUM_LLM_PROVIDER=demo`, so every analysis, answer and draft is the deterministic output of the offline
>   demo provider ([ADR 0012](adr/0012-offline-demo-provider.md)). For the sample case it returns hand-written
>   Hungarian results; questions are answered by keyword matching. The screenshots show the product's
>   behaviour (quote verification, citations, review flags, versions, cost tracking), **not the quality of
>   Claude's output**.
> - **Fictional data.** Every firm, person, company, address and case is fictional. The e-mail addresses use
>   the reserved `.example` domain. The documents are the fictional sample case in
>   [`samples/`](../samples/README.md).
> - **Illustrative history.** Outside production the seed dates its records over the past weeks (working days
>   only) and gives the users plausible last sign-ins, so the screens look like a firm at work. It also writes
>   illustrative AI usage rows, so the cost figures on the dashboard (02) and the usage report (19) are demo
>   figures, not real Claude bills. The audit log keeps real times. `--no-history` switches this off.

To capture them again, follow [`frontend/e2e/README.md`](../frontend/e2e/README.md): start the stack, load the
demo seed, then run `npm run screenshots` (English set) with `E2E_BASE_URL=http://localhost:8080`. Each run
writes only into its own folder. The Hungarian set is kept as published: `npm run screenshots:hu` overwrites it
only with `E2E_OVERWRITE_HU_SET=1`, and a re-capture would show the language dropdown instead of the old HU/EN
switch. A screen-by-screen description of every page, with
its rules and components, is in [vision.md §8](vision.md#8-screen-by-screen-walkthrough).

**Contents**

- [English interface (default)](#english-interface-default)
  1. [Sign-in](#1-sign-in)
  2. [Dashboard and cases](#2-dashboard-and-cases)
  3. [Documents, OCR and search](#3-documents-ocr-and-search)
  4. [Guided analysis](#4-guided-analysis)
  5. [Questions and answers](#5-questions-and-answers)
  6. [Drafting and review](#6-drafting-and-review)
  7. [Templates](#7-templates)
  8. [Administration](#8-administration)
  9. [Account security](#9-account-security)
  10. [Languages](#10-languages)
- [Hungarian interface (Magyar)](#hungarian-interface-magyar)
  1. [Sign-in, dashboard and cases](#hu-1-sign-in-dashboard-and-cases)
  2. [Documents, OCR and search](#hu-2-documents-ocr-and-search)
  3. [Guided analysis](#hu-3-guided-analysis)
  4. [Questions and answers](#hu-4-questions-and-answers)
  5. [Drafting and review](#hu-5-drafting-and-review)
  6. [Templates](#hu-6-templates)
  7. [Administration](#hu-7-administration)
  8. [Account security](#hu-8-account-security)
  9. [The English interface, as captured with the HU/EN switch](#hu-9-the-english-interface-as-captured-with-the-huen-switch)

---

## English interface (default)

### 1. Sign-in

#### Login page

The sign-in page. The left panel sums up the product: source-cited analysis, template-based drafting, and
firm-level data isolation and encryption. There is no public sign-up: accounts are created by a firm
administrator's invitation. The language dropdown (*English*) is at the top right. A language picked here is
remembered on this device and, after sign-in, saved to the user's account; without a choice here, the language
saved on the account applies.

![Verdictum sign-in page in English, with the product summary on the left, the e-mail and password form on the right and the language dropdown at the top right](images/screenshots-en/01-login.png)

### 2. Dashboard and cases

#### Dashboard

The dashboard of the firm administrator. It shows her open cases (3), the documents in them (5) and this
month's AI cost against the firm's monthly budget: US$22.29 of US$50.00, 45%, 170 AI calls. In the English
interface amounts use decimal points (`US$50.00`); in Hungarian they read `50,00 USD`. These cost figures are
**illustrative demo data** from the seed (see the notice above). Below are her open cases with case type,
procedural stage, document count, her case role and the date of the last change. The *DEMO MODE* badge in the
header marks the offline demo provider, and the language dropdown next to it shows *English*. The
*Administration* menu is shown to firm administrators only. The greeting depends on the time of day.

![Dashboard with three tiles (open cases, documents, AI cost against the monthly budget in US dollars) and three case cards](images/screenshots-en/02-dashboard.png)

#### Case list

The case list with search and a status filter (open, closed, archived, all). The columns are the case title,
case number, client, case type, procedural stage, the user's own case role, document count and the last change.
The first case shows *Not a member*: a firm administrator sees that the case exists and manages its team, but
cannot open its content without joining it, and joining is audited.

![Case list with four open cases, one of which the administrator is not a member of](images/screenshots-en/03-cases.png)

#### Case overview

The sample case *KT/2026/0412*: a contractor's fee dispute between two fictional companies. The header shows the
status (*Open*), the case team's avatars and the user's own role (*My role: Owner*). The overview shows the case
details and the Hungarian case description, the content counts (5 documents, 3 analyses, 3 questions, 2
drafts) and the five workflow steps, all done. The *Delete case* section at the bottom states that deleting a
case removes its documents, analyses, questions and drafts, while the audit log entries stay.

![Case overview with the case details, content counts, the five completed workflow steps and the delete section](images/screenshots-en/04-case-overview.png)

### 3. Documents, OCR and search

#### Documents tab

The upload area (PDF or DOCX, up to 25 MB per file), a search box for the case's documents, and the five sample
documents, all processed (*Ready*). The scanned final invoice `03_vegszamla_szkennelt.pdf` is an image without a
text layer. Its *OCR* badge shows that its text was recognised by Tesseract in the Docker stack.

![Documents tab with the upload area, the search box and five processed documents, one with an OCR badge](images/screenshots-en/05-documents.png)

#### Document viewer

The viewer on the scanned invoice, opened the way a source reference opens it, with one passage highlighted:
the invoice totals (net, VAT, gross; amount payable 43 116 500 Ft). The image shows the whole page: the file
name, *Pages: 1* and the *OCR* badge at the top, the page list (*Page 1*) with the OCR confidence of the page
(*OCR 90%*), and the recognised text under the heading *Page 1*. The text is **raw OCR output**, so some words
and table rows are imperfect, for example "elélegszamla" and the garbled table header above the totals. Answers
and analyses cite this text, and quote verification is tolerant of such recognition errors.

![Document viewer showing the whole OCR text of the scanned invoice with the totals passage highlighted](images/screenshots-en/06-document-viewer.png)

#### Full-text search

A search for *kötbér* (penalty for late performance) on the documents tab of the sample case: six hits in the
contract and the e-mail export, each with its document, page or paragraph label and the matches highlighted,
including inflected forms such as *kötbért*. On PostgreSQL, search uses the `hungarian` full-text configuration.

![Search results for "kötbér" with six highlighted hits in two documents, below the case header and tabs](images/screenshots-en/07-search.png)

### 4. Guided analysis

The analysis screenshots show the top of the page: the case header, the tabs, the three-step stepper
(*Facts and parties → Legal issues → Evidence and gaps*), the guidance field for a new run and the run history,
then the selected step's result. The results themselves are Hungarian, the language of the case.

#### Step 1: facts and parties

The first analysis step. The source verification reports that all 38 statements are backed by sources; the
server compared each quote with the cited passage. The analysis took all 29 passages of the case into account.
Below are the case summary and the parties, each with source chips that name the document and page or
paragraph.

![Facts step with the stepper, the source verification (38 of 38 statements backed), the case summary and the parties table with source chips](images/screenshots-en/08-analysis-facts.png)

#### Step 2: legal issues

The second step, run with the lawyer's guidance "Különösen a kötbért és a beszámítást vizsgáld." ("Look
especially at the penalty and the set-off."). The source verification reports 28 of 30 statements backed by
sources and 2 without a source, marked red. Below are the preliminary legal assessment and the first legal
issue with its legal basis (statute and contract references). The demo generator cannot reason about guidance;
it moved the issues whose title or description contains a guidance keyword to the front (the delay penalty and
its set-off is now issue 1), and the last sentence of the assessment says exactly that. A real model weighs the
guidance as a whole.

![Legal issues step with the lawyer's guidance, the source verification (28 of 30 backed), the preliminary assessment and the first issue on the penalty and set-off](images/screenshots-en/09-analysis-issues.png)

#### Step 3: evidence and gaps

The third step: missing evidence sorted by priority (8 items, each with the reason it is needed) and
contradictions between the documents (4), each backed by the passages that contradict each other. The source
verification reports 13 of 17 statements backed and 4 without a source.

![Evidence step with missing evidence by priority and four contradictions with source chips](images/screenshots-en/10-analysis-evidence.png)

#### Source drawer

Clicking a source chip opens the *Source passage* drawer next to the analysis. It names the document (the
handover protocol) and its paragraphs, shows the verification result (*Verified quote*) and the cited quote,
and below it the whole passage text with the quoted sentence highlighted. A link opens the passage in the
document viewer.

![Source drawer with the document name, the verified-quote badge, the quote and the handover protocol passage with the quoted sentence highlighted](images/screenshots-en/11-source-drawer.png)

### 5. Questions and answers

#### Answers with citations

The last two questions of the case history and the question box. Each answer quotes passages; the numbered chip
right after a quote opens the passage it comes from, and the sources are listed below the answer (document and
page or paragraph). In demo mode the answers are built by keyword matching, which the answer says, and the
model is shown as `demo-offline`. With the Claude API the answers use Claude's native citations, which the
server resolves to the same passages. The question box holds a typed follow-up question that was not sent.

![Two questions with cited answers, a numbered chip after each quote, the source lists and the question box](images/screenshots-en/12-qa.png)

### 6. Drafting and review

#### Drafts tab

The case's drafts: a statement of claim (*Keresetlevél*) at version 3 and a payment demand (*Fizetési
felszólítás*) at version 1, each with its template, status (*Draft*), version, generation state (*Done*) and
last change.

![Drafts tab listing two drafts with template, status, version and generation state](images/screenshots-en/13-drafts.png)

#### Draft editor with review flags

The statement of claim at its current version, v3 (*Manual edit*), ready to edit. The first section shows a
`[[HIÁNYZÓ: az eljáró bíróság megnevezése]]` marker (missing: the name of the competent court) instead of an
invented court, flagged *Needs review*, with the AI's review note and its sources; the parties section below
quotes the companies' registration details from the contract. The *Review* panel on the right counts the
flagged paragraphs (10 of 30), jumps to the next one, explains the colours and lists the missing information.
The *Revise with AI* form starts below it.

![Draft editor at version 3 with a missing-data marker, a review note, source chips and the review panel](images/screenshots-en/14-draft-editor.png)

#### Version comparison

The word diff between version 1 (AI generation) and version 3 (manual edit), changed sections only: 39 words
inserted and 3 deleted. Version 2 was an AI revision with the feedback "Egészítsd ki a tényállást a szerződés
7.3. pontjával: csekély jelentőségű hiányok miatt a Megrendelő az átvételt nem tagadhatja meg." ("Add clause 7.3
of the contract to the facts: the customer cannot refuse acceptance over minor defects."). Its addition is the
green paragraph at the end of the facts section, which quotes clause 7.3 and names the source the way a court
filing does: the contract and its exhibit number (A/2). In version 3 the lawyer replaced the missing
fee-payment exhibit (`[[HIÁNYZÓ: az illeték megfizetésének igazolása]]`) with the bank transfer receipt.

![Version comparison from version 1 to version 3: an added paragraph quoting clause 7.3 and the filled-in fee-payment exhibit](images/screenshots-en/15-version-diff.png)

### 7. Templates

#### Template list

The firm's drafting templates: the four default Hungarian templates, installed by the demo seed. They can be
filtered by case type, procedural stage and objective; general templates appear under every filter. Each row
shows the case type, stage and objective in the interface language, the number of sections, the version, the
status (*Active*) and the last change.

![Template list with four templates and filters for case type, procedural stage and objective](images/screenshots-en/16-templates.png)

#### Template editor

The editor of the statement-of-claim template. It has the basic data (name, description, case type, procedural
stage, objective, language, active switch), the placeholders that fixed text may use (for example
`{{case.reference_no}}`) and the first of its 12 sections, which the AI writes (*AI-written*). The template
language is Hungarian; it is the language of the drafts, not of the interface, and the select offers the draft
languages of the firm's legal profile (Hungarian profile: Hungarian only; India profile: English, Hindi and
Marathi), plus the template's stored language when that is another one. Saving a template increases its version
number, and each draft records the template version it was made from.

The placeholder card names both missing-data markers (*[[MISSING: …]]; [[HIÁNYZÓ: …]] in Hungarian drafts*)
and gives the date example in English (*17 October 2026*), noting that the date is written in the template's
language (retaken on 2026-10-27; the image of 2026-10-19 still showed the Hungarian examples).

![Template editor with basic data, the list of placeholders and the first section](images/screenshots-en/17-template-editor.png)

### 8. Administration

#### Users and invitations

The firm's users with role, status, two-step verification status and last sign-in, and the invitations: a form
for a new invitation and the pending invitation for `gyakornok@kovacs-tarsai.example`. Dr. Tóth Márton has
two-step verification switched on (*Enabled*); the seed gave his demo account a random secret that is stored
only encrypted and never shown. An invitation link is valid for 72 hours and can be used once. Verdictum does
not send e-mail, so the administrator copies the link.

![Users table with four users, one with two-step verification on, and the invitations section with one pending invitation](images/screenshots-en/18-admin-users.png)

#### Usage and costs

The AI usage report for the current month. The monthly budget card reads US$22.29 / US$50.00 (45%, *OK*,
remaining US$27.71). Tiles show the total cost, AI calls (170), input, output and cache-read tokens and
failed calls; below are the daily cost chart and the breakdown by purpose. Amounts use decimal points, and
large numbers are grouped with commas (2,654,995 input tokens). Totals and budgets are shown with two decimals;
the costs per purpose have four (US$4.9940, US$4.9793, …), so the column lines up. **These are illustrative demo figures**: the
seed wrote usage rows with plausible Claude token counts for three weeks of work on the sample case, priced with
the app's price table and labelled *claude-opus-5-5 (illustrative)* in the list of recent calls further down the
page (the label is interface text in the UI language, *illusztratív* in Hungarian, also on stacks seeded before
2026-10-21, which store the Hungarian label). No API call was made; the demo provider's own calls are recorded at
zero cost.

![Usage and costs page with the budget card in US dollars, six tiles, a daily cost chart and a breakdown by purpose](images/screenshots-en/19-admin-usage.png)

#### Audit log

The audit log with filters for action type, actor and date range, and a CSV export. It is filtered to the actor
Dr. Szabó Péter, the lawyer who uploaded the sample documents, ran the analyses, asked questions and created and
revised the drafts. Each entry has the time, the action with its machine name (for example *Draft created*,
`draft.created`), the actor, the affected item and the IP address (none here: the seed acted without an HTTP
request). Audit entries keep their real time, so they show the day the seed ran, not the illustrative dates of
the records. The date fields are the browser's own date inputs; Chromium on Windows shows them as
`mm/dd/yyyy` in English.

![Audit log filtered to one lawyer, with his draft, question and analysis entries](images/screenshots-en/20-admin-audit.png)

### 9. Account security

#### Profile, password, two-step verification and sessions

The account security page: the profile with the *Interface language* (*English*), a password change with the
requirements checked as you type, the two-step verification setup step, and the active session. The QR code
and the secret were hidden and covered with labelled boxes before the screenshot was taken, so they are not in
the image; two-step verification was not switched on.

![Account security page with profile and interface language, password change, the MFA setup step with the QR code and key hidden, and the active session](images/screenshots-en/21-account-security.png)

### 10. Languages

#### Language menu

The open language dropdown in the header. The sign-in page has the same dropdown, and the profile's
*Interface language* field offers the same choices. *English* is selected and *Magyar* (Hungarian) can be
chosen. *हिन्दी (Hindi)* and *मराठी (Marathi)* can be chosen as well and carry an *MT* badge (machine translation,
native review pending); retaken on 2026-10-27 (the image of 2026-10-19 still showed them greyed out as *Coming
soon*). In the signed-in app the choice is saved on the user's account and on the device. In this
close-up the page content below the header is left out (hidden while the image was taken), so the crop does not
cut through the dashboard behind the list.

![The open language dropdown with English selected, and Magyar, Hindi and Marathi selectable, Hindi and Marathi with the MT badge](images/screenshots-en/23-language-menu.png)

#### The interface in Magyar

The dashboard after choosing *Magyar* in the dropdown: the whole interface is in Hungarian (*Irányítópult*,
*Nyitott ügyeim*, *DEMÓ MÓD*), with Hungarian number formats (*22,29 USD*, *Havi keret: 50,00 USD*) and
dates (*2026. okt. 15.*). The Hungarian gallery [below](#hungarian-interface-magyar) shows every screen in
Hungarian.

![The dashboard with the Hungarian interface, the language dropdown showing Magyar](images/screenshots-en/22-hungarian-ui.png)

---

## Hungarian interface (Magyar)

The same screens with the Hungarian interface. The Hungarian translation covers every screen, and the parity
test (`frontend/src/i18n/__tests__/parity.test.ts`) keeps its keys identical to the English ones. The captions
here are short; the [English gallery](#english-interface-default) above explains each screen in detail.

> **Captured before the language dropdown.** These 22 screenshots were taken on 2026-10-19, before the language
> dropdown replaced the HU/EN switch and before English became the default. They show the old two-button HU/EN
> switch at the top right of every page, and the last one shows the English interface. The screens are
> otherwise the same.

### HU 1. Sign-in, dashboard and cases

**01 Bejelentkezés** (sign-in), with the old HU/EN switch at the top right.

![Verdictum sign-in page in Hungarian, with the product summary on the left and the e-mail and password form on the right](images/screenshots/01-login.png)

**02 Irányítópult** (dashboard): open cases, documents and the AI cost against the monthly budget (about 22 of
50 USD, 45%, 170 AI calls; illustrative demo figures). The *DEMÓ MÓD* badge marks the offline demo provider.

![Dashboard with three tiles (open cases, documents, AI cost against the monthly budget) and three case cards](images/screenshots/02-dashboard.png)

**03 Ügyek** (cases): the case list; the first case shows *Nem tag* ("not a member").

![Case list with four open cases, one of which the administrator is not a member of](images/screenshots/03-cases.png)

**04 Áttekintés** (case overview) of the sample case, with the five workflow steps (*Munkafolyamat*) all done.

![Case overview with the case data, content counts, the five completed workflow steps and the delete section](images/screenshots/04-case-overview.png)

### HU 2. Documents, OCR and search

**05 Dokumentumok** (documents): five processed documents (*Kész*, "ready"), the scanned invoice with the *OCR*
badge.

![Documents tab with the upload area, the search box and five processed documents, one with an OCR badge](images/screenshots/05-documents.png)

**06** The document viewer: the OCR text of the scanned invoice with the totals passage highlighted, and the
page list (*Oldalak*) with the OCR confidence.

![Document viewer showing the whole OCR text of the scanned invoice with the totals passage highlighted](images/screenshots/06-document-viewer.png)

**07 Keresés** (search) for *kötbér*: six highlighted hits.

![Search results for "kötbér" with six highlighted hits in two documents, below the case header and tabs](images/screenshots/07-search.png)

### HU 3. Guided analysis

**08 Tények és felek** (facts and parties): the source check (*Forrásellenőrzés*), 38 of 38 statements backed,
the case summary and the parties.

![Facts step with the stepper, the source check (38 of 38 statements backed), the case summary and the parties table with source chips](images/screenshots/08-analysis-facts.png)

**09 Jogi kérdések** (legal issues), run with the lawyer's guidance: 28 of 30 statements backed, 2 flagged red.

![Legal issues step with the lawyer's guidance, the source check (28 of 30 backed), the preliminary assessment and the first issue on the penalty and set-off](images/screenshots/09-analysis-issues.png)

**10 Bizonyítékok és hiányok** (evidence and gaps): missing evidence by priority and contradictions between the
documents.

![Evidence step with missing evidence by priority and four contradictions with source chips](images/screenshots/10-analysis-evidence.png)

**11 Forrásszakasz** (source drawer) with the *Ellenőrzött idézet* (verified quote) badge and the highlighted
quote.

![Source drawer with the document name, the verified-quote badge, the quote and the handover protocol passage with the quoted sentence highlighted](images/screenshots/11-source-drawer.png)

### HU 4. Questions and answers

**12 Kérdések és válaszok** (questions and answers): cited answers, source lists and the question box.

![Two questions with cited answers, a numbered chip after each quote, the source lists and the question box](images/screenshots/12-qa.png)

### HU 5. Drafting and review

**13 Tervezetek** (drafts): the *Keresetlevél* at version 3 and the *Fizetési felszólítás* at version 1.

![Drafts tab listing two drafts with template, status, version and generation state](images/screenshots/13-drafts.png)

**14** The draft editor at v3 (*Kézi szerkesztés*, manual edit), with a `[[HIÁNYZÓ: …]]` marker, a review note
and the *Felülvizsgálat* (review) panel; the *Átdolgozás MI-vel* (revise with AI) form starts below it.

![Draft editor at version 3 with a missing-data marker, a review note, source chips and the review panel](images/screenshots/14-draft-editor.png)

**15 Verziók összehasonlítása** (version comparison) from v1 to v3: 39 words inserted, 3 deleted.

![Version comparison from version 1 to version 3: an added paragraph quoting clause 7.3 and the filled-in fee-payment exhibit](images/screenshots/15-version-diff.png)

### HU 6. Templates

**16 Sablonok** (templates): the four default Hungarian templates, all *Aktív*.

![Template list with four templates and filters for case type, procedural stage and objective](images/screenshots/16-templates.png)

**17** The editor of the statement-of-claim template: *Alapadatok* (basics), the placeholders, and the first
section, written by the AI (*MI által írt*).

![Template editor with basic data, the list of placeholders and the first section](images/screenshots/17-template-editor.png)

### HU 7. Administration

**18 Felhasználók** (users and invitations): Dr. Tóth Márton with two-step verification *Bekapcsolva* (on), and
one pending invitation.

![Users table with four users, one with two-step verification on, and the invitations section with one pending invitation](images/screenshots/18-admin-users.png)

**19 Használat és költségek** (usage and costs): about 22 of 50 USD, 45%, *Rendben* (OK), in Hungarian number
format (*50,00 USD*); illustrative demo figures.

![Usage and costs page with the budget card, six tiles, a daily cost chart and a breakdown by purpose](images/screenshots/19-admin-usage.png)

**20 Naplózás** (audit log), filtered to Dr. Szabó Péter.

![Audit log filtered to one lawyer, with his draft, question and analysis entries](images/screenshots/20-admin-audit.png)

### HU 8. Account security

**21 Fiók biztonsága** (account security): profile with the interface language, password change, the MFA setup
step with the QR code and secret hidden, and the active session.

![Account security page with profile, password change, the MFA setup step with the QR code and key hidden, and the active session](images/screenshots/21-account-security.png)

### HU 9. The English interface, as captured with the HU/EN switch

**22** The overview of the sample case after pressing *EN* on the old HU/EN switch: navigation, case details,
content counts and the five workflow steps in English, while the case data and the AI output stay Hungarian.
English is now the default; the [English gallery](#english-interface-default) shows every screen with the
current language dropdown.

![The case overview with an English interface, captured with the old HU/EN switch: navigation, case details and the five workflow steps](images/screenshots/22-english-ui.png)

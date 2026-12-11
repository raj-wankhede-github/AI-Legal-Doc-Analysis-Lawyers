# Screenshots

This page has three screenshot galleries of Verdictum v0.1.0: two of the Hungarian demo firm, one for each of
its interface languages, and one of the Indian demo firm:

- **[English interface (default)](#english-interface-default)**: 26 screenshots in `docs/images/screenshots-en/`,
  captured on 2026-11-17 (first on 2026-10-28; 24 to 26, switching between accounts, were added on 2026-11-04). English
  is the default language of the sign-in page and of new user accounts.
- **[Indian demo firm (India legal profile)](#indian-demo-firm-india-legal-profile)**: 23 screenshots in
  `docs/images/screenshots-in/`: the full set of 15 with the English interface, captured on 2026-11-17, and four
  each with the Hindi and the Marathi interface (the calendar in Hindi and the hearings in Marathi captured on
  2026-11-17, the others on 2026-10-28). The case has English, Hindi and Marathi documents.
- **[Hungarian interface (Magyar)](#hungarian-interface-magyar)**: 22 screenshots in `docs/images/screenshots/`.
  Every screen is fully translated into Hungarian. A user switches with the language dropdown, and the choice
  is saved on the user's account and on the device. **This set was captured before the language dropdown
  replaced the HU/EN switch**, when Hungarian was still the default, so it shows the old two-button switch.

Since 2026-10-20, Hindi and Marathi can be selected in the language dropdown as machine translations awaiting
native review, marked *MT* ([translations.md](translations.md)). The Hungarian gallery was captured before
that (on 2026-10-19); the English gallery shows the dropdown with all four languages
([screenshot 23](#language-menu)). The [Indian gallery](#indian-demo-firm-india-legal-profile) also shows the
Hindi and Marathi interface.

The English and Hungarian galleries follow the order a lawyer works through a case: sign in, open a case, add
documents, run the guided analysis, ask questions, draft, then the templates, administration and account pages.
The Indian gallery follows the same order with fewer screens. The [project README](../README.md#screenshots)
shows a selection with only English text: the English sign-in page and seven screens of the Indian demo firm's
English case, the hearing diary and the calendar among them.

**How they were made.** The English set was captured on 2026-11-17, the Hungarian set on 2026-10-19, both from the local
Docker Compose stack (PostgreSQL 17, the API and worker with Tesseract OCR, Caddy on a local port, the local evaluation
profile of `.env.example` with AI vision OCR switched off). Playwright signed in through the real login form in Chromium
at 1440 px wide and captured each screen with `frontend/e2e/screenshots.spec.ts`; some images are taller than 900 px to
show a whole page or section, and the language menu (23) is a 576 × 196 px crop of the header captured at twice the
resolution (1152 × 392 px image). The English set was captured from a freshly rebuilt and reseeded stack (Playwright
1.64.1 with its Chromium on Windows), the same run as the [Indian gallery](#indian-demo-firm-india-legal-profile). The
data comes from the demo seed (`python -m verdictum.seed`, see [Development §7.1](development.md#71-demo-data)). The
signed-in user is **Dr. Kovács Anna** (`admin@kovacs-tarsai.example`), the firm's administrator and an owner of the
sample case.

Screenshots 24 to 26 ([switching between accounts](#11-switching-between-accounts)) were added on 2026-11-04 with
the same spec, from the local development stack (a freshly seeded SQLite database, the API with the offline demo
provider, the Vite dev server on `http://localhost:5173`). They sign in the Indian demo firm's administrator,
Adv. Meera Deshpande (`admin@deshpande-advocates.example`), as a second account; 25 is a 576 × 380 px crop of the
header captured at twice the resolution (1152 × 760 px image). Since 2026-11-17 they are captured with the rest of
the set from the Docker stack.

**Three colours changed after the first captures.** On 2026-11-05 three texts got darker colours to reach the contrast
ratio of WCAG AA ([OB-15](open-bugs.md#ob-15-three-texts-were-below-the-contrast-ratio-of-wcag-aa)): *Sign out* and
*Sign out of all accounts* in the user menu (English 25), the processing method of the current page in the document
viewer's page list (English and Hungarian 06, the Indian 04 and 05 in English and 04 in Marathi), and the author line of
the selected version in a draft's history (behind the comparison dialog's overlay in English and Hungarian 15). The
English set and the Indian English set, captured on 2026-11-17, show the new colours; the Hungarian set and the Marathi
04, captured earlier, still show the old, lighter ones (the Hungarian set stays as published).

**The user menu's avatar changed after the first captures.** Since 2026-11-12 the avatar of the user menu at the top
right shows a person icon instead of the user's initials
([OB-16](open-bugs.md#ob-16-the-user-menus-visible-text-starts-with-initials-that-its-accessible-name-leaves-out)). The
images captured on 2026-11-17 (the English set, the Indian English set, the Hindi 15 and the Marathi 14) show the icon;
the Hungarian set and the other Hindi and Marathi images, captured earlier, still show the initials wherever the header
is in the picture (*DK* for Dr. Kovács Anna). The Hungarian set stays as published.

**The case list's role column moved after the first captures.** Since 2026-11-17 the user's role in a case is a badge
under the case's title in the case list instead of a column of its own, so that the list of an Indian firm fits its card
([OB-28](open-bugs.md#ob-28-at-1440-px-the-case-list-of-an-indian-firm-runs-past-its-card)). The English set and the
Indian English set (03 and 01 show the case list) were captured anew the same day from a freshly seeded Docker stack;
the Hungarian 03 and the Hindi 01, captured earlier, still show the role column (*Saját szerepkör*, *मेरी भूमिका*). The
Hungarian set stays as published, and the product owner chose not to capture the Hindi and Marathi images anew.

**Only the interface is translated.** In the English and Hungarian sets the case content stays Hungarian,
because it is the content of a Hungarian case (the Indian gallery has
[its own note](#indian-demo-firm-india-legal-profile)). That includes:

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
>   demo provider ([ADR 0012](adr/0012-offline-demo-provider.md)). For the sample cases it returns hand-written
>   results (Hungarian for the Hungarian case; English for the Indian one, except the Marathi complaint draft);
>   questions are answered by keyword matching. The screenshots show the product's behaviour (quote
>   verification, citations, review flags, versions, cost tracking), **not the quality of Claude's output**.
> - **Fictional data.** Every firm, person, company, address and case is fictional. The e-mail addresses use
>   the reserved `.example` domain. The documents are the fictional sample cases in
>   [`samples/`](../samples/README.md) (Hungarian) and [`samples/in/`](../samples/in/README.md) (Indian).
> - **Illustrative history.** Outside production the seed dates its records over the past weeks (working days
>   only) and gives the users plausible last sign-ins, so the screens look like a firm at work. It also writes
>   illustrative AI usage rows, so the cost figures on the dashboard and the usage report (English and
>   Hungarian screenshots 02 and 19) are demo figures, not real Claude bills. The audit log keeps real times.
>   `--no-history` switches this off.

To capture them again, follow [`frontend/e2e/README.md`](../frontend/e2e/README.md): start the stack, load the
demo seed, then run `npm run screenshots` (English set) with `E2E_BASE_URL=http://localhost:8080`, or
`npm run screenshots:in` (Indian set; `screenshots:in:hi` and `screenshots:in:mr` for the Hindi and Marathi
shots). Each run writes only into its own folder. The Hungarian set is kept as published:
`npm run screenshots:hu` overwrites it only with `E2E_OVERWRITE_HU_SET=1`, and a re-capture would show the
language dropdown instead of the old HU/EN switch. A screen-by-screen description of every page, with its rules
and components, is in [vision.md §8](vision.md#8-screen-by-screen-walkthrough).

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
- [Indian demo firm (India legal profile)](#indian-demo-firm-india-legal-profile)
  1. [Cases and documents](#in-1-cases-and-documents)
  2. [Analysis and questions](#in-2-analysis-and-questions)
  3. [Templates and drafting](#in-3-templates-and-drafting)
  4. [Settings and languages](#in-4-settings-and-languages)
  5. [Hearing diary and calendar](#in-5-hearing-diary-and-calendar)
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
month's AI cost against the firm's monthly budget: ₹2,780.35 of ₹4,797.50, 58%, 210 AI calls. Since 2026-10-28 the
English, Hindi and Marathi interface show amounts in rupees at the fixed rate `VERDICTUM_USD_INR_RATE` (the default
95.95 here, so the budget of US$50.00 reads ₹4,797.50); costs are still stored and billed in US$. In Hungarian
amounts read `50,00 USD` ([screenshot 22](#the-interface-in-magyar)). These cost figures are
**illustrative demo data** from the seed (see the notice above). Below are her open cases with case type,
procedural stage, document count, her case role and the date of the last change. The *DEMO MODE* badge in the
header marks the offline demo provider, and the language dropdown next to it shows *English*. The
*Administration* menu is shown to firm administrators only. The greeting depends on the time of day.

![Dashboard with three tiles (open cases, documents, AI cost against the monthly budget in rupees) and three case cards](images/screenshots-en/02-dashboard.png)

#### Case list

The case list, below the search across the documents of all the user's cases (FU-35): a search by title, number
or client, a status filter (open, closed, archived, all) and filters by case type and procedural stage (FU-39). The
columns are the case title, with the user's own role in the case under it, case number, client, case type,
procedural stage, document count and the last change; all but the document count sort.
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

The upload area with the **document language** (*Hungarian*, preselected; it selects the OCR models, the search
configuration and the page labels) and the drop zone (PDF or DOCX, up to 25 MB per file), a search box for the
case's documents, and the five sample documents, all processed (*Ready*), each with its language badge
(*Hungarian*). The scanned final invoice `03_vegszamla_szkennelt.pdf` is an image without a text layer. Its *OCR*
badge shows that its text was recognised by Tesseract in the Docker stack. A Word file has no fixed pages, so its
*Pages* cell reads *Blocks: N*, the number of paragraph blocks the viewer shows.

![Documents tab with the document language select, the upload area, the search box and five processed Hungarian documents, one with an OCR badge](images/screenshots-en/05-documents.png)

#### Document viewer

The viewer on the scanned invoice, opened the way a source reference opens it, with one passage highlighted:
the invoice totals (net, VAT, gross; amount payable 43 116 500 Ft). The image shows the whole page: the file
name and *Pages: 1* at the top, the *Hungarian* and *OCR* badges with *Change language…* (which processes the
document again in another language of the firm's profile), the page list (*Page 1*) with the OCR confidence of
the page (*OCR 90%*), and the recognised text under the heading *Page 1*. The text is **raw OCR output**, so some words
and table rows are imperfect, for example "elélegszamla" and the garbled table header above the totals. Answers
and analyses cite this text, and quote verification is tolerant of such recognition errors.

![Document viewer showing the whole OCR text of the scanned invoice with the totals passage highlighted](images/screenshots-en/06-document-viewer.png)

#### Full-text search

A search for *kötbér* (penalty for late performance) on the documents tab of the sample case: eight hits
(*Results: 8*) in the contract, the e-mail export and the payment demand, each with its document, page or
paragraph label and the matches highlighted, including inflected and compound forms such as *kötbért*,
*kötbérigényét* and *kötbérkövetelés*. On PostgreSQL a word matches by the `hungarian` full-text configuration
(Snowball stemmer) or by its stem prefix, as on SQLite, so the payment demand that only says *kötbért* is found
too.

![Search results for "kötbér" with eight highlighted hits in three documents, below the case header and tabs](images/screenshots-en/07-search.png)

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
Marathi), plus the template's stored language when that is another one. With Hungarian as the only choice, the
select is greyed out here. Saving a template increases its version number (the note at the top right: *Current
version: v1*), and each draft records the template version it was made from.

The placeholder card names both missing-data markers (*[[MISSING: …]]; [[HIÁNYZÓ: …]] in Hungarian drafts*)
and gives the date example in English (*17 October 2026*), noting that the date is written in the template's
language.

![Template editor with basic data, the list of placeholders and the first section](images/screenshots-en/17-template-editor.png)

### 8. Administration

#### Users and invitations

The firm's users with role, status, two-step verification status and last sign-in, and the invitations: a form
for a new invitation and the pending invitation for `gyakornok@kovacs-tarsai.example`. Dr. Tóth Márton has
two-step verification switched on (*Enabled*); the seed gave his demo account a random secret that is stored
only encrypted and never shown. An invitation link is valid for 72 hours and can be used once. Verdictum does
not e-mail invitations, so the administrator copies the link.

![Users table with four users, one with two-step verification on, and the invitations section with one pending invitation](images/screenshots-en/18-admin-users.png)

#### Usage and costs

The AI usage report for the current month (*1 Oct 2026 – 28 Oct 2026 (UTC)*). A line above the budget card names
the rate (*Amounts in rupees at a fixed rate of US$1 = ₹95.95. AI costs are billed in US$.*). The monthly budget
card reads ₹2,780.35 / ₹4,797.50 (58%, *OK*, remaining ₹2,017.15). Tiles show the total cost, AI calls (210),
input, output and cache-read tokens and failed calls; below are the daily cost chart and the breakdown by purpose.
Rupee amounts use Indian digit grouping and two decimals, also for the costs per purpose (₹645.33, ₹639.60, …);
token counts are grouped with commas (3,449,337 input tokens). The Hungarian interface shows US$ with four
decimals per purpose. **These
are illustrative demo figures**: the seed wrote usage rows with plausible Claude token counts for the work on the
sample case over the past weeks (working days only), priced with
the app's price table and labelled *claude-opus-5-5 (illustrative)* in the list of recent calls further down the
page (the label is interface text in the UI language, *illusztratív* in Hungarian, also on stacks seeded before
2026-10-21, which store the Hungarian label). No API call was made; the demo provider's own calls are recorded at
zero cost.

![Usage and costs page with the rate note, the budget card in rupees, six tiles, a daily cost chart and a breakdown by purpose](images/screenshots-en/19-admin-usage.png)

#### Audit log

The audit log with filters for action type, actor and day range, and a CSV export. It is filtered to the actor
Dr. Szabó Péter, the lawyer who uploaded the sample documents, ran the analyses, asked questions and created and
revised the drafts. Each entry has the time, the action with its machine name (for example *Draft created*,
`draft.created`), the actor, the affected item with its kind (*Draft*, *Question and answer*, *Analysis run*) and
the start of its id, and the IP address (none here: the seed acted without an HTTP request). Audit entries keep
their real time, so they show the day the seed ran, not the illustrative dates of the records. The empty *From
day* and *To day* fields open a calendar and write the picked day like the rest of the page in the interface
language (*1 Oct 2026* in English, *2026. okt. 1.* in Hungarian); the days are UTC days.

![Audit log filtered to one lawyer, with his draft, question and analysis entries](images/screenshots-en/20-admin-audit.png)

### 9. Account security

#### Profile, password, two-step verification and sessions

The account security page: the profile with the firm's legal profile (*Hungary (HU)*) and the *Interface
language* (*English*), a password change with the
requirements checked as you type, the two-step verification setup step, and the active session. The QR code
and the secret were hidden and covered with labelled boxes before the screenshot was taken, so they are not in
the image; two-step verification was not switched on.

![Account security page with profile and interface language, password change, the MFA setup step with the QR code and key hidden, and the active session](images/screenshots-en/21-account-security.png)

### 10. Languages

#### Language menu

The open language dropdown in the header. The sign-in page has the same dropdown, and the profile's
*Interface language* field offers the same choices. *English* is selected and *Magyar* (Hungarian) can be
chosen. *हिन्दी (Hindi)* and *मराठी (Marathi)* can be chosen as well and carry an *MT* badge (machine translation,
native review pending). In the signed-in app the choice is saved on the user's account and on the device. In this
close-up the page content below the header is left out (hidden while the image was taken), so the crop does not
cut through the dashboard behind the list.

![The open language dropdown with English selected, and Magyar, Hindi and Marathi selectable, Hindi and Marathi with the MT badge](images/screenshots-en/23-language-menu.png)

#### The interface in Magyar

The dashboard after choosing *Magyar* in the dropdown: the whole interface is in Hungarian (*Irányítópult*,
*Nyitott ügyeim*, *DEMÓ MÓD*), with Hungarian number formats (*28,98 USD*, *Havi keret: 50,00 USD*) and
dates (*2026. okt. 26.*). The Hungarian gallery [below](#hungarian-interface-magyar) shows every screen in
Hungarian.

![The dashboard with the Hungarian interface, the language dropdown showing Magyar](images/screenshots-en/22-hungarian-ui.png)

### 11. Switching between accounts

Screenshots 24 to 26 show one browser signed in to two accounts of different firms: the Hungarian firm's
administrator, Dr. Kovács Anna, adds the Indian demo firm's administrator, Adv. Meera Deshpande, and switches to
that account without signing out ([ADR 0017](adr/0017-multiple-signed-in-accounts-per-browser.md)).

#### Add another account

*Add another account* in the user menu opens this page (`/login/add`). The account already signed in stays
signed in (*You stay signed in as Dr. Kovács Anna.*); the new account goes through the full sign-in, two-step
verification included when it is switched on. *Cancel* returns to the app. One browser holds at most three
accounts.

![The Add another account page with the e-mail and password fields, the line You stay signed in as Dr. Kovács Anna and a Cancel link](images/screenshots-en/24-add-account.png)

#### User menu with the switch-account section

The open user menu with two accounts signed in: the active account (e-mail, role and firm), *Switch account* with
the other account (its name, its firm and its e-mail, each on a line of its own and shortened with an ellipsis
when too long), *Add another account*, *Account security*, *Sign out* (this account only; the next signed-in
account takes over) and *Sign out of all accounts*. A close-up of the header captured at twice the resolution;
the page content behind the menu is hidden, as in the language menu above.

![The open user menu of Dr. Kovács Anna with Switch account listing Adv. Meera Deshpande, Add another account, Account security, Sign out and Sign out of all accounts](images/screenshots-en/25-account-switcher.png)

#### Switched to the account of another firm

After a click on the other account: the dashboard of the Indian demo firm (its cases, its AI cost in rupees) and
the notice *You are now signed in as Adv. Meera Deshpande (Deshpande & Associates, Advocates).* Every open tab of
the browser follows the switch; a tab that still showed the previous account reloads as the new one.

![The Indian demo firm's dashboard after the switch, with the notice You are now signed in as Adv. Meera Deshpande (Deshpande & Associates, Advocates)](images/screenshots-en/26-account-switched.png)

---

## Indian demo firm (India legal profile)

The India legal profile (`legal_profile = in`) at work: the fictional firm **Deshpande & Associates, Advocates**
(Pune) and its sample case *Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)*
(`DA/2026/0138`), a dishonoured cheque under section 138 of the Negotiable Instruments Act. The case has five
documents in three languages: an English legal notice (PDF), a Hindi delivery receipt (DOCX), a scanned
bilingual Marathi and English return memo (PDF without a text layer), the drawer's Marathi reply (DOCX) and an
English statement of account (DOCX) ([`samples/in/`](../samples/in/README.md)).

The full set has 15 screenshots with the English interface in `docs/images/screenshots-in/en/`. Eight of them
are also taken with another interface language, four in `hi/` (Hindi) and four in `mr/` (Marathi), with the
same file names:

- `01-cases-list.png`: English, Hindi
- `02-case-overview.png`: English
- `03-documents.png`: English
- `04-document-viewer-marathi.png`: English, Marathi
- `05-document-viewer-scan.png`: English
- `06-search-devanagari.png`: English, Marathi
- `07-analysis-facts.png`: English
- `08-analysis-evidence.png`: English
- `09-qa.png`: English, Hindi
- `10-templates-starter.png`: English
- `11-draft-marathi.png`: English, Marathi
- `12-firm-settings-profile.png`: English
- `13-language-menu.png`: English, Hindi
- `14-hearings.png`: English, Marathi
- `15-calendar.png`: English, Hindi

**How they were made.** The English set, 01 to 15, was captured on 2026-11-17 (14 and 15, the hearing diary of the India
profile, were added to the spec on 2026-11-16 with
[FU-45](follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar) and show each user's
own calendar of [FU-50](follow-ups.md#fu-50-each-user-keeps-their-own-calendar-of-hearings)); so were the Hindi 15 and
the Marathi 14, the other Hindi and Marathi images on 2026-10-28. The seed dates its hearings around the seed day. The
set is made with `frontend/e2e/screenshots-in.spec.ts` (`E2E_FIRM=in`; Playwright 1.64.1 with its Chromium on Windows,
1440 px wide, browser time zone Asia/Kolkata) from the local Docker Compose stack of the same kind as above, loaded with
the demo seed: PostgreSQL 17, the API and worker with Tesseract and its Hindi and Marathi models, the offline demo
provider, and AI vision OCR switched off. Some images are taller than 900 px to show a whole page or section; the
language menu (13) is a close-up of the header captured at twice the resolution. The signed-in user is **Adv. Meera
Deshpande** (`admin@deshpande-advocates.example`), the firm's administrator and an owner of the sample case. The three
facts above apply here too: offline demo mode, fictional data and an illustrative history.

**Only the interface is translated.** The case content keeps its own language in every set:

- each document keeps its language (English, Hindi or Marathi), and the text shown is the text extracted from it;
- case titles and descriptions, the AI analyses and the answers are English, the case language;
- the Marathi draft is Marathi, the language of its template.

Case types, procedural stages and objectives are the India categories with an English, a Hindi and a Marathi
label, so they follow the interface language. So do page labels in the interface: *Page 1* in English, *पृष्ठ 1*
in Hindi and Marathi. The Hindi and Marathi interface is a machine translation awaiting review by native
speakers, and the Hindi and Marathi legal terms await review by an Indian advocate
([translations.md](translations.md)). The interface writes numbers and dates with Latin digits in every
language; the Devanagari digits in these screenshots are document text.

### IN 1. Cases and documents

#### 01 Case list

The firm's four open cases: the sample case *DA/2026/0138* (cheque dishonour, five documents), a summary suit
for the price of the same goods (*DA/2026/0139*), a regular bail application (*DA/2026/0129*) and a consumer
dispute over a defective car (*DA/2026/0121*). The case type and procedural stage columns show the India
categories, for example *Cheque dishonour (NI Act s.138)* and *Pre-litigation / legal notice*, and the *Next
hearing* column the next hearing of the two cases with a diary. The administrator is a member of all four cases,
as owner or editor, shown under each title. Above the list is the search across the documents of all the user's
cases. With the role under the title the table fits its card at this width
([OB-28](open-bugs.md#ob-28-at-1440-px-the-case-list-of-an-indian-firm-runs-past-its-card)).

![Case list of the Indian demo firm with four open cases, their India case types and procedural stages, and the administrator's role in each](images/screenshots-in/en/01-cases-list.png)

**Hindi interface** (`hi/01-cases-list.png`, captured on 2026-10-28, before the search across cases, the filters, the
*Next hearing* column and the move of the role under the title): the same list with Hindi navigation, column headings,
roles (*स्वामी*, owner; *संपादक*, editor) and category labels (*चेक अनादरण (एनआई अधिनियम धारा 138)*, *दीवानी – धन
वसूली*), and dates such as *22 अक्टू॰ 2026* with Latin digits. Case titles, case numbers and client names are case data
and stay as entered. The note at the bottom of the navigation asks for review by an advocate (*अधिवक्ता*).

![The case list with the Hindi interface: Hindi navigation, headings, roles and category labels, English case titles](images/screenshots-in/hi/01-cases-list.png)

#### 02 Case overview

The overview of the sample case. The header shows the case type and stage as tags, the case team and the user's
role (*My role: Owner*); the tabs count 5 documents, 4 questions, 2 drafts and 3 members. The case details
include the **case language**, *English*: the language of the case's analyses and answers, and the language
preselected for new uploads. The English case description writes the amounts with Indian digit grouping
(*₹ 4,50,000/-*). All five workflow steps are done.

![Case overview of the cheque dishonour case with the case details including the case language, the content counts and the five completed workflow steps](images/screenshots-in/en/02-case-overview.png)

#### 03 Documents with their languages

The upload card asks for the **document language** first (*Used for OCR, search and page labels*). It is
preselected with the case language and never set automatically: when the language or script detected in the
extracted text disagrees with it, the document only gets the warning *Language may be wrong*
(`language_mismatch`). The search box suggests an English word, a Marathi word and a number (*e.g. dishonour,
धनादेश, 004512*). The five sample documents are all
processed (*Ready*), each with its language badge: English for the notice and the statement of account, Hindi
for the delivery receipt, Marathi for the return memo and the reply. The memo is a scanned PDF without a text
layer, so it carries the *OCR* badge: Tesseract read it with the Marathi and English models (`mar+eng`). A Word
file has no fixed pages, so its *Pages* cell reads *Blocks: N*, the number of paragraph blocks the viewer shows
(see 04), and the viewer's header says *Paragraph blocks: N*.

![Documents tab with the document language select, the search box and five processed documents with English, Hindi and Marathi language badges, the scanned memo with an OCR badge](images/screenshots-in/en/03-documents.png)

#### 04 Document viewer: the Marathi reply

The viewer on the drawer's Marathi reply (`04_reply_notice_mr.docx`). Next to the file name are the language
badge (*Marathi*) and *Change language…*, which processes the document again in another language of the firm's
profile. Word files have no fixed pages, so the text is split into blocks of paragraphs (*Paragraph blocks: 3*):
*¶ 1–12*, *¶ 13–24* and *¶ 25–30*. The shot shows the last block, because only there is the full fictional-data
notice (*काल्पनिक नमुना दस्तऐवज – Verdictum डेमो*) part of the extracted text; the copies in the Word header and
footer are not extracted. The block holds the closing, the signature of the drawer's (fictional) advocate, the
date in Devanagari digits (*दि. २२.०९.२०२६*), the copy line and the notice. The viewer's serif reading font has no
Devanagari letters, so they are drawn with the app's bundled Noto Sans Devanagari, as in the rest of the
interface, not with a system font.

![Document viewer on the Marathi reply with the Marathi language badge, the change-language button, three paragraph blocks and the last block with the signature and the fictional-data notice](images/screenshots-in/en/04-document-viewer-marathi.png)

**Marathi interface** (`mr/04-document-viewer-marathi.png`): the same block with the Marathi interface: the page
list (*पृष्ठे*), the blocks labelled *Word परिच्छेद* (Word paragraphs), the *तयार* (ready) badge and *भाषा बदला…*
(change language).

![The Marathi reply in the document viewer with the Marathi interface](images/screenshots-in/mr/04-document-viewer-marathi.png)

#### 05 Document viewer: the scanned return memo

The bank's bilingual return memo (`03_cheque_return_memo_scanned.pdf`), an image-only scan that Tesseract read
with the Marathi and English models. The header shows the *Marathi* and *OCR* badges, and the page list the OCR
confidence of the page (*OCR 92%*; the stored mean confidence is 91.9). That is above 83, the low-confidence
threshold for Hindi and Marathi pages, so the document has no warning. The page label is stored as
*पृष्ठ 1*, in the document's language, and the English interface shows it as *Page 1*. The text is
**raw Tesseract output** with small recognition errors: the IFSC code reads
*FICTONUCG2?* instead of *FICT0NUC021*, and the rupee sign is read as *रे* (*रे 4,50,000/-*). These are real OCR
results, not a rendering defect. The dates, the cheque number 004512, the digits of the amount, the names and
the account number are read correctly; the character error rate of the page against its source text is 0.0074.
Answers and analyses cite this stored text, errors included: answers through the API's native citations,
analyses and drafts through quotes that quote verification checks against it. Its fuzzy match tolerates small
letter slips but never a changed number, so a quote that corrected the IFSC would be marked unverified. AI vision
is off for this firm and this deployment, so no page image went to an AI provider. Here, too, the Devanagari
letters are drawn with the bundled Noto Sans Devanagari.

![Document viewer on the scanned Marathi and English return memo with the OCR badge, the page confidence of 92% and the recognised text](images/screenshots-in/en/05-document-viewer-scan.png)

#### 06 Search for a Devanagari word

A search for *धनादेश* (Marathi for "cheque") on the documents tab: three hits, in the OCR text of the memo
(*Page 1*) and in two paragraph blocks of the Marathi reply. Hindi and Marathi passages are searched with
PostgreSQL's `simple` configuration on a folded text (Devanagari digits, the danda and the nukta folded) and a
light stemmer, so a word also finds its inflected forms: *धनादेशाचा* ("of the cheque") and *धनादेशावरील* ("on
the cheque") are highlighted too. English passages are searched with the `english` configuration, Hungarian
ones with `hungarian`. The memo's hit shows the same OCR errors as screenshot 05. Digits match across scripts
in Hindi and Marathi passages, and a query with Devanagari digits also finds Latin digits in English and
Hungarian ones (a Latin-digit query does not find Devanagari digits there): in the same stack, *००४५१२* and
*004512* both found the cheque number in the notice, the memo, the reply and the statement of account.

![Search results for the Marathi word for cheque with three highlighted hits in the scanned memo and the Marathi reply](images/screenshots-in/en/06-search-devanagari.png)

**Marathi interface** (`mr/06-search-devanagari.png`): the same search with the Marathi interface
(*दस्तऐवजांमध्ये शोधा*, *परिणाम: 3*); the memo's page label reads *पृष्ठ 1*, and the upload card's language select
shows *इंग्रजी* (English).

![The Devanagari search with the Marathi interface](images/screenshots-in/mr/06-search-devanagari.png)

### IN 2. Analysis and questions

#### 07 Analysis step 1: facts and parties

The first analysis step. The source verification reports all 20 statements backed by sources, and the analysis
took all 14 passages of the case into account. The case summary is in English, the case language, and draws on
all five documents, the Hindi receipt and the Marathi reply included. The parties table below cites the English
notice, the Hindi receipt (*¶ 1–12*) and the statement of account. The guidance field shows the India profile's
example (*Focus on the security-cheque defence and the alleged cash payment.*).

![Facts step of the Indian sample case with the source verification (20 of 20 statements backed), the English case summary and the parties table with source chips](images/screenshots-in/en/07-analysis-facts.png)

#### 08 Analysis step 3: evidence and gaps

The third step: 11 of 11 statements backed by sources. Missing evidence (5), by priority: the India Post
tracking report for the notice, the original cheque and return memo (the file holds only a scan) and copies of
the three invoices (high); proof of the site supervisor's authority, and the client's cash book and bank
statements for August 2026 (medium). Three contradictions, each with the passages on both sides: the steel
quality (the Marathi reply against the Hindi receipt), the cash payment (the reply against the statement of
account) and the purpose of the cheque (the notice against the reply). Below starts the table of assertions and
their support (8: 1 supported, 4 partially supported, 1 unsupported, 2 contradicted). These are the deliberate
gaps of the sample documents
([`samples/in/README.md`](../samples/in/README.md#deliberate-evidentiary-features-evidentiary_features-in-the-manifest)).

![Evidence step with five missing items by priority and three contradictions between the Marathi reply, the Hindi receipt, the statement of account and the notice](images/screenshots-in/en/08-analysis-evidence.png)

#### 09 Questions and answers

The last two of the case's four questions. Adv. Meera Deshpande asked in English whether the drawer claims that
the cheque was only security; Adv. Rohan Patil asked in Marathi what the reply says about the cash (*उत्तर
नोटिशीत रोख रकमेबद्दल काय म्हटले आहे?*). The answers are written in the case language, English, whatever the
language of the question, and quote the Marathi reply, the scanned memo and the English notice word for word.
The numbered chip after each quote opens its passage, and the sources are listed below each answer. In demo mode
the answers are built by keyword matching, which the answer says (model `demo-offline`). The question box holds
a typed follow-up question that was not sent.

![Two answered questions, one asked in Marathi, with English answers quoting Marathi and English passages, numbered chips, source lists and the question box](images/screenshots-in/en/09-qa.png)

**Hindi interface** (`hi/09-qa.png`): the same answers with the Hindi interface. The headings (*उत्तर*, answer;
*स्रोत*, sources), the dates and the page labels in the source lists (*पृष्ठ 1*, *पृष्ठ 2*) follow the interface,
while the answer text stays English, with *Page 1* inside it, because it is content. The unsent follow-up
question is typed in Hindi.

![The same questions and answers with the Hindi interface and a Hindi follow-up question](images/screenshots-in/hi/09-qa.png)

### IN 3. Templates and drafting

#### 10 Starter templates

The firm's templates: the nine India starter templates that the profile's defaults installed until 2026-12-11, for six
documents (captured on 2026-11-17; since 2026-12-11 the defaults also install sixteen English court papers for the Debts
Recovery Tribunal, which this screenshot does not show yet: it is to be recaptured). They are the legal notice under
s.138 NI Act in English, Hindi and Marathi; the complaint under ss.138/142 in English and Marathi; a plaint for the
recovery of money (CPC Order VII / Order XXXVII); a written statement (CPC Order VIII); a regular bail application (BNSS
s.480 / s.483); and a consumer complaint (CPA 2019 s.35). Each carries the *Starter template* badge and the note that an
advocate must review it before use. Their statutory references are hints marked "verify", and their Hindi and Marathi
texts are machine-written. Because the India profile drafts in three languages, the list has a *Language* column and
filter; a Hungarian firm does not see them.

![Template list with nine starter templates in English, Hindi and Marathi, each with the starter-template badge, and a language filter](images/screenshots-in/en/10-templates-starter.png)

#### 11 The Marathi draft

The Marathi complaint (*फिर्याद – मुळशी व्हॅली विरुद्ध कुलकर्णी*), version 1 (AI generation), drafted from the
Marathi s.138/142 complaint template. The case language is English, but a draft is written in the language of
its template when the profile allows it. The first section is fixed template text that leaves the court to the
advocate: a missing-data marker, `[[MISSING: प्रथम वर्ग न्यायदंडाधिकारी / महानगर दंडाधिकारी व ठिकाण]]` (the
Judicial Magistrate First Class or Metropolitan Magistrate, and the place), flagged *Needs review*. The marker
keeps the English keyword `MISSING` in English, Hindi and Marathi drafts. The *Review* panel counts 14 flagged
paragraphs of 36 (21 backed by a source, 3 without a source, 12 template text) and lists the missing
information in Marathi.

![The Marathi complaint draft at version 1 with a missing-data marker flagged for review, template text sections and the review panel](images/screenshots-in/en/11-draft-marathi.png)

**Marathi interface** (`mr/11-draft-marathi.png`): the same draft with the Marathi interface (*पुनरावलोकन*,
review; *Word मध्ये निर्यात करा*, export to Word). Only the interface changed; the draft text is the same.

![The Marathi draft with the Marathi interface](images/screenshots-in/mr/11-draft-marathi.png)

### IN 4. Settings and languages

#### 12 Firm settings with the legal profile

The firm settings of an India-profile firm. The **legal profile**, *India (IN)*, sets the document languages,
the categories, the starter templates and the legal frame of the AI prompts. *Install missing defaults* adds
the profile's categories and starter templates that the firm does not have yet; it never changes or deletes
existing ones. The **default document language** is English. *AI vision for low-confidence scans* is off: new
India-profile firms start with it off, because it sends page images to the AI provider and is charged per page,
and this deployment has switched vision off altogether (*Switched off for this deployment.*), so the firm's
switch is greyed out. The monthly AI budget of US$30 is entered and shown in whole rupees (*₹2,879* at the
default rate), with the rate named below the field.

![Firm settings with the legal profile India, the install-missing-defaults button, the default document language English and the AI vision switch off for this deployment](images/screenshots-in/en/12-firm-settings-profile.png)

#### 13 Language menu

The open language dropdown, a close-up of the header captured at twice the resolution (1208 × 392 px image).
*English* is selected; *Magyar*, *हिन्दी (Hindi)* and *मराठी (Marathi)* can be chosen, Hindi and Marathi with the
*MT* badge (machine translation, native review pending). The list is the same in every firm: the legal profile
decides the document languages, not the interface languages.

![The open language dropdown of the Indian demo firm with English selected, and Magyar, Hindi and Marathi selectable, Hindi and Marathi with the MT badge](images/screenshots-in/en/13-language-menu.png)

**Hindi interface** (`hi/13-language-menu.png`, 1140 × 392 px): *हिन्दी (Hindi)* is selected, and the demo badge
reads *डेमो मोड*.

![The language dropdown with the Hindi interface and Hindi selected](images/screenshots-in/hi/13-language-menu.png)

### IN 5. Hearing diary and calendar

Firms of the India profile keep the court details and the hearings of their cases (2026-11-16, the owner's decision
in [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#hearing-diary-and-calendar-2026-11-16);
[workflows §2.2.1](workflows.md#221-keep-the-hearing-diary-india-profile)). The seed gives two cases court details
and five hearings dated around the seed day, so the screens below show past and coming hearings on any day the stack
is seeded.

#### 14 Hearing diary of a case

The *Hearings* tab of the regular bail application *State v. Amit Pawar – regular bail* (*DA/2026/0129*, Court of
Sessions, Pune, court hall 12), of which the signed-in admin is the owner. The next hearing stands on top, *Arguments on
bail* at 11:30 on the working day after the seed day, with *Download for my calendar app*, which downloads it as an
`.ics` file. Under the tab's title, *In my calendar* (with *Remove*) says that the case is in the admin's own calendar;
a member who has not added it sees *Add to my calendar*
([FU-50](follow-ups.md#fu-50-each-user-keeps-their-own-calendar-of-hearings)). Below it come the upcoming hearings,
among them *Order on the bail application* without a time, and the past one, *Say of the prosecution* at 14:30, with its
outcome (*Adjourned: the prosecution sought time to file its say on the bail application.*). Editors and owners see *Add
hearing* and, per hearing, edit and delete (*Record outcome* on a past hearing without an outcome); a viewer sees the
same diary without them. The court details, with the CNR number and *Check on eCourts* (and, since 2026-11-17, the
dialog *Details from eCourts*, not in a screenshot), are on the case's overview.

![The hearing diary of the bail application: the next hearing with its calendar download, the upcoming hearings and a past hearing with its outcome](images/screenshots-in/en/14-hearings.png)

**Marathi interface** (`mr/14-hearings.png`): the same diary with the Marathi interface (*सुनावण्या*, hearings;
*पुढील सुनावणी*, next hearing). The purposes and the outcome stay English: they are case content.

![The hearing diary with the Marathi interface](images/screenshots-in/mr/14-hearings.png)

#### 15 Calendar

The *Calendar* page of the month: a month grid, its weeks starting on Monday in English, with the hearings of the cases
in the admin's own calendar (both seeded diaries) on their days and today marked, and below it the month's agenda by day
with each hearing's time (or *Time not set*), case, purpose, case number and court. A day's link opens the case's
hearings. *Download upcoming hearings for my calendar app* downloads every coming hearing as one `.ics` file, and
*Subscribe in your calendar app* at the foot of the page makes the private link that a calendar app follows by itself
([FU-48](follow-ups.md#fu-48-a-private-calendar-subscription-link-that-stays-up-to-date)).

![The Calendar page with the month grid, the hearings on their days and the agenda of the month](images/screenshots-in/en/15-calendar.png)

**Hindi interface** (`hi/15-calendar.png`): the weeks start on Sunday, as Indian calendars do in Hindi and Marathi,
and the labels are Hindi (*कैलेंडर*, *सुनवाइयाँ*); the case titles and purposes stay English.

![The Calendar page with the Hindi interface, weeks starting on Sunday](images/screenshots-in/hi/15-calendar.png)

---

## Hungarian interface (Magyar)

The same screens with the Hungarian interface. The Hungarian translation covers every screen, and the parity
test (`frontend/src/i18n/__tests__/parity.test.ts`) keeps its keys identical to the English ones. The captions
here are short; the [English gallery](#english-interface-default) above explains each screen in detail.

> **Captured before the language dropdown.** These 22 screenshots were taken on 2026-10-19, before the language
> dropdown replaced the HU/EN switch and before English became the default. They show the old two-button HU/EN
> switch at the top right of every page, and the last one shows the English interface. They also predate the
> later changes that the English gallery of 2026-10-27 shows, among them the document language at upload,
> *Blocks: N* for Word files, the eight search hits for *kötbér* and the calendar date fields of the audit log.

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

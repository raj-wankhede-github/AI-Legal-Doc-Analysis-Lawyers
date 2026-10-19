# Screenshots

This page has all 22 screenshots of Verdictum v0.1.0, in the order a lawyer works through a case: sign in, open
a case, add documents, run the guided analysis, ask questions, draft, then the templates, administration and
account pages. The [project README](../README.md#screenshots) shows the twelve most important ones.

**How they were made.** The screenshots were captured on 2026-10-19 from the local Docker Compose stack
(PostgreSQL 17, the API and worker with Tesseract OCR, Caddy on `http://localhost:8080`, the local evaluation
profile of `.env.example`). Playwright signed in through the real login form in Chromium at 1440 px wide and
captured each screen with `frontend/e2e/screenshots.spec.ts`; some images are taller than 900 px to show a whole
page or section. The data comes from the demo seed (`python -m verdictum.seed`, see
[Development §7.1](development.md#71-demo-data)). The signed-in user is
**Dr. Kovács Anna** (`admin@kovacs-tarsai.example`), the firm's administrator and an owner of the sample case.
The interface is Hungarian, its default language; the last screenshot shows the English interface.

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
demo seed, then run `npm run screenshots` with `E2E_BASE_URL=http://localhost:8080`. A screen-by-screen
description of every page, with its rules and components, is in [vision.md §8](vision.md#8-screen-by-screen-walkthrough).

**Contents**

1. [Sign-in](#1-sign-in)
2. [Dashboard and cases](#2-dashboard-and-cases)
3. [Documents, OCR and search](#3-documents-ocr-and-search)
4. [Guided analysis](#4-guided-analysis)
5. [Questions and answers](#5-questions-and-answers)
6. [Drafting and review](#6-drafting-and-review)
7. [Templates](#7-templates)
8. [Administration](#8-administration)
9. [Account security](#9-account-security)
10. [English interface](#10-english-interface)

---

## 1. Sign-in

### Login page

The sign-in page (*Bejelentkezés*). The left panel sums up the product: source-backed analysis, template-based
drafting, and a separate, encrypted workspace for each firm. There is no public sign-up: accounts are created by
a firm administrator's invitation. The HU/EN switch is at the top right.

![Verdictum sign-in page in Hungarian, with the product summary on the left and the e-mail and password form on the right](images/screenshots/01-login.png)

## 2. Dashboard and cases

### Dashboard

The dashboard (*Irányítópult*) of the firm administrator. It shows her open cases (3), the documents in them
(5) and this month's AI cost (*MI-költség*) against the firm's monthly budget: about 22 of 50 USD, 45%, 170 AI
calls. These cost figures are **illustrative demo data** from the seed (see the notice above). Below are her
open cases with case type, procedural stage, document count, her case role and the date of the last change. The
*DEMÓ MÓD* badge in the header marks the offline demo provider. The *Adminisztráció* menu is shown to firm
administrators only.

![Dashboard with three tiles (open cases, documents, AI cost against the monthly budget) and three case cards](images/screenshots/02-dashboard.png)

### Case list

The case list (*Ügyek*) with search and a status filter (open, closed, archived, all). The columns are the case
title, reference number, client, case type, procedural stage, the user's own case role, document count and the
last change. The first case shows *Nem tag* ("not a member"): a firm administrator sees that the case exists and
manages its team, but cannot open its content without joining it, and joining is audited.

![Case list with four open cases, one of which the administrator is not a member of](images/screenshots/03-cases.png)

### Case overview

The sample case *KT/2026/0412*: a contractor's fee dispute between two fictional companies. The header shows the
status (*Nyitott*, open), the case team's avatars and the user's own role. The overview shows the case data and
description, the content counts (5 documents, 3 analyses, 3 questions, 2 drafts) and the five workflow steps
(*Munkafolyamat*), all done. The delete section at the bottom states that deleting a case removes its
documents, analyses, questions and drafts, while the audit entries stay.

![Case overview with the case data, content counts, the five completed workflow steps and the delete section](images/screenshots/04-case-overview.png)

## 3. Documents, OCR and search

### Documents tab

The upload area (PDF or DOCX, up to 25 MB per file), a search box for the case's documents, and the five sample
documents, all processed (*Kész*, "ready"). The scanned final invoice `03_vegszamla_szkennelt.pdf` is an image
without a text layer. Its *OCR* badge shows that its text was recognised by Tesseract in the Docker stack.

![Documents tab with the upload area, the search box and five processed documents, one with an OCR badge](images/screenshots/05-documents.png)

### Document viewer

The viewer on the scanned invoice, opened the way a source reference opens it, with one passage highlighted:
the invoice totals (net, VAT, gross; amount payable 43 116 500 Ft). The image shows the whole page: the file
name and *OCR* badge at the top, the page list with the OCR confidence of the page (*OCR 90%*), and the
recognised text. The text is **raw OCR output**, so some words and table rows are imperfect, for example
"elélegszamla" and the garbled table header above the totals. Answers and analyses cite this text, and quote
verification is tolerant of such recognition errors.

![Document viewer showing the whole OCR text of the scanned invoice with the totals passage highlighted](images/screenshots/06-document-viewer.png)

### Full-text search

A search for *kötbér* (penalty for late performance) on the documents tab of the sample case: six hits in the
contract and the e-mail export, each with its document, page or paragraph label and the matches highlighted,
including inflected forms such as *kötbért*. On PostgreSQL, search uses the `hungarian` full-text configuration.

![Search results for "kötbér" with six highlighted hits in two documents, below the case header and tabs](images/screenshots/07-search.png)

## 4. Guided analysis

The analysis screenshots show the top of the page: the case header, the tabs, the three-step stepper
(*Tényállás → Jogi kérdések → Bizonyítékok*), the guidance field for a new run and the run history, then the
selected step's result.

### Step 1: facts and parties

The first analysis step (*tényállás*). The source check reports that all 38 statements are backed by a verified
quote; the server compared each quote with the cited passage. The analysis used all 29 passages of the case.
Below are the case summary and the parties, each with source chips that name the document and page or
paragraph.

![Facts step with the stepper, the source check (38 of 38 statements backed), the case summary and the parties table with source chips](images/screenshots/08-analysis-facts.png)

### Step 2: legal issues

The second step, run with the lawyer's guidance "Különösen a kötbért és a beszámítást vizsgáld." ("Look
especially at the penalty and the set-off."). The source check reports 28 of 30 statements backed by sources and
2 without a source, marked red. Below are the preliminary legal assessment and the first legal issue with its
legal background (statute and contract references). The demo generator cannot reason about guidance; it moved
the issues whose title or description contains a guidance keyword to the front (the delay penalty and its
set-off is now issue 1), and the last sentence of the assessment says exactly that. A real model weighs the
guidance as a whole.

![Legal issues step with the lawyer's guidance, the source check (28 of 30 backed), the preliminary assessment and the first issue on the penalty and set-off](images/screenshots/09-analysis-issues.png)

### Step 3: evidence and gaps

The third step: missing evidence sorted by priority (8 items, each with the reason it is needed) and
contradictions between the documents (4), each backed by the passages that contradict each other. The source
check reports 13 of 17 statements backed and 4 without a source.

![Evidence step with missing evidence by priority and four contradictions with source chips](images/screenshots/10-analysis-evidence.png)

### Source drawer

Clicking a source chip opens the source drawer (*Forrásszakasz*) next to the analysis. It names the document
(the handover protocol) and its paragraphs, shows the verification result (*Ellenőrzött idézet*, verified
quote) and the quote, and below it the whole cited passage with the quoted sentence highlighted. A link opens
the passage in the document viewer.

![Source drawer with the document name, the verified-quote badge, the quote and the handover protocol passage with the quoted sentence highlighted](images/screenshots/11-source-drawer.png)

## 5. Questions and answers

### Answers with citations

The last two questions of the case history (*Kérdések és válaszok*) and the question box. Each answer quotes
passages; the numbered chip right after a quote opens the passage it comes from, and the sources are listed below
the answer (document and page or paragraph). In demo mode the answers are built by keyword matching, which the
answer says, and the model is shown as `demo-offline`. With the Claude API the answers use Claude's native
citations, which the server resolves to the same passages. The question box holds a typed follow-up question
that was not sent.

![Two questions with cited answers, a numbered chip after each quote, the source lists and the question box](images/screenshots/12-qa.png)

## 6. Drafting and review

### Drafts tab

The case's drafts: a statement of claim (*Keresetlevél*) at version 3 and a payment demand (*Fizetési
felszólítás*) at version 1, each with its template, review status, version, generation state and last change.

![Drafts tab listing two drafts with template, status, version and generation state](images/screenshots/13-drafts.png)

### Draft editor with review flags

The statement of claim at its current version, v3 (*Kézi szerkesztés*, manual edit), ready to edit. The first
section shows a `[[HIÁNYZÓ: az eljáró bíróság megnevezése]]` marker (missing: the name of the competent court)
instead of an invented court, with the AI's review note and its sources; the parties section below quotes the
companies' registration details from the contract. The review panel on the right counts the flagged paragraphs
(10 of 30), jumps to the next one, explains the colours and lists the missing information. The AI revision form
(*Átdolgozás MI-vel*) starts below it.

![Draft editor at version 3 with a missing-data marker, a review note, source chips and the review panel](images/screenshots/14-draft-editor.png)

### Version comparison

The word diff between version 1 (AI generation) and version 3 (manual edit), only changed sections: 39 words
inserted and 3 deleted. Version 2 was an AI revision with the feedback "Egészítsd ki a tényállást a szerződés
7.3. pontjával: csekély jelentőségű hiányok miatt a Megrendelő az átvételt nem tagadhatja meg." ("Add clause 7.3
of the contract to the facts: the customer cannot refuse acceptance over minor defects."). Its addition is the
green paragraph at the end of the facts section, which quotes clause 7.3 and names the source the way a court
filing does: the contract and its exhibit number (A/2). In version 3 the lawyer replaced the missing
fee-payment exhibit (`[[HIÁNYZÓ: az illeték megfizetésének igazolása]]`) with the bank transfer receipt.

![Version comparison from version 1 to version 3: an added paragraph quoting clause 7.3 and the filled-in fee-payment exhibit](images/screenshots/15-version-diff.png)

## 7. Templates

### Template list

The firm's drafting templates (*Sablonok*): the four default Hungarian templates, installed by the demo seed. They
can be filtered by case type, procedural stage and objective; general templates appear under every filter. Each
row shows the number of sections, the version, the status (*Aktív*) and the last change.

![Template list with four templates and filters for case type, procedural stage and objective](images/screenshots/16-templates.png)

### Template editor

The editor of the statement-of-claim template. It has the basic data (name, description, case type, procedural
stage, objective, language, active switch), the placeholders that fixed text may use (for example
`{{case.reference_no}}`) and the first of its 12 sections, which the AI writes (*MI által írt*). Saving a
template increases its version number, and each draft records the template version it was made from.

![Template editor with basic data, the list of placeholders and the first section](images/screenshots/17-template-editor.png)

## 8. Administration

### Users and invitations

The firm's users (*Felhasználók*) with role, status, two-step verification status and last sign-in, and the
invitations: a form for a new invitation and the pending invitation for `gyakornok@kovacs-tarsai.example`. Dr.
Tóth Márton has two-step verification switched on (*Bekapcsolva*); the seed gave his demo account a random
secret that is stored only encrypted and never shown. An invitation link is valid for 72 hours and can be used
once. Verdictum does not send e-mail, so the administrator copies the link.

![Users table with four users, one with two-step verification on, and the invitations section with one pending invitation](images/screenshots/18-admin-users.png)

### Usage and costs

The AI usage report (*Használat és költségek*) for the current month: the monthly budget (about 22 of 50 USD,
45%, *Rendben*), tiles for cost, AI calls (170), input, output and cache-read tokens and failed calls, the daily
cost chart and the breakdown by purpose. **These are illustrative demo figures**: the seed wrote usage rows with
plausible Claude token counts for three weeks of work on the sample case, priced with the app's price table and
labelled `claude-opus-5-5 (illusztratív)` in the list of recent calls. No API call was made; the demo provider's
own calls are recorded at zero cost.

![Usage and costs page with the budget card, six tiles, a daily cost chart and a breakdown by purpose](images/screenshots/19-admin-usage.png)

### Audit log

The audit log (*Naplózás*) with filters for action, actor and date range, and a CSV export. It is filtered to
the actor Dr. Szabó Péter, the lawyer who uploaded the sample documents, ran the analyses, asked questions and
created and revised the drafts. Each entry has the time, the action with its machine name, the actor, the
affected item and the IP address (none here: the seed acted without an HTTP request). Audit entries keep their
real time, so they show the day the seed ran, not the illustrative dates of the records.

![Audit log filtered to one lawyer, with his draft, question and analysis entries](images/screenshots/20-admin-audit.png)

## 9. Account security

### Profile, password, two-step verification and sessions

The account security page (*Fiók biztonsága*): the profile with the interface language, a password change with
the requirements checked as you type, the two-step verification setup step, and the active session. The QR code
and the secret were hidden and covered with labelled boxes before the screenshot was taken, so they are not in
the image; two-step verification was not switched on.

![Account security page with profile, password change, the MFA setup step with the QR code and key hidden, and the active session](images/screenshots/21-account-security.png)

## 10. English interface

### The case overview in English

The overview of the sample case with the interface switched to English: navigation, case details, content
counts and the five workflow steps. Only the interface is translated. The case data and the AI output stay in
the language of the documents, Hungarian.

![The case overview with an English interface: navigation, case details and the five workflow steps](images/screenshots/22-english-ui.png)

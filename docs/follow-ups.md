# Follow-ups

This file lists follow-up work that came out of finished work: features and improvements that were proposed, or
found in a review or a test, but not built yet, and small clean-ups that were left for later. Each entry has a
stable id, so it can be referred to from other documents, pull requests and cards.

What goes where:

- **Here:** a follow-up of work that is already merged: something the product should do better, a missing
  safeguard, a cost saving that needs code, or a clean-up. Nothing in it gives users a wrong result today.
- **[open-bugs.md](open-bugs.md):** a concrete wrong result (something reads, shows or computes the wrong thing)
  whose fix was deferred.
- **[testing.md §13](testing.md#13-gaps-and-next-steps):** what is not tested or not measured yet. A test problem
  that also needs work is listed here as well.
- **The roadmap** ([../README.md](../README.md#status-and-roadmap),
  [requirements-traceability.md §10](requirements-traceability.md#10-not-yet-implemented-consolidated-list)):
  larger planned features of the product scope (e-mail, password reset, SSO, streaming, ...).
- **[security.md](security.md#known-gaps-and-residual-risks):** security gaps and residual risks.

## How to add an entry

1. Take the next free id: `FU-` and the next number. Ids are never reused or renumbered.
2. Add a section `### FU-n: <short title>` under "Open" with the fields below, each checked against the code.
3. Link the entry from the places that describe the gap, and list those places under "Where it is referenced".
4. When it is done, set the status to *Done (date, pull request)*, say how it was checked, and move the section to
   "Done". Keep the section, so that links and ids stay valid. A follow-up that is dropped gets *Dropped (date, who
   decided, why)* and moves to "Done" too.

Fields of an entry:

- **Status:** *Open*, *Done* or *Dropped*.
- **Raised:** the date, and in which work it came up.
- **Area:** the part of the product.
- **Priority:** *High* (needed before the related feature is used in earnest), *Medium* (users or administrators
  notice it; worth doing soon) or *Low* (cost, code or test hygiene; nobody is blocked).
- **Today:** what happens now, checked against the code.
- **Why it matters.**
- **Proposal:** what to build, and the files it touches.
- **Size:** *Small* (about a day), *Medium* (a few days) or *Large* (a week or more), a rough guess.
- **How to check it once done.**
- **Where it is referenced:** the files and documents that link to the entry.

## Open

FU-1 to FU-10 came up on 2026-10-28 in the work on the AI model and effort per feature, the separate revision and OCR
efforts, the 1-hour Q&A cache and the price fixes (pull requests #27 to #31): in the code review, the browser test in
Docker, the completeness check, and the cost analysis before it. FU-11 came from full frontend test runs. FU-12 to FU-16
came up on 2026-10-30 in a review of the code structure with a knowledge graph of the repository (graphify): module
size, import cycles and weakly connected groups of code. They change no behaviour. FU-17 came up on 2026-11-02 in the
work on FU-6, FU-18 in the check of FU-11, FU-19 in the work on FU-17, FU-20 on 2026-11-03 in the work on FU-8, FU-21 on
2026-11-04 in the work on switching between signed-in accounts, FU-22 the same day in the work on FU-21, FU-23 and FU-24
the same day in the work on the functional Playwright suite, FU-25 to FU-32 on 2026-11-05 in the work on FU-23 (FU-25 at
the product owner's answer "3a", the others the gaps the new journeys left), FU-33 on 2026-11-12 in the work on FU-26,
FU-34 to FU-44 on 2026-11-16 in a scan of the interface by hand (the Docker stack of `main` with the demo provider and
the demo seed, in Chrome on Windows; the defects of that scan are OB-22 to OB-26 in [open-bugs.md](open-bugs.md#open)),
and FU-45 to FU-48 the same day in the work on the hearing diary and calendar of the India profile (the owner's decision
of 2026-11-16 in [USER_DECISIONS.md](design/indic/USER_DECISIONS.md)), and FU-49 the same day in the work on FU-45, and
FU-50 and FU-51 the same day at the owner's answers on the calendar subscription link and on the reminders, and FU-52 on
2026-11-17 in the work on FU-47, and FU-55 to FU-65 on 2026-12-10 and 2026-12-11 in the work on the court papers of a
practice before the Debts Recovery Tribunal (FU-53 and FU-54 belong to the work on local models, in another pull
request), and FU-66 on 2026-12-11 in the fix of
[OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans). FU-4 to FU-7 and FU-10 were done
on 2026-11-02 (pull request #43), FU-11 to FU-16 the same day (pull request #44), FU-17 to FU-19 too (pull request #46),
FU-8 on 2026-11-03 for drafting only and FU-20 the same day (pull request #53), FU-21 and FU-22 on 2026-11-04 (pull
request #57), FU-24 on 2026-11-05 (pull request #60), FU-23 the same day (pull request #61) and FU-25 to FU-27 and FU-29
to FU-32 on 2026-11-12 (pull request #65), FU-33 on 2026-11-13 (pull request #66) and FU-34 to FU-46 and FU-48 on
2026-11-16 (pull request #71), FU-49 the same day (pull request #72) and FU-50 and FU-51 the next day (pull request
#75), FU-47 the same day (pull request #78); they are under "Done". The part of FU-28 that needs no Mac was done on
2026-11-13 (pull request #65); FU-28 stays open for Safari on macOS.

### FU-3: Check Sonnet 5.5 and Haiku 5.5 per feature before a firm moves off Opus 5.5

- **Status:** Open.
- **Raised:** 2026-10-28, cost analysis for the model choice per feature.
- **Area:** AI quality; the firm administrator's model setting.
- **Priority:** High before any firm is advised to use the cheaper models; nothing changes while every firm stays
  on the deployment default (Opus 5.5).
- **Today:** an administrator can choose Sonnet 5.5 or Haiku 5.5 for each AI feature, and
  [ai-costs.md §5.5](ai-costs.md#55-model-options-per-feature-and-their-cost) estimates the saving (recommended mix
  about 44% below all Opus, budget mix about 68% below). All AI behaviour so far was exercised with the offline demo
  provider and fake SDK clients; no feature has been compared on the real models.
- **Why it matters:** the saving is only worth it if the answers stay good enough. Weak spots named in the analysis:
  legal writing on Haiku 5.5, citation accuracy of revision and Q&A, Devanagari and Hungarian accents in vision OCR,
  and refusals on criminal-law and bail templates (Haiku 5.5 has no server-side fallback).
- **Proposal:** run all templates on the Hungarian and Indian sample cases with Opus 5.5 and with the candidate model
  of each feature, and compare: facts and issues recall, dropped citations and whether the cited text supports the
  statement, schema-valid rate, truncated and refused calls, a lawyer's blind 1–5 rating per draft section, the OCR
  character error rate on the proof pages, and the real tokens, cost and time per call. Record the result and the
  recommended model per feature in ai-costs.md. This is the AI part of the roadmap's "Evaluate with the real Claude
  API".
- **Size:** Medium, plus the cost of the real API calls and a lawyer's time.
- **How to check it once done:** a dated results table per feature and model in ai-costs.md, and the advice given to
  firms follows it.
- **Where it is referenced:** [ai-costs.md §5.5](ai-costs.md#55-model-options-per-feature-and-their-cost).

### FU-9: Native-speaker review of the new Hindi and Marathi texts

- **Status:** Open; skipped for now by the product owner on 2026-11-03 ("FU-9 - skip for now.",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#batch-api-fu-9-and-ob-1-2026-11-03)).
- **Raised:** 2026-10-28, pull request #29.
- **Area:** the Hindi and Marathi interface.
- **Priority:** Medium (part of the review already planned for the whole Hindi and Marathi interface).
- **Today:** the new texts of the AI model setting card, its audit-log entries, its warnings and confirmation
  dialog (`frontend/src/i18n/locales/{hi,mr}/admin.json`), like the rest of the Hindi and Marathi interface, are
  machine-written and marked *native review pending* in [translations.md](translations.md). So are the 77 keys of
  the hearing diary and calendar of 2026-11-16, the hearing reminder e-mail and the labels of the `.ics` files
  (translations.md, "The 77 keys of the hearing diary").
- **Proposal:** include these keys in the planned native-speaker review, and record the result in translations.md.
- **Size:** Small, within the larger review.
- **How to check it once done:** translations.md lists the reviewed keys with the date and the reviewer's role.
- **Where it is referenced:** this file only. Related: the review status in [translations.md](translations.md) and
  the planned review in the [README](../README.md#status-and-roadmap) ("Still open for Hindi, Marathi and the India
  profile").

### FU-28: Run the journeys in Safari on macOS

- **Status:** Open; the part that needs no Mac was done on 2026-11-13 (pull request #65): every journey ran in
  Firefox and WebKit on Windows and passed, with no difference to fix or file
  ([testing.md §6.1](testing.md#61-functional-browser-journeys-playwright)). The run on a Mac and the check in
  Safari itself remain.
- **Raised:** 2026-11-05, in the work on FU-23 (the WebKit project).
- **Area:** browser tests.
- **Priority:** Low (most Indian and Hungarian firms use Chrome or Edge on Windows; a firm with Macs would use
  Safari).
- **Today:** `npm run e2e:browsers` runs the journeys in Playwright's WebKit (`functional-webkit`), which is Safari's
  engine but not Safari: on Windows and Linux it lacks Safari's own networking, cookie and storage policies
  (Intelligent Tracking Prevention among them), its fonts and its form controls. Firefox and WebKit run by hand only
  (the owner's answer "13a"). On 2026-11-13 the whole suite of 51 tests ran once per engine on a development stack on
  Windows (AI vision on, a Mailpit catcher, `E2E_MAIL_API`, `E2E_CLI`, freshly seeded before each run): 50 passed in
  Firefox in 38.1 minutes and 50 in WebKit in 37.0 minutes, the lockout journey 15 skipped in both as intended
  (Chromium only, the answer "5a"); all 51 passed in Chromium on the same stack.
- **Why it matters:** the session cookies (`SameSite=Strict`, `vd_accounts` with `Path=/api`), `BroadcastChannel`,
  downloads and the date fields are where browsers differ.
- **Proposal:** a run by hand of `npm run e2e:browsers` (or the WebKit project) on a Mac, then a manual check in
  Safari itself of sign-in with two-step verification, the account switcher across tabs, an upload, the Word download
  and the audit log's date fields; record the result in [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright) and fix or file what differs. A macOS runner in CI costs
  ten times the Linux minutes, so only by hand.
- **Size:** Small (a Mac is needed).
- **How to check it once done:** a dated result per engine and the Safari check in testing.md.
- **Where it is referenced:** [testing.md §6.1 and §13](testing.md#13-gaps-and-next-steps), frontend/e2e/README.md
  (the results), README.md, ADR 0018, architecture.md §12, development.md §16, requirements-traceability.md §10,
  vision.md and workflows.md.

### FU-52: An automatic eCourts lookup through a paid provider

- **Status:** Open, deferred: the product owner wants no extra cost (2026-11-17: "See if its doable without adding extra
  cost for me as i am already paying heavily for LLM API calls to Anthropic."). FU-47 was built without it.
- **Raised:** 2026-11-17, in the work on FU-47.
- **Area:** court details and the hearing diary (India profile).
- **Priority:** Low.
- **Today:** the lawyer opens the official eCourts page from *Check on eCourts*, answers its CAPTCHA and brings the
  page's text back to Verdictum with the *Send to Verdictum* bookmark, the clipboard or a paste
  ([FU-47](#fu-47-fill-in-the-court-details-and-the-next-date-from-ecourts-by-cnr-number)); Verdictum proposes the
  details and the next date, and the lawyer confirms them.
- **Why it matters:** an automatic lookup could refresh the next dates of all of a firm's cases without a lawyer opening
  each page, and warn of a date change.
- **Proposal:** eCourts has no free official interface for third parties, and its pages ask for a CAPTCHA on every
  lookup, which Verdictum must not get around. Paid providers sell CNR lookups; checked on 2026-11-17, eCourtsIndia
  charges ₹1.50 per CNR lookup and ₹0.15 per refresh plus 18% GST on pay as you go (smallest deposit ₹1,000; ₹200 of
  credit once at sign-up), Surepass and Vakeel360 sell similar services. Each sends the firm's CNR numbers to the
  provider. Needs the owner's decision on the provider, its cost and sending the numbers; then a server-side client with
  a recorded fake in the tests, proposing changes as the FU-47 dialog does, never overwriting. A browser extension that
  reads the eCourts page as soon as it shows (without the bookmark's click) is another option: an install per browser,
  upkeep with the browsers, and a store fee (Chrome Web Store, US$5 once).
- **Size:** Medium, plus the provider's contract.
- **How to check it once done:** the recorded fake in the tests; nothing reaches the provider from CI.
- **Where it is referenced:** [FU-47](#fu-47-fill-in-the-court-details-and-the-next-date-from-ecourts-by-cnr-number).

### FU-55: Her other file types: Word 97 documents, photos, archives and larger PDFs

- **Status:** Open; the next pull request after the court papers (the product owner's plan of 2026-12-10).
- **Raised:** 2026-12-10, in a dry run over the 1,729 PDF and DOCX files of a real DRT practice and a count of the rest
  of its folder (see
  [OB-29](open-bugs.md#ob-29-a-pdf-whose-pdf--header-follows-a-few-line-breaks-is-refused-as-an-unsupported-file)).
- **Area:** upload checks and ingestion: `backend/verdictum/services/ingestion/validate.py` (`check_extension`),
  the extractors, `VERDICTUM_MAX_UPLOAD_MB`.
- **Priority:** High for that practice: part of her folder cannot be uploaded today.
- **Today:** only `.pdf` and `.docx` are accepted (`check_extension`); anything else is refused with
  `415 unsupported_file_type`. The upload limit is 25 MB by default (`max_upload_mb`, at most 500). Her folder also
  holds 65 Word 97 `.doc` files, 98 photos (`.jpg`, `.jpeg`), 16 `.zip` archives (chat exports), 2 spreadsheets
  (`.xlsx`, her matter register) and 10 Google Docs shortcuts (`.gdoc`, which hold only a link); 19 of her PDFs are over
  25 MB (the largest 76 MB; the longest has 213 pages, under the 500-page limit).
- **Why it matters:** the advocate keeps her whole practice in that folder and should not have to convert files first.
- **Proposal:** `.doc` converted to DOCX or PDF with LibreOffice (already in the image for the PDF export) inside the
  same sandbox limits; photos read by OCR as one-page scans (Tesseract, then AI vision where the firm allows it); a
  higher default limit (about 100 MB) or a per-deployment note; archives unpacked into their documents (size, count and
  path checks against zip bombs and path traversal) or refused with a clear reason; `.gdoc` refused with "a Google Docs
  shortcut holds no document: download it as Word or PDF"; the spreadsheet for FU-57. Fix OB-29 to OB-31 in the same
  pull request. New error texts in all four bundles.
- **Size:** Medium.
- **How to check it once done:** fictional samples of each type in the tests; the dry run over her folder repeated on
  that laptop (FU-56) with no refusal left but the intended ones.
- **Where it is referenced:** [open-bugs.md](open-bugs.md) (OB-29 to OB-31),
  [FU-56](#fu-56-a-test-run-over-a-real-practices-whole-folder).

### FU-56: A test run over a real practice's whole folder

- **Status:** Open; after FU-55.
- **Raised:** 2026-12-10, in the plan for the advocate who will use Verdictum on one laptop.
- **Area:** ingestion, OCR, search, analysis, drafting and Q&A on real documents, with local models.
- **Priority:** High before she uses Verdictum in earnest.
- **Today:** the suites and journeys use fictional samples only (`samples/`); a dry run on 2026-12-10 took her 1,729 PDF
  and DOCX files through the upload checks, extraction, chunking and language detection without OCR (no crash, exact
  chunk offsets; OB-29 to OB-31 found). OCR, the AI features and the browser were not run on her files.
- **Why it matters:** real files bring cases no sample has (scanned Marathi orders, stamps, mixed layouts, very large
  PDFs).
- **Proposal:** a Verdictum that runs only on that laptop, with local models only: upload her whole folder, read a
  sample of about 1,500 scanned pages (all 10,846 would take about 15 hours of OCR), run analysis, Q&A and drafting on a
  few of her matters, record each failure (counts and kinds only), fix, and repeat until clean. Her files never leave
  the laptop and are deleted from the test stack afterwards; nothing of them goes into the repository, tests, logs or
  notes.
- **Size:** Medium.
- **How to check it once done:** the recorded counts of the last run (no failure but the intended refusals), kept
  outside the repository.
- **Where it is referenced:** [FU-55](#fu-55-her-other-file-types-word-97-documents-photos-archives-and-larger-pdfs).

### FU-57: Her matters in the hearing diary: the matter register and DRT cases

- **Status:** Open.
- **Raised:** 2026-12-10, in the plan for the advocate who will use Verdictum on one laptop.
- **Area:** hearing diary (India profile): `backend/verdictum/services/hearings.py`, the *Hearings* tab, the court
  details of a case.
- **Priority:** Medium.
- **Today:** cases and hearings are typed in one by one; *Check on eCourts* brings the court details and the next date
  of a case with a CNR number from the eCourts page
  ([FU-47](#fu-47-fill-in-the-court-details-and-the-next-date-from-ecourts-by-cnr-number)). Debts Recovery Tribunal
  cases are not on eCourts (they have their own case-status site), so nothing helps with them. Her matter register is a
  spreadsheet.
- **Why it matters:** most of her matters are before the DRT; typing the register again would take hours.
- **Proposal:** an import of a matter-register spreadsheet (`.xlsx`, columns chosen by the user, a preview, nothing
  saved before she confirms) into cases and their next hearings; a DRT case-status helper on the model of FU-47 (the
  official page in a window, the CAPTCHA left to the lawyer, the page's text read in the browser and proposed, never
  applied unasked), after a look at the DRT page with the owner.
- **Size:** Medium.
- **How to check it once done:** a fictional register in the tests; Vitest and a journey step with a fictional DRT page.
- **Where it is referenced:** this entry.

### FU-58: Verdictum for whichever Windows user is signed in on one laptop

- **Status:** Open; to design with the product owner.
- **Raised:** 2026-12-10: the advocate uses the owner's laptop under her own Windows user ("this is her own PC but she
  uses different user on this PC. SHe will be using verdictum inside this very laptop.").
- **Area:** deployment on Windows: `docker-compose.yml`, [deployment.md](deployment.md), the local-model setup.
- **Priority:** High for that advocate.
- **Today:** the deployment guide assumes a Linux server with Docker, and Docker Desktop for evaluation on Windows.
  Docker Desktop on Windows Home runs only while its user is signed in, so a stack started under one Windows user is
  not there for another. Ollama keeps its models per user unless `OLLAMA_MODELS` points to a shared folder.
- **Why it matters:** she must be able to open Verdictum from her own Windows account without the owner's help.
- **Proposal:** choose between services that start at boot (Docker Engine in WSL started by a scheduled task, or a
  native install of the API, worker and PostgreSQL as Windows services) and a per-user Docker Desktop with a shared data
  folder; Ollama models in a shared folder; an India firm for her with her login, a desktop shortcut, local models only
  (`VERDICTUM_LLM_PROVIDER=ollama`), and a backup of the database and documents to a folder she chooses. Write it up in
  deployment.md.
- **Size:** Medium.
- **How to check it once done:** sign in to Windows as a second user and open Verdictum from the shortcut; a draft,
  an answer and a backup made from that account.
- **Where it is referenced:** this entry.

### FU-59: The whole filing set of a securitisation application from one case record

- **Status:** Open.
- **Raised:** 2026-12-11, in the work on the court papers of a DRT practice.
- **Area:** drafting (India profile): templates, the case record, the export.
- **Priority:** Medium.
- **Today:** each paper is a draft of its own, from its own starter template (the securitisation application, its
  synopsis and list of dates, affidavit in support, memorandum of address, Vakil Patra, docket …); each takes the
  parties from the case's free-text fields and the documents, and each is exported on its own.
- **Why it matters:** a filing is one bundle (cover, index, synopsis, application, affidavit, Vakil Patra, memorandum,
  docket, list of documents, separator sheets); typing the parties and the case details into every paper again
  invites differences between them.
- **Proposal:** structured parties on the case (roles, capacities, legal heirs numbered 1A to 1D, the holder of an
  authority), co-counsel, service records and instalment rows; one action that drafts the set and exports it as one
  Word or PDF file with an index and page numbers; the stay application set and the praecipe in each forum's format.
- **Size:** Large.
- **How to check it once done:** a fictional case in the tests; a journey step that exports the set.
- **Where it is referenced:** this entry.

### FU-60: A timeline of the SARFAESI measures with computed checks

- **Status:** Open.
- **Raised:** 2026-12-11, in the work on the court papers of a DRT practice.
- **Area:** analysis and drafting (India profile).
- **Priority:** Medium.
- **Today:** the AI sections of the securitisation application plead the dates the documents give (with sources);
  nothing computes a time limit, and the statutory statements carry a "verify" note.
- **Why it matters:** limitation and the time limits between the notices decide such applications; a computed check
  with the source of each date helps the advocate catch a defect early.
- **Proposal:** the measures of the bank as a timeline from the documents (notice under s.13(2), its receipt, the
  objection and the reply under s.13(3A), possession under s.13(4), publication, sale notice), each date with its
  source, and computed checks for the advocate to verify: 45 days of s.17 from the latest measure, 60 days after receipt
  before possession, the reply to an objection within 15 days, publication within 7 days, 30 days before a sale (15 for
  a re-sale) [verify each]; amounts and addressees compared across the notices. Shown as warnings, never pleaded
  automatically.
- **Size:** Medium.
- **How to check it once done:** fictional notices with known dates in the tests; every rule marked "verify" until a
  lawyer has checked it.
- **Where it is referenced:** this entry.

### FU-61: Consistency checks of a court paper before the filing copy

- **Status:** Open.
- **Raised:** 2026-12-11, in the work on the filing copy.
- **Area:** drafting and the export.
- **Priority:** Medium.
- **Today:** before the filing copy is downloaded, the draft editor lists the version's missing information and the
  paragraphs flagged for review (a warning with *Download anyway*, not a block); nothing compares the papers of a
  filing or the parts of one paper.
- **Why it matters:** filed papers are returned for small inconsistencies: a case number or bench that differs
  between pages, a verification naming the wrong paragraphs, annexure letters that do not match the list of documents,
  a registry blank left typed in.
- **Proposal:** checks of one draft (and of a set, with FU-59): case numbers and the bench, the paragraph ranges of the
  verification, annexure letters against the list, leftover blanks; listed in the same warning before the download.
- **Size:** Small to medium.
- **How to check it once done:** fictional drafts with each inconsistency in the tests; the warning in a journey step.
- **Where it is referenced:** this entry.

### FU-62: The respondent's constitution by type of lender

- **Status:** Open.
- **Raised:** 2026-12-11, in the work on the court papers of a DRT practice.
- **Area:** drafting (India profile).
- **Priority:** Low.
- **Today:** the AI sections describe the respondent from the documents and the case's opposing party; there is no
  list of the usual descriptions per type of lender.
- **Why it matters:** the cause title and the first paragraphs describe a nationalised bank, the State Bank of India,
  a private bank, a co-operative bank, a housing finance company, an NBFC or an asset reconstruction company acting as
  trustee each in their own way; a wrong constitution is a common objection.
- **Proposal:** a small library of descriptions per lender type, offered in the template's instructions and checked by
  the advocate [verify].
- **Size:** Small.
- **How to check it once done:** a fictional case per type in the demo drafts.
- **Where it is referenced:** this entry.

### FU-63: A "true English translation" annexure from a Marathi document

- **Status:** Open.
- **Raised:** 2026-12-11, in the work on the court papers of a DRT practice.
- **Area:** drafting (India profile).
- **Priority:** Low.
- **Today:** Marathi documents are read, searched and cited, and drafts can be written in Marathi; nothing prepares the
  English translation that the tribunal expects next to a Marathi annexure.
- **Why it matters:** many annexures of the practice are Marathi notices and orders; their translations are typed by
  hand today.
- **Proposal:** a draft type that translates one document's text into English paragraph by paragraph, with the
  translator's certificate as fixed text, every paragraph flagged for the advocate's check; never filed unchecked.
- **Size:** Medium.
- **How to check it once done:** the Marathi sample documents (`samples/in`) in the tests.
- **Where it is referenced:** this entry.

### FU-64: The back docket, the welfare-fund stamp note and Legal paper size

- **Status:** Open.
- **Raised:** 2026-12-11, in the work on the filing copy.
- **Area:** the export.
- **Priority:** Low.
- **Today:** the docket is a starter template with one fixed section, which the filing copy prints on a new A4 page,
  in its right half; there is no folded back-docket layout, no note for the Advocates' Welfare Fund stamp and no
  paper size other than A4.
- **Why it matters:** some forums still ask for a back docket and the stamp, and a few for Legal paper.
- **Proposal:** a back-docket layout of the docket template, a placeholder note for the stamp, and a paper size per
  template (A4 by default, Legal with a 5.08 cm binding margin as an option).
- **Size:** Small.
- **How to check it once done:** the page size and margins of the exported Word file in the tests.
- **Where it is referenced:** this entry.

### FU-65: Court papers that need no document drafted without one

- **Status:** Open.
- **Raised:** 2026-12-11, in the work on the court papers of a DRT practice.
- **Area:** drafting: `ensure_documents_ready` in `backend/verdictum/services/drafting.py`.
- **Priority:** Low.
- **Today:** a draft is refused with `409 no_documents_ready` while the case has no processed document, and the
  generation job fails the same way, even when every section of the template is fixed text (the docket, for
  example) or the paper needs only the case's own details (a Vakil Patra, a memorandum of address).
- **Why it matters:** an advocate often prepares the Vakil Patra and the docket before the client's documents are
  uploaded.
- **Proposal:** skip the check for a template without AI sections, and let an AI section that needs no documents say
  so (or treat its missing facts as `[[MISSING: …]]` markers) instead of refusing the draft.
- **Size:** Small.
- **How to check it once done:** a docket and a Vakil Patra drafted on a case without documents, in the tests.
- **Where it is referenced:** this entry.

### FU-66: The Marathi cross-check model and the journey count in CI

- **Status:** Open.
- **Raised:** 2026-12-11, in the fix of
  [OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans) (the Marathi OCR
  cross-check). A fix pull request must not change `.github/` (CLAUDE.md), so it left both changes, as FU-45 left
  [FU-49](#fu-49-name-the-journey-count-of-the-ci-workflow-after-journey-51).
- **Area:** CI (`.github/workflows/ci.yml`, `.github/workflows/browser-journeys.yml`).
- **Priority:** Low (the container job's self-test already reads all four OCR proof pages with `mar_best`; the
  journeys workflow runs every journey whatever it says).
- **Today:**
  * the `backend` job installs Ubuntu's `hun`, `eng`, `hin` and `mar` models and the pinned Hindi model over Ubuntu's
    `hin`, but not `mar_best`. So `test_real_tesseract_passes_the_self_test` (`backend/tests/test_ocr_selftest.py`)
    reads only the three older proof pages there, with the cross-check off, and
    `test_real_tesseract_reads_devanagari_scans` (`backend/tests/test_ingestion_extract.py`) skips its
    `mr_inkspread` case; the fourth page, `mr_inkspread.pdf`, needs `mar_best` and is read in the api image by the
    `docker` job's OCR self-test;
  * `browser-journeys.yml` says 50 journeys and 52 tests (its header and the name of its journeys step); since
    journey 52 there are 51 journeys and 53 tests.
- **Why it matters:** the real-Tesseract test of the backend job would check the cross-check outside the image too,
  and the Actions page would show the right count.
- **Proposal:** in one small pull request, with the product owner's OK: in the step *Install OCR engine (…)* of the
  `backend` job, download `mar.traineddata` of tessdata_best commit `e12c65a915945e4c28e237a9b52bc4a8f39a0cec` (SHA-256
  `799405456528ffd688bc8173ea9179c0646120436ac35099dccb175c4c70f652`), check it, install it as
  `mar_best.traineddata` in the same `tessdata` folder (with `sudo install -m 0644`, as for the Hindi model) and
  check it again; update the step's name and
  `test_ci_installs_the_models_and_runs_the_self_test_in_the_built_image`. In `browser-journeys.yml`, say 51 journeys
  and 53 tests.
- **Size:** Small.
- **How to check it once done:** the CI `backend` job runs `test_real_tesseract_passes_the_self_test` over all four
  proof pages (its output lists `mr_inkspread.pdf`) and no longer skips the `mr_inkspread` case of
  `test_real_tesseract_reads_devanagari_scans`; `grep -n "journeys" .github/workflows/browser-journeys.yml`
  names 51 journeys and 53 tests.
- **Where it is referenced:**
  [open-bugs.md OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans),
  [testing.md §3.3, §9 and §14](testing.md#33-real-tesseract-tests-and-the-ocr-proof),
  [requirements-traceability.md NF-25](requirements-traceability.md), [../README.md](../README.md) (CI).

## Done

### FU-47: Fill in the court details and the next date from eCourts by CNR number

- **Status:** Done (2026-11-17, pull request #78), without an automatic lookup and at no cost, at the product owner's
  requests of the same day ("please add FU-47 from follow up as well. See if its doable without adding extra cost for me
  …" and "go with option B.", `docs/design/indic/USER_DECISIONS.md`). *Check on eCourts* still copies the CNR number,
  and now opens the official case status page in a small window over Verdictum (`noopener`). Once eCourts shows the
  case, the lawyer brings the page's text back in one of three ways: the *Send to Verdictum* bookmark (a bookmarklet,
  set up once per browser by dragging it from the dialog to the bookmarks bar; browsers do not let a website add a
  bookmark itself), *Read copied text* (the clipboard, after Ctrl+A and Ctrl+C) or a paste box. The bookmark moves the
  eCourts window to Verdictum's public page `/ecourts-receive` with the text in the address's fragment (never sent to a
  server), which hands it to the waiting case page over a `BroadcastChannel` and closes the window
  (`features/hearings/ecourtsBridge.ts`, `pages/EcourtsReceivePage.tsx`); Verdictum's `Cross-Origin-Opener-Policy` stays
  `same-origin`. The dialog *Details from eCourts* reads the text in the browser (`ecourtsParse.ts`: the court, the case
  number and year with the case type's code, the judge and court hall from *Court Number and Judge* or the coram, the
  filing date, the next hearing date with the case stage as its purpose, a disposal) and proposes what differs
  (`ecourtsImport.ts`): the court details for the case owner, the next date as a new hearing for editors and owners,
  unless the diary has a hearing that day. Nothing changes until the lawyer ticks and applies (`PATCH /api/cases/{id}`
  and `POST /api/cases/{id}/hearings`, audited as before); a page of another CNR number applies nothing; viewers get the
  eCourts window only. Verdictum sends nothing to eCourts, makes no AI call and leaves the CAPTCHA to the lawyer. Not
  built: an automatic lookup ([FU-52](#fu-52-an-automatic-ecourts-lookup-through-a-paid-provider): no free official
  interface, the paid providers cost money) and a browser extension. Checked by Vitest (`ecourtsParse.test.ts` with
  fictional district, High Court, disposed and line-by-line pages, `ecourtsImport.test.ts`, `ecourtsBridge.test.ts` with
  the bookmarklet run on a fake page, `EcourtsImportModal.test.tsx`, `EcourtsReceivePage.test.tsx`,
  `CaseDetailPage.test.tsx`) and by a step of journey 51 that serves a fictional eCourts page at the eCourts address
  (nothing reaches eCourts), runs the bookmark's script on it and applies the details. The reader was written from the
  published layout of the eCourts pages, not from a recorded page; a real page is still to be tried ([testing.md
  §13](testing.md#13-gaps-and-next-steps)).
- **Raised:** 2026-11-16, in the work on the hearing diary.
- **Area:** court details and the hearing diary (India profile): `frontend/src/features/hearings/EcourtsLookup.tsx`,
  `EcourtsImportModal.tsx`, `ecourtsParse.ts`, `ecourtsImport.ts` and `ecourtsBridge.ts`,
  `frontend/src/pages/EcourtsReceivePage.tsx` (the route `/ecourts-receive`).
- **Priority:** Low.
- **Before:** the lawyer typed the court details and every hearing date by hand; *Check on eCourts* (pull request #71)
  copied the CNR number and opened the official page in a new tab, and Verdictum read nothing back.
- **Where it is referenced:** [workflows.md](workflows.md) (eCourts), [security.md](security.md) (the eCourts row),
  [testing.md](testing.md) (journey 51 and §13), [translations.md](translations.md), [vision.md](vision.md),
  [building-blocks.md](building-blocks.md) (the routes), the README (the case diary).

### FU-51: A reminder on the morning of a hearing, and reminder times per firm

- **Status:** Done (2026-11-17, pull request #75), at the product owner's answer of 2026-11-16 on the hearing reminders
  ([FU-46](#fu-46-let-each-user-choose-whether-and-when-they-get-hearing-reminders)): "yes also need morning of the
  hearing reminder and also reminder per firm for the admin." Migration `0011` adds `firms.hearing_reminder_hour` and
  `hearing_morning_reminder_hour` (null: the deployment defaults `VERDICTUM_HEARING_REMINDER_HOUR`, 18, and the new
  `VERDICTUM_HEARING_MORNING_REMINDER_HOUR`, 8), `firms.hearing_morning_reminders` (default on),
  `hearings.morning_reminder_queued_at` and `users.hearing_reminders_morning` (default on). From the firm's morning hour
  the worker claims the day's hearings in open cases that have not started yet (no time, or a time still ahead) and
  queues `hearing.reminder` jobs with `reminder: "morning"` (old payloads without it stay evening ones) to the members
  who have the case in their own calendar ([FU-50](#fu-50-each-user-keeps-their-own-calendar-of-hearings)) and have not
  switched the morning reminder off; a late or retried morning job leaves out what has started and sends nothing once
  its day is over. The e-mail (*Hearings today, {date}*, in en, hu, hi and mr, the Marathi in the formal आपण) names no
  case or party and says it is sent on the morning of a hearing. The evening pass uses the firm's evening hour. A firm
  administrator sets both hours (evening 14 to 22, morning 5 to 11, whole hours in India time) and the morning switch
  in *Admin › Settings* (`GET`/`PATCH /api/admin/hearing-reminders`, India profile only, audited as
  `firm.hearing_reminders_changed`); *Account security* has a second switch, and both help texts name the firm's times
  (`firm.hearing_reminder_times` and `hearing_reminders_morning` of `GET`/`PATCH /api/auth/me`). The testing aid
  `queue-hearing-reminders` gained `--morning`. Checked with new cases of `test_hearing_reminders.py` (the morning day,
  the not-started rule, claims, the firm's hours and switch, both user switches, late and retried jobs, old payloads,
  the e-mails in four languages, the CLI), the new `test_admin_hearing_reminders.py`, `test_account.py`,
  `test_auth_login.py`, `test_admin_access.py`, `test_config.py`, `test_hearings_api.py` (a moved hearing clears both
  claims), `test_migrations.py` (offline SQL, SQLite round trip, PostgreSQL downgrade of `0011`) and
  `test_postgres_rls.py` (the morning pass as the application role), and Vitest
  (`HearingReminderSettingsCard.test.tsx`, `AccountSecurityPage.test.tsx`); journey 51 gained the morning e-mail and a
  read-only look at both cards, and passed on the Docker stack on 2026-11-17 with the other journey tests (the e-mails in a
  mail catcher).
- **Raised:** 2026-11-16, the owner's answer on FU-46.
- **Area:** hearing reminders (`backend/verdictum/services/hearing_reminders.py`,
  `services/admin/hearing_reminders.py`), *Admin › Settings*, *Account security*.
- **Priority:** Medium.
- **Today (before):** one reminder, the evening before, at the deployment's hour for every firm; one switch per user.
- **Why it matters:** a lawyer at court in the morning wants the day's list then, and firms keep different hours.
- **Proposal:** a second claim and switch for the morning reminder, and the two hours per firm in the admin settings.
- **Size:** Medium.
- **How to check it once done:** with e-mail on, a hearing of today that has not started gets the morning e-mail from
  the firm's morning hour (or at once with `queue-hearing-reminders --morning`), a started one none; a firm's own hours
  move both passes; each user switch stops its reminder only.
- **Where it is referenced:** [api.md](api.md) (`/api/auth/me`, §2.5.1, §2.11 *Hearing reminders*, the audit
  actions), [data-model.md](data-model.md) (the columns, migration `0011`, the `hearing.reminder` payload),
  [workflows.md](workflows.md) (§2.2.1, *Account security*, *Admin › Settings*), [security.md](security.md),
  [deployment.md](deployment.md), [operations.md](operations.md), [development.md §7.4](development.md),
  [translations.md](translations.md), [testing.md §13](testing.md#13-gaps-and-next-steps), [../README.md](../README.md).

### FU-50: Each user keeps their own calendar of hearings

- **Status:** Done (2026-11-17, pull request #75), at the product owner's answer of 2026-11-16 on the calendar subscription
  link ([FU-48](#fu-48-a-private-calendar-subscription-link-that-stays-up-to-date)): "individual login should store in
  its own calendar. if another lawyer needs same case, he/she has to add it." Migration `0010` adds
  `case_members.in_calendar` (not null, default false; backfilled true for each member who added a hearing of the case,
  on PostgreSQL one firm at a time under its tenant, as `FORCE` RLS binds the schema owner too). Adding a hearing puts
  its case into its author's calendar; any member, viewers included, adds a case or takes it out with `PUT`/`DELETE
  /api/cases/{id}/calendar` (`204`, idempotent, `404` without membership or a hearing diary; audited
  `hearing.calendar_added` and `hearing.calendar_removed` with `via`), and `GET /api/cases/{id}/hearings` says
  `in_my_calendar`. The Calendar page (`GET /api/hearings`, now with `calendar_cases`), the file of upcoming hearings,
  the subscription link and the evening reminder e-mails
  ([FU-46](#fu-46-let-each-user-choose-whether-and-when-they-get-hearing-reminders)) hold only the cases in the user's
  own calendar; the case's *Hearings* tab, its next hearing in the case list and on the case page stay the same for
  every member. The *Hearings* tab shows *Add to my calendar*, or *In my calendar* with *Remove*; the `.ics` buttons
  became *Download for my calendar app* so that the two are not confused; the Calendar page says how to add a case while
  the calendar holds none. The Indian demo seed puts each diary into its author's calendar and the consumer case into
  the admin's too, so screenshots 14 and 15 still show both diaries. Checked with new and changed cases of
  `test_hearings_api.py`, `test_hearing_feed.py`, `test_hearing_reminders.py`, `test_seed.py`, `test_migrations.py`
  (offline SQL, the SQLite round trip with the backfill, and a PostgreSQL downgrade test that runs the migration as a
  schema owner without `BYPASSRLS`), `test_postgres_rls.py`, and Vitest (`HearingsTab.test.tsx`,
  `CalendarPage.test.tsx`, `labelInName.test.ts`); journey 51 gained the clerk adding the case to their own calendar
  and passed on the Docker stack on 2026-11-17, and the Indian screenshots 14 and 15 (English, the Hindi 15 and the
  Marathi 14) were captured anew the same day.
- **Raised:** 2026-11-16, the owner's answer on FU-48.
- **Area:** the hearing diary of the India profile: the calendar, the `.ics` file of upcoming hearings, the subscription
  link and the reminders (`backend/verdictum/services/hearings.py`, `api/hearings.py`, `services/hearing_reminders.py`,
  `frontend/src/features/hearings/HearingsTab.tsx`, `frontend/src/pages/CalendarPage.tsx`).
- **Priority:** Medium.
- **Today (before):** every personal view held the hearings of every case the user was a member of, so a lawyer added
  to a colleague's case for reading got its hearings in their calendar, their subscribed calendar app and their
  reminder e-mails.
- **Why it matters:** a calendar crowded with other people's hearings is not read; the owner wants each login's
  calendar to hold what that user chose.
- **Proposal:** a per-member flag on `case_members`, set by adding a hearing and by an *Add to my calendar* control,
  read by the calendar, the `.ics` file, the feed and the reminder pass.
- **Size:** Medium.
- **How to check it once done:** a member who has not added a case sees none of its hearings on the Calendar page, in
  the `.ics` file and the feed, and gets no reminder; after *Add to my calendar* they do; leaving the case drops it.
- **Where it is referenced:** [api.md §2.5.1](api.md#251-hearing-diary-and-calendar-india-profile),
  [data-model.md](data-model.md) (`case_members.in_calendar`, migration `0010`, the audit actions),
  [workflows.md §2.2.1](workflows.md#221-keep-the-hearing-diary-india-profile), [security.md](security.md) (the hearing
  diary controls, the authorization matrix, known gap 29), [translations.md](translations.md),
  [testing.md §13](testing.md#13-gaps-and-next-steps), [screenshots.md](screenshots.md), [../README.md](../README.md).

### FU-49: Name the journey count of the CI workflow after journey 51

- **Status:** Done (2026-11-16, pull request #72) at the product owner's "yes please fix." (the answer to "may I fix the
  journey count in .github/workflows/browser-journeys.yml in a small separate PR?"): the workflow's header and the
  name of its journeys step say 50 journeys and 52 tests, the header names journey 51's e-mail step next to journey
  38's (both skip without a mail catcher), and the timing history says when journey 51 joined. Checked with
  `grep -n -E "[0-9]+ (journeys|tests)" .github/workflows/browser-journeys.yml` (the new counts and the dated
  history only) and by the workflow's run on this pull request, which runs when the file changes.
- **Raised:** 2026-11-16, in the work on FU-45 (journey 51).
- **Area:** CI (`.github/workflows/browser-journeys.yml`).
- **Priority:** Low (wording only; the workflow runs every journey whatever it says).
- **Today:** since FU-45 the functional suite has 50 journeys and 52 tests, and every document says so, but the
  workflow's descriptions still say "49 journeys (51 tests)" and "Run the 49 journeys". A feature pull request must not
  change `.github/` (CLAUDE.md), so FU-45 left it.
- **Why it matters:** the Actions page and the workflow's input help show a count that is one short.
- **Proposal:** change the two texts in `browser-journeys.yml` in a pull request of its own (or with the next change
  to the workflow), and check that nothing else there counts journeys.
- **Size:** Small.
- **How to check it once done:** `grep -n "journeys" .github/workflows/browser-journeys.yml` names 50 journeys and 52
  tests, and the next run's summary agrees.
- **Where it is referenced:** this file only.

### FU-45: A browser journey and screenshots of the hearing diary and calendar

- **Status:** Done (2026-11-16, pull request #71). Journey 51 in `frontend/e2e/functional/india.spec.ts` (firm C's
  administrator on the seeded case DA/2026/0121, the clerk made a viewer for a while): the *Check on eCourts* links,
  a past hearing added with the date and time pickers and its outcome recorded with the next date, that date as the
  next hearing on the diary, the overview, the cases list and the *Calendar* page, both `.ics` downloads (file names,
  `BEGIN:VCALENDAR`, the UID), no edit actions for the clerk in Hindi and `403` from the API, and, with `E2E_CLI` and
  `E2E_MAIL_API`, the reminder e-mails read in Mailpit after the new CLI testing aid `queue-hearing-reminders` queued
  tomorrow's reminders at once. The Indian screenshot sets gained `14-hearings.png` (English, Marathi) and
  `15-calendar.png` (English, Hindi), captioned in [screenshots.md](screenshots.md). Checked on 2026-11-16 on a
  freshly seeded Docker stack of this branch (PostgreSQL 17, Tesseract, the demo provider, simulated AI vision, a
  Mailpit catcher, `E2E_CLI` and `E2E_MAIL_API` set): all 52 functional tests passed in 15.1 minutes, the five key
  screens matched their baselines, and the four screenshots were captured with `run-screenshots.js --only`.
- **Raised:** 2026-11-16, in the work on the hearing diary (see "Open").
- **Area:** the functional Playwright suite (`frontend/e2e/functional/`) and the Indian screenshot sets
  (`docs/images/screenshots-in/{en,hi,mr}/`).
- **Priority:** Medium.
- **Today:** the hearing diary, the court details, the *Next hearing* column and the *Calendar* page are covered by
  backend tests (`test_hearings_api.py`, `test_hearing_reminders.py`, `test_ics.py`, the seed contract) and Vitest
  (`HearingsTab.test.tsx`, `CalendarPage.test.tsx`, `CaseDetailPage.test.tsx`, `CasesPage.test.tsx`), not by a
  browser journey, and no screenshot shows them. The Indian demo firm's seed has the court details of two cases and
  five hearings around the seed day, so a stack shows them at once.
- **Why it matters:** a journey catches what jsdom cannot (the date and time pickers in real browsers, the month
  grid's layout, the `.ics` download), and the sales screenshots of the India profile do not show the feature yet.
- **Proposal:** a journey in `frontend/e2e/functional/india.spec.ts` (firm C): add a hearing, record its outcome with
  the next date, see it on the overview, in the cases list and in the calendar, download the `.ics`, and as a viewer
  find no edit actions; with `E2E_MAIL_API`, run the reminder pass and read the e-mail in Mailpit. Then re-capture
  the Indian sets with `npm run screenshots:in` (and `:hi`, `:mr`) with the *Hearings* tab and the *Calendar* page
  added to `screenshots-in.spec.ts`, and update the captions in `docs/screenshots.md`.
- **Size:** Medium.
- **How to check it once done:** the journey passes in *Browser journeys* (`gh workflow run browser-journeys.yml`),
  and the new screenshots are in the three Indian sets.
- **Where it is referenced:** [testing.md §13](testing.md#13-not-yet-tested-or-measured).

### FU-48: A private calendar subscription link that stays up to date

- **Status:** Done (2026-11-16, pull request #71), at the product owner's request "also do the follow-ups FU-45 to
  FU-48", which replaces the earlier "No subscription link" of the hearing-diary decision. Migration `0009` adds to
  `users` the hash of a secret feed token (unique), its creation time and its last use. `POST /api/hearings/feed`
  creates or replaces the link and shows it once, `GET` says whether one exists, `DELETE` revokes it; the public
  `GET /api/calendar/{token}.ics` needs no session, finds the user by the token's SHA-256 (constant-time compare),
  sets the tenant and serves that user's upcoming hearings of their member cases, with `Cache-Control: private,
  no-store`, rate-limited per IP, and the same 404 for an unknown or revoked token, an inactive user or a firm without
  the India profile. The token is kept out of the API and Caddy logs. A password change, an administrator's *Sign out
  sessions* and deactivation revoke the link too; creation and revocation are audited `hearing.feed_created` and
  `hearing.feed_revoked`. The *Calendar* page has a card to create, copy, replace and revoke the link, with a warning
  that anyone with the link sees the hearings' case titles ([security.md](security.md), known gap 29). An independent
  security review of the feed is still advised before production use. Checked with the new tests of the feed (token
  hash only, revocation, another firm, rate limit, the RLS test as the application role), `test_migrations.py` for
  `0009`, and `CalendarPage.test.tsx`; no real calendar app has subscribed yet. Since
  [FU-50](#fu-50-each-user-keeps-their-own-calendar-of-hearings) (the same day) the feed holds the cases in the user's
  own calendar instead of every member case.
- **Raised:** 2026-11-16, in the work on the hearing diary (see "Open").
- **Area:** the calendar (`GET /api/hearings/upcoming.ics`).
- **Priority:** Low.
- **Today:** *Add to my calendar* downloads an `.ics` file of one hearing or of every upcoming hearing (the owner chose
  this over a live feed on 2026-11-16). A hearing added or moved later reaches Google Calendar or Outlook only when
  the user downloads and imports again (the stable `UID` lets some calendars update the event).
- **Why it matters:** a subscribed calendar follows every change by itself.
- **Proposal:** a per-user secret feed URL (`/api/calendar/<token>.ics`, the token stored only hashed, shown once,
  revocable and audited), served without a session cookie and rate-limited; a security review first, since the URL
  then carries the case titles to whoever holds it.
- **Size:** Medium.
- **How to check it once done:** backend tests of the token (hash only, revocation, another firm's token, rate limit)
  and a manual subscription in Google Calendar.
- **Where it is referenced:** this file only.

### FU-46: Let each user choose whether and when they get hearing reminders

- **Status:** Done (2026-11-16, pull request #71) for the switch itself; the "morning of the day" variant and a
  firm-level hour were not built then (no one had asked for them yet). The owner asked for both the same day; they were
  built as [FU-51](#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm). Migration `0008` adds
  `users.hearing_reminders` (not null, default on). `GET /api/auth/me` returns it (`null` in a Hungarian firm) and
  `PATCH /api/auth/me` sets it (422 `not_available` in a Hungarian firm); the reminder pass skips users who switched it
  off, and the job checks again before it sends. The e-mail ends with a line on how to switch it off, and *Account
  security* has a *Hearing reminders* card for users of India-profile firms, with a note when the installation sends no
  e-mail. Checked with new cases of `test_account.py`, `test_hearing_reminders.py`, `test_migrations.py` (offline SQL,
  SQLite round trip, PostgreSQL downgrade of `0008`) and `AccountSecurityPage.test.tsx`.
- **Raised:** 2026-11-16, in the work on the hearing diary (see "Open").
- **Area:** hearing reminders (`backend/verdictum/services/hearing_reminders.py`), account settings.
- **Priority:** Low.
- **Today:** every active member of an open case gets the reminder e-mail the evening before a hearing; the hour is
  one deployment setting (`VERDICTUM_HEARING_REMINDER_HOUR`, default 18 in the firm's timezone) and the reminders are
  switched on or off for the whole deployment (`VERDICTUM_HEARING_REMINDERS_ENABLED`). A member who does not want
  them (an assistant, a viewer added for reading) cannot turn them off.
- **Why it matters:** unwanted e-mails get filtered as spam, and then the wanted ones are missed too.
- **Proposal:** a user preference on *Account security* (or a profile page): reminders on or off, perhaps the
  morning of the day instead of the evening before; stored on `users` (a migration), read by `_queue_for_firm`.
  Optionally a firm-level hour in *Admin > Settings*.
- **Size:** Small to Medium.
- **How to check it once done:** backend tests that a user who switched them off gets no job, Vitest of the setting.
- **Where it is referenced:** this file only.

### FU-44: Mark the search words inside the opened passage

- **Status:** Done (2026-11-16, pull request #71). Search hits (of a case and across one's cases) open the viewer
  with `&q=`; `GET /api/documents/{id}/pages/{n}?q=` then adds to each chunk the page offsets of its matches
  (`match_ranges` in `services/search.py`, the search's own matching: stems, Snowball lexemes on PostgreSQL,
  Devanagari folding, accents), and the viewer marks them with `<mark>` on every page while `q` stays in the address;
  the opened passage stays highlighted and its screen-reader cue is unchanged. Without `q` the response is exactly as
  before; a blank `q` counts as none and one over 200 characters gives 422. Journey 03 checks the marks. Checked
  with the new `backend/tests/test_page_search_marks.py`, `test_documents_api.py` and the viewer's Vitest cases.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** search and the document viewer (`?chunk=…&from=search`; `GET /api/documents/{id}/pages/{n}`).
- **Priority:** Low.
- **Today:** a search hit shows its snippet with the matched words marked (`highlights` of `SearchHitOut`). Opening
  it highlights the whole passage on the page, which can be 20 lines, but not the words that matched, so the lawyer
  searches the passage again by eye.
- **Why it matters:** it saves a second search on every opened hit, most of all in long passages and in Devanagari
  text, where a stem match is not the typed word.
- **Proposal:** carry the query to the viewer (`&q=`) and mark its matches within the highlighted passage, with the
  ranges computed by the server with the same matching as the search (stems, Devanagari folding), not by a client
  string search.
- **Size:** Small to Medium.
- **How to check it once done:** backend tests of the ranges (Hungarian accents, Devanagari), Vitest cases of the
  marks, journey 03 (search) extended.
- **Where it is referenced:** this file only.

### FU-43: Readable line breaks of PDF text in the document viewer

- **Status:** Done (2026-11-16, pull request #71). The document viewer shows the text of PDF pages (read from the text
  layer, by OCR or by AI vision) as running text by default: a line break becomes a space unless the next line starts a
  numbered point or a list item, a line is blank, or the line is an all-capitals heading (`flowLineBreaks` in
  `features/documents/documentUtils.ts`). The replacement is one character for one, so the highlighted passage and the
  search marks keep their offsets, and the stored text, the quotes and their verification are untouched. A switch
  above the page turns the original lines back on, remembered on the device (`useFlowText.ts`, localStorage inside
  try/catch); Word pages are unchanged. Checked with new cases of `documentUtils.test.ts` (numbered points, headings,
  Hungarian and Devanagari lines) and `DocumentPage.test.tsx`.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** the document viewer (`frontend/src/features/documents/DocumentViewer.tsx`, `PageTextView`;
  `DocumentViewer.module.css`: `.page` 46rem wide, `.block` with `white-space: pre-wrap`).
- **Priority:** Low.
- **Today:** the viewer keeps every line break of a PDF's text layer, and lines longer than the reading column wrap,
  so most lines of a contract page read as a full line followed by a few words: on page 3 of
  `01_vallalkozasi_szerzodes.pdf`, "6.2. A késedelmi kötbér mértéke a nettó Vállalkozói Díj 0,5%-a minden késedelmes"
  / "naptári nap után," / "legfeljebb azonban a nettó Vállalkozói Díj 10%-a."
- **Why it matters:** the viewer is where lawyers check every cited passage; ragged text is slow to read.
- **Proposal:** a display-only "Flow text" choice (remembered on the device) that joins a line break unless the next
  line starts a numbered point, a heading or follows a blank line, or a wider column for PDF pages. The stored chunk
  text, quote verification, the highlighted passage and search offsets stay untouched.
- **Size:** Small.
- **How to check it once done:** Vitest cases of the joining rule (Hungarian and Devanagari lines, numbered points),
  the source-drawer and viewer journeys green, the viewer's visual baseline updated if it changes.
- **Where it is referenced:** this file only.

### FU-42: Keep the last owner of a case from being demoted or removed in the interface

- **Status:** Done (2026-11-16, pull request #71). In a case's *Members* tab (`MembersTab.tsx`) the only owner's role
  select offers *Editor* and *Viewer* disabled, with the hint "Make another member owner first." under it (its
  accessible description) and as the tooltip of the disabled *Remove*; the server's `409 last_owner` check is
  unchanged and still shown translated when the page is out of date. Journey 31 checks the disabled options, the hint
  and the disabled *Remove*, then sends the PATCH and DELETE through the API and expects `409 last_owner`. Checked
  with the new cases of `MembersTab.test.tsx` (one owner guarded, two owners free, a stale page shows the server's
  409); the two old cases that demoted or removed the only owner through the interface were replaced, since the
  interface now prevents it.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** *Members* tab of a case (`frontend/src/features/cases/`; the server's check in
  `backend/verdictum/services/cases.py`).
- **Priority:** Low.
- **Today:** the role select and *Remove* of a case's only owner are enabled. Choosing *Editor* for the sole owner
  calls the server, which refuses (`409 last_owner`, shown as "A case must have at least one owner."), and the tab
  shows the generic red box "An error occurred" with a reference ID, as for an unexpected failure.
- **Why it matters:** a rule the interface knows in advance reads as a system error.
- **Proposal:** disable the role select's lower roles and *Remove* for the last owner, with a short hint ("Make
  another member owner first"); keep the server check as it is.
- **Size:** Small.
- **How to check it once done:** a Vitest case of the members tab with one and with two owners; journey 31 (case
  team) still green.
- **Where it is referenced:** this file only.

### FU-41: Let an administrator change a user's e-mail address

- **Status:** Done (2026-11-16, pull request #71). `PATCH /api/admin/users/{id}` accepts `email` (alone or with the
  role and the active flag, applied together or not at all): normalised with the invitations' `Email` type and unique
  across all firms (`409 email_in_use`). A change ends the user's sessions (an administrator who changes their own
  address keeps the current one), is audited `user.email_changed` with the old and the new address, and, when SMTP is
  configured, queues one `email_change.notice` job per address (`services/email_change_notices.py`), each in the
  user's language; a failed e-mail fails only its job. *Change email address* is in a user's actions menu on the
  *Users* page, and the profile's hint is true now: lawyers and assistants read that their firm administrator can
  change their address, administrators that they can change addresses, their own included, under *Administration*
  › *Users* (this replaces the interim text of
  [OB-26](open-bugs.md#ob-26-the-profile-says-the-administrator-changes-e-mail-addresses-but-no-one-can)). Checked
  with the new `test_admin_user_email.py`, `test_admin_users.py`, `test_jobs.py`, `test_audit.py`, and the Vitest
  cases of the users and account security pages.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open"), with
  [OB-26](open-bugs.md#ob-26-the-profile-says-the-administrator-changes-e-mail-addresses-but-no-one-can).
- **Area:** *Users* (`frontend/src/features/admin/UsersPanel.tsx`, `UserActionModal.tsx`); `PATCH
  /api/admin/users/{id}` (`AdminUserUpdate`: `role` and `is_active` only).
- **Priority:** Low (Medium once a firm uses the product in earnest: addresses change).
- **Today:** no one can change an account's e-mail address in the application or with the CLI; since the fix of
  OB-26 the profile says so (an administrator can ask the operator of the installation).
- **Why it matters:** the e-mail is the sign-in name; a changed firm domain or name otherwise needs a database
  change by the operator or a second account without the first one's cases.
- **Proposal:** an action *Change e-mail address* for administrators: the new address normalised and unique across
  firms (`409 email_in_use`), the user's sessions signed out, an audit event with the old and new address
  (`user.email_changed`), and an e-mail to both addresses when e-mail is configured. Then OB-26's hint is true.
- **Size:** Small to Medium.
- **How to check it once done:** backend tests (admin only, another firm's user gives 404, a taken address, the
  sessions ended, the audit event), a Vitest case and a journey step that signs in with the new address.
- **Where it is referenced:**
  [OB-26](open-bugs.md#ob-26-the-profile-says-the-administrator-changes-e-mail-addresses-but-no-one-can).

### FU-40: Name the case, the document or draft and the user in the Jobs list

- **Status:** Done (2026-11-16, pull request #71). `AdminJob` (`GET /api/admin/jobs` and the retry response) carries
  the case title, the subject (`kind`, `id`, `label`, `deleted`: the document's file name, the draft's title or the
  analysis step) and the user who started the job, resolved in the administrator's firm only with a fixed number of
  queries per page (`job_views` in `services/admin/jobs.py`). The *Jobs* table links the case by its title, shows the
  subject under the job type and has a *Started by* column. Journey 27 checks the title link, the subject and the
  starter. Checked with new cases of `test_admin_jobs.py` (another firm's names never appear, a deleted subject) and
  `AdminJobsPage.test.tsx`.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** *Jobs* (`frontend/src/features/admin/JobsTable.tsx`; `AdminJob` in `backend/verdictum/schemas/admin.py`).
- **Priority:** Low.
- **Today:** each row shows the job type, status, attempts, times, an *Open case* link and the error code. A job
  carries only `case_id`: which document failed to process, which draft or analysis a job belongs to and who started
  it are not shown, so a failed *Document processing* job has to be matched by its time.
- **Why it matters:** an administrator who retries a failed job wants to know what it is before retrying it.
- **Proposal:** add the case title, the subject (document file name, draft title or analysis step) and the starting
  user to `AdminJob`, resolved in the firm's scope (a deleted subject shows as such); show them in the table instead
  of the bare *Open case* link.
- **Size:** Small.
- **How to check it once done:** backend tests (another firm's names never appear, a deleted document), a Vitest
  case, journey 27 (job monitor and retry) still green.
- **Where it is referenced:** this file only.

### FU-39: Sort the cases list and filter it by case type and stage

- **Status:** Done (2026-11-16, pull request #71). `GET /api/cases` takes `sort` (`updated`, `title`, `reference_no`,
  `client`, `case_type`, `stage`, and `next_hearing` in firms with the hearing diary), `order` (`asc`, `desc`; without
  it the last change is newest first and every other column ascending), `case_type` and `stage` (category keys);
  invalid values give 422, empty values sort last, ties fall back to the last change. Case type and stage sort by the
  firm's own category order. The *Cases* page has sortable headers (`aria-sort`) and *Case type* and *Procedural
  stage* filters next to the status filter, kept in the address like `status` and `q`; *Clear filters* resets the
  filters and keeps the sort. Checked with the new `backend/tests/test_cases_list_sort.py`, `test_cases_api.py` and
  new cases of `CasesPage.test.tsx`.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** *Cases* (`frontend/src/pages/CasesPage.tsx`; `list_cases` in `backend/verdictum/services/cases.py`).
- **Priority:** Low (matters once a lawyer has many cases).
- **Today:** the list is ordered by last change (`updated_at` descending) and filters by status and a text search;
  the column headers (title, number, client, type, stage, role, documents, last updated) cannot be clicked, and
  there is no filter by case type, procedural stage or "my role". Pages hold 25 cases.
- **Why it matters:** with dozens of matters, finding "all my employment cases at first instance" needs filters.
- **Proposal:** sortable headers (`aria-sort`), and filters for case type and stage from the firm's taxonomy, kept
  in the address like `status` and `q`; `sort`, `case_type` and `stage` parameters of `GET /api/cases`.
- **Size:** Small.
- **How to check it once done:** backend tests of the parameters (and of a deactivated taxonomy item), Vitest cases
  for the headers and filters, the visual baseline of the list if it is one of the key screens.
- **Where it is referenced:** this file only.

### FU-38: Copy a template

- **Status:** Done (2026-11-16, pull request #71). `POST /api/templates/{id}/copy` (administrators, like other
  template writes) with an optional `{name}` creates version 1 of a copy with the same description, filters, language,
  starter flag and sections, INACTIVE so that it is not offered in the draft picker until the administrator activates
  it; audited `template.created` with the source template and version. *Copy template* on the template page (disabled
  while the form has unsaved changes) names the copy with the interface language's suffix, opens it and says so.
  Checked with new cases of `test_templates_api.py` (permissions, another firm's template 404, independence of the
  copy) and of the template page and API tests in Vitest.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** templates (`backend/verdictum/api/templates.py`, `frontend/src/pages/TemplateEditorPage.tsx`).
- **Priority:** Low.
- **Today:** a template can be created, edited (each save is a new version), deactivated and, while no draft uses
  it, deleted. A variant (another court, a shorter payment demand) means a new template from scratch: up to 20
  sections with instructions of up to 4,000 characters each.
- **Why it matters:** firms keep families of similar templates; copying one is the usual way to start a variant.
- **Proposal:** *Copy template* on the template page (`POST /api/templates/{id}/copy` or a prefilled *New template*
  form): the same sections, filters and language, the name with "(copy)", version 1, inactive until saved;
  audited like a new template.
- **Size:** Small.
- **How to check it once done:** backend tests (admin only, another firm's template gives 404, the copy is
  independent of the original), a Vitest case and a journey step.
- **Where it is referenced:** this file only.

### FU-37: Export AI usage and costs per case as CSV

- **Status:** Done (2026-11-16, pull request #71). `GET /api/admin/usage/export.csv` (administrators only) takes the
  period parameters of `GET /api/admin/usage` and writes one row per AI call, oldest first: time (UTC), case id,
  number and title, client, user name and e-mail, purpose and feature, model, batch yes or no, status, the token
  counts and `cost_usd` (US$, six decimals). It reuses the audit export's machinery (UTF-8 with BOM, CRLF, the formula
  guard, keyset batches, the 100,000-row cap with `X-Total-Count` and `X-Export-Truncated`), has its own rate limit
  (30 an hour per user) and is audited `usage.exported` with the period and the row count (new target type
  `ai_usage`, filter prefix `usage.`). *Export CSV* sits in the usage page's period row (a shared `CsvExportLink`
  now builds both export links). No per-case summary rows. Checked with the new `test_admin_usage_export.py`,
  `test_admin_access.py` and the Vitest cases of the usage and audit pages.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** *Usage and costs* (`GET /api/admin/usage`, `frontend/src/pages/AdminUsagePage.tsx`).
- **Priority:** Medium (firms that pass AI costs on to clients need it).
- **Today:** the page shows the totals, the day chart, the costs by purpose, user and case (the 100 most expensive
  cases) and the last 50 calls; the only CSV export of the admin console is the audit log's
  (`GET /api/admin/audit/export.csv`). An administrator who bills AI costs per matter copies the numbers by hand.
- **Why it matters:** law firms bill per matter; AI costs per case and month are a billing line.
- **Proposal:** `GET /api/admin/usage/export.csv?from=&to=` (the period picker's range), one row per AI call with the
  day, case number and title, client, user, feature, model, batch or not, tokens and `cost_usd`, amounts in US$ as
  everywhere in exports; optionally a summary per case. UTF-8 with BOM like the audit export, the same rate limit,
  and an audit event for the export. An *Export CSV* link on the page, as on the audit log.
- **Size:** Small.
- **How to check it once done:** backend tests (admin only, another firm's rows absent, a deleted case, US$
  amounts), a Vitest case for the link.
- **Where it is referenced:** this file only.

### FU-36: Leave possible duplicates out of the AI context

- **Status:** Done (2026-11-16, pull request #71). `select_passages` (`backend/verdictum/ai/context.py`) skips a
  ready document with the warning `duplicate_document` while its original (the oldest ready document of the case with
  the same SHA-256) is still in the case, and takes the copy in again once the original is deleted. The number left
  out is recorded as `excluded_duplicates` in the passage selection (`context_info` of analysis runs, the draft's
  context, the answer's), and the analysis review banner, the draft editor and the answer say how many duplicates were
  left out. Analysis, questions, drafts and batch drafts all select through it. The Hungarian demo outputs did not
  change (the sample case has no duplicate). Checked with four new tests in `test_ai_context.py` (left out while the
  original is there, counted again after its deletion, only a marked copy of a ready document of the same case, a
  recorded selection keeps its count), a new test in `test_analysis_api.py`, `test_drafts_lifecycle.py`, and new cases
  of `AnalysisTab.test.tsx`, `normalize.test.ts` and `QAExchangeView.test.tsx`.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** AI passage selection (`backend/verdictum/ai/context.py`, `_load_candidates` and `select_passages`);
  the documents table.
- **Priority:** Medium (cost; nothing is wrong today).
- **Today:** an upload whose SHA-256 matches a document of the same case is kept and marked *Possible duplicate*
  (`duplicate_document`, `services/ingestion/pipeline.py`), but `_load_candidates` takes every chunk of every ready
  document, so the duplicate's passages go to the model with every analysis, question and draft. On the scan's test
  case (one PDF of 2 pages uploaded twice and a scan) the facts analysis reported "The analysis took all 12 document
  passages of the case into account": the copy's passages were among them.
- **Why it matters:** with Claude each duplicate is paid for again on every call and takes room from the passage
  budget (`VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`) in large cases, and the model may cite the copy instead of the
  original.
- **Proposal:** skip documents with the warning `duplicate_document` whose original is still in the case (the
  original is the oldest document with that hash), say so in the run's context line ("1 duplicate left out"), and
  take the copy in again when the original is deleted. A per-document "Leave out of AI work" switch for case owners
  and editors is a possible second step.
- **Size:** Small (Medium with the switch).
- **How to check it once done:** tests of `select_passages` (duplicate skipped, taken in after the original's
  deletion), the Hungarian demo golden outputs unchanged (the sample case has no duplicate).
- **Where it is referenced:** this file only.

### FU-35: Search the documents of all one's cases at once

- **Status:** Done (2026-11-16, pull request #71). `GET /api/search?q=` searches the documents of every case the
  caller is a member of (administrators too: only their member cases, as document access works), in any case status,
  with the firm filter and the memberships in the query and Row-Level Security underneath (`services/search.py`). It
  runs the per-case search statements, so each chunk matches and ranks as in its own case, and returns the best hits
  overall with their case's id, title, number and status, plus the words left out as too common. The per-case
  statements and their goldens did not change. The *Cases* page has a card *Search the documents of your cases*
  (`features/documents/SearchAllCases.tsx`) that groups the hits by case, each opening the viewer as a case search
  hit does; the case-list search box is unchanged. Checked with the 11 tests of the new
  `backend/tests/test_search_all.py`, the new PostgreSQL test
  `test_search_across_cases_under_rls_finds_the_member_cases_of_the_tenant_only` of `test_postgres_rls.py`,
  `test_search_service.py` (goldens unchanged) and two new cases of `pages/__tests__/CasesPage.test.tsx`.
- **Raised:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** search (`backend/verdictum/services/search.py`, `GET /api/cases/{id}/search`); a new page or a search box
  in the header.
- **Priority:** Medium.
- **Today:** the full-text search works inside one case only (*Documents* › *Search the documents*). The search box
  of *Cases* matches the case title, number, client and opposing party (`list_cases` in
  `backend/verdictum/services/cases.py`), not document text. A lawyer looking for a clause, a name or an invoice
  number across matters opens each case and searches again.
- **Why it matters:** "where did we see this counterparty or clause before?" is a daily question in a firm.
- **Proposal:** `GET /api/search?q=` over the documents of the cases the user is a member of (an administrator's
  non-member cases stay out, as their documents do today), both tenant layers (firm filter and case membership in
  the query, RLS underneath); hits grouped by case with the snippet, the document, the location and a link that
  opens the viewer as a case hit does. Each chunk keeps the search configuration of its language. The per-case
  statements and results stay as recorded (`GOLDEN_HU_SQL`, `search_without_devanagari_digits.json`).
- **Size:** Medium.
- **How to check it once done:** backend tests (membership, another firm, a viewer, mixed Hungarian, English and
  Devanagari cases, the per-case golden statements unchanged), a frontend test of the result list, and a journey.
- **Where it is referenced:** this file only.

### FU-34: Export an analysis and the questions and answers to Word

- **Status:** Done (2026-11-16, pull request #71). `GET /api/analyses/{id}/export.docx` exports one succeeded
  analysis run (facts, legal issues or evidence) and `GET /api/cases/{id}/qa/export.docx` all questions and answers
  of a case, oldest first, built by the new `backend/verdictum/services/docx_export_results.py` on the plain-run
  helpers of `docx_export.py`: the title block, the "must be reviewed by a lawyer" notice, the model and prompt
  version, every section with each statement's sources ("file · location") and support status, sources of a deleted
  document marked, and the answers' numbered sources. Headings follow the language the content was written in
  (Hungarian profile Hungarian, India profile the case's language, English otherwise). Any case member may export
  (viewer and up); a non-member administrator and another firm get 404, a run that did not succeed is refused, and the
  exports are audited `analysis.exported` and `qa.exported`. The interface has *Export to Word* in an analysis run's
  footer (at the bottom of a result) and on the *Questions and answers* tab, and *Copy* per answer (the text with its
  numbered sources). Checked with the 35 tests of the new `backend/tests/test_docx_export_results.py` (content per
  step, untrusted text, languages including Hindi and Marathi, file names, the permission matrix, audit, a demo run
  end to end) and the new cases of `RunFooter.test.tsx`, `QATab.test.tsx`, `citations.test.ts` and
  `AdminAuditPage.test.tsx`.
- **Raised:** 2026-11-16, in a scan of the interface by hand on the Docker stack (see "Open").
- **Area:** the *Analysis* and *Questions and answers* tabs; Word export.
- **Priority:** Medium (lawyers notice it in the first week).
- **Today:** only a draft version can be exported (`GET /api/drafts/{id}/versions/{n}/export.docx`,
  `backend/verdictum/services/docx_export.py`, audited `draft.exported`). The results of the guided analysis (case
  summary, parties, chronology, amounts, assertions, document overview, open questions, legal issues, evidence and
  gaps) and the answers of *Questions and answers* exist only on screen: no export and no copy button
  (`frontend/src/features/analysis/`, `frontend/src/features/qa/QAExchangeView.tsx`). Copying from the page loses the
  sources and the support marks.
- **Why it matters:** the analysis is the main working result before a draft. Lawyers keep it in the case file,
  discuss it with a partner and build a client memo on it, which today means retyping it.
- **Proposal:** `GET /api/analyses/{id}/export.docx`: one run with its sections, each statement with its sources
  ("file · location") and support status, plus the model, prompt version, date and the "AI-generated content must be
  reviewed by a lawyer" notice; an *Export to Word* button next to the run's footer (`RunFooter.tsx`). For Q&A, a
  *Copy* button per answer that copies the text with its numbered sources (`CopyTextButton`), and optionally an
  export of the case's exchanges. Reuse `docx_export.py` (plain runs, nothing evaluated as a template; security.md
  LLM05), audit `analysis.exported`, allowed to every case member who can read the analysis.
- **Size:** Medium.
- **How to check it once done:** backend tests (the permission matrix, another firm's run gives 404, a run whose
  source document was deleted, Hungarian and Devanagari text), Vitest cases for the buttons, and a journey that
  downloads the file.
- **Where it is referenced:** this file only.

### FU-33: Linux baselines of the key screens and a CI run

- **Status:** Done (2026-11-13, pull request #66), at the product owner's request of 2026-11-13 ("implement FU-33 as
  well.", [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#follow-up-fu-33-2026-11-13)).
  - **The workflow** `.github/workflows/browser-journeys.yml` compares the five key screens of the `visual` project
    with their Linux baselines (`npm run e2e:visual`) before the journeys, on the freshly seeded stack (the journeys
    change firm settings and users for a while), in the weekly run, a run by hand and a pull request that changes the
    workflow; the journeys then run also when a screen differs, and either failing fails the run. The screens write
    to folders of their own, `test-results-visual/` and the report `playwright-report-visual/`, both in the artifact
    `browser-journeys-report` on a failure (each Playwright run empties its output folder and rewrites its report).
  - **What a run by hand runs** (the input `run`): `journeys-and-screenshots` (the default, as the weekly run),
    `screenshots-only`, or `update-linux-baselines`, which writes them with `npm run e2e:visual:update` instead of
    comparing, skips the journeys, uploads all five `*-linux.png` as the artifact `visual-baselines-linux` (5 days)
    and prints in its summary the `gh run download` command that takes them over.
  - **The runner image is pinned:** `runs-on: ubuntu-26.04` instead of `ubuntu-latest` (which pointed at it), because
    the Linux baselines belong to that image's fonts and libraries; another image needs new baselines. The header of
    the workflow now says 49 journeys (51 tests) and names journey 15's `expire-lock` step and why journeys 38 and 50
    skip there.
  - **The Linux baselines:** `frontend/e2e/visual/key-screens.spec.ts-snapshots/*-linux.png`, written by the run by
    hand `update-linux-baselines` (run 43366524392: `ubuntu-26.04`, the Chromium of Playwright 1.64.1, the Docker
    Compose stack with PostgreSQL 17) and looked at before they were committed (the fonts, the masks over the dates,
    the greeting and the version picker, the person icon of OB-16). The `win32` set is unchanged.
  - Also: `.gitignore` (the two new folders), the comments of `frontend/playwright.config.ts` and
    `frontend/e2e/visual/key-screens.spec.ts`, and the documents listed below.

  How it was checked, on GitHub Actions:
  - the run by hand `update-linux-baselines` passed in 3 min 20 s (the five screens in 14.2 seconds);
  - a run by hand `journeys-and-screenshots` on the branch with the new baselines, on another runner and a freshly
    seeded stack: the five screens passed (21.1 seconds), then the 51 journey tests (49 journeys; all passed, no
    retry); the whole run took 18 min 56 s;
  - a run by hand `screenshots-only` on a throwaway branch with the brand navy one shade lighter (`primaryShade`
    light 6 instead of 7 in `frontend/src/theme.ts`) failed as intended: the sign-in page by 15,150 pixels, the
    dashboard by 4,663, the source drawer by 580 (the logo under the drawer's overlay) and the draft editor by 6,843,
    each on both attempts (CI retries once); the dark sign-in page passed (its shade was not changed), and the
    journeys did not run. The artifact `browser-journeys-report` held each screen's expected, actual and diff image
    and the HTML report; the throwaway branch and the artifact were deleted afterwards. Its first attempt stopped
    before any test at a Docker Hub error (`502 Bad Gateway` while resolving `docker/dockerfile:1` for the web
    image) and passed that step when rerun.
- **Raised:** 2026-11-12, in the work on FU-26 (pull request #65), which changed nothing in `.github/`.
- **Area:** browser tests (`frontend/e2e/visual/`); the CI workflow *Browser journeys*.
- **Priority:** Low.
- **Before:** the Playwright project `visual` compared five key screens with baselines
  ([FU-26](#fu-26-compare-a-few-key-screens-with-screenshot-baselines)), but only the Windows baselines (`*-win32.png`)
  existed, and only a run by hand on a Windows machine checked them. A baseline belongs to one operating system and
  browser build, so the Linux runner of *Browser journeys* had nothing to compare with, and the workflow did not run
  the project.
- **Why it matters:** a layout or theme change was caught only when someone ran `npm run e2e:visual` on Windows
  before merging; the weekly run catches it too now.
- **Proposal:** make the Linux baselines on the runner: a run by hand of the workflow with a step that runs `npx
  playwright test --project=visual --update-snapshots` against its stack and uploads
  `frontend/e2e/visual/key-screens.spec.ts-snapshots/*-linux.png` as an artifact, reviewed and committed; then a step
  in `.github/workflows/browser-journeys.yml` that runs `npm run e2e:visual` after the journeys (about a minute) and
  keeps the diff images with the report. Update both sets together whenever a covered screen changes on purpose. (The
  step runs before the journeys instead, on the stack as seeded.)
- **Size:** Small.
- **How to check it once done:** the weekly run passes with the Linux baselines, and a deliberate CSS change on a
  branch fails its run by hand with a diff image in the artifact.
- **Where it is referenced:** [testing.md §1, §6.2, §9, §10 and
  §13](testing.md#62-screenshot-baselines-of-key-screens-playwright-visual),
  [frontend/e2e/README.md](../frontend/e2e/README.md#screenshot-baselines-visual) (the projects, the files, the CI
  section, the defaults and the section on the baselines), [frontend/README.md](../frontend/README.md),
  [development.md](development.md) (§8.4, §14 and §16),
  [ADR 0018](adr/0018-functional-end-to-end-tests-with-playwright.md), [architecture.md](architecture.md) (§12, the
  risk of the browser tests),
  [requirements-traceability.md](requirements-traceability.md) (NF-14 and §10), [third-party.md](third-party.md),
  [docs/README.md](README.md), [vision.md](vision.md) (§12), [workflows.md](workflows.md) (§8), `README.md` (the test
  table, the functional journeys and the roadmap), `CLAUDE.md`, `frontend/playwright.config.ts`, the header of
  `.github/workflows/browser-journeys.yml` and FU-26.

### FU-26: Compare a few key screens with screenshot baselines

- **Status:** Done (2026-11-12, pull request #65), at the product owner's request of 2026-11-12 ("start with FU-25 to
  FU 32 all in single PR but with multiple commits (1 commit for each FU)",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#open-bugs-ob-16-to-ob-20-and-follow-ups-fu-25-to-fu-32-2026-11-12)).
  - **A project of its own:** `visual` in `frontend/playwright.config.ts`, Chromium, `default: false`, so neither `npm
    run e2e` nor the weekly CI run starts it; its spec `frontend/e2e/visual/key-screens.spec.ts` is outside
    `functional/`, and the `screenshots` project ignores `visual/`. Its `snapshotPathTemplate` keeps the baselines next
    to the spec (`frontend/e2e/visual/key-screens.spec.ts-snapshots/<name>-<platform>.png`, never `docs/images/`). New
    npm scripts: `e2e:visual` and `e2e:visual:update` (`--update-snapshots`).
  - **Five screens:** the sign-in page and, because it costs a few lines and checks the dark theme's colours, the
    same in the dark scheme; the dashboard of a fresh firm A lawyer named `Visual Baseline`, an editor of one case the
    test makes (*Minta Kft. kontra Példa Zrt.*, `VB/2026/0001`), which firm A's admin deletes at the end, also after a
    failure or a timeout (`deferCleanup`), and the lawyer deactivated; the source drawer of the sample case's facts step
    and the draft editor of its Keresetlevél (v3), seeded and only read. The viewport, 1440×900, of each.
  - **The same image on every run and seed:** the project fixes English (the spec reuses `functional/support.ts`,
    which refuses another `E2E_LANG` or `E2E_FIRM`), the viewport and `deviceScaleFactor` 1, the locale en-GB (also
    `--lang`), the time zone Europe/Budapest, the light scheme and reduced motion, with animations disabled and the
    caret hidden; every shot waits for `settle()` of `e2e/support/app.ts` (fonts and images loaded, no spinner,
    skeleton, toast, tooltip or scrolling). Masked: every date and time the English interface writes (`DATE_TIME`), the
    draft editor's version picker and the dashboard's greeting of the time of day. The tolerance is two named constants
    of the config, `VISUAL_MAX_DIFF_PIXEL_RATIO = 0.00002` (about 26 pixels of a shot) and `VISUAL_THRESHOLD = 0.1`:
    a missing 18 px icon differs by 74 pixels, which 0.1 % (about 1,300 pixels) would let pass, and at Playwright's
    default threshold of 0.2 the brand navy's buttons one shade lighter passed.
  - **Baselines:** the `win32` set is committed, made on Windows 10 with the Chromium of Playwright 1.64.1 against the
    development stack. Linux baselines for the CI runner were not made (CI is `.github/`, out of scope here): how to
    make them, and that a baseline belongs to one operating system and browser build, is in
    [frontend/e2e/README.md](../frontend/e2e/README.md#screenshot-baselines-visual); the CI run is
    [FU-33](#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run), done on 2026-11-13 (pull request #66).

  How it was checked: on the development stack (SQLite, the demo provider, no Tesseract) the five tests passed twice
  in a row unchanged (27 and 29 seconds), twice more after a fresh reseed of the database, each test alone, and
  twice more with the final tolerance; with the pixel ratio at 0 three runs differed by no pixel at a threshold of
  0.1, and one run by 4 pixels at a threshold of 0 (the corners of the focused e-mail field of the dark sign-in
  page). A deliberate CSS change, the theme's light primary shade 6 instead of 7 (`frontend/src/theme.ts`), failed
  the sign-in page, the dashboard and the draft editor with an expected, an actual and a diff image each (15,124,
  4,627 and 6,561 pixels), shown in the line reporter's output and in the HTML report; a quote highlight 3 pixels
  wider (`padding` in `frontend/src/styles/global.css`) failed the source drawer (3,136 pixels), and a missing icon
  on a dashboard tile (`frontend/src/pages/DashboardPage.tsx`) failed the dashboard with the final tolerance (74
  pixels); one more word in the dashboard case's title differed by 419 pixels and passed the first tolerance of
  0.1 %, which is why it was lowered. Each change was reverted exactly (`git diff` shows nothing of them) and the runs
  passed again.
  A failed dashboard test still deleted its case and deactivated its lawyer (the file's `afterEach`; checked in the
  stack's database). `tsc -b` and ESLint clean; the `functional` and `screenshots` projects list the same tests as
  before, and a plain `playwright test --list` none of `visual`.
- **Raised:** 2026-11-05, in the work on FU-23 (the item *visual comparison of key screens* of its proposal, left
  out).
- **Area:** browser tests (`frontend/e2e/`).
- **Priority:** Low.
- **Before:** the journeys checked roles, names, texts and the server's answers, and the accessibility journeys
  contrast through axe-core, but nothing compared how a screen looks: a broken layout that keeps every label and role
  (an overlapping panel, a missing icon, a theme colour gone wrong) passed. The screenshot specs write `docs/images/`
  and compare nothing.
- **Why it matters:** the published screenshots and the client demos depend on the layout, and a theme or CSS change
  can break it without failing any test.
- **Proposal:** `toHaveScreenshot()` baselines of a few stable screens (the sign-in page, the dashboard, the source
  drawer, the draft editor), with dates, names and counts masked (`mask`) and animations off, kept next to the specs
  (never in `docs/images/`), in a project of their own with `default: false` so that a plain run never needs them.
  Baselines differ per operating system and browser build, so they belong to the machine or the CI runner that checks
  them (for example the Linux runner of *Browser journeys*, updated with `--update-snapshots` in a run by hand).
- **Size:** Small to Medium.
- **How to check it once done:** a deliberate CSS change fails the comparison with a diff image in the report; an
  unchanged run passes twice in a row.
- **Where it is referenced:** [testing.md §13](testing.md#13-gaps-and-next-steps); since it was done also [testing.md
  §1, §6.1, §6.2 and §9](testing.md#62-screenshot-baselines-of-key-screens-playwright-visual),
  [frontend/e2e/README.md](../frontend/e2e/README.md#screenshot-baselines-visual) (the projects, the files, the
  commands, the artifacts, the defaults and the section on the baselines), `frontend/playwright.config.ts` (its
  header), [frontend/README.md](../frontend/README.md), [development.md](development.md) (§8.4, §14 and §16),
  [ADR 0018](adr/0018-functional-end-to-end-tests-with-playwright.md),
  [requirements-traceability.md](requirements-traceability.md) (NF-14 and §10), [third-party.md](third-party.md),
  [docs/README.md](README.md), [vision.md](vision.md), [workflows.md](workflows.md),
  [architecture.md](architecture.md) (the risk of the browser tests), `README.md`, `CLAUDE.md` and FU-33.

### FU-30: The firm's AI vision switch on a test stack

- **Status:** Done (2026-11-12, pull request #65), at the product owner's request of 2026-11-12 ("start with FU-25 to
  FU 32 all in single PR but with multiple commits (1 commit for each FU)",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#open-bugs-ob-16-to-ob-20-and-follow-ups-fu-25-to-fu-32-2026-11-12)).
  - **Simulated vision in the demo provider:** `DemoProvider.transcribe_page_image` returns a fixed page text per
    content language from the new `backend/verdictum/ai/demo/vision_texts.json` (`ai/demo/vision.py`, schema-checked:
    one non-empty text for each of `hu`, `en`, `hi`, `mr`), whatever the image shows, with a usage of zero tokens. Each
    text says it is a simulated AI transcription, not the page's text, and its first line is marked `[DEMO]`,
    `[DEMÓ]` or `[डेमो]`; Hindi ends its sentences with the danda, Marathi, Hungarian and English with the full stop,
    and each is detected as its own language (no `language_mismatch`). The log line `ai.demo.vision_ocr_simulated`
    names only the image size and the language. The Hungarian prompts, sample files, demo fixtures and golden
    snapshots are unchanged.
  - **The same gates as the real provider:** `_vision_transcriber` in `services/ingestion/pipeline.py` lost its two demo
    exclusions (the `llm_provider == "demo"` check and the `provider.name == "demo"` early return), nothing else: vision
    still needs `VERDICTUM_OCR_VISION_FALLBACK=true`, the firm's `ocr_vision_fallback` and budget left (checked before
    every page; a budget of 0 skips it), and is tried only for a page whose text layer is too thin when Tesseract is
    missing, switched off, has no model for the language or failed, or reads below the language's threshold. The call
    is recorded like a real one: method `vision`, an `ocr.vision` usage row (provider `demo`, model `demo-offline`) at
    $0, so `_note_budget_thresholds` never fires a budget alert for it. `/api/meta` reports
    `ocr_vision_fallback` as the setting is (`api/users.py`), so the firm's switch is editable on a demo stack with the
    setting on. The default of `VERDICTUM_OCR_VISION_FALLBACK` stays `false`.
  - **Where the setting was already true with the demo provider:** nowhere that runs. `docker-compose.yml`,
    `.env.example` (and so the CI stack of *Browser journeys*, which copies it) and `config.py` default to `false`;
    `ci.yml` and the seed do not set it (the seed sets only the firms' own switches: on for the two Hungarian firms by
    their profile, off for firm C); in the tests only `test_meta_reports_the_vision_fallback` (`demo`, `true` gave
    `false`), `test_vision_is_never_used_in_demo_mode` and the two `test_vision_ocr_is_unavailable_in_demo_mode*` of
    `test_ai_demo.py` combined them, and they asserted the old behaviour; they were changed to the new one (the demo
    case now gives `true`, with `demo`, `false` added) and replaced by tests of the simulated reading. Behaviour
    changes only on a stack that sets the switch on with the demo provider: there the Hungarian demo firms' scans (their
    own switch is on), the seed's scanned invoice included when the seed runs with it, get the demo text where
    Tesseract is missing or not confident.
  - **The firm's own switch:** `firms.ocr_vision_fallback` defaults to the legal profile's value (`True` for `hu`,
    `False` for `in`; `models/tenancy.py`), not to the deployment switch, so with the setting on firm A's and firm B's
    scans go through the simulated vision and firm C's do not until its admin switches it on.
  - **Journeys:** new journey 50 (`india.spec.ts`, firm C's admin; firm C because the AI vision upload hints show only
    for Hindi and Marathi): with the setting off (`/api/meta`) it checks the read-only switch and its note and skips
    the rest with the annotation `vision`; otherwise it switches the firm's switch on in *Admin > Settings* (`PATCH
    {ocr_vision_fallback: true}`, one `settings.updated` entry `{from: false, to: true}`, `/api/auth/me` following),
    checks the Hindi and Marathi upload hints (re-read by AI vision; none for English), uploads `hi_clean.pdf` and
    `mr_degraded.pdf` of `samples/ocr-smoke/` and finds each page read with method `vision` and exactly the demo text,
    shown as *AI transcription* without a confidence badge, with `lang` and the OCR badge, and one `ocr.vision` call
    each at $0 among the usage report's recent calls of the case; switched off again (audited `{from: true, to:
    false}`) the hints say re-reading is off and `mr_clean.pdf` is not read by AI vision, with no new call. A scan that
    Tesseract reads at or above 83 is recorded as not sent to AI vision (no committed scan reads below the threshold:
    the Docker stack reads the proof pages at about 92). Firm C's switch is restored to the seed's `false` through
    `deferCleanup`, also after a timeout. Journeys 02 and 40 got a third branch, AI vision (method `vision`, the
    shared `expectVisionPage` and `demoVisionText` of `functional/support.ts`, which reads the backend's JSON file),
    taken only where `/api/meta` (and in 40 the firm's own switch from `/api/auth/me`) has it on; journey 40's upload
    hints now follow both switches instead of the deployment's alone, so they no longer assume firm C's switch.
    Journey 20 needed no change (it already read the deployment switch). The viewer note of OB-20 is unchanged: a
    page AI vision read has text, so neither *empty page* message shows.

  How it was checked: backend tests of the simulated reading and its gates, with the real `DemoProvider` (no test
  double): `test_ai_demo.py` (the text per language, deterministic whatever the image, marked, the sentence ends, its
  stored form unchanged by `normalize_text`, not a text of the Hungarian fixtures, $0, the log line without the text, an
  unknown language, a malformed file refused) and `test_ingestion_pipeline.py`
  (`test_the_demo_provider_simulates_vision_ocr_at_no_cost`: method `vision`, the Hungarian text, detected `hu`, an
  `ocr.vision` row of `demo-offline` at $0 and no budget alert at 95 % of the budget; the per-language test for
  `en`, `hi`, `mr` without `language_mismatch`; the gates: the deployment switch, the firm's switch, a used-up
  budget; the trigger: 59 goes to vision, 60 stays Tesseract), plus
  `test_users_api.py`; 108 tests of the three files passed on SQLite, and the vision tests of `test_ingestion_pipeline`
  and `test_users_api` (26) on PostgreSQL 17 (`deploy/scripts/test-pg.sh`); the golden, demo-fixture, prompt-hash and
  extraction tests passed unchanged; ruff, ruff format and mypy `--strict` clean. On a development stack (SQLite, the
  demo provider, no Tesseract) with `VERDICTUM_OCR_VISION_FALLBACK=true`, journey 50 passed twice in a row and alone
  (22 and 20 seconds), and failed while the demo provider returned the English text for every language
  (`language_mismatch` on the Hindi scan; reverted exactly); journeys 02, 03, 20, 26, 33, 34, 40 and 46 passed (02 and
  40 in the AI vision branch, 40 also with firm C's switch on); with the setting off journey 50 passed with only the
  read-only check, and 02, 20 and 40 passed in their earlier branches. `tsc -b` and ESLint clean.
- **Raised:** 2026-11-05, in the work on FU-23 (journey 20 checks only the read-only state).
- **Area:** browser tests; firm settings (`frontend/src/features/admin/FirmSettingsCard.tsx`); the demo provider.
- **Priority:** Low.
- **Before:** the firm's *AI vision for scans* switch could be changed only when the deployment switch was on, and
  `/api/meta` reported the deployment switch as off whenever the provider was the demo provider (`ocr_vision_fallback =
  settings.ocr_vision_fallback and settings.llm_provider != "demo"` in `backend/verdictum/api/users.py`), whatever
  `VERDICTUM_OCR_VISION_FALLBACK` said; ingestion never called vision with the demo provider either. So on every test
  stack the switch was read-only, and journey 20 checked that state, its note and, through the API, the profile
  switch's side effect on it.
- **Why it matters:** saving the switch, its audit entry (`settings.updated`) and the upload hints that follow it were
  tested only through the API and in components.
- **Proposal:** let the demo provider simulate vision OCR (a deterministic text for the proof scans, marked as demo
  output, at no cost) when `VERDICTUM_OCR_VISION_FALLBACK=true`, so that `/api/meta` may report it on with the demo
  provider; then a journey switches the firm's setting on and off (audited), uploads a low-confidence scan and finds
  its page read with method `vision`. Without such a simulation, a run by hand on a stack with the real provider is
  the only way, and it costs money (the owner's go-ahead first).
- **Size:** Medium.
- **How to check it once done:** on a test stack with the setting on, the switch is editable, its change is audited,
  and a page read by the simulated vision shows the vision badge; with the setting off nothing changes for the
  existing journeys.
- **Where it is referenced:** [testing.md §13](testing.md#13-gaps-and-next-steps); since it was done also [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright) and the security control table,
  [frontend/e2e/README.md](../frontend/e2e/README.md) (the stack, the scan journeys' branches, the journey tables, the
  data policy, the results and the defaults), [api.md](api.md) (`/api/meta`, `ocr_unavailable`),
  [deployment.md](deployment.md) (§5 and §8.1), [development.md](development.md) (§8.3 and §9),
  [ai-costs.md](ai-costs.md), [ai-pipeline.md](ai-pipeline.md), [security.md](security.md#vision-ocr-what-is-sent),
  [operations.md](operations.md), [data-model.md](data-model.md), [prompts.md](prompts.md),
  [building-blocks.md](building-blocks.md), [translations.md](translations.md), [ADR
  0007](adr/0007-tesseract-ocr-with-vision-fallback.md), [ADR 0012](adr/0012-offline-demo-provider.md), [ADR
  0018](adr/0018-functional-end-to-end-tests-with-playwright.md),
  [requirements-traceability.md](requirements-traceability.md) (FR-07, NF-14), the journey counts in `README.md`,
  `CLAUDE.md` and the other documents, `docker-compose.yml` and `.env.example`.

### FU-27: Check the batch-draft e-mail in a mail catcher

- **Status:** Done (2026-11-12, pull request #65), at the product owner's request of 2026-11-12 ("start with FU-25 to
  FU 32 all in single PR but with multiple commits (1 commit for each FU)",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#open-bugs-ob-16-to-ob-20-and-follow-ups-fu-25-to-fu-32-2026-11-12)).
  - **The catcher:** Mailpit 1.32.0 (of 2026-10-22, the newest release at least two weeks old), pinned by digest
    (`axllent/mailpit:v1.32.0@sha256:0790692be935ea4420d085694f7985b1f692ca6a8771ab0e0bd8ba75ac180498`), is the
    service `mailpit` of `docker-compose.yml` under the compose profile `mail`, so a plain `docker compose up` does not
    start it (only `--profile mail` does, or naming the service): its web page and API on `127.0.0.1` only (port
    `VERDICTUM_MAIL_CATCHER_PORT`, default 8025), its SMTP port 1025 on the compose network only (`egress`, the
    worker's), the shared hardening (read-only root, no capabilities) as the user `nobody` (65534; the image would run
    as root), its version check off. The stack sends to it with `VERDICTUM_SMTP_HOST=mailpit`,
    `VERDICTUM_SMTP_PORT=1025`, `VERDICTUM_SMTP_SECURITY=none` and a sender (commented lines in `.env.example`). A
    test aid, never for production ([deployment.md §5.10](deployment.md#510-outgoing-e-mail-smtp),
    [security.md](security.md#outgoing-e-mail)).
  - **Journey 38:** the draft is now started by a fresh firm A lawyer, an editor of the admin's case, so that its
    e-mail goes to an address of the run's own. With `E2E_MAIL_API` (the catcher's address;
    `frontend/e2e/functional/support-mail.ts`) a second fresh lawyer, who picked Hungarian on the invitation page,
    starts a second batch draft through the API, and a new step reads each lawyer's message (only messages to that
    address; it deletes only the ones it read): to that lawyer only, without a copy; plain text marked
    `Auto-Submitted: auto-generated`; the subject and the whole text exactly the backend's own in the lawyer's
    interface language (read from `TEXTS` of `services/draft_emails.py`, filled with the name, the firm, the draft's
    day and the link); the link the draft's page with ids only, which, followed in the lawyer's signed-in page, shows
    the draft's editor (in Hungarian for the second lawyer); none of the case's title and reference, the template's
    and the drafts' names, the document's file name and lines, or the drafts' paragraphs in it. Without the variable
    the step is skipped with the annotation `E2E_MAIL_API` (the CI stack has no catcher); with it, a stack that sends
    no e-mail (`email_enabled` false) fails at once, before the batch wait. The editor's line that says whether an
    e-mail will be sent follows `/api/meta` as before.

  How it was checked: on a development stack with one Mailpit container and the API sending to it
  (`VERDICTUM_SMTP_HOST=127.0.0.1`, port 1025, `none`), journey 38 passed twice in a row and alone with
  `E2E_MAIL_API=http://127.0.0.1:8025` (58 and 59 seconds), without the variable (the step skipped and annotated), and
  with e-mail off on the stack (the banner's "check back" line); journey 22, which also reads `email_enabled`, passed
  with e-mail on. With `compose_email` changed to write English whatever the recipient's language, the journey failed
  at the Hungarian lawyer's subject; the change was reverted exactly (`git diff` showed nothing), the API restarted,
  and the passes above came after. `docker compose --env-file .env.example config` passes with and without
  `--profile mail`; the compose service, started once on a throwaway compose project (`--profile mail up -d
  mailpit`), became healthy as `nobody` and kept a test message in its `/tmp`, and a dry run showed that naming the
  service starts it without the profile. The backend tests already cover the Hungarian e-mail of a Hungarian user
  (`test_a_ready_batch_draft_is_mailed_once_to_the_lawyer_who_started_it` and
  `test_the_email_is_written_in_the_recipients_language` in `backend/tests/test_draft_emails.py`). The places that
  still called the AI budget alert the only e-mail (`README.md`, [operations.md](operations.md),
  [workflows.md](workflows.md) §8, [third-party.md](third-party.md) §11, [security.md](security.md),
  [requirements-traceability.md](requirements-traceability.md) FR-32 and §10) now name the batch-draft e-mail too.
- **Raised:** 2026-11-05, in the work on FU-23 (journey 38 checks the batch draft but not its e-mail).
- **Area:** browser tests; outgoing e-mail (`backend/verdictum/services/draft_emails.py`, `services/mail.py`).
- **Priority:** Low.
- **Before:** journey 38 waited for a batch draft in demo mode and checked the editor's line that says whether an
  e-mail will be sent (`email_enabled` of `/api/meta`); the stacks of the journeys had no SMTP server, so no e-mail was
  sent and none was read. The e-mail code was tested only against a fake `smtplib` ([testing.md
  §13](testing.md#13-gaps-and-next-steps)). The AI budget alert e-mails need a charged usage row, which the demo
  provider never writes (it costs nothing), so they still cannot be reached from a browser without a paid call.
- **Why it matters:** the lawyer learns that a batch draft is ready only from that e-mail; its link, language and
  recipient were not checked end to end.
- **Proposal:** a mail catcher such as Mailpit as an optional service of the test stack (`VERDICTUM_SMTP_HOST`
  pointing at it, `VERDICTUM_SMTP_SECURITY=none`), and a step in journey 38 that reads the message through the
  catcher's API when its address is given (an `E2E_MAIL_API` variable, skipped with an annotation when unset, like
  `E2E_CLI`): the recipient is the lawyer who started the draft, the subject and text are in their interface language,
  the link opens the draft, and no document text is in the message.
- **Size:** Small.
- **How to check it once done:** the step passes against a stack with the catcher and is skipped with its annotation
  without it; a draft started by a Hungarian user gets a Hungarian e-mail.
- **Where it is referenced:** [testing.md §13](testing.md#13-gaps-and-next-steps); since it was done also [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright), [frontend/e2e/README.md](../frontend/e2e/README.md)
  (the mail catcher, the journey tables, the limits and the defaults), [deployment.md](deployment.md) (§1, §5.7 and
  §5.10), [development.md](development.md) (§8.3), [security.md](security.md#outgoing-e-mail),
  [third-party.md](third-party.md#9-container-images-and-system-packages), `docker-compose.yml` and `.env.example`.

### FU-32: AI output on a Hindi case

- **Status:** Done (2026-11-12, pull request #65), at the product owner's request of 2026-11-12 ("start with FU-25 to
  FU 32 all in single PR but with multiple commits (1 commit for each FU)",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#open-bugs-ob-16-to-ob-20-and-follow-ups-fu-25-to-fu-32-2026-11-12)).
  A new journey, 49 (`frontend/e2e/functional/india.spec.ts`, the next free number of the India, languages and
  platforms group), runs on a Hindi case: the seed has none (its Indian cases are English), so firm C's advocate
  makes one through the API (case type `cheque_dishonour`, stage `pre_litigation`, case language Hindi) with the
  Hindi receipt (the case's language) and the English notice and ledger of `samples/in/`, and adds the clerk as an
  editor. Then:
  - the clerk, in their Hindi interface, asks a Hindi question the receipt answers ("माल किस हालत में प्राप्त हुआ?",
    in what condition were the goods received?): the answer opens with the Hindi frame, its closing line is Hindi and
    ends with the danda (`।`), not a full stop; its citations include the receipt, every chip is verified, and the
    source drawer, in Hindi, shows the passage as verified;
  - the advocate, in their Marathi interface, asks a Hindi question no document answers ("मानसून के मौसम का
    पूर्वानुमान क्या है?"): the answer is exactly the Hindi "no answer", ending with the danda, without citations, and
    the Marathi one is nowhere on the page (the case language decides the answer's language, never the interface);
  - the clerk drafts from the Hindi s.138 legal notice, which the new-draft dialog offers with its Hindi language
    badge: the stored version has `output_language` `hi`, exactly the template's sections, each with a Hindi title
    and Hindi in every paragraph (English quotes stay English inside), the cheque number and the amount from the
    documents and no Hungarian marker, and the editor marks the paragraphs `lang="hi"` and nothing else.

  It makes 3 AI requests per run (the clerk's question and draft, the advocate's question) and 3 uploads of the
  advocate; the case is deleted at the end, also after a timeout (`deferCleanup`; `india.spec.ts` now has the
  `afterEach` that runs it). How it was checked: journey 49 passed on a development stack twice in a row and alone
  (26 and 36 seconds), and journeys 41 and 42 passed after the change (journey 41 shares the `ask` helper, which now
  takes the interface language). With the Hindi closing line of the demo provider (`ANSWER_TEXTS["hi"]` of
  `backend/verdictum/ai/demo/qa.py`) changed to end with a full stop, the journey failed at the question's danda
  check; with the Hindi "no answer" changed the same way, it failed at the unanswerable question; each change was
  reverted exactly (`git diff` showed nothing), the API restarted, and the two passes above came after.
- **Raised:** 2026-11-05, in the work on FU-23 (journey 41 drives a Marathi case only).
- **Area:** browser tests; the India profile.
- **Priority:** Low.
- **Before:** journey 41 checked a Q&A answer in Marathi (the Marathi frame, the full stop and no danda), the facts
  step's verified Devanagari quotes and a draft written in Marathi. No journey asked a question on a Hindi case or
  drafted from a Hindi starter template, where answers end with the danda (`।`). The demo analysis writes English prose
  whatever the case language (`backend/verdictum/ai/demo/analysis/heuristics_in.py`), so analysis prose cannot be
  checked for language (journey 49 does not run an analysis either).
- **Why it matters:** the Hindi and Marathi rules differ exactly where a regression would be silent (the sentence end,
  the "no answer" text, the output language of a draft).
- **Proposal:** a journey as firm C's clerk (Hindi interface) or advocate on a Hindi case: a Hindi question answered
  with the Hindi frame ending with `।` and verified citations, an unanswerable one with the Hindi "no answer", and a
  draft from the Hindi s.138 legal notice with `output_language` `hi` and `lang=hi` paragraphs. It costs up to 3 AI
  requests of that account per run.
- **Size:** Small.
- **How to check it once done:** the journey passes twice in a row and alone, and fails when the Hindi answer frame is
  changed to end with a full stop.
- **Where it is referenced:** [testing.md §13](testing.md#13-gaps-and-next-steps); since it was done also [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright), [frontend/e2e/README.md](../frontend/e2e/README.md)
  (the journey tables and the limits), [translations.md](translations.md) (the journey's Hindi questions) and every
  place that counts the journeys.

### FU-31: Upload refusals that need special files

- **Status:** Done (2026-11-12, pull request #65), at the product owner's request of 2026-11-12 ("start with FU-25 to
  FU 32 all in single PR but with multiple commits (1 commit for each FU)",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#open-bugs-ob-16-to-ob-20-and-follow-ups-fu-25-to-fu-32-2026-11-12)).
  Journey 34 (`frontend/e2e/functional/case-documents.spec.ts`) now uploads one selection of eleven files instead of
  seven. Four of them are made in the test by new helpers of `frontend/e2e/functional/support-g3.ts`, next to
  `docxWithMacros`:
  - a password-protected PDF (`passwordProtectedPdf`: one page whose text is encrypted with the standard security
    handler, RC4 with a 40-bit key; PDFium opens it only with the user password), refused with `pdf_encrypted`;
  - a PDF of blank pages, one more than the page limit (`blankPdf`), refused with `too_many_pages`;
  - a Word file with an added part of 4 MiB deflated to about 4 KB (`docxCompressionBomb`; `zipArchive` can now
    deflate a file), refused with `archive_suspicious`;
  - a Word file whose settings attach a template through an external relationship to an `https:` address under
    `.invalid` (`docxWithRemoteTemplate`), refused with `macro_not_allowed`.

  The journey checks each translated reason in the upload list, that 8 of the 11 files were sent, and the code and
  details of every refusal the server sent (`recordRefusals`): the reasons `content_mismatch`, `vba_project`,
  `compression_ratio` and `remote_template`, no details for `pdf_encrypted`, and `page_count` 501 against
  `max_pages` 500. Only the two accepted Word files reach the case. `/api/meta` does not expose
  `VERDICTUM_MAX_PAGES`, so the journey assumes its default, 500 (`STACK_MAX_PAGES` in the spec, listed under
  "Defaults you can change" in [frontend/e2e/README.md](../frontend/e2e/README.md#defaults-you-can-change)). On a
  stack with a higher limit the journey fails at that file with a message that names the constant; with a lower one
  it fails at the refusal's `max_pages`. The server's own size limit stays with the backend tests.

  How it was checked:
  - The four files were written out once and read by the backend's `validate_upload`: it refused each with the
    expected code and reason.
  - PDFium refused the PDF without a password (error 4) and opened it with the user password, and its page text read
    back.
  - The blank PDF has 501 pages and passes a limit of 501.
  - Journey 34 passed on a development stack twice in a row and alone (29 and 23 seconds).
  - With `STACK_MAX_PAGES` set to 499 for one run, the journey failed at the 500-page file with the constant's
    message.
- **Raised:** 2026-11-05, in the work on FU-23 (journey 34 covered the refusals that need no special file).
- **Area:** browser tests; upload validation (`backend/verdictum/services/ingestion/validate.py`).
- **Priority:** Low (the backend tests cover each refusal with files made in memory by
  `backend/tests/fixtures/ingestion/builders.py`).
- **Before:** journey 34 checked in a browser the refusals of a wrong type, a size over the limit (in the browser
  only), an empty file, a text file named `.pdf`, a Word file with macros and a `.docm`. It did not check a
  password-protected PDF (`pdf_encrypted`), a PDF with more pages than allowed (`too_many_pages`,
  `VERDICTUM_MAX_PAGES`, 500 by default), a compression bomb (`archive_suspicious`), a Word file with a remote
  template (`macro_not_allowed`), or the server's own size limit (it would upload 26 MB per run).
- **Why it matters:** each refusal has its own translated reason in the upload list, which only the component tests
  checked, against a mocked API.
- **Proposal:** make those files in the test (as `docxWithMacros` and `unreadableDocx` do: a small encrypted PDF, a
  PDF of blank pages one more than the stack's page limit, a DOCX whose parts inflate past the allowed ratio, a DOCX
  with an external `attachedTemplate`) and upload them in one selection in journey 34 or a new journey, checking each
  translated reason and that nothing reaches the case. The server's size limit can stay with the backend tests.
- **Size:** Small.
- **How to check it once done:** the journey shows each reason, and the case has no document of the refused files.
- **Where it is referenced:** [testing.md §13](testing.md#13-gaps-and-next-steps),
  [security.md](security.md#security-testing).

### FU-29: The second lockout and the 4-hour cap in a browser

- **Status:** Done (2026-11-12, pull request #65), at the product owner's request of 2026-11-12 ("start with FU-25 to
  FU 32 all in single PR but with multiple commits (1 commit for each FU)",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#open-bugs-ob-16-to-ob-20-and-follow-ups-fu-25-to-fu-32-2026-11-12)).
  A second test-only CLI command next to `expire-invitation`, `python -m verdictum.cli expire-lock --email <address>`
  (`backend/verdictum/cli.py`, [development.md §7.3](development.md#73-testing-aid-end-a-sign-in-lock)), lets the
  running sign-in lock of an account end now (`locked_until` set to now) and keeps `failed_login_count`, so the next
  wrong password locks for twice as long. It audits the new action `user.lock_expired` without an actor in the user's
  firm (`{failed_count, via: "cli"}`; the audit log labels it in all four languages) and exits 2, changing nothing,
  for an unknown or invalid address and for an account that is not locked. Like `expire-invitation` it works in every
  deployment, but for `expire-lock` that is the agent's default, taken by analogy with the owner's answer 19a for
  `expire-invitation` ([USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05)), and
  the product owner's answer is pending: it lets in no one an administrator's *Unlock sign-in* would not, and the count
  it keeps makes the next lock longer. Journey 15 now, with `E2E_CLI` (without it the step is skipped with the
  annotation `E2E_CLI`), ends each lock with the command and types one more wrong password, up to the failure count 10
  (`LAST_FAILED_COUNT` in `frontend/e2e/functional/accounts.spec.ts`): after the sixth the correct password gets "Please
  try again in 30 minutes.", after the tenth "Please try again in 4 hours." (the cap, not 8 hours; `WAIT_SHOWN_AT`); the
  locks in between are checked in their `auth.login.locked` entries (`lock_seconds` 900, doubling to 14,400 and staying
  there). *Admin > Users* shows no *Locked* badge after the first end, with the count kept, and the badge again before
  *Unlock sign-in*. The journeys' `retryAfterHint` (`support-g1.ts`) formats hours as the app does. With `E2E_CLI` the
  journey uses 13 failed sign-ins of the IP instead of 6 (the suite's share with the rate limits on is now at most 15
  per Chromium run, [frontend/e2e/README.md](../frontend/e2e/README.md#limits-when-the-rate-limits-are-on)). Checked
  with pytest (`test_cli_worker.py`: a lock ended with the count kept, then locks of 30 and 60 minutes after the next
  wrong passwords, the audit rows, the correct password signing in and resetting the count, a further run refused; an
  unknown and an invalid address, an account never locked, one with failures below the threshold and one whose lock has
  run out refused and left unchanged), on PostgreSQL 17 with `test-pg.sh -k expire`
  (`test_postgres_rls.py::test_cli_expire_lock_runs_as_the_app_role`: as the application role, the audit row visible
  only in the user's firm), with Vitest (the audit label in `pages/__tests__/AdminAuditPage.test.tsx`, the bundle
  parity) and with journey 15 on a development stack: twice in a row and alone with `E2E_CLI` (its new step took 22
  seconds), and once without it (the step skipped and annotated).
- **Raised:** 2026-11-05, in the work on FU-23 (journey 15 covered the first lockout only).
- **Area:** browser tests; sign-in (`backend/verdictum/api/auth.py`, `_lock_duration`); the CLI
  (`backend/verdictum/cli.py`).
- **Priority:** Low (the backend tests freeze the clock and cover the doubling and the cap).
- **Before:** five consecutive wrong passwords lock an account for 15 minutes; each further failure after the lock has
  run out doubles it, up to 4 hours (`LOCKOUT_BASE`, `LOCKOUT_MAX`). While the account is locked, a sign-in is refused
  without counting, so the next failure can only come after the first lock has expired: a browser journey would wait
  15 minutes, and an administrator's *Unlock sign-in* resets the count instead. Journey 15 checked the first lock and
  the unlock.
- **Why it matters:** the message the user sees with a longer wait (30 minutes, then hours:
  `errors:alert.retry_after`) and the badge in *Admin > Users* were checked in a browser for 15 minutes only.
- **Proposal:** a second test-only CLI command next to `expire-invitation`, for example `expire-lock --email
  <address>`, that lets a running lock end now and keeps the failure count (audited like `invitation.expired`); then a
  step in journey 15: one more wrong password locks for 30 minutes (the translated wait), and with the count set high
  enough the cap of 4 hours. It costs failed sign-ins of the IP, so it needs the rate limits off (as the suite does).
- **Size:** Small.
- **How to check it once done:** pytest for the command (as for `expire-invitation`), and the journey step shows
  "Please try again in 30 minutes." and then the 4-hour wait.
- **Where it is referenced:** [testing.md §13](testing.md#13-gaps-and-next-steps); since it was done also
  [development.md §7.3](development.md#73-testing-aid-end-a-sign-in-lock),
  [frontend/e2e/README.md](../frontend/e2e/README.md#the-test-only-cli-step-e2e_cli) (and its Defaults), [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright), [security.md](security.md) (the testing aid),
  [translations.md](translations.md) and [ADR 0018](adr/0018-functional-end-to-end-tests-with-playwright.md).

### FU-25: Delete a template that no draft uses

- **Status:** Done (2026-11-12, pull request #65), at the product owner's request of 2026-11-12 ("start with FU-25 to
  FU 32 all in single PR but with multiple commits (1 commit for each FU)",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#open-bugs-ob-16-to-ob-20-and-follow-ups-fu-25-to-fu-32-2026-11-12)).
  `DELETE /api/templates/{template_id}?permanent=true` (firm admins only) deletes a template, active or inactive, that
  no draft of the firm was made from, audited as the new action `template.deleted` with `{name, language, is_starter,
  version}`. While a draft refers to it, the answer is `409 template_in_use` with `details.draft_count` and the template
  stays unchanged; the foreign key `drafts.template_id` refuses the delete in the database too, also for a draft made at
  the same moment (the same `409`). A new draft that a committed delete beats is refused with `422 invalid_template`, as
  for a missing template (not a `500`), and of two permanent deletes at the same moment the second finds no row and
  answers `404`, so the template is deleted and audited once. Another firm's template answers `404`, a lawyer or an
  assistant `403`. No schema change. Template responses carry `draft_count` for firm admins (`null` for the other
  roles), so the editor (`frontend/src/features/templates/TemplateForm.tsx`) offers *Delete permanently* only at 0, not
  while the form has unsaved changes, with a confirmation that names *Install missing defaults* and says that it cannot
  be undone, and then returns to the template list; for a template that drafts use it shows their number and why it can
  only be deactivated, and a `409` in between reloads the template and says why in a notification. A starter or default
  template deleted this way comes back with *Install missing defaults*. The audit log labels the new action in all four
  languages. Journeys 28, 36 and 38 delete their templates at the end (`deferTemplateDeletion` in
  `frontend/e2e/functional/support-g3.ts`, registered after the case that holds the template's draft; journey 36 in the
  editor), so they leave no template behind. Checked with pytest (`test_templates_api.py`: an unused and an inactive
  template deleted, `204`, the row gone, the audit row; `409 template_in_use` for a template two drafts use, unchanged;
  the foreign key refusing a draft the count missed; a delete that finds no row, `404` without an audit row; `404` for
  another firm's admin, `403` for a lawyer and an assistant, the CSRF check; a deleted Marathi starter template back
  after *Install missing defaults*; `draft_count` for admins only; `test_drafts_api.py`: `422 invalid_template` for a
  draft whose template is deleted meanwhile), on PostgreSQL 17 with `test-pg.sh -k`
  (`test_postgres_rls.py::test_template_permanent_delete_as_the_app_role`, as the application role: the `DELETE` grant,
  RLS hiding another firm's template, the foreign key, and the API flow with `204`, `409` and `404`;
  `test_template_permanent_delete_races_as_the_app_role`: a second permanent delete and a new draft that wait for
  another transaction's uncommitted delete of the template answer `404` and `422` once it commits, and nothing is
  audited; and the new tests of `test_templates_api.py` and `test_drafts_api.py`), with Vitest
  (`pages/__tests__/TemplatePages.test.tsx`: the button, its confirmation and the way back to the list, the note for a
  template that drafts use, the `409`; `api/__tests__/templates.test.ts`; the audit label in
  `pages/__tests__/AdminAuditPage.test.tsx`) and with journeys 28, 36 and 38 on a development stack, each twice in a
  row and alone, with no `E2E template` left in its database afterwards.
- **Raised:** 2026-11-05, in the work on FU-23, at the product owner's answer "3a" ("accept the leftovers and add a
  follow-up for deleting templates that no draft uses",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05)).
- **Area:** templates (`backend/verdictum/api/templates.py`, `services/templates.py`; the template editor in
  `frontend/src/features/templates/`).
- **Priority:** Low (an inactive template is hidden unless *Include inactive templates* is on; nobody is blocked).
- **Before:** `DELETE /api/templates/{template_id}` only deactivated a template (soft delete, `template.updated` with
  `change: "deactivated"`), so that existing drafts keep it (`drafts.template_id` refers to it); there was no hard
  delete. A template made by mistake, or by a test, stayed in the firm for good. Browser journeys 28, 36 and 38 left
  one inactive `E2E template <stamp>-<n>` each per run in firm A ([frontend/e2e/README.md, Data
  policy](../frontend/e2e/README.md#data-policy)).
- **Why it matters:** the inactive list grows with every template that was tried and dropped, and with every journey
  run on a test stack; a firm cannot tidy it.
- **Proposal:** a permanent delete for a template that no draft refers to: for example `DELETE
  /api/templates/{template_id}?permanent=true` (firm admin only), refused with `409 template_in_use` while any draft
  of the firm refers to it, audited as a new action `template.deleted` (name, language, starter flag); a *Delete
  permanently* button in the template editor for such a template, with a confirmation. A starter template deleted this
  way comes back with *Install missing defaults*. Journeys 28, 36 and 38 then delete their templates at the end instead
  of deactivating them. No schema change is needed (the foreign key already guards drafts).
- **Size:** Small.
- **How to check it once done:** pytest: the permanent delete of an unused template (`204`, the row gone, the audit
  row), the refusal of one a draft uses (`409 template_in_use`, the template unchanged), another firm's template
  (`404`), a lawyer (`403`); Vitest for the button and its confirmation; journeys 28, 36 and 38 leave no template
  behind.
- **Where it is referenced:** [frontend/e2e/README.md](../frontend/e2e/README.md#defaults-you-can-change), [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright) and §5,
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05); since it was done also
  [api.md §2.9](api.md#29-templates) and §5, [workflows.md §6.9](workflows.md#69-templates),
  [translations.md](translations.md) and [requirements-traceability.md](requirements-traceability.md) (FR-16).

### FU-23: Cover more of the application with the functional Playwright suite

- **Status:** Done (2026-11-06, pull request #61), at the product owner's request of 2026-11-05 ("once FU-24 is done,
  please start with FU-23 and cover maximum of features available in the application",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05)). 37 more journeys in 15
  new spec files of `frontend/e2e/functional/`, 47 in all (49 tests, the phone journeys at two sizes; [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright)), in four groups:
  - **accounts and sign-in (11 to 19):** invitation links (revoked, replaced, expired, used) and the password rules;
    password change ending the other sessions; the sessions list; recovery codes, new recovery codes and turning
    two-step verification off; lockout and *Unlock sign-in*; roles and the last administrator; deactivation,
    reactivation and the two-step reset; *Continue as* and the three-account limit; the sign-in's return address and
    the profile;
  - **administration (20 to 29):** the legal profile switch and *Install missing defaults*; *Require two-step
    verification for every user*; the AI model and effort per feature and batch drafting; the AI budget in rupees and
    US$ with its validation; the "nearly used" notice; the audit log's filters and CSV export; usage and costs; the
    job monitor with *Retry* of a failed job; tenant isolation in the browser; categories;
  - **cases, documents, analysis and drafting (30 to 38):** the case lifecycle and the case list; the case team
    (viewer, editor, removed, *Leave the case*); a viewer of a draft and an administrator outside a case; the document
    language with the mismatch warning and processing again; refused uploads, a duplicate, the download and deleted
    documents; analysis steps 2 and 3 with the run history; a firm template; draft review, revision, word diff,
    statuses and deletion; batch drafting in demo mode;
  - **India, languages and platforms (40 to 48):** the Indian demo firm's documents in English, Hindi and Marathi with
    Devanagari search; Q&A, facts and a draft in Marathi; the India starter templates and rupee amounts; the Hindi and
    Marathi interface loaded on demand; phone width at 390 × 844 and 360 × 740; accessibility with axe-core in four
    languages, light and dark; and the two opt-in projects `functional-firefox` and `functional-webkit` (`npm run
    e2e:browsers`).

  The owner's answers of 2026-11-05 added to it: the five application defects the journeys found fixed with their
  tests and the journeys changed to assert the new behaviour ("1a", "15a";
  [OB-8](open-bugs.md#ob-8-after-sign-out-the-next-account-to-sign-in-was-sent-to-the-previous-accounts-page),
  [OB-10](open-bugs.md#ob-10-accepting-an-invitation-sent-one-more-invitation-lookup) to
  [OB-13](open-bugs.md#ob-13-without-tesseract-an-unreadable-scanned-page-never-showed-its-explanation)) and the
  sign-out rules "16a" and "17b"
  ([OB-9](open-bugs.md#ob-9-back-after-a-sign-out-still-reached-the-sign-in-page-with-the-previous-page-as-its-return-address));
  new recovery codes, `POST /api/auth/mfa/recovery-codes` and *Make new recovery codes* on *Account security*, keeping
  the other sessions ("2b", "18a"; [api.md §2.2](api.md#22-authentication-and-account-apiauth)); the test-only CLI
  command `expire-invitation`, allowed in every deployment, and the journey step through `E2E_CLI` ("4b", "19a";
  [development.md §7.2](development.md#72-testing-aid-expire-an-invitation)); the lockout journey in Chromium only
  ("5a"); a fresh user for every journey, so the test stacks run with `VERDICTUM_RATE_LIMIT_ENABLED=false` ("6b");
  `@axe-core/playwright` 4.14.0 installed, failing on critical, serious and moderate violations ("11a", "12b");
  Firefox and WebKit by hand only ("13a"); the second phone size ("14b"). The axe triage fixed a second banner
  landmark and three contrast failures in the application
  ([OB-14](open-bugs.md#ob-14-an-open-dialog-or-drawer-gave-the-page-a-second-banner-landmark),
  [OB-15](open-bugs.md#ob-15-three-texts-were-below-the-contrast-ratio-of-wcag-aa)) and allow-listed four
  label-in-name cases as open defects (OB-16 to OB-19). The answers of 2026-11-06 kept the fix of a blank page after
  *Sign out* followed at once by Back ("20a";
  [OB-21](open-bugs.md#ob-21-back-pressed-right-after-sign-out-left-a-blank-page-at-the-previous-pages-address)) and
  let journey 14 try seven of the eight old recovery codes ("21b"). Where each answer and default can be changed:
  [frontend/e2e/README.md, Defaults you can change](../frontend/e2e/README.md#defaults-you-can-change).

  Checked: each group's journeys passed twice in a row on a development stack of its own (SQLite, the demo provider,
  the embedded worker, no Tesseract) and each journey alone with `--grep`; the journeys changed after the answers
  passed again alone and together, journeys 11 to 19 also with `SHARE_ACCOUNT_USER = true` on a stack with the rate
  limits on, and journeys 01 to 10, 21, 33, 34 and 40 to 48 in Firefox and WebKit (before the answers' changes);
  `npx playwright test --list` lists
  only functional tests and the screenshot list still has 26; ESLint, `tsc -b --noEmit` and the full Vitest suite
  pass, and so do the backend suite on SQLite and the PostgreSQL-only tests on PostgreSQL 17. On 2026-11-06 the
  whole suite ran on the Docker stack (PostgreSQL 17, the worker with Tesseract, a batch poll of 60 seconds, the
  rate limits off): on a freshly seeded stack 48 of the 49 tests passed in 14.9 minutes, and journey 43 failed
  because its count of Hindi bundles included a page load whose bundles the browser took from its cache (the
  built files are `immutable`); the journey now stays within one page load, passed twice alone, and then all 49
  passed in one run of 15.4 minutes on the same stack. What is still not covered:
  [testing.md §13](testing.md#13-gaps-and-next-steps) and FU-25 to FU-32.
- **Raised:** 2026-11-04, in the work on the functional Playwright suite ([ADR
  0018](adr/0018-functional-end-to-end-tests-with-playwright.md)), at the product owner's request ("Also add in follow
  up or new feature that what additional features in application can be used for playwright.",
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#functional-playwright-suite-2026-11-04)).
- **Area:** browser tests (`frontend/e2e/functional/`).
- **Priority:** Medium (each item guards a workflow that was tested only through the API and in components; nobody was
  blocked).
- **Before:** the ten journeys of 2026-11-04 covered the owner's list of that day in desktop Chromium, in the English
  interface, against the Hungarian demo firm. The rest of the application was tested only by the backend's API tests
  and the Vitest component tests (jsdom, a mocked `fetch`).
- **Why it matters:** the browser is where the cookies, the route guards, the messages between tabs, the downloads and
  the real layout meet. A fault there passes the API and component tests: the user menu that lay outside phone screens
  was found by hand on 2026-10-27 ([testing.md §13](testing.md#13-gaps-and-next-steps)), and the work of 2026-11-05
  found the defects OB-8 to OB-21 ([open-bugs.md](open-bugs.md)): eight in the application's workflows, and eight
  accessibility failures with axe-core.
- **Proposal (as raised):** further journeys in the style of the existing ones (numbered from 11, unique names per
  run, the clean-up in `finally`, and for firm-wide or account-wide state `deferCleanup` of `functional/support.ts`,
  which the spec file's `afterEach` runs also after a timeout; the firm split of the [data
  policy](../frontend/e2e/README.md#data-policy)), grouped by area. What each would prove:
  - **Accounts and sign-in**
    - *Invitation acceptance on its own:* an expired, revoked or used link shows the invalid-invitation page; a
      weak or common password is refused by the password rules; a language picked on the accept page is kept after
      sign-in. Journey 01 only accepts one valid invitation.
    - *Password change and session revocation (Account security):* the old password is refused and the new one
      works; another browser of the same user is signed out by the change (its next request gets `401`); a session
      ended in the sessions list ends that browser. This proves that the server ends the sessions, not only the
      page.
    - *Recovery codes:* signing in with a recovery code (*Use a recovery code* on `/login/mfa`), the same code
      refused a second time, and two-step verification turned off again.
    - *Lockout:* repeated wrong passwords give the "too many attempts" message with its wait, and the admin's
      *Unlock sign-in* lets the user in at once. It needs a user of its own, and the per-address and per-IP counters
      apply to the whole stack, so it runs last or on a stack of its own.
    - *Continue as and the three-account limit:* when the active account signs out or expires while others stay
      signed in, the sign-in page offers *Continue as*; with three accounts *Add another account* is disabled and a
      fourth sign-in is refused with `409 account_limit_reached`. Journey 07 uses two accounts only.
  - **Administration**
    - *User management:* changing a role (with the warning for one's own role), deactivating, resetting two-step
      verification and unlocking, each with its audit entry and its effect at the user's next sign-in.
    - *Firm settings:* the legal profile switch and *Install missing defaults* (the profile's categories and
      templates appear; a second click changes nothing); *Require two-step verification for every user* holds a user
      without it on the account security page until they set it up.
    - *Audit log:* the filters (person, action, the app's own date fields) and *Export CSV* (the download, its header
      row, only the filtered rows, the export itself audited).
    - *Usage and costs:* the journeys' own AI requests appear per user, case and purpose (US$0 with the demo
      provider), in rupees in the English interface and in US$ in the Hungarian one.
    - *Job monitor:* the journeys' jobs with their states, and *Retry* of a failed job (it needs a reliable way to
      make an ingest or draft job fail on a test stack).
    - *The 90 % budget notice:* in firm A, whose month has the seed's illustrative spend (firm B has none, and the
      demo provider's requests cost US$0, so its spend stays 0), a budget just above the month's spend (about spend
      ÷ 0.95, read from `GET /api/admin/usage` first) makes every page show the administrators' "nearly used" notice
      while AI still works; the budget is restored as in journey 08, which checks the "used up" notice the same
      way with a budget of US$0.01. (A budget of 0 is AI switched off on purpose and gets no notice at all.)
  - **Cases, documents and search**
    - *Cases and case teams:* creating, editing, closing and archiving a case; a member added as editor or viewer (a
      viewer can read a draft but cannot edit, revise or export it), an assistant who sees only the cases they were
      added to, a member removed.
    - *Tenant isolation in the browser:* a case or document URL of firm A opened by firm B's admin shows the
      not-found page (`404`, no hint that it exists).
    - *Document language change and re-processing:* a document whose content language is changed is processed again
      (back to processing, then ready), its page labels and search follow the new language, and text in another
      script shows the *Language may be wrong* warning (`language_mismatch`).
    - *Upload refusals and deletion:* a file of another type and a Word file with macros are refused with the
      translated reason; a deleted document leaves the list and the search results.
  - **Analysis and drafting**
    - *Analysis steps 2 and 3 (issues, evidence):* the runs after the facts step, the run history and a re-run with
      other guidance. Journey 08 only checks that their run forms are paused while the budget is used up.
    - *Template editor:* a new firm template with an AI section and fixed text, edited and deactivated; it is offered
      in the new-draft dialog for its case type and stage while active, and not after.
    - *Draft review, revision and comparison:* moving between the flagged paragraphs of a seeded draft and clearing
      a flag; *Revise with AI* on a section, which creates a new version (demo provider; journey 08 only checks that
      *Start revision* is paused while the budget is used up); the word diff of two
      versions in the comparison dialog; the status workflow (in review, final and locked, reopened by an owner);
      deleting a draft.
    - *Batch drafting in demo mode:* an administrator switches batch drafting on, and a new draft waits for its
      simulated batch (the job is deferred between checks) until it is ready. It needs a short
      `VERDICTUM_AI_BATCH_POLL_SECONDS` on the test stack (default 60 seconds per AI section), and a mail catcher
      such as Mailpit to see the lawyer's e-mail.
  - **The India profile and the other interface languages**
    - *The Indian demo firm with Hindi and Marathi documents:* documents of `samples/in/` uploaded with their content
      languages, the scanned Marathi memo read by Tesseract `mar+eng` (Docker stack), search for `धनादेश` and for
      the Devanagari-digit `००४५१२`, a Q&A answer and a draft in the case language. It needs the India demo set of
      the seed and a spec or project for `E2E_FIRM=in` (`functional/support.ts` refuses that firm today).
    - *The Hindi and Marathi interface:* the bundle loaded on demand, the *MT* badge, Devanagari in the navigation
      and the tab titles.
  - **Platforms and quality**
    - *Phone width and the phone drawer:* a project at phone size (for example 390×844): no horizontal scroll on the
      main pages, the user menu and the drawer reachable, the drawer's account entries
      ([testing.md §13](testing.md#13-gaps-and-next-steps)).
    - *Accessibility with axe:* `@axe-core/playwright` on the main pages, in each interface language and both colour
      schemes, with no violations. A new development dependency (MPL-2.0, like other build tools; to be recorded in
      [third-party.md](third-party.md)).
    - *Firefox and WebKit:* the journeys in two more Playwright projects (`npx playwright install firefox webkit`):
      cookies (`SameSite=Strict`, `Path=/api`), `BroadcastChannel` and downloads per browser engine. WebKit on
      Windows is not Safari; a Safari check needs a Mac.
    - *Visual comparison of key screens:* `toHaveScreenshot()` baselines of a few stable screens (the sign-in page,
      the dashboard, the source drawer) with dates and names masked, kept next to the specs and never in
      `docs/images/`. Baselines differ per operating system, so they belong to the machine or CI runner that checks
      them.
- **Size:** Large in all; each group was Small to Medium on its own. Done in one pull request.
- **How to check it:** each new journey is listed in
  [testing.md §6.1](testing.md#61-functional-browser-journeys-playwright), passes twice in a row against a freshly
  seeded development stack and against the Docker stack, and alone with `--grep`; the rows of
  [testing.md §13](testing.md#13-gaps-and-next-steps) that it closes are updated.
- **Where it is referenced:** [testing.md §6.1 and §13](testing.md#13-gaps-and-next-steps),
  [ADR 0018](adr/0018-functional-end-to-end-tests-with-playwright.md),
  [frontend/e2e/README.md](../frontend/e2e/README.md), the [README](../README.md#status-and-roadmap) (roadmap),
  [requirements-traceability.md](requirements-traceability.md) (NF-14),
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05),
  [open-bugs.md](open-bugs.md) (OB-8 to OB-21), FU-25 to FU-32 (the gaps it left).

### FU-24: Run the functional Playwright suite in CI

- **Status:** Done (2026-11-05, pull request #60), with the product owner's choice of 2026-11-05 ("Weekly and by
  hand please", [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#browser-journeys-in-ci-2026-11-05)). A workflow
  of its own, `.github/workflows/browser-journeys.yml` (*Browser journeys*), runs the ten journeys against the Docker
  Compose stack: weekly on Monday at 03:17 UTC on `main`, by hand (*Actions > Browser journeys > Run workflow* on any
  branch, or `gh workflow run browser-journeys.yml`), and on a pull request that changes the workflow file, so a
  change to it is tried before it is merged. `ci.yml` is unchanged, so no other run costs more minutes. Checked:
  its first run, on pull request #60, passed in 4 min 32 s (10 journeys passed, no retry; about 5 billed minutes, half
  the estimate below; [testing.md §10](testing.md#10-ci-pipeline)). After the merge (2026-11-05): a run by hand on
  `main` passed in 5 min 34 s (the ten journeys in 1.7 min); a run by hand on a throwaway branch with one
  deliberately broken label in journey 09 failed as intended (1 failed, 9 passed; the failing journey retried once)
  and uploaded the artifact `browser-journeys-report` (8.9 MB) with the HTML report and, for both attempts,
  `trace.zip`, the failure screenshot and `error-context.md`, and the throwaway branch and the artifact were deleted
  afterwards; the `main` run of `ci.yml` after the merge passed, the full suite on PostgreSQL included. Since pull
  request #62 the workflow runs the 47 journeys of FU-23 on a stack with `VERDICTUM_RATE_LIMIT_ENABLED=false` and
  with `E2E_CLI` set ([testing.md §10](testing.md#10-ci-pipeline)); its first run there, on that pull request, passed
  in 15 min 56 s (the 49 tests in 12.0 min).
- **Raised:** 2026-11-04, in the work on the functional Playwright suite
  ([ADR 0018](adr/0018-functional-end-to-end-tests-with-playwright.md)).
- **Area:** CI (`.github/workflows/browser-journeys.yml`); browser tests.
- **Priority:** Medium (nothing was wrong, but a journey broken by a change was found only by a manual run).
- **Before:** no CI job started a browser. The journeys ran when someone ran `npm run e2e` against a seeded stack,
  and the Tesseract branch of journey 02 only where someone started the Docker stack.
- **Why it matters:** a renamed label, a moved route, a cookie path or a broken message between tabs breaks a
  journey without failing any job of `ci.yml`.
- **What the workflow does:** it builds the api and web images, reading (not writing) the layer cache of the
  `Container images` job of `ci.yml`; starts the compose stack in the local evaluation profile of `.env.example`
  (the demo provider, `http://localhost:8080`) with fresh random secrets for the run, masked in the log; seeds it
  (`docker compose --profile demo run --rm seed`); runs `npm ci --ignore-scripts`,
  `npx playwright install --with-deps chromium` and `E2E_BASE_URL=http://localhost:8080 npm run e2e` (with `CI`
  set: one retry, `forbidOnly`, the HTML report); on a failure uploads `frontend/playwright-report/` and
  `frontend/test-results/` (the traces of the failed journeys) as the artifact `browser-journeys-report` for 5 days
  and prints the stack's logs; and always removes the stack with `down -v`. The production-mode stack of the
  `Container images` smoke test was not reused: its seed needs `--allow-production` and a password of its own. The
  artifact holds what the failed journeys' pages showed and sent: traces and screenshots with the demo accounts'
  public password, session cookies of the throwaway stack and the fictional seed's case content, and for any failed
  journey Playwright's `error-context.md`, an accessibility snapshot of a page at the failure. Journey 01 keeps no
  trace and no screenshot (`mfa.spec.ts` turns both off, as they would hold the invitee's password, TOTP codes and
  key and recovery codes), but its `error-context.md` can still show the TOTP key or the recovery codes if it fails
  while they are on screen; the invitee is a throwaway account of a throwaway stack, deactivated at the end. Hence
  the short retention and the private repository.
- **The options and their estimated minutes** (2026-11-04, an estimate, not measured; Linux runners count one
  minute per minute, each job is rounded up to whole minutes, and a cancelled run still costs what it used): about
  **10 minutes per run**. The image builds with the cache 2 to 3 (the `Container images` job took 2 min 14 s on
  2026-11-04), the stack start, migrations and seed 1 to 2, `npm ci` about 1, Chromium with its system packages 1
  to 2, the journeys 2.5 to 4 (2.3 to 2.6 minutes against the local development stack, 1.4 and 1.5 against the
  local Docker stack). Per month, against the 2,000 free minutes:
  1. `main` had 51 runs on pushes from 2026-10-17 to 2026-11-04 (`gh run list`), about 80 a month at that pace;
     with code in about half of them, about 40 runs, **about 400 minutes (20 %)**, and up to about 800 (40 %) if
     every push had code;
  2. nightly: at most about 30 runs, **about 300 minutes (15 %)**, fewer in weeks with fewer merges;
  3. weekly and by hand: about 5 to 8 runs, **50 to 80 minutes (3 to 4 %)**.

  In October the existing jobs alone used about 2,011 job-minutes in 102 runs, before the savings of 2026-11-02,
  so option 1 needs the current monthly use measured first; options 2 and 3 fit more easily. The owner chose
  option 3, weekly and by hand.
- **Size:** Small (one workflow of about 120 lines and its documentation).
- **How to check it:** the workflow passes on its pull request and in a run by hand on `main`; a deliberately broken
  label in a run by hand fails it with a trace in the artifact; [testing.md §10](testing.md#10-ci-pipeline) lists the
  workflow with its measured minutes per run.
- **Where it is referenced:** `.github/workflows/browser-journeys.yml`, the
  [README](../README.md#testing-and-quality) (Testing and quality, roadmap),
  [testing.md §1, §6.1, §10 and §13](testing.md#13-gaps-and-next-steps),
  [development.md §14.1 and §16](development.md#16-not-yet-implemented),
  [requirements-traceability.md §10](requirements-traceability.md#10-not-yet-implemented-consolidated-list) (NF-14),
  [ADR 0018](adr/0018-functional-end-to-end-tests-with-playwright.md),
  [frontend/e2e/README.md](../frontend/e2e/README.md),
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#browser-journeys-in-ci-2026-11-05).

### FU-22: Show the firm of each account in the switcher

- **Status:** Done (2026-11-04, pull request #57), asked for by the product owner the same day ("do fu-22 as well
  please"). A new shared component `frontend/src/components/AccountLines.tsx` shows each signed-in account as its
  name, then its **firm on a line of its own**, then its e-mail, each truncated with the full text as a native
  tooltip; the user menu's switcher, the phone drawer and the sign-in page's *Continue as* entries use it. The user
  menu is 310 px wide instead of 280, so a firm name like *Deshpande & Associates, Advocates* and the active
  account's label fit without an ellipsis. Checked with `components/__tests__/AccountLines.test.tsx` (the line order,
  the firm apart from the e-mail, truncation and tooltips, `withoutName` for the drawer) and the updated assertions
  of `layout/__tests__/AppLayout.test.tsx` and `pages/__tests__/LoginPage.test.tsx` (firm and e-mail on separate
  lines in the menu, the drawer and *Continue as*); screenshot 25 captured again (firm and e-mail in full); a phone
  check at 360 px (the open menu spans x 34 to 344, the drawer entry shows the three lines, no horizontal scroll).
- **Raised:** 2026-11-04, in the work on FU-21 (screenshot 25 of the English gallery).
- **Area:** the user menu and the phone drawer (`frontend/src/layout/AppLayout.tsx`), the sign-in page
  (`frontend/src/pages/LoginPage.tsx`).
- **Priority:** Low (nobody was blocked; the name and e-mail already told the demo accounts apart).
- **Before:** each other account under *Switch account* showed its name on the first line and "e-mail · firm" on
  the second, truncated at the menu's width (280 px). With an e-mail of ordinary length the firm was cut off: the
  first capture of screenshot 25 showed `admin@deshpande-advocates.exa…` and no firm.
- **Why it matters:** the switcher exists for accounts of different firms, and the firm is what tells two accounts
  of the same person apart.
- **Size:** Small.
- **How to check it:** screenshot 25 shows the other account's firm; the layout test finds the firm on its own line;
  the page has no horizontal scroll with a long e-mail and firm name.
- **Where it is referenced:** [FU-21](#fu-21-show-the-account-switcher-in-the-screenshots).

### FU-21: Show the account switcher in the screenshots

- **Status:** Done (2026-11-04, pull request #57). Three shots were added to the English gallery of the Hungarian
  demo firm, in `docs/images/screenshots-en/`: `24-add-account.png` (the *Add another account* page),
  `25-account-switcher.png` (the open user menu with *Switch account*, a 2× close-up) and `26-account-switched.png`
  (the Indian demo firm's dashboard with the switch notice). They come from `frontend/e2e/screenshots.spec.ts`
  (describe *switching between signed-in accounts*: its own browser context, the Indian firm's admin added as the
  second account in `beforeAll`, both accounts signed out at the end; `snap()` got the option `keepNotifications`
  for the notice). Checked with `node e2e/run-screenshots.js en --only 24,25,26` (3 passed) against a freshly
  seeded local development stack, by looking at each image, and with `git status docs/images/screenshots/`
  (the locked Hungarian set is unchanged; `E2E_OVERWRITE_HU_SET` stayed unset). Captions in
  [screenshots.md](screenshots.md#11-switching-between-accounts) (section 11) and a new README section
  ([Switching between accounts](../README.md#switching-between-accounts)) with screenshot 25. Not captured: the
  *Continue as* entries of the sign-in page (they appear only when the active account has ended while others are
  still signed in; `pages/__tests__/LoginPage.test.tsx` covers them) and an Indian-set copy (the shots already
  show both firms). The firm cut off in the first capture of screenshot 25 became
  [FU-22](#fu-22-show-the-firm-of-each-account-in-the-switcher), done in the same pull request.
- **Raised:** 2026-11-04, in the work on switching between signed-in accounts
  ([ADR 0017](adr/0017-multiple-signed-in-accounts-per-browser.md)).
- **Area:** documentation screenshots (`frontend/e2e/`).
- **Priority:** Low (the feature works and is tested; only the pictures were missing).
- **Before:** the user menu with *Switch account*, *Add another account* and *Sign out of all accounts*, the
  *Add another account* page (`/login/add`) and the "Continue as" entries of the sign-in page appeared in no
  screenshot. The screenshot specs signed in one account only, and new screenshots were left out of the feature on
  purpose: the Hungarian set (`docs/images/screenshots/`) is locked.
- **Why it matters:** the README and [screenshots.md](screenshots.md) show the product to clients; a firm with
  accounts in two firms, or the Hungarian and Indian demo firms side by side, is easier to see than to describe.
- **Proposal (as raised):** in the English set of the Hungarian demo firm (and, if wanted, the Indian set), sign in a
  second demo account with *Add another account* (for example the Indian firm's lawyer), open the user menu and
  capture it, then capture the switch notice. Add the captions to screenshots.md and the README. Never write into
  the locked Hungarian set. Done with the Indian firm's admin instead of its lawyer: the lawyer's account has the
  Marathi interface, which would have switched the English set's language.
- **Size:** Small.
- **How to check it:** the new images exist in `docs/images/screenshots-en/`, screenshots.md lists them, and
  `docs/images/screenshots/` is unchanged.
- **Where it is referenced:** [requirements-traceability.md](requirements-traceability.md) (FR-38),
  [screenshots.md](screenshots.md#11-switching-between-accounts).

### FU-20: Retry a section refused in a batch on the normal API with the server-side fallback

- **Status:** Done (2026-11-03, pull request #53), chosen by the product owner the same day ("please implement FU-20
  as well.", [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#batch-api-fu-9-and-ob-1-2026-11-03)). Built with FU-8
  below. No paid call was made. Checked with `test_drafts_batch.py` (fake batch provider, scripted direct calls):
  `::test_a_section_refused_in_its_batch_is_written_once_by_a_direct_call_with_the_fallback` (Opus 5.5: the batch
  refusal and one direct call with the same instruction and effort; the draft succeeds; the refusal row is flagged
  `batch` at half price, $0.0124, and the direct row costs the same tokens at the normal price, $0.0248; both rows are
  in the version's usage ids; the section's first paragraph carries the review note and no other section does),
  `::test_a_refusal_in_a_batch_fails_a_required_section_on_a_model_without_a_fallback` (Claude Haiku 5.5: no direct
  call, the draft fails with `ai_refused`), `::test_no_direct_retry_when_the_deployment_has_the_fallback_off`
  (`VERDICTUM_AI_FALLBACKS=false`), `::test_a_direct_retry_that_is_refused_again_fails_the_section_as_before` (one
  direct attempt, then today's failure path, both refusal rows) and
  `::test_an_optional_section_refused_in_its_batch_and_again_directly_becomes_a_marker`. Two FU-8 tests of the refusal
  path now run on Claude Haiku 5.5, so that they keep testing the path without a retry.
- **Raised:** 2026-11-03, in the work on FU-8.
- **Area:** draft generation in batch mode (`services/drafting.py`, `_section_output`).
- **Priority:** Low.
- **Before:** a section the model declined in its batch failed like a refused direct call without a fallback: a
  required section failed the draft, an optional one became a missing-data marker. The same section in the
  normal mode would have been retried server-side on Claude Opus 5 or Opus 4.8 (Opus 5.5) or Claude Sonnet 5
  (Sonnet 5.5).
- **Why it matters:** a batch draft that fails after hours is worse for the lawyer than a direct one that falls
  back. Anthropic suggests resubmitting refused batch items "on a fallback model as a new batch or as direct
  requests" (*Refusals and fallback*, "Refusals in Message Batches", read 2026-11-03).
- **What was built:** when a batch result is a refusal and a direct call of the model would have the server-side
  fallback (the Claude API with `VERDICTUM_AI_FALLBACKS` on and a model that has it, `model_choice.
  supports_server_fallback`: Opus 5.5 and Sonnet 5.5, not Haiku 5.5), the section is written once by a direct call
  (`_Run.call`, with the fallback, at the normal price) instead of failing. The batch refusal keeps its usage row
  (half price, flagged `batch`; billed only in the categories Anthropic bills), the direct call gets its own. The
  section's first paragraph gets the review note `DraftTexts.batch_retry_note` in the draft's language. Without
  the fallback, or when the direct call is refused too, the refusal follows today's path.
- **Size:** Small.
- **How to check it once done:** the tests above.
- **Where it is referenced:** FU-8 below; [ai-pipeline.md §12](ai-pipeline.md#12-drafting-and-revision) (batch
  mode); [ai-costs.md §5.6](ai-costs.md#56-batch-drafting);
  [ADR 0016](adr/0016-batch-drafting-with-waiting-jobs.md).

### FU-8: Use the Batch API for analysis and drafting at half price

- **Status:** Done (2026-11-03, pull request #53, with FU-20 above), for **drafting only**: the product owner decided
  on 2026-11-03 "Implement only for draft and not for analysis"
  ([USER_DECISIONS.md](design/indic/USER_DECISIONS.md#batch-api-fu-9-and-ob-1-2026-11-03)); the guided analysis, *Revise
  with AI*, Q&A and vision OCR stay on the normal Messages API. No paid call was made (the owner: "I do not want to
  spend money as of now, please test it yourself"). Checked with: `test_ai_batch_provider.py`, a real
  `anthropic.Anthropic` client on a mock HTTP transport (the request the SDK puts on the wire is the direct request's
  parameters without `fallbacks` and its beta, not streamed even above 21,333 output tokens, with both cache breakpoints
  on the 1-hour lifetime; `processing_status`, the JSON Lines results, `succeeded`, `errored` by error type, `expired`,
  `canceled`, refusal without fallback, truncation, unusable output, a missing result, an unreachable or gone batch,
  cancel; Bedrock refuses; the demo provider's simulated batch gives the direct output; every price is half, cache
  writes, reads and the Haiku 5.5 long-prompt tier included, Opus 5.5 at $2 / $10 per MTok); `test_drafts_batch.py`, 22
  tests through the job queue (with FU-20): the whole flow with the demo provider (the administrator switches it on, a
  lawyer creates a draft, the job submits each AI section, waits without a lock or a counted attempt, collects and goes
  on; the draft equals the same template's draft in the normal mode: texts, sources, review counts, missing
  information), never a second submission for a pending section (also after a stale-lock re-queue), an unreachable Batch
  API (waits, gives up as expired after 25 hours and cancels), expiry and server errors submitted again within the job's
  attempts, a batch that keeps expiring (failed draft, `ai_batch_expired`, e-mail), a refusal on a model without a
  fallback (no direct call, a `refusal` usage row flagged batch; the retry of FU-20 above is tested there too), optional
  sections, a deleted draft (its batch canceled), the deployment switch turned off mid-way, a provider without batches,
  Bedrock, the budget check (402), usage rows at half price with the real SDK on the mock transport, and an
  administrator's retry through the API
  ([OB-7](open-bugs.md#ob-7-an-administrators-retry-of-a-failed-draft-job-kept-the-model-the-job-had-pinned));
  `test_draft_emails.py` (one e-mail to the lawyer who started the draft, in each of the four interface languages, Hindi
  sentences ending with the danda and Marathi ones with the full stop, no case or draft title, the creator when the
  requester is inactive, nobody of another firm, nothing when e-mail is off, a retry when the mail server is down, a
  refused address fails only the e-mail job); `test_admin_ai_settings.py` (admin only, CSRF, per firm, audited, 409
  `ai_batch_unavailable` on Bedrock and with `VERDICTUM_AI_BATCH_ENABLED=false`, nothing in other roles' responses);
  `test_jobs.py` (`JobDeferred`); `test_ai_context.py` (a recorded passage selection keeps its refs after the documents
  change); `test_migrations.py` (migration `0006` offline, on SQLite and on PostgreSQL); the frontend tests
  `BatchDraftingCard.test.tsx` and `GenerationIndicator.test.tsx`. A smoke run with the demo provider on a scratch
  SQLite database (migrations up to `0006`, the demo seed, the API and the worker as processes, the poll interval at 5
  seconds, a local SMTP sink): the administrator switched batch drafting on through the API (audited), a lawyer started
  a payment demand of 10 sections (`generation_mode: "batch"`), the worker submitted and collected its 7 AI sections one
  after another (7 usage rows flagged `batch`, latency 5 to 9 seconds each, cost 0 with the demo provider), the version
  was stored, and the lawyer got one English e-mail with the draft link and no case or draft title; the worker log held
  no address.
- **Raised:** 2026-10-28, cost analysis for the model choice per feature.
- **Area:** draft generation; job queue; AI prices; firm settings; outgoing e-mail.
- **Priority:** Low.
- **Before:** every call went to the Messages API at the normal price. Verdictum had no batch code.
- **Why it matters:** Anthropic's Message Batches cost half the normal price, so for drafts that can wait the
  drafting part of the bill halves (about 48% less per draft with the 1-hour cache,
  [ai-costs.md §5.6](ai-costs.md#56-batch-drafting)).
- **What was built** ([ADR 0016](adr/0016-batch-drafting-with-waiting-jobs.md)): the firm setting
  `firms.ai_batch_drafting` (migration `0006`, off by default), switched only by a firm administrator in *Admin >
  Settings > Batch drafting* (`PATCH /api/admin/ai-settings` with `batch_drafting`, audited as
  `firm.ai_batch_drafting_changed`); the card explains the trade-offs (half price; usually within an hour, at most
  24 hours; an e-mail; no refusal fallback; no zero data retention) and is disabled with the reason on Bedrock or
  with `VERDICTUM_AI_BATCH_ENABLED=false`. A draft started in batch mode submits each AI section as a batch of one
  request (`custom_id` `draft-<draft id>-<section index>`), stores the pending batch with the passage selection's
  chunk ids and waits with `JobDeferred` (queued again every `VERDICTUM_AI_BATCH_POLL_SECONDS`, no worker, no
  lock, no attempt used). The result goes through the same verification as a direct answer; the usage row is
  flagged `batch` and priced at half (`pricing.BATCH_PRICE_FACTOR`); `latency_ms` is the time from submission to
  result. The lawyer sees "being prepared in batch mode" with the progress and gets an e-mail (`draft.email`)
  when the draft is ready or failed. The offline demo provider simulates batches.
- **Size:** Large.
- **How to check it once done:** the tests above; a batch draft gives the same result as the normal mode and is
  recorded at half price. Not checked against the real Batch API (no paid call): see
  [testing.md §13](testing.md#13-gaps-and-next-steps).
- **Where it is referenced:** [ai-costs.md §4](ai-costs.md#4-prices) and
  [§5.5](ai-costs.md#55-model-options-per-feature-and-their-cost)
  (updated), [§5.6](ai-costs.md#56-batch-drafting) (new); [ADR 0016](adr/0016-batch-drafting-with-waiting-jobs.md);
  FU-20 above.

### FU-18: Keep the slowest frontend tests clear of the timeout

- **Status:** Done (2026-11-02, pull request #46). Measured per step (the time of each `await` of the slow tests,
  and a CPU profile of the slowest): as in FU-11, most of the time was typing. `user.type` sends one input event per
  character, and each one re-rendered the whole page around the field: about 40 ms per character on the sign-in page
  (the e-mail address and the password, 43 characters, 1.7 s of the 2 s of each sign-in test run alone), in the
  password and two-step forms of the account page and in the new-draft dialog, about 0.12 s in the draft editor (13
  characters, 1.6 s of the conflict test). The tests now enter each text in one input event with
  `enterText(user, field, text)` from `frontend/src/test/utils.tsx` (it clicks the field, then pastes; the `enter`
  helper of `TemplatePages.test.tsx` from FU-11 moved there), also in the invitation form of `AdminUsersPage.test.tsx`
  and the firm name and category labels of `AdminSettingsPage.test.tsx`. `user.type` stays where the keys are under
  test: the six-digit codes, the budget and order number fields (they format and refuse keys) and the live e-mail
  check of the invitation form; Enter that saves a draft title or submits the new-draft form is now pressed with
  `user.keyboard` after the text. The pagination test of `AdminAuditPage.test.tsx` rendered a full page of 50 audit
  rows, and again on each page change; the pages come from `total` alone, so its server answers with two entries per
  page. No assertion was changed or removed, no test was split or added, and no timeout was raised. The slowest tests
  left are those whose cost is the page itself, rendered again on every click: the template editor's edit, reorder and
  add test, the audit and usage date filters (each calendar click) and the draft editor; in React's development build,
  which the tests use, creating the elements alone was about a quarter of the CPU time of the template editor test.
  Checked: (1) the eight changed files run one after another in one worker, the old and the new version in turn, twice
  each (best of the two): the eight sign-in tests that submit the form from between 2.5 and 3.0 s to between 0.5 and
  0.8 s, the two password tests of the account page from 2.7 and 2.4 s to 0.7 and 0.8 s, the new-draft test from 2.3 s
  to 0.9 s, the audit pagination from 2.1 s to 0.9 s, the draft editor's conflict test from 3.2 s to 2.1 s, all 159
  tests of the eight files from 137 s to 111 s. (2) The full suite with one worker per CPU thread (`--maxWorkers=8`,
  harsher than the default): the slowest test from 10.4 s (the template editor test; the sign-in tests 9.9, 9.7, 8.2
  and 8.1 s, the draft editor's conflict test 8.8 s) to 8.2 s (the audit date filters). (3) Three full local
  `npm test` runs with the default number of workers, one after another, on the same machine (busier than in the run
  before the change): each 1,004 of 1,004 passed without a timeout (229.7 s, 203.7 s and 217.2 s); the slowest test
  took 5.1 s, 4.8 s and 5.2 s (the template editor test twice, the audit date filters once), the slowest sign-in test
  1.4 s, 1.0 s and 2.2 s. The run before the change on that machine: 1,004 passed in 206 s, the slowest test 3.9 s,
  eight sign-in tests between 3.2 and 3.9 s.
- **Raised:** 2026-11-02, the three full frontend runs that checked FU-11.
- **Area:** frontend tests (`frontend/src/pages/__tests__/LoginPage.test.tsx`, `AdminAuditPage.test.tsx`,
  `DraftEditorPage.test.tsx`, `features/drafts/__tests__/DraftsTab.test.tsx`; also `AccountSecurityPage.test.tsx`,
  `AdminUsersPage.test.tsx`, `AdminSettingsPage.test.tsx` and `TemplatePages.test.tsx`).
- **Priority:** Low.
- **Before:** after FU-11 these were the slowest tests of the suite. In the third of the three runs (default number of
  workers, a loaded machine, 437 s in all) `LoginPage.test.tsx` took 13.3 s and 12.7 s for two tests, and tests of
  `DraftEditorPage.test.tsx`, `DraftsTab.test.tsx` and `AdminAuditPage.test.tsx` about 8.5 s, against the 15-second
  timeout. None timed out; why they were slow was not examined.
- **Why it matters:** the next red local run that is not a real failure would have come from one of them.
- **What was done:** render less, as proposed: one render per entered text instead of one per character, and a smaller
  audit page in the pagination test. No timeout was raised.
- **Size:** Small.
- **Where it is referenced:** FU-11; [testing.md §9](testing.md#9-how-to-run-the-tests) (practical notes) and
  `CLAUDE.md` (Local pitfalls) give the rule;
  [development.md §13.4](development.md#134-adding-a-frontend-page-or-feature),
  [building-blocks.md](building-blocks.md) and `frontend/README.md` name the helper.

### FU-19: Keep the job lock fresh during one vision OCR call

- **Status:** Done (2026-11-02, pull request #46). Checked with
  `test_ingestion_pipeline.py::test_one_vision_call_longer_than_the_stale_window_keeps_the_job_lock`: one vision
  OCR call takes 20 minutes on the test clock inside the `document.ingest` job, and a second worker runs
  `requeue_stale` after 10 and after 20 minutes. Without the heartbeat the second check re-queued the job
  (`[0, 1]`); with it nothing is re-queued, the page is transcribed once (one `ocr.vision` usage row) and the job
  succeeds on its first attempt. The other vision tests pass unchanged.
- **Raised:** 2026-11-02, in the work on FU-17.
- **Area:** document ingestion (`backend/verdictum/services/ingestion/pipeline.py`), vision OCR fallback.
- **Priority:** Low.
- **Before:** the ingestion job refreshed its lock after every PDF page (`make_heartbeat`, at most once a
  minute), but not during the vision OCR call of a page. That call uses the same SDK client as analysis and
  drafting (600 seconds per attempt, up to 3 retries after timeouts), so it could run longer than `STALE_AFTER`,
  and another worker loop could re-queue the job and transcribe the pages again.
- **Why it matters:** the same double run and double billing as in FU-17, for the vision OCR pages of a scanned
  document (a smaller amount per call).
- **What was built:** the vision OCR call runs inside `jobs.lock_heartbeat` (FU-17); `process_document` and
  `_vision_transcriber` take the ingestion job (`job=`), and `handle_ingest_job` passes it. Without a job (direct
  calls in tests and scripts) nothing changes.
- **Size:** Small.
- **How to check it:** the test above.
- **Where it is referenced:** FU-17 below; [ai-costs.md §3, "Retries"](ai-costs.md#retries);
  [ai-pipeline.md §16](ai-pipeline.md#16-known-limitations-and-next-steps) ("Job lock for long AI jobs");
  [architecture.md](architecture.md) (document ingestion); [workflows.md](workflows.md) (stale lock).

### FU-17: Keep the job lock fresh during one long AI call

- **Status:** Done (2026-11-02, pull request #46). The gap was confirmed first: the five new job tests below
  (analysis twice, draft, revision, and the vision OCR test of FU-19) all failed while the calls ran without the
  heartbeat (the lock was not refreshed during the call, and in the vision OCR test a second worker re-queued the
  running job after 20 minutes). After the change they pass. Checked with:
  `test_analysis_job.py::test_one_ai_call_longer_than_the_stale_window_keeps_its_lock` (one analysis call takes 30
  minutes on the test clock, twice `STALE_AFTER`; another worker's `requeue_stale` after 10, 20 and 30 minutes
  re-queues nothing; one call, one usage row, the job `succeeded` on its first attempt),
  `test_drafts_jobs.py::test_one_section_call_longer_than_the_stale_window_keeps_its_lock` and
  `::test_one_revision_call_longer_than_the_stale_window_keeps_its_lock` (every section call of a draft and of a
  revision takes 20 minutes; nothing re-queued, no section written twice),
  `test_analysis_job.py::test_the_heartbeat_ends_with_a_failed_ai_call` (a call that fails after 20 minutes stops
  the heartbeat thread, and the retry releases the lock), and in `test_jobs.py`: one step of 30 minutes keeps its
  lock; the heartbeat stops when the step returns and when it raises, after which the lock ages and the job of a
  worker that died is still re-queued at 16 minutes (and not at 14); it never takes back a job that someone else
  marked succeeded, failed or re-queued, or that another run claimed again (another worker, or the same worker on
  the next attempt): it stops by itself and leaves the row as written; no heartbeat without a claimed job or
  without a second connection (a session bound to one connection, in-memory SQLite); a failed update is logged
  (error type only) and tried again. On PostgreSQL, as the application role with Row-Level Security in force,
  `test_postgres_job_heartbeat.py` runs the same long step while the job's session holds an open transaction under
  the tenant, checks that every heartbeat transaction has `app.firm_id` set to the job's firm, and that a re-queued
  job is not taken back. The heartbeat thread uses the test clock; the tests move the clock and wait a few
  milliseconds of real time for the beat, so nothing sleeps for minutes. The review of the change found
  [OB-6](open-bugs.md#ob-6-a-run-whose-job-was-taken-over-still-wrote-the-jobs-final-state) (fixed in the same
  change) and FU-19 (done).
- **Raised:** 2026-11-02, in the work on FU-6.
- **Area:** job queue (`backend/verdictum/jobs.py`), analysis and draft jobs.
- **Priority:** Low.
- **Before:** since FU-6, analysis jobs refreshed their lock before and after their AI call, and draft and
  revision jobs after every section (`jobs.refresh_lock`). One provider call was not covered: the SDK waits up to
  600 seconds per attempt and retries an attempt that timed out up to 3 times (`CLIENT_TIMEOUT_SECONDS`,
  `CLIENT_MAX_RETRIES` in `ai/anthropic_provider.py`), so one call can take up to about 40 minutes, and a streamed
  analysis call with the 32,000-token cap takes longer than a short one. If one call ran longer than 15 minutes
  (`STALE_AFTER`), another worker loop could re-queue the job while it waited, and the second run made the call
  again.
- **Why it matters:** rare (it needs more than one worker loop and a call that hangs in timeouts), but a call made
  by both runs is billed twice when both get an answer.
- **What was built:** `jobs.lock_heartbeat(db, job)`, a context manager around one long step. It starts a
  `LockHeartbeat` thread that sets `locked_at` to now every 60 seconds (`LOCK_HEARTBEAT_INTERVAL_S`, a code
  constant that tests patch, not a setting) through its own database session (sessions are not thread-safe), scoped
  to the job's firm with `set_tenant` like every job session (the `jobs` table itself has no RLS policy). Its
  update matches only while the job is still `running` with the worker id and attempt number it had when the
  heartbeat started; when it matches nothing, the heartbeat stops by itself, so it never brings back a job that
  was finished, failed, re-queued or claimed again. Leaving the `with` block stops the thread, also when the call
  raises (it waits at most 5 seconds, `LOCK_HEARTBEAT_STOP_TIMEOUT_S`). The analysis AI call
  (`services/analysis.py`) and every draft and revision section call (`_Run.call` in `services/drafting.py`) run
  inside it, and the vision OCR call of ingestion since FU-19. Q&A is not a job. No heartbeat runs for a job that
  no worker claimed or when there is no safe second connection (a session bound to one connection, in-memory
  SQLite with `StaticPool`). A longer stale window for the AI job kinds was not chosen: it would also delay the
  recovery of a job whose worker died.
- **Size:** Small.
- **How to check it:** the tests above: one AI call that outlasts `STALE_AFTER` is not re-queued by another
  worker, and a job whose worker died still is.
- **Where it is referenced:** [ai-costs.md §3, "Retries"](ai-costs.md#retries) (updated: only a worker that
  stalls as a whole can still repeat a call);
  [ai-pipeline.md §14 and §16](ai-pipeline.md#16-known-limitations-and-next-steps) ("Job lock for long AI jobs",
  updated to what is left: a worker that stalls as a whole); [testing.md §13](testing.md#13-gaps-and-next-steps)
  (the row "One AI call longer than the stale-lock window" is removed, and §3.2 and §5 name the tests);
  [workflows.md](workflows.md) (stale lock); [development.md](development.md) (background work); FU-6 below;
  [open-bugs.md OB-5](open-bugs.md#ob-5-a-long-analysis-or-draft-job-was-re-queued-while-it-was-still-running)
  (its last open part).

### FU-16: Split the frontend admin API module by area

- **Status:** Done (2026-11-02, pull request #44). `frontend/src/api/admin/` is a folder: `users.ts` (users and
  invitations, 162 lines), `settings.ts` (80), `aiSettings.ts` (79), `taxonomy.ts` (88), `usage.ts` (146, with the
  usage per feature of FU-4), `audit.ts` (98), `jobs.ts` (60), `keys.ts` (`adminKeys`, 21) and `index.ts` (44),
  which re-exports all of them, so every `import … from '…/api/admin'` keeps working. Each area has its own
  endpoint object (`usersApi`, `settingsApi`, …); `index.ts` combines them into `adminApi`, as before. The types,
  endpoint functions, cache helpers and hooks moved line by line (a script checked that every line of the old
  file is in exactly one new module); the hooks call their own area's object instead of `adminApi`. Checked:
  ESLint, `tsc -b --noEmit`, the full `npm test` and `npm run build` pass; no test changed.
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository; the group of admin pages is
  one of the two least connected groups of frontend code).
- **Area:** administration screens (`frontend/src/api/admin/`).
- **Priority:** Low.
- **Before:** `frontend/src/api/admin.ts` had 721 lines: the types of every admin area, the query keys, the
  endpoint functions (`adminApi`), the cache helpers and the TanStack Query hooks for users and invitations,
  settings, AI model settings and taxonomy, and usage, audit and jobs. 30 files in `features/admin/`, `pages/` and
  the tests imported from it.
- **Why it matters:** each admin screen pulled in the types and hooks of all the others, and the file was hard to
  review.
- **What was done:** the proposal as written.
- **Size:** Small.
- **Where it is referenced:** [building-blocks.md](building-blocks.md) (the frontend `api/` row and the admin
  screens) and [security.md](security.md) name the new modules.

### FU-15: Split `seed.py` into a package

- **Status:** Done (2026-11-02, pull request #44). `verdictum/seed/` is a package: `data.py` (the fictional
  demo data of both sets, 385 lines), `preflight.py` (the checks before anything is written, `SeedRefused`, 324),
  `seeder.py` (`Seeder` and `Timeline`, 993), `cli.py` (`build_parser`, `main`, the exit codes, 310),
  `__main__.py` (so `python -m verdictum.seed` runs `cli.main`) and `__init__.py` (the module docstring and the
  re-exported names of `test_seed.py` and `test_legal_profiles.py`, 178). Every top-level statement moved
  unchanged except one: `default_samples_dir` takes `<repo>/samples` from `parents[3]` instead of `parents[2]`
  of its own file, because the file is one folder deeper (no test covered the default before;
  `test_the_default_samples_dir_is_the_repository_samples_folder` does now). `test_seed.py` patched
  `make_engine` and `get_settings` on the old module and read `_describe` and `legal_profiles` from it; those
  four lines now use `verdictum.seed.cli` and `verdictum.seed.seeder`, the modules that look the names up, so the
  patches still take effect. Checked: an AST comparison of the 120 top-level statements; `test_seed.py` and
  `test_legal_profiles.py` pass; `python -m verdictum.seed --help` prints the usage, and a full
  `python -m verdictum.seed` run against a scratch SQLite database (default samples folder, demo AI provider)
  loaded both demo sets and a second run reported them as already loaded; mypy `--strict` and ruff pass. Not
  checked: the `seed` service of a Docker stack (it runs the same `python -m verdictum.seed` command).
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository).
- **Area:** demo seed (`backend/verdictum/seed/`).
- **Priority:** Low.
- **Before:** `seed.py` had 1,925 lines: the fictional demo data (`UserSpec`, `CaseSpec`, `FirmSpec`; lines 179
  to 540), the preflight and sample loading (`check_password`, `load_samples`, `check_contract`; lines 541 to
  803), the `Seeder` class with its `Timeline` (lines 805 to 1662) and the command line (`build_parser`,
  `main`). It runs as `python -m verdictum.seed` from the `Makefile` and the `seed` service of
  `docker-compose.yml`.
- **Why it matters:** the demo data, the safety checks and the seeding steps change for different reasons, and
  the safety checks (refusing production-like settings, password rules) were easy to miss in a long module.
- **What was done:** the proposal as written.
- **Size:** Small to Medium.
- **Where it is referenced:** `CLAUDE.md` (repository layout), [README](../README.md) (repository tree),
  [development.md](development.md), [building-blocks.md](building-blocks.md), [ai-costs.md](ai-costs.md) and
  [requirements-traceability.md](requirements-traceability.md) (FR-31) name the package; FU-14.

### FU-14: Split `services/admin.py` by admin area

- **Status:** Done (2026-11-02, pull request #44). `services/admin/` is a package: `users.py` (231 lines),
  `invitations.py` (144), `settings.py` (173), `ai_settings.py` (142), `usage.py` (293, with the usage report per
  feature of FU-4), `audit.py` (254), `jobs.py` (228), `taxonomy.py` (158), `common.py` (62: the user lookups,
  report dates and the `invalid_period` error that several areas use) and `__init__.py` (146), which re-exports
  every public name of the former module, so `api/admin.py`, `seed/seeder.py` and the tests keep working. The firm
  row lock is `lock_firm` in the new `services/firm_lock.py`, imported by `admin/users.py` and
  `legal_profiles.py`; `admin/settings.py` imports `legal_profiles` at the top, and the two function-level imports
  are gone. The helpers shared between modules have public names now (`day_start`, `user_ref`, `users_by_id`,
  `rowcount`, `invalid_period`, `lock_firm`); every other statement moved unchanged, except the `TYPE_CHECKING`
  import of `InstalledDefaults`, now a normal import. One more change keeps a test meaningful:
  `api/admin.py` passes `batch_size=service.EXPORT_BATCH_SIZE` to the CSV export, as it already passed
  `EXPORT_MAX_ROWS`, so a test that sets the package's batch size still pages through the log (the value is the
  same). Checked: an AST comparison of the 87 top-level statements (equal after the renames, apart from the
  `TYPE_CHECKING` block); no module of the package, `firm_lock.py` or `legal_profiles.py` imports a name that
  starts with `_` from another module or imports inside a function; each module imports on its own in a fresh
  interpreter; the `test_admin_*` modules (unchanged), `test_legal_profiles.py` and `test_seed.py` pass (382
  passed); mypy `--strict` and ruff pass. `test_postgres_profiles.py` called the private `admin_service._lock_firm`
  and now calls `admin_service.lock_firm`; it runs on PostgreSQL only and was not run here.
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository).
- **Area:** administration (`backend/verdictum/services/admin/`, `services/firm_lock.py`,
  `services/legal_profiles.py`, `api/admin.py`).
- **Priority:** Low.
- **Before:** `services/admin.py` had 1,571 lines and about 60 functions in eight sections: helpers, users,
  invitations, settings, AI model settings, usage, audit log, jobs and taxonomy. There was also a cycle:
  `services/legal_profiles.py` imported the private helper `_lock_firm` from `services/admin.py`, which imported
  `legal_profiles` inside two functions to avoid a circular import at load time.
- **Why it matters:** each admin change meant working in one long module, and a private helper used across modules
  hid a dependency.
- **What was done:** the proposal as written, with `common.py` for the helpers several areas share.
- **Size:** Medium.
- **Where it is referenced:** [api.md](api.md), [architecture.md](architecture.md),
  [building-blocks.md](building-blocks.md) (the technical-debt row on the shared private helper was removed),
  [data-model.md](data-model.md), [development.md](development.md),
  [requirements-traceability.md](requirements-traceability.md), [security.md](security.md) and
  [workflows.md](workflows.md) name the new modules.

### FU-13: Move the shared demo text helpers out of `ai/demo/analysis.py`

- **Status:** Done (2026-11-02, pull request #44). The shared helpers and constants moved unchanged into the
  new `ai/demo/text.py`, which imports nothing from the three generator modules: `INDIA_PROFILE`,
  `legal_profile`, the sentence split (`sentence_spans`, `split_sentences`), `find_verbatim`, `window_span`,
  `shorten`, `DEVA_DIGITS` and the India keyword terms (`IN_STOPWORDS`, `TERM_GLOSSARY`, `term_key`,
  `term_counts`, `term_keys`, `cluster_prefix`). `qa.py` and `drafting.py` import them from there; `analysis.py`
  re-exports the names its callers and tests use, so no test changed. Checked: `qa.py` and `drafting.py` import
  nothing from `analysis.py`; the golden snapshots are unchanged and the demo tests (`test_demo_*`,
  `test_drafts_demo.py`, `test_ai_demo.py`, `test_text_scripts.py`, `test_seed.py`) pass; a before-and-after
  comparison of about 490 demo outputs of both profiles (analysis, drafting with revise mode, Q&A) was
  byte-identical; mypy `--strict` and ruff pass.
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository; it reports the import cycle).
- **Area:** offline demo provider (`backend/verdictum/ai/demo/`).
- **Priority:** Low.
- **Before:** `ai/demo/__init__.py` imports `analysis`, `drafting` and `qa` at its end so that their generators
  register themselves; that import is intended and stays. But `qa.py` also imported `INDIA_PROFILE`,
  `legal_profile`, `sentence_spans`, `shorten` and `term_counts` from `analysis.py`, and `drafting.py` imported
  `DEVA_DIGITS`, `INDIA_PROFILE`, `legal_profile`, `term_keys` and `split_sentences` from it. `analysis.py` marked
  these parts as shared ("text helpers (shared with qa)", "India keyword terms (shared)"). So the Q&A and drafting
  generators depended on the analysis generator's module, and the graph reported the cycle `ai/demo/__init__.py`
  → `qa.py` → `analysis.py` → `ai/demo/__init__.py`.
- **Why it matters:** a change to the analysis generator could break Q&A and drafting, and the helpers were hard
  to find.
- **What was done:** the proposal as written: the shared helpers and constants in `ai/demo/text.py`, imported
  by `analysis.py`, `qa.py` and `drafting.py`; the registration import in `__init__.py` kept.
- **Size:** Small.
- **Where it is referenced:** FU-12; [ai-pipeline.md §15](ai-pipeline.md#15-demo-mode) and
  [building-blocks.md](building-blocks.md) name `ai/demo/text.py`.

### FU-12: Split the demo provider's drafting and analysis modules

- **Status:** Done (2026-11-02, pull request #44). Both modules are packages now, with every top-level
  statement moved unchanged (only imports, module docstrings and section comments are new):
  - `ai/demo/analysis/`: `__init__.py` (registers the three generators and re-exports the names callers and
    tests use, 207 lines), `fixtures.py` (228), `samples.py` (251), `heuristics_hu.py` (610), `heuristics_in.py`
    (680), `guidance.py` (the notes and the lawyer's guidance, 175) and `common.py` (passages per document,
    sentences and limits shared by the others, 157).
  - `ai/demo/drafting/`: `__init__.py` (the registered entry point `draft_section` and `draft_section_in`,
    143 lines), `corpus.py` (302), `writer.py` (the output builder, 65), `hu_facts.py` (441), `hu.py` (the
    Hungarian composers, 793), `india_facts.py` (564), `india.py` (the India composers, 800) and `revise.py`
    (revise mode of both profiles, 114).

  Names with a leading underscore are shared only between the modules of their package. The fixture files stay
  in `ai/demo/fixtures/` (the Dockerfile's build check reads them there). One test line changed:
  `test_demo_sample_fixtures_in.py` found the fixture directory next to `analysis.py`, so it now takes it from
  the `verdictum.ai.demo` package and also asserts that the directory holds the documents fixture. Checked: an
  AST comparison of the top-level statements (164 of the analysis module, 163 of the drafting module) found each
  one unchanged in the new modules; a before-and-after comparison of about 490 demo outputs of both profiles
  (analysis, drafting with revise mode, Q&A) was byte-identical; the golden snapshots `hu_demo_analysis.json`,
  `hu_demo_drafts.json` and `hu_demo_qa.json` are unchanged; the `test_demo_*`, `test_drafts_demo.py`,
  `test_ai_demo.py`, `test_text_scripts.py`, `test_ocr_selftest.py` and `test_seed.py` tests pass, and every
  module of both packages imports on its own in a fresh interpreter; mypy `--strict` and ruff pass; no module has
  more than 800 lines.
- **Raised:** 2026-10-30, code structure review (knowledge graph of the repository).
- **Area:** offline demo provider (`backend/verdictum/ai/demo/drafting/`, `ai/demo/analysis/`).
- **Priority:** Low. Code hygiene; the demo output does not change.
- **Before:** the two largest modules of the backend. `ai/demo/drafting.py` had 3,024 lines: helpers, the
  corpus, the Hungarian facts (`Facts`), the output builder, three Hungarian composers (payment demand, statement
  of claim, defence and opinion), revise mode, the India-profile composers (`InFacts`, `InSection`; about 1,250
  lines) and the entry point. `ai/demo/analysis.py` had 2,419 lines (2,077 after FU-13): the sample fixtures,
  sample case recognition and outputs, the generic heuristics, the India heuristics and the registered
  generators. The knowledge graph found the Hungarian facts, the India facts, the India sections and the date
  parsing as separate groups inside them.
- **Why it matters:** a change to one profile meant reading a file that is mostly about the other, and two
  modules of this size are slow to review.
- **What was done:** the proposal, with the parts named above; the names the tests import from
  `verdictum.ai.demo.analysis` and `verdictum.ai.demo.drafting` are re-exported. FU-13 was done first.
- **Size:** Medium.
- **Where it is referenced:** [ai-pipeline.md §15](ai-pipeline.md#15-demo-mode),
  [building-blocks.md](building-blocks.md), [glossary.md](glossary.md) and
  [ADR 0012](adr/0012-offline-demo-provider.md) name the new paths.

### FU-11: Make the slow template-language test reliable under load

- **Status:** Done (2026-11-02, pull request #44). The cause was the typing, not the test's size: `user.type` sends one
  input event per character, and each one re-rendered the whole template editor (every section card, the placeholder
  card, the three category selects, the text areas). In jsdom that cost about 0.1 s per character, several times that on
  a loaded machine, and the editor tests typed 10 to 40 characters each. The tests now put each text into its field in
  one input event (`enter`: click the field, then `user.paste`; since FU-18 the shared `enterText` of
  `frontend/src/test/utils.tsx`); nothing in the editor depends on single keystrokes, and every assertion is unchanged.
  The timeout stays at 15 seconds and the test is not split. Checked: `TemplatePages.test.tsx` alone, on the same loaded
  machine, before and after: the slowest test (edit, reorder and add sections) from 14.8 s to 4.0 s, the India
  template-language test from 6.4 s to 1.5 s, creating a template from 6.5 s to 0.9 s; then three full local `npm test`
  runs with the default number of workers, one after another, each 1,000 of 1,000 passed without a timeout (325.8 s,
  351.1 s and 437.2 s; the slowest `TemplatePages.test.tsx` test took 5.0 s and 8.0 s in the two runs with a JSON
  report). Other tests were then the slowest of the suite (up to 13.3 s for `LoginPage.test.tsx` in the third run):
  [FU-18](#fu-18-keep-the-slowest-frontend-tests-clear-of-the-timeout), done the same day.
- **Raised:** 2026-10-27 and again 2026-10-28, full frontend test runs.
- **Area:** frontend tests (`frontend/src/pages/__tests__/TemplatePages.test.tsx`).
- **Priority:** Low.
- **Before:** a test of `TemplatePages.test.tsx` went over its 15-second timeout in two full local Vitest runs on a
  loaded machine. On 2026-10-28 it was the India template-language test, in a run with the default number of
  workers (`maxWorkers: '50%'` in `frontend/vite.config.ts`); the suite passed with `--maxWorkers=3`, and the file
  passed alone (21 of 21 in 5.7 seconds). On 2026-10-27 one test of the file (not named in the record) timed out
  and passed when the file was run again. In the work on pull request #43 (2026-11-02) a test of the file
  timed out once more, at 15.45 s.
- **Why it matters:** a red local run that is not a real failure costs a rerun and trust in the suite.
- **What was done:** render less: one render per entered text instead of one per character.
- **Size:** Small.
- **Where it is referenced:** the frontend row of the test table in [testing.md](testing.md) (the two runs and the
  fix); [testing.md §9](testing.md#9-how-to-run-the-tests) (practical notes) and `CLAUDE.md` (Local pitfalls) give
  the rule for typing into large forms. The row of [testing.md §13](testing.md#13-gaps-and-next-steps) was removed.

### FU-10: Small clean-ups in the AI model settings code

- **Status:** Done (2026-11-02, pull request #43). Checked: in `backend/`, no quotation of "Claude Haiku 5.5 has
  no server-side fallback" is left (the module docstring of `ai/model_choice.py`, the docstring in
  `tests/test_ai_anthropic_provider.py` and the comment in `tests/test_admin_ai_settings.py` quote Anthropic's
  sentence "Claude Haiku 5.5 has neither server-side fallback nor fallback credit"; so does
  [ai-pipeline.md §3](ai-pipeline.md#3-models-effort-and-other-settings)); the new API test
  `test_models_server_fallback_follows_the_deployment_like_the_features` (Claude API with fallbacks on: Opus 5.5 and
  Sonnet 5.5 `true`, Haiku 5.5 `false`; fallbacks off, Bedrock and the demo provider: all `false`, like the
  features) and the updated `test_get_lists_every_feature_with_default_override_and_effective_value` (with the demo
  provider every model is `false` now; before it was `true` for Opus 5.5 and Sonnet 5.5: an intended change); a
  search for `ai_models.in_use`, and for the `in_use` key in the four `admin.json` files, finds nothing, and the
  frontend parity test passes.
- **Raised:** 2026-10-28, code review and completeness check of pull requests #29 and #31.
- **Area:** `backend/verdictum/ai/model_choice.py`, `services/admin.py`, `schemas/admin.py`, admin translations.
- **Priority:** Low. None of these changes what users see or pay.
- **Before:**
  - **Haiku fallback sentence:** the module docstring of `ai/model_choice.py` and a docstring in
    `tests/test_ai_anthropic_provider.py` quoted Anthropic as "Claude Haiku 5.5 has no server-side fallback", and an
    inline comment in `tests/test_admin_ai_settings.py` repeated it, while ai-costs.md quoted "Claude Haiku 5.5 has
    neither server-side fallback nor fallback credit".
  - **`server_fallback` in `GET /api/admin/ai-settings`:** `features[].server_fallback` took the deployment into
    account (Claude API only, `VERDICTUM_AI_FALLBACKS` on), but `models[].server_fallback` (`AIModelOption`) only
    said whether the model has a fallback at all, also on Bedrock or with fallbacks switched off.
  - **Unused translation key:** `ai_models.in_use` ("In use: {{choice}}") existed in all four `admin.json` files
    but no component used it.
- **What was built:** the exact sentence where it is quoted; `models[].server_fallback` applies the same deployment
  check as `features[].server_fallback` (`services/admin.ai_model_settings`), and both fields are described in the
  schema (`schemas/admin.py`), the frontend type and [api.md §2.11](api.md#211-administration-apiadmin); the key
  `ai_models.in_use` is removed from the four bundles ([translations.md](translations.md)).
- **Size:** Small.
- **How to check it:** as in the status above.
- **Where it is referenced:** this file only.

### FU-7: Count refused attempts only when Anthropic bills them

- **Status:** Done (2026-11-02, pull request #43). Checked with the backend tests of `test_ai_pricing.py` (a
  refusal before any output: `bio`, `frontier_llm` and `reasoning_extraction` charged, `general_harms`, `cyber`, no
  category and an unknown category $0; a refusal after some output charged whatever its category; a refusal on
  Bedrock charged; with the server-side fallback the declined attempt follows its category and the fallback attempt
  is charged at its own model's price, Opus 4.8; a declined attempt with output, or whose outcome is unknown,
  charged; when every attempt declines, each follows its own category) and of `test_ai_anthropic_provider.py` (the
  provider reads the category of a declined attempt from the response's `fallback` block, for each category with
  the fallback; every attempt declined; without a matching `fallback` block the outcome stays unknown and the
  attempt is charged; a refusal without the fallback for `cyber` and `bio`; the same on a streamed request through a
  real SDK client on a mock transport). The existing wire test of the server-side fallback now records the declined
  `cyber` attempt at $0, so its expected cost went from $0.0495 to $0.0375: an intended change. All with fake SDK
  clients; the usage report was not compared with a real Anthropic invoice.
- **Raised:** 2026-10-28, code review of pull requests #27 to #31.
- **Area:** usage and cost recording (`backend/verdictum/ai/pricing.py`, `ai/provider.py`,
  `ai/anthropic_provider.py`).
- **Priority:** Low. The error was on the safe side: the report showed more than the invoice, never less.
- **Before:** `pricing.cost()` priced every attempt of a call, including an attempt the model refused, at its token
  cost. Anthropic bills a refusal that comes before any output only in the categories `bio`, `frontier_llm` and
  `reasoning_extraction` (as of September 2026). Refusals in other categories (`cyber`, `general_harms`, or none)
  are not billed, but Verdictum still counted them, in the usage report and against the firm's budget. The category
  of a call that ended in a refusal was read (`AIRefusalError.category`), the category of a refused attempt followed
  by a fallback attempt was not, and neither was used for pricing.
- **Why it matters:** a firm with many refusals reached its budget a little early, and the usage report did not
  match the invoice.
- **What was built:**
  - `LLMUsage.refusal_category` (`stop_details.category` of a refused response) and, per attempt,
    `UsageIteration.stop_reason` and `refusal_category`: with the server-side fallback every attempt but the last
    declined, and its category is the `trigger.category` of the matching `fallback` content block; the last attempt
    has the response's own stop reason. When the earlier attempts and the `fallback` blocks do not pair up, the
    outcome stays unknown.
  - `BILLED_REFUSAL_CATEGORIES` in `ai/pricing.py` (`bio`, `frontier_llm`, `reasoning_extraction`) with its source,
    Anthropic's *How refusals are billed* (read 2026-11-02, "as of September 2026"), and `unbilled_refusal`: on the
    Claude API a refused attempt without output whose category is not in that set costs $0. An attempt that
    declined after producing output, an attempt whose outcome is unknown and any refusal on Bedrock (billed by AWS
    on its own terms) keep their token price.
- **Size:** Small.
- **How to check it:** a refused `general_harms` attempt costs 0, a refused `bio` attempt costs its tokens, and the
  fallback attempt after it is still charged at its own model's price.
- **Where it is referenced:** [ai-costs.md §2](ai-costs.md#2-model-and-effort-per-feature) ("Server-side refusal
  fallback") and [§3, "Failures and what is charged"](ai-costs.md#failures-and-what-is-charged), both updated;
  [ai-pipeline.md §13](ai-pipeline.md#13-cost-tracking-and-budgets) (price table, "Refusals").

### FU-6: Keep the job lock fresh during long analysis and draft jobs

- **Status:** Done (2026-11-02, pull request #43). The risk was confirmed first: in
  `test_drafts_jobs.py::test_a_long_draft_that_keeps_writing_sections_is_not_requeued` (every AI section takes 10
  minutes on the test clock, and after each section a second worker runs `requeue_stale`) and in
  `test_analysis_job.py::test_a_long_analysis_job_that_makes_progress_is_not_requeued` (preparation, the AI call and
  the source check take 10 minutes each) the second worker re-queued the running job at the 20-minute check, so it
  was recorded as [OB-5](open-bugs.md#ob-5-a-long-analysis-or-draft-job-was-re-queued-while-it-was-still-running)
  and fixed in the same change. After the fix both tests pass (nothing re-queued, every section and the analysis
  call made once, the job `succeeded` on its first attempt), and
  `test_a_dead_draft_job_is_still_requeued_and_resumed` and `test_a_dead_analysis_job_is_still_requeued_and_rerun`
  show that a claimed job without progress is not re-queued at 14 minutes, is at 16, and the next run finishes it.
  The ingestion tests and `test_jobs.py` pass unchanged.
- **Raised:** 2026-10-28, cost notes in ai-costs.md; the review of pull request #29 touched the same path.
- **Area:** job queue (`backend/verdictum/jobs.py`), analysis and draft jobs.
- **Priority:** Medium.
- **Before:** the worker re-queued a running job whose `locked_at` was older than 15 minutes (`STALE_AFTER`,
  `requeue_stale` in `jobs.py`). The ingestion job refreshed its lock during long OCR runs
  (`services/ingestion/pipeline.py`); analysis, draft and revision jobs did not. A draft job that ran longer than 15
  minutes could therefore be picked up a second time while the first run was still going, and some sections could
  be generated, and billed, twice.
- **Why it matters:** double cost and two runs writing to the same draft.
- **What was built:** `jobs.refresh_lock(db, job)` sets `locked_at` to now (and commits, unless the caller commits
  right after). The analysis job calls it before and after its AI call (`services/analysis.py`); draft generation
  and revision set it with every committed section (`_persist_partial` in `services/drafting.py`), without an extra
  commit. Not covered then: one AI call that itself runs longer than 15 minutes, which became follow-up
  [FU-17](#fu-17-keep-the-job-lock-fresh-during-one-long-ai-call), done the same day (pull request #46: a
  heartbeat during every AI call of a job).
- **Size:** Small.
- **How to check it:** the tests above: a job running for longer than `STALE_AFTER` is not re-queued while it makes
  progress, and a really dead job still is.
- **Where it is referenced:** [ai-costs.md §3, "Retries"](ai-costs.md#retries) (updated; the "Possible double
  billing, not tested" item is gone); [testing.md §13](testing.md#13-gaps-and-next-steps) (the row named the
  remaining gap, FU-17, and was removed when FU-17 was done);
  [ai-pipeline.md §14 and §16](ai-pipeline.md#16-known-limitations-and-next-steps) ("Job lock for long AI jobs");
  [open-bugs.md OB-5](open-bugs.md#ob-5-a-long-analysis-or-draft-job-was-re-queued-while-it-was-still-running).

### FU-5: A smaller passage budget when Haiku 5.5 is chosen

- **Status:** Done (2026-11-02, pull request #43). Checked with `test_ai_context_budget.py`: the budget per
  model (Claude Haiku 5.5, its Bedrock id and a dated snapshot 80,000; Opus 5.5, Sonnet 5.5 and Haiku 4.5 the
  deployment's 150,000; a smaller deployment budget applies to Haiku 5.5 too); a question and a facts step on a case
  with about 190,000 estimated tokens of passages, with the firm's choice of Haiku 5.5, through the real provider
  class on a fake SDK client that reports the request's own prompt size: the prompt stays at or below 100,000
  tokens and the usage row is priced at the lower tier (and the budget is logged with the model, without document
  text); with Sonnet 5.5 (Q&A) and Opus 5.5 (analysis) the passages still fill 140,000 to 150,000 tokens. In
  `test_drafts_jobs.py` draft and revision jobs select their passages with 80,000 on Haiku 5.5 and 150,000 on Sonnet
  5.5. The token counts are Verdictum's estimate (`ai/context.estimate_tokens`, which counts more tokens than the
  model's tokenizer); no request reached Anthropic.
- **Raised:** 2026-10-28, cost analysis for the model choice per feature.
- **Area:** passage selection for analysis, drafting, revision and Q&A.
- **Priority:** Medium once a firm uses Haiku 5.5 for a feature; Low before.
- **Before:** `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET` (default 150,000 tokens of case passages) applied to every
  passage-based feature and every model of the deployment. A Haiku 5.5 request whose prompt is above 100,000 tokens
  (cache reads and writes included) pays five times every price, so on a large case a feature set to Haiku 5.5
  always paid the higher rate. The admin card warned about it, but the administrator could not change the budget.
- **Why it matters:** on large cases most of the saving of Haiku 5.5 was lost, without anyone seeing why.
- **What was built:** `model_choice.context_token_budget(settings, model)`: the deployment budget, but at most
  `HAIKU_CONTEXT_TOKEN_BUDGET` (80,000) when the feature's effective model is Claude Haiku 5.5 (also a dated snapshot
  or the Bedrock id). Analysis, draft generation, revision and Q&A take the budget from the model they run on, and
  log it (`analysis.context_budget`, `draft.context_budget`, `qa.context_budget`, with the model and the case or
  draft id). The admin card's Haiku warning says so now (all four languages, [translations.md](translations.md)).
- **Size:** Small.
- **How to check it:** a Haiku 5.5 call on a large case stays at or below 100,000 prompt tokens and is priced at the
  lower tier; the other models still get 150,000.
- **Where it is referenced:** [ai-costs.md §2 and §5.5](ai-costs.md#55-model-options-per-feature-and-their-cost)
  ("Haiku 5.5 and large cases"), updated; [ai-pipeline.md §6](ai-pipeline.md#6-context-selection-and-token-budget);
  the README (AI model and effort per feature).

### FU-4: Raise or split the 16,000-token output cap

- **Status:** Done (2026-11-02, pull request #43). Checked with the backend tests of `test_config.py` (the cap
  per feature: analysis 32,000 and every other feature the global 16,000 by default; an empty value means the global
  cap; values below 256 refused; the compose defaults), `test_ai_anthropic_provider.py` (the streaming threshold
  pinned to the installed SDK's own rule, so 21,333 tokens are sent without streaming and 21,334 streamed; a
  streamed request is the same request with the same usage, its request id taken from the stream; the fallback beta,
  Bedrock and Haiku 5.5 on the streamed path; refusal and truncation detected before the content; Q&A and vision OCR
  with their own caps; failures during a stream mapped: an `error` event `overloaded_error` or `api_error` and a
  dropped connection are retryable, `invalid_request_error` is not; with a real `anthropic.Anthropic` client on a
  mock transport replaying server-sent events: a streamed request without and with the server-side fallback, its
  `usage.iterations` and `fallback` block, a streamed refusal and an `error` event during the stream),
  `test_admin_ai_settings.py` (`max_output_tokens` per feature in `GET /api/admin/ai-settings`),
  `test_admin_usage.py` (`by_feature`: calls and truncated calls per feature), `test_drafts_jobs.py` and
  `test_ai_context_budget.py` (draft, revision and analysis calls send their feature's cap), and the frontend tests
  `AiModelSettingsCard.test.tsx` (the hint at `xhigh` and `max` with the feature's cap, in English and Hungarian,
  none at the other efforts) and `AdminUsagePage.test.tsx` (the table *Cut-off answers by feature* and its empty
  state). Not checked: a facts step on a real large case at high effort, which needs paid calls (part of
  [FU-3](#fu-3-check-sonnet-55-and-haiku-55-per-feature-before-a-firm-moves-off-opus-55)).
- **Raised:** 2026-10-28, cost analysis and code review of the model setting.
- **Area:** AI calls (`VERDICTUM_AI_MAX_OUTPUT_TOKENS`).
- **Priority:** Medium.
- **Before:** `ai_max_output_tokens` (`backend/verdictum/config.py`, default 16,000) was the `max_tokens` of every AI
  call, for every feature and model, and adaptive thinking counts towards it. A call that reaches it stops with
  `max_tokens`, fails with `ai_output_truncated` (`AITruncatedError`) and is still charged. In the cost estimate's
  high case the facts and issues steps need about 19,000 and 18,000 output tokens, above the cap on any model. The
  admin's model setting offers the efforts `xhigh` and `max`, which think longer and so reach the cap sooner. The
  calls were not streamed, and the SDK accepts non-streaming requests only up to 21,333 `max_tokens`.
- **Why it matters:** a large case could fail its facts or issues step and still cost money; an administrator who
  picks `max` effort to get better output could get no output instead.
- **What was built:**
  - A maximum output per feature, `VERDICTUM_AI_MAX_OUTPUT_TOKENS_ANALYSIS`, `_DRAFT`, `_REVISE`, `_QA` and `_OCR`
    (empty: `VERDICTUM_AI_MAX_OUTPUT_TOKENS`), resolved in one place, `model_choice.max_output_tokens`. **Analysis
    defaults to 32,000**, a deliberate default, so that the high case of the estimate fits; every other feature
    keeps the global 16,000. In the Docker stack an unset analysis value gives 32,000 and an empty one the global
    cap.
  - Above 21,333 tokens (`NON_STREAMING_MAX_TOKENS`, the SDK's own limit: 60 minutes × `max_tokens` / 128,000 must
    not exceed its 10-minute timeout) the provider streams the request (`messages.stream(...)`, with the fallback
    beta when it is on, and on Bedrock) and handles the collected message (`get_final_message()`) like a
    non-streamed one: usage and attempts, stop reason, refusal, the served model. Failures during the stream are
    mapped like the same failures before it.
  - In the admin card, a hint at the efforts `xhigh` and `max` that answers can be cut off at the feature's cap,
    with the cap from the new `features[].max_output_tokens` of `GET /api/admin/ai-settings`.
  - In the usage report, `by_feature` (calls and truncated calls per AI feature) and the table *Cut-off answers by
    feature* on *Admin > Usage and costs*. No schema change: the usage rows already record the status `truncated`.
  - Hindi and Marathi texts machine-written ([translations.md](translations.md)).
- **Size:** Medium with streaming.
- **How to check it:** a facts step on a large sample case at high effort finishes without `ai_output_truncated`
  (needs the real API); the usage report shows the truncated share per feature.
- **Where it is referenced:** [ai-costs.md §2](ai-costs.md#2-model-and-effort-per-feature) ("Maximum output"),
  §5.1, §5.4 and [§5.5](ai-costs.md#55-model-options-per-feature-and-their-cost) ("Output cap"), updated;
  [ai-pipeline.md §3](ai-pipeline.md#3-models-effort-and-other-settings) (settings and the streaming note), §4.1, §14
  and §16; [requirements-traceability.md §10](requirements-traceability.md#10-not-yet-implemented-consolidated-list)
  (the streaming row now covers only streaming Q&A answers to the screen); [architecture.md](architecture.md)
  (risk 9); [deployment.md §5.1](deployment.md#51-application-settings-settings-prefix-verdictum_);
  [operations.md §5](operations.md#5-ai-usage-costs-and-budgets); [api.md §2.11](api.md#211-administration-apiadmin);
  the README (AI model and effort per feature).

### FU-2: Alert the firm's administrators when the AI budget is nearly or fully used

- **Status:** Done (2026-11-02, pull request #40). The in-app notice was done on 2026-10-30 (pull request
  #38); the audit entry and the e-mail alert followed on 2026-11-02, at the product owner's request. Checked with
  the backend tests of `test_budget_alerts.py` (90% and then 100% give two alerts, two audit entries and two jobs;
  more usage in the month nothing more; the next UTC month starts again; a jump past both thresholds; no alert
  without a budget, with a budget of 0, or for calls that cost nothing; a budget raised in the month does not alert
  twice; the alert rolls back with the caller's transaction; a failing check keeps the usage row and logs an error
  without amounts; a second claim of the same alert gets nothing; the audit log shows the entry to the firm's own
  administrator only; one e-mail per active administrator in each one's language, with US$ in Hungarian and rupees
  with Indian grouping in English, Hindi and Marathi, and no addresses, names, amounts or the password in the logs;
  the 90% e-mail superseded by the 100% one; nothing sent and `skipped_no_smtp` with e-mail off; no administrator;
  an unreachable server retried without e-mailing anyone twice; a refused address, a refused sign-in and a server
  without STARTTLS; a retried failed job e-mails only the rest; implicit TLS; the error classes of the mail
  module), the PostgreSQL tests of `test_postgres_budget_alerts.py` as the application role (two requests that
  reach the budget at the same time give one alert, one audit entry and one job per threshold; a request that
  waits for the firm lock counts the cost of the one before it; two transactions claiming the same alert get it
  once; another firm and a session without a tenant see no alert; the e-mail job, with its commits between
  messages, under RLS), the migration tests of revision `0005` in `test_migrations.py` (offline SQL, SQLite round
  trip, PostgreSQL downgrade to the exact 0004 schema, `alembic check`), the seeded alert per firm in
  `test_postgres_rls.py`, the settings tests in `test_config.py`, and the frontend test of the audit label in four
  languages (`AdminAuditPage.test.tsx`). The PostgreSQL tests ran locally on PostgreSQL 16 (CI runs 17). The mail
  server was a fake `smtplib.SMTP` throughout: no e-mail was sent to a real server, and nothing was checked in a
  browser or in the Docker stack.
- **Raised:** 2026-10-28, completeness check of pull requests #27 to #31.
- **Area:** administration, usage and costs; outgoing e-mail.
- **Priority:** Medium.
- **Before:** from 2026-10-30 firm administrators saw a notice above every page from 90% of the monthly budget and
  once it was used up (`frontend/src/features/admin/AdminBudgetNotice.tsx`). Verdictum sent no e-mail at all, so an
  administrator who was not signed in heard of it from a lawyer or at the next sign-in, and the moment the budget
  was reached was not in the audit log. "First reached in this month" needed a per-firm marker set race-safely,
  because the spend grows in `record_usage` from several requests and worker jobs at once.
- **Why it matters:** for the firm, all AI work stops until someone notices.
- **What was built:**
  - Done on 2026-10-30 (pull request #38): the in-app notice for administrators on every page from 90% and at 100%
    of the budget, using the `budget` part of `GET /api/admin/usage`.
  - The table `firm_budget_alerts` (migration `0005`, Row-Level Security with the `tenant_isolation` policy and
    grants like every tenant table): one row per firm, UTC month and threshold (90 or 100), unique on
    `(firm_id, month, threshold)`, with the budget and the month's spend at that moment in US$ and what the e-mail
    job did (`email_status`, `emailed_at`, `emailed_user_ids`).
  - After every charged usage row, `record_usage` (`backend/verdictum/services/usage.py`) checks a budget above 0:
    it locks the firm row (`FOR NO KEY UPDATE`, until the caller commits), adds up the month's spend and claims
    each threshold reached with `INSERT … ON CONFLICT DO NOTHING … RETURNING` (`claim_budget_alert`). Only the
    request that created the row writes the audit entry `firm.ai_budget_threshold_reached` (no actor; details:
    threshold, month, budget, spend, alert and usage ids) and queues the job `budget_alert.email`, all in the
    caller's transaction. The check runs in a savepoint: if it fails it is logged and rolled back, and the AI
    request and its usage row are not affected. A budget raised later in the month does not alert a second time for
    a threshold already recorded. Changing the budget is not itself a trigger: a lowered budget is compared at the
    next charged call, and if the spend is already above it, new AI work is refused, so an alert is written only if
    a call that was already running records its cost (the administrator who lowered it sees the notice, and the
    change is audited as `settings.updated`).
  - Outgoing e-mail over SMTP (`backend/verdictum/services/mail.py`, standard library only), off unless
    `VERDICTUM_SMTP_HOST` is set; settings `VERDICTUM_SMTP_PORT`, `_SECURITY` (`starttls`, `tls`, `none`),
    `_USERNAME`, `_PASSWORD`, `_FROM` and `_TIMEOUT_SECONDS` ([deployment.md
    §5.10](deployment.md#510-outgoing-e-mail-smtp)). It is written to be reused by the roadmap item "E-mail
    delivery of invitations, and a password-reset flow", which stays open.
  - The job (`backend/verdictum/services/budget_alerts.py`) e-mails every active administrator of the firm once, in
    that administrator's interface language (en, hu, hi, mr), with the spend and the budget (US$ in Hungarian,
    rupees at `VERDICTUM_USD_INR_RATE` with Indian grouping in the others, as the interface shows them) and links
    to *Usage and costs* and the budget setting. A 90% e-mail not yet sent when the 100% alert exists is not sent
    (`superseded`). Without SMTP the job records `skipped_no_smtp`; an unreachable server is retried with the job
    queue's back-off; a refused address, sign-in or TLS fails the job (`failed`), and an administrator can retry it
    under Admin → Jobs, which e-mails only those who did not get it.
  - The audit log and the jobs page label the new action and job in all four interface languages (2 keys); the
    Hindi and Marathi texts, including the e-mails, are machine-written ([translations.md](translations.md)).
- **Size:** Small (in-app notice); Medium (audit entry, e-mail delivery and alert).
- **How to check it:** with the spend at 90% and at 100% of the budget, an administrator sees the notice on the
  dashboard and on the case screens and a lawyer does not; the audit log has one `firm.ai_budget_threshold_reached`
  per threshold and month, also when two requests reach the budget at the same time; with SMTP configured each
  active administrator gets one e-mail per threshold and month in their own language.
- **Where it is referenced:** [ai-costs.md, "When the firm's AI budget is used
  up"](ai-costs.md#when-the-firms-ai-budget-is-used-up) (updated to describe the audit entry and the e-mail);
  [requirements-traceability.md](requirements-traceability.md) (FR-23, updated; FR-32 now *Partial*). The e-mail
  part was also named in [../CLAUDE.md](../CLAUDE.md), whose list of entries an agent cannot finish alone no
  longer names FU-2.

### FU-1: Tell lawyers before they click that the AI budget is used up

- **Status:** Done (2026-10-30, pull request #39). Checked with the backend tests of `test_ai_available.py` (the
  rule against `check_budget`; the flag for lawyer, assistant and admin after sign-in, MFA verification, the profile
  update and the invitation acceptance, with no amount anywhere in `Me`; per firm; following the budget when an
  administrator raises, zeroes or removes it, while a direct `POST /api/cases/{id}/qa` still gets
  `402 ai_budget_exceeded`), the updated `test_auth_login.py`, a new PostgreSQL test
  (`test_postgres_rls.py::test_ai_available_reads_the_firms_own_usage_under_rls`: the sign-in response reads the
  firm's own usage as the application role under RLS), and the frontend tests of the notice, the disabled buttons
  with their tooltip and the reload of `me` after a 402 on the Q&A, analysis, drafts and draft-editor screens
  (`AiPaused.test.tsx`, `client.test.ts`, `QATab.test.tsx`, `AnalysisTab.test.tsx`, `DraftsTab.test.tsx`,
  `DraftEditorPage.test.tsx`). Not checked in a browser against the Docker stack.
- **Raised:** 2026-10-28, browser test of the budget stop (pull request #31).
- **Area:** case screens (Q&A, analysis, drafting, revision); `/api/auth/me`.
- **Priority:** Medium.
- **Before:** once the firm's monthly AI budget was used up, the *Send question*, *Run analysis* / *Run again*,
  *Generate draft* and *Start revision* buttons stayed enabled, and no screen a lawyer sees mentioned the budget.
  The lawyer learned of it only after clicking, from the `402 ai_budget_exceeded` error box ("The firm's monthly AI
  budget has been used up. Please contact your administrator."). The budget state was only in the administrators'
  `GET /api/admin/usage` (`budget.exceeded`); `/api/auth/me` (`Me` in `backend/verdictum/schemas/auth.py`) and
  `/api/meta` carried nothing about it.
- **Why it matters:** a lawyer may type a long question or fill in a draft dialog and only then hear that it
  cannot run. It also looks like a fault rather than a firm setting.
- **What was built:**
  - `firm.ai_available` in `Me` (`FirmBrief` in `backend/verdictum/schemas/auth.py`), for every role and without
    amounts, computed by `budget_exceeded` in `backend/verdictum/services/usage.py`, which `check_budget` now uses
    too (the rule itself is `over_budget`, also used for `budget.exceeded` of the admin usage report). The sign-in
    and invitation endpoints scope the session to the firm before building `Me`, because the usage rows are under
    RLS; `firm_brief` refuses to run unscoped. The server check and its `402` are unchanged.
  - In the case screens a notice (`common:ai_paused`: "AI features are paused until an administrator raises the
    firm's AI budget.") above the question field, in the run form of each analysis step, under the heading of the
    drafts tab and at the top of the *New draft* dialog, and in the *Revise with AI* box; the four AI buttons are
    disabled with the same text as their tooltip (`frontend/src/components/AiPaused.tsx`, `useAiPaused.ts`).
    Viewers see their usual read-only notes instead.
  - The request helper broadcasts `402 ai_budget_exceeded` like the MFA codes (`AUTH_REFRESH_EVENT` in
    `frontend/src/api/client.ts`), and the auth provider reloads `me`, so the screens follow without a reload.
  - Hindi and Marathi texts machine-written and recorded in [translations.md](translations.md).
- **Size:** Small to Medium.
- **How to check it:** with the budget at 0, a lawyer sees the notice and disabled buttons on every case tab; after
  an administrator raises the budget the buttons work again after the next refetch of `me` (window focus after a
  minute, or a reload); a direct API call still gets `402`.
- **Where it is referenced:** [ai-costs.md, "When the firm's AI budget is used
  up"](ai-costs.md#when-the-firms-ai-budget-is-used-up) (updated to describe the notice).

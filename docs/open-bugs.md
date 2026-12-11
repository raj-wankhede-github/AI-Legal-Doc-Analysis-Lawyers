# Open bugs and known defects

This file lists defects that were found and confirmed but are not fixed yet, usually because the product owner
deferred the fix. It keeps them from being forgotten and gives each one a stable id to refer to.

What goes where:

- **Here:** a concrete wrong result of the product, its fixtures or its tooling (something reads, shows or
  computes the wrong thing), whose fix was left for later.
- **[testing.md §13](testing.md#13-gaps-and-next-steps):** what is not tested or not measured yet (gaps in
  coverage, missing benchmarks). A gap that turns up a concrete wrong result gets an entry here as well.
- **The roadmap** ([../README.md](../README.md#status-and-roadmap),
  [requirements-traceability.md §10](requirements-traceability.md#10-not-yet-implemented-consolidated-list)):
  features and reviews that are not done yet.
- **[follow-ups.md](follow-ups.md):** follow-ups of finished work (smaller features, improvements and clean-ups)
  that give no wrong result today.
- **[security.md](security.md#known-gaps-and-residual-risks):** security gaps and residual risks.

## How to add an entry

1. Take the next free id: `OB-` and the next number. Ids are never reused or renumbered.
2. Add a section `### OB-n: <short title>` under "Open" with the fields below, each checked against the code, the
   fixtures or a recorded measurement.
3. Link the entry from the places that describe the defect, and link those places back in "Where it is
   referenced".
4. When it is fixed, set the status to *Fixed (date, pull request or commit)*, say how the fix was checked, and move
   the section to "Closed". Keep the section, so that links and ids stay valid.

Fields of an entry:

- **Status:** *Open* (and, when the fix was deferred, who deferred it and when) or *Fixed*.
- **Found:** the date, and in which work it turned up.
- **Area:** the part of the product, fixtures or tooling.
- **Severity:** *High* (users get wrong results or data is at risk), *Medium* (wrong results in a narrow case, or
  a workaround is needed) or *Low* (tests, fixtures, tooling or cosmetics; no wrong result for users is known).
- **Description:** what happens, with the exact values seen.
- **Impact:** what it breaks or hides.
- **How to reproduce:** commands and the output that shows the defect.
- **Workaround:** what keeps things working until the fix, or *none*.
- **Where it is referenced:** the files and documents that mention it.
- **Proposed fix:** the next attempt, and what is not a fix.
- **Revisit:** when, or on which trigger, to look at it again.

## Open

OB-29 to OB-31 were found on 2026-12-10 in a dry run of the upload checks, text extraction, chunking and language
detection (without OCR) over the 1,729 PDF and DOCX files of a real DRT practice, on the laptop where it is kept (no
file, name or result of it left that laptop; the counts below are the only record). They are to be fixed in the pull
request that adds her other file types
([FU-55](follow-ups.md#fu-55-her-other-file-types-word-97-documents-photos-archives-and-larger-pdfs)). OB-32 was found
on 2026-12-11 in documenting the filing copy and the PDF export and fixed in the same pull request (under "Closed").
OB-33, reported by the product owner on 2026-12-11, was fixed the same day in a pull request of its own (under
"Closed"). OB-28, found on
2026-11-17 in the capture of the English screenshots, and OB-27, found on 2026-11-16 in the work on FU-34 to FU-48, were
fixed at the product owner's decision; OB-22 to OB-26, found the same day in a scan of the interface by hand (the Docker
stack of `main` in Chrome), were fixed that day (all under "Closed"); the add-on features found in that scan are FU-34
to FU-44 in [follow-ups.md](follow-ups.md). Since the fix of OB-19 the accessibility journeys 47 and 48 accept no
violation: `ALLOW_LIST` in `frontend/e2e/functional/a11y.spec.ts` is empty.

### OB-29: A PDF whose `%PDF-` header follows a few line breaks is refused as an unsupported file

- **Status:** Open.
- **Found:** 2026-12-10, in the dry run over a real practice's files (see "Open").
- **Area:** upload checks and ingestion: `backend/verdictum/services/ingestion/validate.py` (`validate_upload`,
  `detect_kind`).
- **Severity:** Medium.
- **Description:** 27 of the 1,729 files are genuine PDFs whose first bytes are 2 to 9 bytes of CR LF line breaks
  before `%PDF-` (made by iLovePDF, Word 2010 to 2021, several office scanners, iOS and PDF Complete). PDFium opens all
  27, as do PDF readers. `validate_upload` requires the file to start with `%PDF-` and refuses them with
  `415 unsupported_file_type` (`details.reason = "content_mismatch"`); `detect_kind` has the same check.
- **Impact:** the lawyer cannot upload these documents, and the message ("Only PDF and DOCX files can be uploaded")
  does not say why, since the file is a PDF.
- **How to reproduce:** prepend `\r\n\r\n` to any sample PDF (`printf '\r\n\r\n' > x.pdf; cat
  samples/in/01_legal_notice_s138_en.pdf >> x.pdf`) and upload it: `415 unsupported_file_type`, reason
  `content_mismatch`.
- **Workaround:** open and save the PDF again in a PDF reader, or print it to PDF.
- **Where it is referenced:** this entry.
- **Proposed fix:** accept the header within the first 1,024 bytes when only whitespace comes before it (what PDF
  readers accept), in both functions; keep the polyglot protections (a ZIP or HTML prefix stays refused); decide
  whether to store the file as uploaded (same hash, duplicates found as before) or without the prefix. Tests with a
  prefixed fictional PDF.
- **Revisit:** in the pull request of
  [FU-55](follow-ups.md#fu-55-her-other-file-types-word-97-documents-photos-archives-and-larger-pdfs).

### OB-30: An English PDF with a thin layer of junk text gets the Hungarian language warning in an India firm

- **Status:** Open.
- **Found:** 2026-12-10, in the dry run over a real practice's files (see "Open").
- **Area:** language detection at ingestion: `backend/verdictum/services/ingestion/pipeline.py` (`language_evidence`,
  `language_mismatch`).
- **Severity:** Low.
- **Description:** for 3 English PDFs whose text layer is a thin layer of OCR junk, the function-word count detects
  `hu`. `language_mismatch` then reports a mismatch with the chosen `en` (same script, detected language differs), so
  the document gets the `language_mismatch` warning, although Hungarian is not a language of the India profile.
- **Impact:** a misleading warning on the document; nothing else changes (the chosen language is kept).
- **How to reproduce:** `language_mismatch(LanguageEvidence(detected="hu", …), "en")` returns `True` whatever the
  firm's profile; the 3 files are not in the repository.
- **Workaround:** ignore the warning.
- **Where it is referenced:** this entry.
- **Proposed fix:** in a firm whose profile does not allow a detected language (`hu` in the India profile), treat the
  detection as unsure (`None`) for the warning; the Hungarian firm's behaviour and the golden snapshots must not
  change.
- **Revisit:** in the pull request of
  [FU-55](follow-ups.md#fu-55-her-other-file-types-word-97-documents-photos-archives-and-larger-pdfs).

### OB-31: An Office lock file named like a Word document is refused as an unsupported file type

- **Status:** Open.
- **Found:** 2026-12-10, in the dry run over a real practice's files (see "Open").
- **Area:** upload checks: `backend/verdictum/services/ingestion/validate.py`, the upload error texts of the SPA.
- **Severity:** Low.
- **Description:** Word leaves a small lock file `~$<name>.docx` next to an open document (5 in the folder). It is
  not a ZIP, so the upload is refused with `415 unsupported_file_type` (`content_mismatch`), shown as "Unsupported file
  type. Only PDF and DOCX files can be uploaded." for a file whose name ends in `.docx`. (An empty file already gets
  its own message, "The file is empty.")
- **Impact:** a confusing message when a folder is uploaded as it is.
- **How to reproduce:** upload a 162-byte file named `~$test.docx` that is not a ZIP: the message above.
- **Workaround:** none needed; the lock file holds no content.
- **Where it is referenced:** this entry.
- **Proposed fix:** recognise `~$` names (and a non-ZIP `.docx`) and say that it is a Word lock file or a damaged
  document, in all four bundles; or skip lock files when several files are uploaded at once.
- **Revisit:** in the pull request of
  [FU-55](follow-ups.md#fu-55-her-other-file-types-word-97-documents-photos-archives-and-larger-pdfs).

## Closed

OB-8 to OB-15 were found and fixed on 2026-11-05, and OB-21 found on 2026-11-05 and fixed on 2026-11-06, in the work
on the functional browser journeys
([FU-23](follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite)). OB-16 to OB-20,
found in the same work, were fixed on 2026-11-12 (pull request #64). OB-22 to OB-26 were found on 2026-11-16 in a
scan of the interface by hand (the Docker stack of `main` in Chrome) and fixed the same day (pull request
#70). OB-27, found the same day in the work on FU-34 to FU-48, was fixed the next day (pull request
#75). OB-28, found on 2026-11-17 in the capture of the English screenshots, was fixed the same day (pull request #76). OB-32, found on
2026-12-11 in documenting the filing copy and the PDF export, was fixed the same day (pull request #86). OB-33,
reported by the product owner on 2026-12-11, was fixed the same day (pull request #PR).

### OB-33: Marathi OCR reads the letter va as ba on photocopied scans

- **Status:** Fixed (2026-12-11, pull request #PR) at the product owner's request of the same day ("व is treated as
  ब in marathi in most of the cases, can you fix it?", then "yes please build fix as its own PR.",
  [USER_DECISIONS](design/indic/USER_DECISIONS.md#marathi-ocr-va-read-as-ba-2026-12-11)). The fix: scanned Marathi
  pages are read a second time with the more accurate `tessdata_best` `mar` model, and that reading only decides ब
  against व (`VERDICTUM_OCR_CROSS_CHECK`, on by default; `OCR_CROSS_CHECKS` in `backend/verdictum/languages.py`,
  `cross_check_text` and `PageOcr` in `backend/verdictum/services/ingestion/ocr.py`):
  * the api image adds the model as `mar_best.traineddata` (tesseract-ocr/tessdata_best commit
    `e12c65a915945e4c28e237a9b52bc4a8f39a0cec`, file `mar.traineddata`, SHA-256
    `799405456528ffd688bc8173ea9179c0646120436ac35099dccb175c4c70f652`, 13,437,670 bytes, Apache-2.0) with
    `ADD --checksum`, checks it again with `sha256sum -c` and lists the five models as the runtime user (uid 10001),
    as for the Hindi model of OB-1;
  * a Marathi page whose main reading (the Debian "fast" `mar` model with `eng`) holds a ब is read again with
    `mar_best+eng`. The two readings are aligned word by word, then letter by letter inside each differing stretch
    of at most 120 characters, and only a ब of the main reading whose aligned letter in the second reading is व
    becomes व. Nothing else of the second reading is used: the text, its lines and its confidence stay those of the
    main reading, and a व is never turned into ब;
  * where `mar_best` is not installed, the worker start lists it in `ocr.language_pack_missing` and Marathi pages
    are read once, with the warning "ocr cross-check model unavailable; the cross-check is skipped" (once per
    document); a failed second reading keeps the main one. The log records only the number of corrected letters;
  * Hungarian, English and Hindi pages, and Marathi pages without a ब, are read once as before. A page with a usable
    text layer is not OCR'd at all; a broken Marathi text layer (fragmented, Shree-Lipi or Kruti Dev) re-read by
    Tesseract gets the same cross-check.

  How it was checked (2026-12-11):
  * unit tests: `backend/tests/test_ocr_cross_check.py` (the alignment, only ब → व and never the reverse, lines and
    other differences kept, long stretches left alone, only Marathi, the setting, the engine and the allow-list, a
    missing model not retried and logged once, a failed second reading, no text in the log), a scanned Marathi page
    read with `mar+eng` and `mar_best+eng` in `test_ingestion_pipeline.py`, and `test_config.py`,
    `test_worker_ocr_packs.py`, `test_ingestion_extract.py` and `test_ocr_selftest.py`;
  * a fourth fictional OCR proof page, `samples/ocr-smoke/mr_inkspread.pdf` (12 pt, spread ink like a photocopy of
    a photocopy, 200 DPI; [testing.md §3.3](testing.md#33-real-tesseract-tests-and-the-ocr-proof)). In the api image
    the gated self-test reads it at gate CER 0.0153 with all six tokens, among them the व words पावती, वाहनाची and
    सुनावणीचे; with `VERDICTUM_OCR_CROSS_CHECK=false` the gate CER is 0.0209 and those three words are missing (read
    with ब). Its `max_cer` is 0.04 and its tokens are enforced; the three older pages read exactly as before;
  * browser journey 52 (`frontend/e2e/functional/india.spec.ts`): the page, uploaded as Marathi, shows the three व
    words in the viewer and keeps the real ब of जबाब, थकबाकी and बोजा, and a case search for पावती finds it.
- **Found:** 2026-12-11, by the product owner, comparing OCR readings of real Marathi court scans of a pilot user
  with the pages (read locally, not in the repository).
- **Area:** OCR of scanned Marathi documents (`backend/verdictum/services/ingestion/ocr.py`, the Tesseract models of
  the api image).
- **Severity:** Medium (wrong text in a narrow but common case: photocopies, faxes and blurred scans of about 150 DPI).
- **Description:** where spread ink or blur fills in the loop of व, the Debian "fast" `mar` model reads it as ब. On
  the hand-corrected lines of the pilot user's pages (5 of 15 pages, 159 lines, doubtful letters settled in a blind
  check by the product owner) it read 13 of the 152 व as ब; on fictional renders of a photocopy of a photocopy, 12 %
  of the व (57 % in one typeface), for example वकील as बकील and किंवा as किंबा.
- **Impact:** a search for a word with व missed the page (search folds neither letter into the other), quotes in
  answers and drafts carried the misspelling, and the viewer showed the wrong word.
- **How to reproduce (before the fix):** in the api image, `VERDICTUM_OCR_CROSS_CHECK=false python -m
  verdictum.ocr_selftest --fixtures /fixtures`: `mr_inkspread.pdf` misses पावती, वाहनाची and सुनावणीचे.
- **Workaround:** none before the fix (a search with ब instead of व).
- **Measurement (2026-12-11, locally, no cost):** OCR programs compared on the hand-corrected lines (character error
  rate): Surya 2.78 % (its model weights' licence restricts commercial use; about 4 minutes a page on the laptop),
  Tesseract with the Debian "fast" `mar` model 3.02 %, `tessdata_best` `mar` 3.93 %, `tessdata_best`
  `script/Devanagari` 3.94 %, PaddleOCR-VL 4.06 % (about 4 minutes a page), PaddleOCR 4.5 to 5.0 %, EasyOCR 10.6 %,
  the local vision model qwen3.5:4b 13 %. No program that fits the image and runs at Tesseract's speed reads better
  than the fast model, so it stays the main reading. The `tessdata_best` model reads व better but the other letters
  worse, so it only decides ब against व: on the lines it corrected 10 of the 13 misread व and changed none of the 88
  real ब (CER 3.02 % → 2.91 %), at about 3.3 s more per page on the laptop (Tesseract 5.4) and 1.5 to 2.2 s more per
  Marathi proof page in the image (Tesseract 5.3.0). On all 15 pages it changed 0 to 12 letters a page. On the 7
  pages that were not corrected by hand it changed 28 words; in a blind check (each word's two spellings next to its
  crop of the scan, in random order) the product owner judged the corrected spelling right in all 28.
- **Where it is referenced:** [testing.md §3.3](testing.md#33-real-tesseract-tests-and-the-ocr-proof),
  [deployment.md §5.1 and §5.9](deployment.md#59-ocr-languages-and-language-packs), [operations.md](operations.md),
  [ai-pipeline.md](ai-pipeline.md), [architecture.md](architecture.md),
  [ADR 0007](adr/0007-tesseract-ocr-with-vision-fallback.md), [third-party.md](third-party.md),
  [translations.md](translations.md),
  [follow-ups.md FU-66](follow-ups.md#fu-66-the-marathi-cross-check-model-and-the-journey-count-in-ci),
  [../samples/ocr-smoke/README.md](../samples/ocr-smoke/README.md), `backend/verdictum/languages.py`.
- **Proposed fix:** done as described. Not done: a correction from Tesseract's Marathi word list (ब → व where only
  the व spelling is a word) turned real ब into व; switching the main reading to the `tessdata_best`
  model would read the other letters worse; Surya and PaddleOCR-VL take about 4 minutes a page on the laptop (and
  Surya's licence restricts commercial use).
- **Revisit:** when the Tesseract models change, when more real Marathi pages can be measured, or when another letter
  confusion shows up (`OCR_CROSS_CHECKS` takes more letter pairs and languages); Hindi scans were not measured.

### OB-32: The audit log calls every draft export "Draft exported (DOCX)", also a PDF and a filing copy

- **Status:** Fixed (2026-12-11, pull request #86): `auditActionKey` labels `draft.exported` by
  `details.format` and `details.mode` ("Draft exported (PDF)", "Filing copy exported (DOCX)", "Filing copy exported
  (PDF)", new keys in the four bundles); an entry without them, like every earlier one and every Hungarian export, keeps
  "Draft exported (DOCX)". Checked by the Vitest test "names a draft export by its format and copy" of
  `frontend/src/pages/__tests__/AdminAuditPage.test.tsx` (the four labels in one list, the keys in every bundle).
- **Found:** 2026-12-11, in documenting the filing copy and the PDF export.
- **Area:** the audit page of the SPA: `admin:audit.actions.draft_exported` in the four locale bundles,
  `auditActionKey` in `frontend/src/features/admin/adminUtils.ts`.
- **Severity:** Low.
- **Description:** since 2026-12-11 `draft.exported` also records PDF exports and filing copies (details
  `{version_no, format: "docx" | "pdf", mode: "review" | "filing", bytes}`), but the audit page names the action with
  the fixed label "Draft exported (DOCX)" ("Tervezet exportálva (DOCX)" in Hungarian), whatever `format` and `mode`
  say.
- **Impact:** an administrator reading the audit log sees a PDF export or a filing copy listed as a Word export of
  the review copy; the stored details and the CSV export are right.
- **How to reproduce:** in an India-profile firm, export a draft's *Filing copy (PDF)*, then open Administration →
  Audit log: the entry reads "Draft exported (DOCX)".
- **Workaround:** the CSV export of the audit log carries the details.
- **Where it is referenced:** [api.md §5](api.md#5-audit-actions) (the details of `draft.exported`).
- **Proposed fix:** choose the label from `details.format` and `details.mode` in `auditActionKey` (as for
  `auth_login_mfa_pending`), with keys in all four bundles, or drop "(DOCX)" from the label.

### OB-28: At 1440 px the case list of an Indian firm runs past its card

- **Status:** Fixed (2026-11-17, pull request #76) at the product owner's decision of the same day ("fix now.",
  `docs/design/indic/USER_DECISIONS.md`): the user's role is no longer a column of its own but a badge under each case's
  title, next to the *Closed* or *Archived* badge, which screen readers read as "My role: Owner" (*Not a member* for an
  administrator outside the case; the role column did not sort, so no sort was lost). The title column's minimum width
  is 220 px instead of 240, the cells' padding 8 px instead of 10, and the width below which the table scrolls sideways
  880 px instead of 960. Measured on a seeded development stack: the Indian list needs 996 px instead of 1,128 and fits
  its card from a 1366 px wide window, in English, Hindi and Marathi (the card is 1,090 px wide at 1440 px and 1,016 px
  at 1366 px); the Hungarian list needs 886 px instead of 1,014 and fits from 1280 px (930 px). Narrower windows still
  scroll the table sideways. Checked by journey 51, which now asserts that the Indian list fits its card at 1440 and
  1366 px (`expectCaseListFits` in `frontend/e2e/functional/support-g4.ts`), by the changed
  `frontend/src/pages/__tests__/CasesPage.test.tsx` (seven columns in a Hungarian firm, the role in the title's cell
  with its spoken label, no role column header), and by the English and the Indian English screenshot sets, captured
  anew from a freshly seeded Docker stack (03 and 01 show the case list). The Hungarian 03 and the Hindi 01, captured
  earlier, still show the role column (the owner: no new capture).
- **Found:** 2026-11-17, in the capture of the English screenshots (Indian screenshot 01).
- **Area:** `frontend/src/features/cases/CasesTable.tsx` (the case list of the *Cases* page).
- **Severity:** Low.
- **Description:** in a firm with a hearing diary the table had nine columns since the *Next hearing* column of the
  hearing diary (pull request #68) and the sort buttons of FU-39. At a 1440 px wide window the table was wider than its
  card (1,128 px in a 1,090 px card): the last column, *Last updated*, was cut at the card's right edge ("12 Nov 2…")
  and needed a sideways scroll of the table (`Table.ScrollContainer`, `minWidth` 960). Hungarian firms had eight
  columns and fit at 1440 px, but not at 1280 px.
- **Impact:** the date of the last change was hidden until the user scrolled the table sideways; nothing was lost.
- **How to reproduce (before the fix):** sign in as the Indian demo firm's administrator and open *Cases* in a
  1440 × 900 window.
- **Workaround:** scroll the table sideways, or widen the window.
- **Where it is referenced:** [screenshots.md](screenshots.md) (the caption of Indian screenshot 01 and the note on
  the role column), [vision.md](vision.md) §8.4, [testing.md](testing.md) (journey 51).
- **Proposed fix (as first written):** let the case-number, case-type and stage columns take less width (shorter
  headers or a smaller minimum width), or show *Next hearing* and *Last updated* in one column; check the layout at
  1280 and 1440 px.

### OB-27: The Marathi e-mails address the reader with तुम्ही, not the formal आपण of the interface

- **Status:** Fixed (2026-11-17, pull request #75) at the product owner's decision of the same day ("switch now.
  dont wait for FU-9 review.", `docs/design/indic/USER_DECISIONS.md`): the Marathi texts of the four e-mails use आपण,
  आपला, आपल्या and आपल्याला (the verb forms stay the same), and so do the two calendar texts of the Marathi bundle
  that still had तुमच्या (`cases:calendar.description` and `cases:calendar.empty`). Checked by the new
  `backend/tests/test_email_register.py` (every table of e-mail texts of the four modules, tables added later
  included: no informal Marathi or Hindi form, the formal one present) and by the Marathi terminology test of the
  bundles, which now also catches तुमच्या, तुम्हांला and तुझ्या. The texts stay machine-written; the native review of
  [FU-9](follow-ups.md#fu-9-native-speaker-review-of-the-new-hindi-and-marathi-texts) still covers them.
- **Found:** 2026-11-16, in the work on FU-34 to FU-48 (the review of FU-41's e-mail texts).
- **Area:** the Marathi texts of the outgoing e-mails: `backend/verdictum/services/budget_alerts.py` (1 form),
  `draft_emails.py` (7), `email_change_notices.py` (6) and `hearing_reminders.py` (3).
- **Severity:** Low.
- **Description:** the interface's Marathi texts use the formal *आपण* and its forms (`docs/translations.md` §3, "Marathi
  uses the formal *आपण* and polite forms"; checked for the bundles by `frontend/src/i18n/__tests__/terminology.test.ts`,
  "[mr] uses the formal address (आपण), never तू or तुम्ही"). The e-mails written by the backend use तुम्ही, तुमचा,
  तुमच्या and तुम्हाला instead, e.g. the batch-draft e-mail's subject "तुमचा मसुदा तयार आहे". No test covers the e-mails'
  form of address, and translations.md says of the e-mail-change notice that it "addresses the reader with तुम्ही as the
  other Marathi e-mails do".
- **Impact:** a Marathi user reads a formal interface and informal e-mails from the same product; nothing is wrong in
  content.
- **How to reproduce:** `grep -n "तुम्ही\|तुमच\|तुम्हाला" backend/verdictum/services/*.py`.
- **Workaround:** none needed.
- **Where it is referenced:** [translations.md](translations.md) (the e-mail-change notice's paragraph).
- **Proposed fix:** rewrite the Marathi e-mail texts with आपण, आपला, आपल्या and आपल्याला (verb forms stay the same), and
  extend the terminology check to the e-mail texts (a backend test over the four `TEXTS` tables). Best done with the
  native review of FU-9, which would also confirm the register a Marathi law firm expects in e-mails.
- **Revisit:** with FU-9 (the native review of the texts).

### OB-26: The profile says the administrator changes e-mail addresses, but no one can

- **Status:** Fixed (2026-11-16, pull request #70) by making the hint true; the administrator's action itself is
  [FU-41](follow-ups.md#fu-41-let-an-administrator-change-a-users-e-mail-address). The profile now says that e-mail
  addresses cannot be changed in Verdictum yet: lawyers and assistants read that their firm administrator can ask the
  operator of the installation (`account:profile.email_hint`, new value), administrators that the operator can change
  them (`account:profile.email_hint_admin`, new). Checked with the new case *says that e-mail addresses cannot be
  changed in the application yet, to lawyers and to administrators (OB-26)* of
  `pages/__tests__/AccountSecurityPage.test.tsx` and the bundle parity tests. Later the same day FU-41 (pull request #71) added the
  administrators' action and gave both hints their final texts.
- **Found:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** *Account security* › *Profile* (`frontend/src/features/account/ProfileCard.tsx`, the key
  `profile.email_hint` of `frontend/src/i18n/locales/{en,hu,hi,mr}/account.json`); the users API
  (`AdminUserUpdate` in `backend/verdictum/schemas/admin.py`); `backend/verdictum/cli.py`.
- **Severity:** Low.
- **Description:** the profile says "Contact your firm administrator to change your email address." (Hungarian: "Az
  e-mail-cím módosításához forduljon az iroda adminisztrátorához."), to administrators as well. An administrator
  cannot do it: the actions of the *Users* page are the role, deactivate or activate, reset two-step verification,
  sign out the sessions and unlock, `PATCH /api/admin/users/{id}` accepts only `role` and `is_active`, and no CLI
  command (`create-admin`, `expire-invitation`, `expire-lock`) changes an address. An invitation to the new address
  makes a second account, without the case memberships of the first.
- **Impact:** a user whose address changes (a new name, a new firm domain) is sent to an administrator who cannot
  help; only a manual database change by the operator does.
- **How to reproduce:** sign in with any demo account and open *Account security*; as `admin@kovacs-tarsai.example`,
  open *Users* and a user's actions menu.
- **Workaround:** the operator changes `users.email` in the database (lower case, unique), or the firm invites the
  new address and adds the new account to the cases again.
- **Where it is referenced:** [FU-41](follow-ups.md#fu-41-let-an-administrator-change-a-users-e-mail-address).
- **Proposed fix:** make the hint true with FU-41, or, until then, change it in all four bundles to say that the
  address cannot be changed in the application (and whom the administrator can ask). Not a fix: dropping the hint,
  which leaves the user without an answer.
- **Revisit:** with FU-41, or with the password reset of the roadmap (it also turns on the account's e-mail).

### OB-25: The notice after a switch of accounts is in the previous account's interface language

- **Status:** Fixed (2026-11-16, pull request #70). The notices of a switch (`useIdentityChangeWatcher`) and of a
  sign-out that hands over to the next account (`useSignOut`) in `frontend/src/layout/AppLayout.tsx` now get small
  components as their message (`SignedInAsNotice`, `SignedOutSwitchedNotice`) that translate when they render, so the
  text follows the interface language once it has changed to the new account's. Checked with two new cases in
  `layout/__tests__/AppLayout.test.tsx` (a switch from a Hungarian to an English account, and a sign-out of a
  Hungarian account that hands over to an English one, each expecting the English notice and no Hungarian one), which
  fail without the fix, and the rest of that file. The journey with the Indian advocate as the second account that
  [testing.md §13](testing.md#13-gaps-and-next-steps) names is still to be written.
- **Found:** 2026-11-16, in the scan of the interface by hand (see "Open"), in the gap "Switching accounts not driven
  with an account of another interface language" of [testing.md §13](testing.md#13-gaps-and-next-steps).
- **Area:** the account switcher (`frontend/src/layout/AppLayout.tsx`, `useIdentityChangeWatcher`;
  `frontend/src/auth/AuthProvider.tsx`, which sets the account's language with `setLanguage` in an effect).
- **Severity:** Low.
- **Description:** after *Switch account* the dashboard opens in the new account's language, but the notice (shown
  for 8 seconds) keeps the text it got in the language that was active when the account changed. Switching from
  `advocate@deshpande-advocates.example` (Marathi) to `admin@kovacs-tarsai.example` (English) showed "आपण आता Dr.
  Kovács Anna (Kovács & Társai Ügyvédi Iroda) म्हणून साइन इन आहात." on the English dashboard; switching back showed
  "You are now signed in as Adv. Rohan Patil (Deshpande & Associates, Advocates)." on the Marathi one. The hand-over
  notice of *Sign out* (`auth:logged_out_switched`, `useSignOut`) is made the same way and was not checked.
- **Impact:** the message that confirms the switch is in a language the new user may not read. Accounts of one
  language, such as those of the Hungarian firms, are not affected.
- **How to reproduce:** on a seeded stack, sign in as `advocate@deshpande-advocates.example`, add
  `admin@kovacs-tarsai.example` with *Add another account*, switch between the two in the user menu, and read the
  notice at the top right.
- **Workaround:** none needed: the notice closes by itself and only names the account.
- **Where it is referenced:** [testing.md §13](testing.md#13-gaps-and-next-steps) (the row on switching accounts).
- **Proposed fix:** give the notice a small component as its `message` that translates with the current language
  (so it follows the switch), or show it once the new account's language is active; the same for the hand-over
  notice. A Vitest case in `layout/__tests__/` with two accounts of different locales, and the step the gap in
  testing.md §13 already names: the Indian advocate as the second account in a journey, asserting the notice's
  language.
- **Revisit:** with that journey.

### OB-24: The daily cost chart's rupee axis shows uneven amounts

- **Status:** Fixed (2026-11-16, pull request #70). `CostByDayChart` now gets the daily costs in the currency it
  shows (`toDisplayAmount` in `features/admin/adminUtils.ts`: rupees at `usd_inr_rate`, US$ in the Hungarian
  interface and while the rate loads), so the chart chooses its axis steps in rupees; the axis shows whole-rupee steps
  without paise (`formatDisplayAmount` with `axis`, through `yAxisProps.tickFormatter`) and the tooltip two decimals.
  The Hungarian chart is unchanged (US$, steps of 0,70 USD in the scan's data). Amounts stay stored and sent in US$.
  Checked with the new case *gives charts their amounts in the currency shown, with whole-rupee axis steps (OB-24)* of
  `features/admin/__tests__/adminUtils.test.ts` and `pages/__tests__/AdminUsagePage.test.tsx`.
- **Found:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** *Usage and costs* (`frontend/src/features/admin/UsageCharts.tsx`, `CostByDayChart`;
  `frontend/src/i18n/useMoney.ts`).
- **Severity:** Low.
- **Description:** the chart gets the daily costs in US$ and converts only the labels (`valueFormatter` →
  `formatCost(value, money)`), so the axis steps are chosen in US$ and shown in rupees. For the Hungarian demo firm in
  the English interface (period *This month*, 16 November 2026) the axis read ₹0.00, ₹67.16, ₹134.33, ₹201.50 and
  ₹268.66, steps of US$0.70 at 95.95 rupees; in the Hungarian interface the same chart reads 0,00, 0,70, 1,40, 2,10
  and 2,80 USD.
- **Impact:** in the English, Hindi and Marathi interface the axis is hard to read; the bars and the tooltips are
  right.
- **How to reproduce:** on a seeded stack, sign in as `admin@kovacs-tarsai.example` (English) and open *Usage and
  costs*; the axis of *Daily breakdown*.
- **Workaround:** read the amounts from the tooltips.
- **Where it is referenced:** this file only.
- **Proposed fix:** when `money.currency` is `INR`, hand the chart the amounts in rupees (US$ × `usd_inr_rate`) and
  format them without a second conversion, whole rupees on the axis; a Vitest case on the data or ticks the chart
  gets. Rounding the converted labels is no fix (the steps stay uneven). Amounts stay stored and sent in US$.
- **Revisit:** with the next change to the usage page.

### OB-23: The questions-and-answers page does not scroll to an answer when it arrives

- **Status:** Fixed (2026-11-16, pull request #70). `QATab.tsx` now also scrolls when the newest answered exchange
  changes (its id), not only when the number of entries grows, so the page follows the answer that replaces a pending
  question; the first load still does not scroll. Checked with the new case *scrolls to the end when a question is
  sent and again when its answer arrives (OB-23)* of `features/qa/__tests__/QATab.test.tsx` (with `scrollIntoView`
  replaced by a spy), which passes with the fix and fails without it (one call instead of two), and the rest of that
  file.
- **Found:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** the *Questions and answers* tab (`frontend/src/features/qa/QATab.tsx`, the effect on `entryCount`;
  `frontend/src/api/qa.ts`, `useAskQuestion` and `usePendingQuestions`).
- **Severity:** Low.
- **Description:** the tab scrolls to its end when the number of entries grows (`entryCount` = answered exchanges +
  questions still being answered; the code comment says "when a question is sent or answered"). Sending a question
  adds a pending entry, so the page scrolls to it. When the answer comes, `onSuccess` puts the exchange into the
  cached list while the request still counts as pending, and the pending entry goes in the same render, so the count
  does not change and the page does not scroll. Measured on the sample case in a window of 1920 × 953 CSS pixels:
  after the question "Ki a műszaki ellenőr?", `scrollIntoView` ran once (on sending), and with the answer shown the
  page stood at `scrollY` 1767 of 2320, so 553 pixels with the answer and the question box were below the window.
- **Impact:** with the demo provider the answer comes at once and the page seems not to react; with Claude (seconds
  to a minute) the lawyer sees the pending entry and then has to scroll to read the answer and to reach the box for
  the next question. Nothing is lost.
- **How to reproduce:** on a seeded stack, open the sample case's *Questions and answers* tab, scroll to the box, ask
  a question and wait for the answer: the window still ends with the question; `window.scrollY` stays below
  `document.documentElement.scrollHeight - innerHeight`.
- **Workaround:** scroll down, or press End.
- **Where it is referenced:** this file only.
- **Proposed fix:** scroll when the newest answer changes (its id, or a pending question that turned into an
  answer), not only when the count grows; a Vitest case in `features/qa/__tests__/` with `scrollIntoView` mocked (no
  test covers the scrolling today).
- **Revisit:** with the next change to the tab, at the latest with streamed answers (roadmap, "Streaming Q&A answers
  to the screen").

### OB-22: Unnumbered source chips are named with the shortened file name, and chips of one passage look alike

- **Status:** Fixed (2026-11-16, pull request #70). A chip keeps its accessible name, which holds the visible
  chip text (WCAG 2.5.3, label in name), and gets an accessible description (`aria-description`, built in
  `SourceChip.tsx` from the new keys `common:source.chip_description` and `chip_description_no_quote`): the whole
  file name, the location, the check status (verified, unverified or document deleted) and the quote, cut to 160
  characters. Chips that quote one passage now differ in their descriptions, and Q&A chips get the same description.
  The tooltip with the quote opens on keyboard focus as well as on hover. `aria-description` and not a visually
  hidden element, because a chip inside an answer would then be read twice in browse mode and copied with the answer
  text (the case *renders answer blocks as text with inline numbered citation chips* of `QATab.test.tsx` showed the
  extra text); Chrome and Edge expose it to screen readers, and where a browser does not, the name and the tooltip on
  focus remain. The visible chips did not change, so the screenshot baselines stay valid. Checked with three new
  cases in `components/__tests__/SourceDrawer.test.tsx` (the name of a chip with a shortened file name, three chips
  of one passage with three descriptions, the tooltip on focus) and the tests of the analysis, drafts and Q&A
  features.
- **Found:** 2026-11-16, in the scan of the interface by hand (see "Open").
- **Area:** the source chips (`frontend/src/components/SourceChip.tsx`; `shortenFilename` in
  `frontend/src/components/sourceView.ts`) where they carry no number: the analysis results
  (`frontend/src/features/analysis/SourcesLine.tsx`) and the draft paragraphs
  (`frontend/src/features/drafts/ParagraphCard.tsx`). The numbered chips of answers (`features/qa/QAExchangeView.tsx`)
  are named with the full file name.
- **Severity:** Low.
- **Description:** a chip without a number shows the file name shortened to 28 characters, and its accessible name is
  built from the same text: "Open source: 01_vallalkozasi_szerzod….pdf · Page 1" instead of the full name
  `01_vallalkozasi_szerzodes.pdf`, which numbered chips use (`source.open_numbered`). When a finding or a paragraph
  cites several quotes of one passage, its chips have the same text and the same name. In the sample case's facts
  analysis the first claim under *Assertions and claims of the parties* has two chips "05_fizetesi_felszolitas.pdf ·
  Page 1" for two different quotes of one passage (ref `S28`, one chunk), and in the draft *Keresetlevél – vállalkozói
  díj megfizetése* the paragraph *Felperes: Építő-Mester Kft. …* has four chips "01_vallalkozasi_szerzod….pdf · Page
  1". The quote that tells such chips apart is shown only in the chip's tooltip, which opens on mouse hover (the
  Mantine default; not on keyboard focus).
- **Impact:** a screen reader reads a cut-off file name and several identical buttons; a keyboard user sees several
  identical chips and has to open each drawer to find a quote. With a mouse the tooltip shows it. No source is cited
  wrongly.
- **How to reproduce:** on a seeded stack, sign in as `admin@kovacs-tarsai.example`, open the sample case
  *Építő-Mester Kft. kontra Lakóház Beruházó Zrt.*, tab *Analysis*, section *Assertions and claims of the parties*
  (or tab *Drafts*, *Keresetlevél*), and list the buttons in the browser's accessibility tree.
- **Workaround:** open the chip: the drawer shows the whole file name and the quote.
- **Where it is referenced:** this file only.
- **Proposed fix:** name a chip with the full file name and the location, as `source.open_numbered` does; tell chips
  of one passage apart (a running number such as "· Page 1 (2)", or the quote's first words in the accessible name);
  let the tooltip open on focus as well (`events={{ hover: true, focus: true, touch: false }}`). Cases in
  `components/__tests__/SourceChip.test.tsx`; journeys 47 and 48 must stay green. Merging the chips of one passage
  into one chip is a fix only if its drawer then shows every quote.
- **Revisit:** with the next accessibility work, at the latest before a formal WCAG audit
  ([requirements-traceability.md](requirements-traceability.md) NF-21).

### OB-20: An empty scanned page whose OCR run failed gets no explanation

- **Status:** Fixed (2026-11-12, pull request #64). The viewer (`PageTextView` in
  `frontend/src/features/documents/DocumentViewer.tsx`, its new prop `ocrFailed` computed in `DocumentPage.tsx`)
  now shows `documents:viewer.empty_page_ocr` also on an empty page of method `text` in a document with the warning
  `ocr_failed`. An empty page of method `ocr` (a blank page Tesseract did read) or `vision` (a blank page the vision
  fallback read) still shows only "This page has no extractable text.", and `ocr_unavailable` and
  `ocr_language_unavailable` keep the rule of OB-13. Checked against ingestion: `ocr_failed` comes only from
  `PageOcr.recognize()` (`backend/verdictum/services/ingestion/ocr.py`), for a page whose text layer is too thin
  (`_extract_page` in `extract_pdf.py`), and such a page keeps the method `text` only when neither Tesseract nor
  vision read it. The backend needed no change: the API already sends the document's warnings and the page's
  method. Checked with two new cases of `pages/__tests__/DocumentPage.test.tsx` (an empty page of method `text` with
  `ocr_failed` shows the explanation, which failed before the fix; a blank page of method `ocr` with `ocr_failed`
  does not), with a scripted check in Chromium on a development stack (SQLite, the demo provider, no Tesseract) that
  opened the seeded scan `03_vegszamla_szkennelt.pdf` with only its document response's `warnings` rewritten to
  `ocr_failed` (the explanation showed with the page method `text`, not with `ocr`, and not with the fix reverted),
  and with journeys 02 to 04 and 40 to 42, which open the viewer, on that stack: all passed on 2026-11-12. No
  journey can make Tesseract fail on a page, so none covers this case.
- **Found:** 2026-11-05, in the fix of OB-13.
- **Area:** the document viewer (`frontend/src/pages/DocumentPage.tsx`, `ocrUnavailable`;
  `frontend/src/features/documents/DocumentViewer.tsx`, `PageTextView`); ingestion
  (`backend/verdictum/services/ingestion/ocr.py`, `recognize`).
- **Severity:** Low.
- **Description:** when Tesseract timed out or crashed on a page, `recognize()` kept the empty text layer with the
  method `text`, and the document got only the warning `ocr_failed`. The viewer then showed "This page has no
  extractable text." and the *Text recognition failed* badge, but not the explanation
  `documents:viewer.empty_page_ocr` ("The text of this scanned page could not be recognised, so the page is not
  included in analyses."), which since OB-13 appeared for `ocr_unavailable` and `ocr_language_unavailable` only.
- **Impact:** the page itself said only that it had no text; that it was left out of analyses was said only in the
  tooltip of the *Text recognition failed* badge.
- **How to reproduce (before the fix):** a document with the warning `ocr_failed` and an empty page of method `text`
  (the new case *explains an unreadable scan: an OCR run that failed on the page* of `DocumentPage.test.tsx` showed
  the page without the explanation).
- **Workaround:** none needed after the fix.
- **Where it is referenced:**
  [OB-13](#ob-13-without-tesseract-an-unreadable-scanned-page-never-showed-its-explanation),
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05) (15a).

### OB-19: Hungarian *Törlés* in the documents table is named with another word form

- **Status:** Fixed (2026-11-12, pull request #64). The Hungarian accessible name of the documents table's delete
  button, `documents:list.delete_label`, now starts with the word the button shows: "Törlés: {{name}}" ("Törlés:
  01_vallalkozasi_szerzodes.pdf"), no longer "{{name}} törlése". A check of every `aria-label` built from a UI text
  found the same pattern on three more buttons, in Hungarian only, and their names now start with the visible word
  too: `cases:members.remove_label` (*Eltávolítás* in a case team) "{{name}} eltávolítása az ügyből" became
  "Eltávolítás az ügyből: {{name}}", `admin:invitations.revoke_label` (*Visszavonás* of a pending invitation) "{{email}}
  meghívójának visszavonása" became "Visszavonás: {{email}} meghívója", and `admin:jobs.retry_label` (*Újraindítás* of
  a failed job) "{{kind}} feladat újraindítása" became "Újraindítás: {{kind}} feladat"
  ([translations.md](translations.md)). The visible Hungarian texts and the English, Hindi and Marathi names did not
  change. The other names passed the check: icon-only buttons show no text, the links to a case, document, draft or
  template show the title or file name their name contains, and *Kijelentkeztetés: {{device}}* already started with
  its word. Checked with the new Vitest file `src/i18n/__tests__/labelInName.test.ts` (in all four languages, the
  names of these four buttons and of the sessions' *Sign out* contain the visible text as whole words; it failed for
  the four old Hungarian names), with the updated cases of `DocumentsTab.test.tsx`, `MembersTab.test.tsx`,
  `AdminUsersPage.test.tsx` and `AdminJobsPage.test.tsx` (the new name, and the button shows its word), with a
  scripted axe run of `label-content-name-mismatch` in Hungarian on a development stack (SQLite, the demo provider:
  nine violations with the old names, on the five delete buttons of the sample case's documents, the three remove
  buttons of its team and the revoke button of the seeded invitation, and none with the new ones; the stack had no
  failed job, so the retry button was checked in Vitest only), and with journeys 47 and 48 on that stack after the
  last `ALLOW_LIST` entry was removed: both passed on 2026-11-12. Journeys 11, 27, 31 and 34, which press these
  buttons, run in English and take the names from the bundles, so they needed no change.
- **Found:** 2026-11-05, journey 48 (`label-content-name-mismatch`, serious), on the sample case's documents in
  Hungarian.
- **Area:** the documents table (`frontend/src/features/documents/DocumentsTable.tsx`, `aria-label` from
  `documents:list.delete_label`; `hu/documents.json`); the same pattern in the case team (`MembersTab.tsx`), the
  pending invitations (`InvitationsPanel.tsx`) and the job monitor (`JobsTable.tsx`; `hu/cases.json`,
  `hu/admin.json`).
- **Severity:** Low.
- **Description:** in Hungarian the delete button showed "Törlés" and was named "<file> törlése" (another form of
  the word). axe compares the visible text and the name word by word, so the visible word was not part of the name.
  English, Hindi and Marathi passed. The same pattern (`<object> <verb>-e`) named three more Hungarian buttons, on
  pages that the journeys do not audit in Hungarian.
- **Impact:** speech-input users of the Hungarian interface.
- **How to reproduce (before the fix):** remove the entry built with `ariaLabelOf('documents:list.delete_label', …)`
  from `ALLOW_LIST` and run journey 48.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** `frontend/e2e/functional/a11y.spec.ts` (its `ALLOW_LIST` entry and the helper
  `ariaLabelOf` are removed; the list is empty), [frontend/e2e/README.md](../frontend/e2e/README.md#accessibility-axe),
  [testing.md §13](testing.md#13-gaps-and-next-steps), [translations.md](translations.md) (the four keys),
  [requirements-traceability.md](requirements-traceability.md) (NF-21 and §10), [architecture.md](architecture.md)
  (risk 4), [vision.md](vision.md) and the roadmap of [README.md](../README.md#status-and-roadmap).

### OB-18: The version buttons of a draft's history are named "View vN" but show "vN" and the source

- **Status:** Fixed (2026-11-12, pull request #64). Each version button of a draft's history (the `UnstyledButton` in
  `frontend/src/features/drafts/VersionHistory.tsx`) is named by the text it shows first, the version and its source,
  then by what it does: `drafts:history.show` takes the source label the badge shows (`drafts:source.*`) as
  `{{source}}` and is "v{{version}}, {{source}}: view this version" in English ("v3, Manual edit: view this
  version"), "v{{version}}, {{source}}: a verzió megtekintése" in Hungarian, "v{{version}}, {{source}}: यह संस्करण
  देखें" in Hindi and "v{{version}}, {{source}}: ही आवृत्ती पाहा" in Marathi, so the visible text comes first in each
  language ([translations.md](translations.md)). A space now separates the version from the badge: axe joins the text
  of the two as it is ("v3Manual edit"), and "v3manual" is no word of the name. A flex container does not render text
  that is only white space, so nothing moves. Checked with the Vitest case *names each version button with the text
  it shows first, the version and its source (OB-18)* in `src/features/drafts/__tests__/VersionHistory.test.tsx`, in
  the four languages (the name, the button's text with the space, and that the name starts with the words the button
  shows; it fails with the old name and without the space), with a scripted axe run of `label-content-name-mismatch`
  on the sample case's revised draft of a development stack (three violations with the old name "View vN", three
  with the new name but without the space, none with both; none on the Indian demo firm's Marathi draft), and with
  journeys 47 and 48 on that stack (SQLite, the demo provider) after the `drafts:history.show` entry of `ALLOW_LIST`
  was removed: both passed on 2026-11-12. Journeys 06 and 32, which open version 1 by its button's name (now with the
  source *AI generation*), passed on that stack the same day.
- **Found:** 2026-11-05, journeys 47 and 48 (`label-content-name-mismatch`, serious), in English and Marathi.
- **Area:** the draft editor's version history (`frontend/src/features/drafts/VersionHistory.tsx`, `aria-label` from
  `drafts:history.show`).
- **Severity:** Low.
- **Description:** a version button showed "v3 Manual edit"; its name was "View v3". The badge text was not part of
  the name, and in Marathi the words of the name ("v1 पाहा") came in another order than the visible text.
- **Impact:** every version button, in all four languages.
- **How to reproduce (before the fix):** remove the entry built with `ariaLabelOf('drafts:history.show', …)` from
  `ALLOW_LIST` and run journeys 47 and 48.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** `frontend/e2e/functional/a11y.spec.ts` (its `ALLOW_LIST` entry is removed),
  [frontend/e2e/README.md](../frontend/e2e/README.md#accessibility-axe), [testing.md
  §13](testing.md#13-gaps-and-next-steps), [translations.md](translations.md) (`drafts:history.show`),
  [requirements-traceability.md NF-21](requirements-traceability.md#42-language-quality-and-engineering), journeys 06
  and 32 (`frontend/e2e/functional/ai.spec.ts`, `cases.spec.ts`; the button's name).

### OB-17: The analysis steps' accessible names leave out the step number their icon shows

- **Status:** Fixed (2026-11-12, pull request #64). The step buttons of the analysis stepper (`Stepper.Step` in
  `frontend/src/features/analysis/AnalysisTab.tsx`) have no `aria-label` any more, so each is named by the text it
  shows: the label, then the state ("2. Legal issues Completed"; the browser puts a space between the two lines). The
  icon with the step number (or the state's check or exclamation mark) stays `aria-hidden`, so the name holds one step
  number, not two. axe's `label-content-name-mismatch` checks only controls with an `aria-label` or
  `aria-labelledby`, so the steps are out of its scope, and WCAG 2.5.3 is met because the name is the visible text.
  Hiding the icon's number alone would not have been enough: it was already `aria-hidden`, and axe compares the text
  on screen (the hidden icon included). Checked with the Vitest case *names each step by the text it shows, without
  the number of its hidden icon (OB-17)* in `src/features/analysis/__tests__/AnalysisTab.test.tsx` (no `aria-label`,
  the icon `aria-hidden`, the name is the label and the state; jsdom loads no CSS and joins the two without the space;
  this case and the layout case fail with the old `aria-label`), with a scripted axe run of
  `label-content-name-mismatch` on the sample case's analysis tab of a development stack (three violations with the
  old `aria-label`, none without; Chromium names the buttons "1. Facts and parties Completed" and so on, at 1440 and
  375 px), and with journey 47 on that stack (SQLite, the demo provider) after the `data-step` entry of `ALLOW_LIST`
  was removed: it passed on 2026-11-12. The journeys that select a step by its name, 04, 08 and 35 (now
  `<label> <state>` instead of `<label>: <state>`), passed on that stack the same day.
- **Found:** 2026-11-05, journey 47 (`label-content-name-mismatch`, serious), on the sample case's analysis tab.
- **Area:** the analysis stepper (`frontend/src/features/analysis/AnalysisTab.tsx`, `Stepper.Step`, which had the
  `aria-label` `${label}: ${description}`).
- **Severity:** Low.
- **Description:** a step button showed its icon's number, the label and the state ("2 2. Legal issues Completed");
  its accessible name was "2. Legal issues: Completed", without the icon's number.
- **Impact:** the three steps (`data-step` facts, issues and evidence), in every language.
- **How to reproduce (before the fix):** remove the entry for `data-step` from `ALLOW_LIST` and run journey 47.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** `frontend/e2e/functional/a11y.spec.ts` (its `ALLOW_LIST` entry is removed),
  [frontend/e2e/README.md](../frontend/e2e/README.md#accessibility-axe), [testing.md
  §13](testing.md#13-gaps-and-next-steps), journey 04 in [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright) (the step's name), [requirements-traceability.md
  NF-21](requirements-traceability.md#42-language-quality-and-engineering).

### OB-16: The user menu's visible text starts with initials that its accessible name leaves out

- **Status:** Fixed (2026-11-12, pull request #64), with the person icon that the product owner chose that day ("OB-16
  go with the person icon";
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#open-bugs-ob-16-to-ob-20-and-follow-ups-fu-25-to-fu-32-2026-11-12)).
  Two changes in `UserMenu` (`frontend/src/layout/AppLayout.tsx`): the avatar shows Tabler's `IconUser` instead of the
  initials (it keeps the colour that the name picks, `color="initials"`, and stays `aria-hidden`), and a space
  separates the name from the firm. The space was needed too: axe joins the text of the two lines as it is, and
  "Dr. Kovács AnnaKovács & Társai Ügyvédi Iroda" contains the word "AnnaKovács", which the name does not; with the
  icon alone, axe still reported the button. A flex container does not render text that is only white space, so
  nothing moves. The visible text is now the name and the firm, which start the accessible name. Checked with the
  Vitest case *names the user menu with the name and firm it shows…* in `src/layout/__tests__/AppLayout.test.tsx`
  (the button's text is the name, a space and the firm; the avatar holds the icon and no text), with a scripted axe
  run of `label-content-name-mismatch` on the dashboard of a development stack (reported with the icon alone, not
  with the space), and with journeys 47 and 48 on that stack (SQLite, the demo provider) after the user-menu entry
  of `ALLOW_LIST` was removed: both passed on 2026-11-12. The other avatars (the account switcher, the phone drawer,
  *Continue as* on the sign-in page) keep their initials; their buttons have no `aria-label` and are named by what
  they show.

  The published screenshots show the initials in the user menu until they are next captured: the English and
  Indian sets were not regenerated for this fix, and the Hungarian set is locked and stays as published
  ([screenshots.md](screenshots.md#screenshots)).
- **Found:** 2026-11-05, journey 47 with axe-core 4.14 (`label-content-name-mismatch`, serious, WCAG 2.5.3 *Label in
  Name*).
- **Area:** the header's user menu (`frontend/src/layout/AppLayout.tsx`, `UserMenu`).
- **Severity:** Low (the name is meaningful; speech-input users who say the visible text may not reach the menu).
- **Description:** the menu button showed the avatar's initials, then the name and the firm (for example "DK Dr.
  Kovács Anna Kovács & Társai Ügyvédi Iroda"). Its accessible name was "User menu"; since 2026-11-05 it is "Dr. Kovács
  Anna, Kovács & Társai Ügyvédi Iroda: user menu" (`nav.user_menu` with the name and firm), and the avatar is
  `aria-hidden`. axe still compared the text on screen, the initials included and the two lines joined without a
  space, so the name did not contain the visible text.
- **Impact:** every signed-in page, in every interface language.
- **How to reproduce (before the fix):** remove the user-menu entry of `ALLOW_LIST['label-content-name-mismatch']`
  and run `npm run e2e -- --grep "47 accessibility"`: the violation named `data-testid="user-menu"`.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** `frontend/e2e/functional/a11y.spec.ts` (its `ALLOW_LIST` entry is removed),
  [frontend/e2e/README.md](../frontend/e2e/README.md#accessibility-axe), [testing.md
  §13](testing.md#13-gaps-and-next-steps),
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#open-bugs-ob-16-to-ob-20-and-follow-ups-fu-25-to-fu-32-2026-11-12),
  [translations.md](translations.md) (`nav.user_menu`), [screenshots.md](screenshots.md#screenshots).

### OB-21: Back pressed right after Sign out left a blank page at the previous page's address

- **Status:** Fixed (2026-11-06, pull request #61), with the other defects of this work (the product owner's answer
  "1a" for the defects found in it). Two changes: the sign-out's move to `/login` is rendered at once
  (`navigate('/login', { replace: true, flushSync: true })` in `useSignOut`, `frontend/src/layout/AppLayout.tsx`, for
  *Sign out* and *Sign out of all accounts*), not as a transition that keeps the previous page on screen while the
  sign-in page's code loads; and the three redirects of the route guard (`frontend/src/auth/RequireAuth.tsx`) are
  keyed by the location (`key={location.key}`), so every location mounts a redirect of its own. Checked with a
  Vitest case in `src/auth/__tests__/RequireAuth.test.tsx` (*redirects again when Back reaches a guarded page before
  the sign-in page has rendered*: it failed without the key, the tab staying at `/cases/7`, and passes with it), and
  with browser journey 19, which now signs out and presses Back without waiting for the *Documents* tab or the sign-in
  page: without the two changes it failed 3 of 3 times in WebKit (Back stayed at `/cases/<id>`); with them it passed
  3 of 3 times each in Chromium, Firefox and WebKit on 2026-11-06.
- **Found:** 2026-11-05, browser journey 19 in the WebKit project (`functional-webkit`): "Back to the case" stayed
  at `/cases/<id>` instead of reaching the sign-in page, in four runs on a development stack. Reproduced the same day
  in Chromium as well.
- **Area:** the sign-out (`frontend/src/layout/AppLayout.tsx`) and the route guard
  (`frontend/src/auth/RequireAuth.tsx`) with React Router 7.18.4's `<Navigate>` and React 19's transitions.
- **Severity:** Low.
- **Description:** *Sign out* on a case's *Documents* tab moved the tab to `/login` (replacing the tab's address).
  Back pressed before the sign-in page had rendered (within a few tens of milliseconds) returned to the previous
  history entry, the case's own page load (`/cases/<id>`), and the page stayed empty: only the notice "You have been
  signed out." showed, with no sign-in form and no redirect (`GET /api/auth/me` answered `401`). A reload led to the
  sign-in page.
- **Cause:** React Router renders its navigations as transitions, and React keeps the previous screen during a
  transition while new content (the sign-in page's lazy module) loads. The guard's `<Navigate to="/login" replace>`
  redirects from an effect that runs again only when its target changes. When Back popped to an entry with the same
  route and target before the sign-in page had been committed, the same `<Navigate>` stayed mounted and redirected no
  more; when the entry was even the one still on screen (the *Documents* tab's own transition had not finished), the
  router's location did not change at all.
- **Impact:** a user who pressed Back at once after signing out saw an empty page until they reloaded or typed an
  address. Nothing of the account was shown: the session had ended and the cache was dropped.
- **How to reproduce (before the fix):** journey 19 as it is now, in `functional-webkit`; or by hand in a throwaway
  Playwright script: sign in as `lawyer@kovacs-tarsai.example`, open the sample case `KT/2026/0412` (a page load),
  click its *Documents* tab, choose *Sign out* in the user menu, and press Back as soon as `location.pathname` is
  `/login` (on 2026-11-05: 11 of 12 tries in WebKit, 8 of 10 in Chromium, 0 of 6 in Firefox).
- **Workaround:** none needed after the fix.
- **Where it is referenced:** `frontend/e2e/functional/accounts.spec.ts` (journey 19), [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright) (journey 19).

### OB-8: After Sign out, the next account to sign in was sent to the previous account's page

- **Status:** Fixed (2026-11-05, pull request #61), at the product owner's answer "1a"
  ([USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05)). `useLogout` and
  `useLogoutAll` (`frontend/src/api/auth.ts`) now mark the tab as signed out here (`markSignedOutHere`, which replaces
  `forgetShownUser`) before `me` becomes `null`; `RequireAuth` and `MfaPage` then send the tab to `/login` without
  `next`, and the mark ends when the layout shows a user again (`rememberShownUser`). The account the tab showed, or
  signed out of, stays the owner of any return path (`returnPathOwner`, also kept for the tab in `sessionStorage`,
  `RETURN_PATH_OWNER_KEY`), and `LoginPage` and `MfaPage` let only that account follow a `next` (the answer "16a");
  any other account lands on the dashboard. *Sign out of all accounts* and *Cancel* on the two-step page with nobody
  left had the same race and follow the same rule; switching accounts is unchanged. Checked with new Vitest cases in
  `layout/__tests__/AppLayout.test.tsx` (the describe *what a sign-out leaves in the address bar*: before the fix 3 of
  its cases failed, the sign-out ending on `/login?next=%2Fcases%2F7%2Fdocuments` and another account landing on
  `/cases/7/documents`), `api/__tests__/auth.test.tsx`, `auth/__tests__/RequireAuth.test.tsx` and
  `pages/__tests__/MfaPage.test.tsx`, each failing with its part of the fix reverted; live on a development stack; and
  in browser journey 19 (*Sign out* on a case's documents page lands on `/login` without `next`, and firm B's admin
  signing in after a typed link lands on the dashboard).
- **Found:** 2026-11-05, in the work on browser journeys 11 to 19 (FU-23).
- **Area:** the sign-out and the route guards (`frontend/src/api/auth.ts`, `auth/RequireAuth.tsx`, `auth/redirect.ts`,
  `pages/LoginPage.tsx`, `pages/MfaPage.tsx`, `layout/AppLayout.tsx`).
- **Severity:** Medium: no data was shown (the server answers `404`), but the next person landed on a not-found page,
  and the address showed the previous user's case id.
- **Description:** *Sign out* from the user menu on any page but the dashboard left the tab on `/login?next=<that
  page>`: when `me` became `null`, `RequireAuth`'s redirect with `next` raced the sign-out's own `navigate('/login')`
  and won. `useLogout` also forgot the shown user, so `returnPathFor` had nobody to compare and let any account follow
  `next`. On a test stack, firm B's admin signing in after firm A's lawyer signed out landed on firm A's
  `/cases/<id>/documents`, against the comments of `LoginPage.tsx` ("another account goes to the dashboard instead")
  and `redirect.ts`.
- **Impact:** a shared computer showed the next user a page of the previous user's case (not found) and its id in the
  address bar.
- **How to reproduce (before the fix):** sign out on `/cases/<id>/documents` and sign in as another account: the
  browser opened that address (3 of 3 times on the test stack; also from `/templates` and `/account/security`).
- **Workaround:** none needed after the fix.
- **Where it is referenced:** [ADR 0017](adr/0017-multiple-signed-in-accounts-per-browser.md),
  [security.md](security.md) (the SPA's sign-out and the control catalogue), [testing.md
  §6.1](testing.md#61-functional-browser-journeys-playwright) (journey 19),
  [follow-ups.md FU-23](follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite),
  [OB-9](#ob-9-back-after-a-sign-out-still-reached-the-sign-in-page-with-the-previous-page-as-its-return-address).

### OB-9: Back after a sign-out still reached the sign-in page with the previous page as its return address

- **Status:** Fixed (2026-11-05, pull request #61), at the product owner's answer "17b". The tab's own sign-out is
  also kept in `sessionStorage` (`SIGNED_OUT_HERE_KEY` in `frontend/src/api/auth.ts`), and `signedOutHere` honours it
  in a later page load reached with Back or Forward (the navigation type `back_forward`, or a page restored from the
  back/forward cache), which then reaches `/login` without `next`; a link typed or pasted into the tab starts a new
  page load that keeps its `next`, for the account that signed out only (OB-8, "16a"). Checked with Vitest cases in
  `api/__tests__/auth.test.tsx` and `auth/__tests__/RequireAuth.test.tsx` (helper `src/test/navigation.ts`) and in
  browser journey 19 (Back within the page load and into an earlier one both show `/login` without `next`).
- **Found:** 2026-11-05, in the live check of the fix of OB-8 on a development stack.
- **Area:** the route guards (`frontend/src/api/auth.ts`, `auth/RequireAuth.tsx`).
- **Severity:** Low (another account no longer followed the address, OB-8; the page was in the browser's own history
  anyway).
- **Description:** the sign-out mark of OB-8's first fix lived only in the page load that signed out. Back across a
  reload (into a page load made before an F5) started a fresh page load that knew no sign-out, so the guard added
  `next` and the address bar showed the signed-out account's earlier page.
- **Impact:** the address bar could show a page, with a case id, of the account that had signed out.
- **How to reproduce (before the fix):** open a case, reload, open another page, sign out, press Back twice:
  `/login?next=…`.
- **Workaround:** none needed after the fix.
- **Where it is referenced:**
  [OB-8](#ob-8-after-sign-out-the-next-account-to-sign-in-was-sent-to-the-previous-accounts-page),
  [ADR 0017](adr/0017-multiple-signed-in-accounts-per-browser.md), [security.md](security.md),
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05).

### OB-10: Accepting an invitation sent one more invitation lookup

- **Status:** Fixed (2026-11-05, pull request #61), at the product owner's answer "1a". `useInvitation`
  (`frontend/src/api/auth.ts`) takes an `enabled` option, and `InviteAcceptPage.tsx` turns the lookup off from the
  moment it submits (`enabled: !(accept.isPending || accept.isSuccess)`); a failed accept turns it on again and shows
  the cached invitation without a new request. Checked with two new cases of
  `pages/__tests__/InviteAcceptPage.test.tsx`: one with a dashboard that loads later, which failed before the fix (the
  invalid-invitation page appeared and a second lookup was sent), and one in which a failed accept keeps the form and
  makes no new lookup; and in browser journey 11, which counts no `GET /api/invitations/{token}` after the accept.
- **Found:** 2026-11-05, in the work on browser journey 11 (FU-23), in the API log of the test stack (every accepted
  invitation was followed within the same second by a `GET /api/invitations/{token}` answered `404`).
- **Area:** the invitation page (`frontend/src/pages/InviteAcceptPage.tsx`, `frontend/src/api/auth.ts`).
- **Severity:** Low.
- **Description:** `useAcceptInvitation`'s `onSuccess` calls `replaceMe`, which drops every cached query except `me`,
  while the invitation page is still shown: the router keeps it until the dashboard's code and texts have loaded. The
  page's lookup then fetched the used invitation again, got `404`, and showed the invalid-invitation page for a
  moment.
- **Impact:** a flash of "This invitation is invalid" after a successful accept, and one more page view against the
  limit of 30 invitation page views per 15 minutes per IP. (In a development build React's StrictMode still sends the
  first lookup twice; a production build sends it once.)
- **How to reproduce (before the fix):** accept an invitation and watch the API log or the network panel.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** [testing.md §6.1](testing.md#61-functional-browser-journeys-playwright) (journey 11).

### OB-11: The document viewer's not-found page for an inaccessible case led to a second not-found page

- **Status:** Fixed (2026-11-05, pull request #61), at the product owner's answer "1a". `DocumentPage.tsx` tells an
  inaccessible case apart the way the draft editor does (`caseGone`: the case answers `404`, or no case id): the
  header's button and the not-found state then offer *Back to cases* (`/cases`, `cases:detail.back_to_list`), and the
  breadcrumbs leave out the case and its *Documents*. A missing document in an accessible case keeps *Back to
  documents*. Checked with two new cases of `pages/__tests__/DocumentPage.test.tsx` (one failed before the fix), live
  on a test stack, and in browser journey 28 (two *Back to cases* links to `/cases`, no link to the case).
- **Found:** 2026-11-05, in the work on browser journey 28 (FU-23).
- **Area:** the document viewer (`frontend/src/pages/DocumentPage.tsx`).
- **Severity:** Low (no data was shown; a cosmetic dead end).
- **Description:** when firm B's admin opened `/cases/<firm A case>/documents/<document>`, the page correctly said not
  found, but both of its links (*Back to documents*, in the header and in the empty state) led to `/cases/<firm A
  case>/documents`, a second not-found page.
- **Impact:** a user who followed a stale or foreign link found no way back but the navigation.
- **How to reproduce (before the fix):** open a document link of another firm and click *Back to documents*.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** [testing.md §6.1](testing.md#61-functional-browser-journeys-playwright) (journey 28).

### OB-12: Retrying a job that no longer exists closed the dialog silently

- **Status:** Fixed (2026-11-05, pull request #61), at the product owner's answer "1a". A *Retry* answered `404` now
  shows a notification (title `admin:jobs.not_retryable.title`, text `admin:jobs.retry_gone`: "The job no longer
  exists, for example because its document was deleted. The list has been refreshed."), which outlives the row and its
  dialog; the list still refreshes through `useRetryJob`'s `onSettled`, and the explanations of `job_not_retryable`
  are unchanged (`frontend/src/features/admin/JobsTable.tsx`). Checked with a new case of
  `pages/__tests__/AdminJobsPage.test.tsx` (it failed before the fix: no notification) and in browser journey 27.
- **Found:** 2026-11-05, in the work on browser journey 27 (FU-23).
- **Area:** the job monitor (`frontend/src/features/admin/JobsTable.tsx`, `frontend/src/api/admin/jobs.ts`).
- **Severity:** Low.
- **Description:** if an administrator clicked *Retry* on a failed job whose document had been deleted meanwhile, the
  API answered `404 not_found`; the list refresh removed the row, and with it the confirmation dialog, before an error
  could show. The dialog vanished without a word.
- **Impact:** the administrator could not tell whether the retry had happened.
- **How to reproduce (before the fix):** open *Admin > Jobs* on *Failed*, delete the failed job's document in another
  tab, then *Retry* the job.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** [testing.md §6.1](testing.md#61-functional-browser-journeys-playwright) (journey 27),
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05).

### OB-13: Without Tesseract, an unreadable scanned page never showed its explanation

- **Status:** Fixed (2026-11-05, pull request #61), at the product owner's answer "15a". The viewer (`PageTextView` in
  `frontend/src/features/documents/DocumentViewer.tsx`, the `ocrUnavailable` prop computed in `DocumentPage.tsx`)
  shows `documents:viewer.empty_page_ocr` on an empty page of a document flagged `ocr_unavailable` or
  `ocr_language_unavailable`, whatever the page's method. Checked against ingestion: without Tesseract (or without the
  language's model) `recognize()` returns the near-empty text layer with the method `text` and adds the warning; with
  Tesseract the page gets the method `ocr` and neither warning, so a blank page Tesseract did read keeps only "This
  page has no extractable text.". Six new cases of `pages/__tests__/DocumentPage.test.tsx` (three show the
  explanation, three do not; two failed before the fix), a live check with the seeded scan
  `03_vegszamla_szkennelt.pdf` on a development stack, and browser journeys 02 and 40 on their branch without
  Tesseract (the Tesseract branch checks that it is absent).
- **Found:** 2026-11-05, in the work on browser journey 40 (FU-23), on a stack without Tesseract.
- **Area:** the document viewer (`frontend/src/features/documents/DocumentViewer.tsx`); ingestion
  (`backend/verdictum/services/ingestion/ocr.py`).
- **Severity:** Low.
- **Description:** the viewer showed the explanation only when the page's method was `ocr` or `vision` and the
  document had `ocr_unavailable`. Without Tesseract, ingestion keeps the page's near-empty text layer, so the method
  stays `text`, and the user saw only "This page has no extractable text." and the warning badge.
- **Impact:** on a deployment without Tesseract, a lawyer was not told on the page that a scanned page is left out of
  analyses.
- **How to reproduce (before the fix):** open the scanned invoice of the Hungarian sample case on a development stack
  without Tesseract.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** [testing.md §6.1](testing.md#61-functional-browser-journeys-playwright) (journeys 02 and
  40), [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05),
  [OB-20](#ob-20-an-empty-scanned-page-whose-ocr-run-failed-gets-no-explanation) (the case it left out, fixed on
  2026-11-12).

### OB-14: An open dialog or drawer gave the page a second banner landmark

- **Status:** Fixed (2026-11-05, pull request #61). Mantine writes a dialog's title row as `<header>` inside `<section
  role="dialog">`, and Chromium exposes it as a second `banner` landmark while the dialog is open. The theme
  (`frontend/src/theme.ts`) now gives `ModalHeader` and `DrawerHeader` the element `div` (`DIALOG_HEADER_ELEMENT`);
  the styling is by class, so nothing looks different. Checked with `components/__tests__/AppMantineProvider.test.tsx`
  (an open modal and an open drawer write the title row as a `div`; both cases failed before the fix) and in browser
  journey 47 (one banner with the new-case dialog open).
- **Found:** 2026-11-05, browser journey 47 (its landmark check, moderate, which fails since the owner's answer
  "12b").
- **Area:** the theme (`frontend/src/theme.ts`).
- **Severity:** Low.
- **Description:** with the new-case dialog open, the page had two banner landmarks.
- **Impact:** screen-reader users who move by landmarks found a second "banner" inside the dialog.
- **How to reproduce (before the fix):** open *Cases > New case* and count the `banner` landmarks.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** [requirements-traceability.md](requirements-traceability.md) (NF-21),
  [follow-ups.md FU-23](follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite),
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05).

### OB-15: Three texts were below the contrast ratio of WCAG AA

- **Status:** Fixed (2026-11-05, pull request #61). Each now reaches at least 4.5:1:
  - *Sign out* and *Sign out of all accounts* in the user menu (`frontend/src/layout/AppLayout.tsx`): Mantine's
    `color="red"` wrote red-6, 3.28:1 on white, in both schemes; they now use the theme's red text colour
    (`SIGN_OUT_TEXT`, red-9 in light, 5.5:1), and `color="red"` stays for the hover background;
  - the method of the current page in the document viewer's page list
    (`frontend/src/features/documents/DocumentViewer.tsx`): dimmed grey on the active navy-light background, 3.72:1;
    it now takes the entry's colour (`PageMeta` with `inheritColor`);
  - the author line of the selected version in a draft's history (`frontend/src/features/drafts/VersionHistory.tsx`):
    dimmed grey on navy-light, 4.45:1; it now uses `SELECTED_META_COLOR` (`--vd-selected-meta`, gray-7 in light,
    `frontend/src/theme.ts`).

  Checked with a new case each in `layout/__tests__/AppLayout.test.tsx`, `pages/__tests__/DocumentPage.test.tsx` and
  the new `features/drafts/__tests__/VersionHistory.test.tsx`, each failing before its fix, a contrast case for the
  new colour in `components/__tests__/AppMantineProvider.test.tsx`, and browser journeys 47 and 48 (axe
  `color-contrast` in light and dark).

  The published screenshots predate the fix and show the old colours: English 25 (the sign-out entries), the
  document viewers (English and Hungarian 06, Indian 04 and 05) and, behind the comparison dialog, English and
  Hungarian 15 ([screenshots.md](screenshots.md#screenshots)). The English and Indian sets change at their next
  capture; the Hungarian set is locked and stays as published.
- **Found:** 2026-11-05, browser journeys 47 and 48 with axe-core 4.14 (`color-contrast`, serious).
- **Area:** the user menu, the document viewer, the draft editor, the theme.
- **Severity:** Low.
- **Description:** see the status: two were dimmed grey on the tinted background of a selected entry, and the red
  sign-out came from a component prop (`color="red"`) that bypasses the theme's red text colour.
- **Impact:** hard to read for users with low vision.
- **How to reproduce (before the fix):** journey 47 failed with `color-contrast` on the three elements.
- **Workaround:** none needed after the fix.
- **Where it is referenced:** [requirements-traceability.md](requirements-traceability.md) (NF-21),
  [follow-ups.md FU-23](follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite),
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05),
  [screenshots.md](screenshots.md#screenshots), [frontend/e2e/README.md](../frontend/e2e/README.md#screenshot-spec).

### OB-7: An administrator's retry of a failed draft job kept the model the job had pinned

- **Status:** Fixed (2026-11-03, pull request #53). Found and fixed in the work on follow-up
  [FU-8](follow-ups.md#fu-8-use-the-batch-api-for-analysis-and-drafting-at-half-price). Before an administrator's
  retry runs, `_plan_domain_reset` in `backend/verdictum/services/admin/jobs.py` now drops the model, effort and
  batch mode the job had pinned from the draft's pending request (`drafting.forget_pinned_choices`); the partial
  results stay, so the finished sections are not written again. Checked with
  `test_drafts_batch.py::test_an_administrators_retry_through_the_api_takes_the_current_model_and_batch_mode`,
  which goes through `POST /api/admin/jobs/{id}/retry`: it failed without the fix (the pinned `ai_choice` was still
  in the request when the retried job ran) and passes with it (the retried job runs on the firm's new model and
  effort and in its new mode). `test_admin_jobs.py` passes unchanged.
- **Found:** 2026-11-03, in the work on FU-8 (how an administrator's retry treats the batch mode a draft job pinned).
- **Area:** the administrators' job retry for draft jobs (`services/admin/jobs.py`, `services/drafting.py`).
- **Severity:** Low. It needs a draft job that failed and a firm whose administrator changed the drafting model or
  effort before retrying it.
- **Description:** a draft generation or revision job keeps the model and effort it started with through automatic
  retries (`ai_choice` in the pending request), and the documentation says that an administrator's retry of a failed
  job is new work that takes the firm's current choice ([api.md](api.md),
  [ai-costs.md §2](ai-costs.md#2-model-and-effort-per-feature),
  [data-model.md](data-model.md)). `_start_run` told the two apart by the draft's state (`failed`), but the retry
  endpoint sets the draft back to `running` before the job runs, so the retried job took the pinned choice. The
  existing test simulated the retry by changing the job row directly and did not see it.
- **Impact:** an administrator who moved drafting to another model (for example away from Claude Haiku 5.5, whose
  refusals have no fallback) and retried the failed job got the old model again.
- **How to reproduce (before the fix):** the test above failed with `AssertionError: assert ('ai_choice' not in
  {... 'ai_choice': {'model': 'claude-haiku-5-5', 'effort': 'low'}, ...})`.
- **Workaround:** none needed after the fix; before it, a new draft instead of the retry.
- **Where it is referenced:**
  [follow-ups.md FU-8](follow-ups.md#fu-8-use-the-batch-api-for-analysis-and-drafting-at-half-price).

### OB-1: Hindi OCR proof page misreads the cheque number

- **Status:** Fixed (2026-11-03, pull request #52). Deferred by the product owner on 2026-10-27 ("thats ok for
  now, but note it down somewhere in any of the file for open bug. … We will revisit this later to fix it.",
  [USER_DECISIONS](design/indic/USER_DECISIONS.md#answers-after-phases-4-and-5-2026-10-27), Q5). On 2026-11-03 the
  product owner answered: "OB-1 - implement (b) now, then decide (c) from the result yourself." (b) was the
  measurement of the next step below, at no cost (see "Measurement" below); the choice of the model, (c), was made
  by the agent under that instruction.

  The fix: the api image reads Hindi with the `tessdata_best` `script/Devanagari` model, saved as
  `hin.traineddata` (tesseract-ocr/tessdata_best commit `e12c65a915945e4c28e237a9b52bc4a8f39a0cec`, SHA-256
  `7ffe34c3cf6d512d2713a83c1f7ca580ae19e2e17d2b71c3f70e225652f907ce`, 28,561,664 bytes, Apache-2.0).
  `backend/Dockerfile` no longer installs `tesseract-ocr-hin`; it adds the file with `ADD --checksum` after the
  Debian packages, checks it again with `sha256sum -c` and lists the four models as the runtime user (uid 10001).
  The CI `backend` job installs the same file over Ubuntu's `hin.traineddata` for its real-Tesseract tests (pull request
  #51). `enforce_must_contain` is `true` for `hi_clean.pdf`, and `max_cer` stays 0.03.
  Marathi, Hungarian and English keep their Debian models; the language codes and the allow-list
  `hun+eng+hin+mar` are unchanged.

  How it was checked (2026-11-03):
  * the api image built from the branch (Docker Desktop with BuildKit accepted `ADD --checksum`; the file
    matched); in it, as uid 10001, `tesseract --list-langs` lists `eng`, `hin`, `hun`, `mar` and `osd`, and
    `hin.traineddata` has the pinned SHA-256;
  * the gated self-test `python -m verdictum.ocr_selftest --fixtures /fixtures` in a read-only container without
    network ended with "all gates passed (3 fixtures)": `hi_clean` found all five tokens at gate CER 0.0058 and
    confidence 94.2; `mr_clean` (0.0015, 94.2) and `mr_degraded` (0.0061, 92.7) read as before;
  * inside the image, the nine OCR-related test modules passed (411 passed, none skipped), among them the seven
    real-Tesseract tests, `test_real_tesseract_reads_devanagari_scans[hi_clean]` with the tokens enforced;
  * the CI job's install step, run as written in an `ubuntu:24.04` container (Tesseract 5.3.4, Ubuntu's
    `tesseract-ocr-hin` replaced by the pinned file, both `sha256sum -c` checks OK): the same seven real-Tesseract
    tests passed, and the gated self-test read all three pages exactly as in the api image;
  * a first build of the change showed why the file is added after apt: when `ADD --chmod=644` created the
    tessdata directories itself, they got mode 0644 too, so uid 10001 saw no model at all, while the build's
    check, run as root, passed. The check now runs as uid 10001.
- **Found:** 2026-10-27, in the phase 4 OCR calibration (WP11, PR #16) of the Hindi and Marathi work.
- **Area:** the Devanagari OCR proof fixtures (`samples/ocr-smoke/`) and the OCR self-test
  (`python -m verdictum.ocr_selftest`); Hindi OCR with the Debian "fast" `hin` model.
- **Severity:** Low. The page passed its gates and the product worked as designed; the defect weakened the proof.
  How often the same model misreads digits on real Hindi scans was not measured.
- **Description (before the fix):** `samples/ocr-smoke/hi_clean.pdf` is a fictional, image-only Hindi page (clean
  300 DPI scan, 15 lines, body text 15 pt). Read with `hin+eng` by Tesseract 5.3.0 (Leptonica 1.82.0, Debian
  "fast" models `1:4.1.0-2`) in the api image, it read the cheque number `004512` (line 3 of `hi_clean.gt.txt`,
  `चेक संख्या 004512 की राशि ₹ 4,50,000 थी।`) as `004542`. It also read `138` (line 14, `धारा 138 …`) as `738` and
  the rupee sign `₹` on line 3 as `F`. Seven runs gave identical results. The page still read at a gate character
  error rate of 0.0058 (0.58 %, within its `max_cer` of 0.03 and the 5 % target), confidence 91.8.
- **Impact (before the fix):** `004512` is one of the page's `must_contain` tokens and was not found, so
  `enforce_must_contain` was `false` for `hi_clean.pdf` in
  [`samples/ocr-smoke/manifest.json`](../samples/ocr-smoke/manifest.json). The self-test (in CI and
  `make ocr-smoke`) and the real-Tesseract test of the proof pages therefore checked the Hindi page by its
  character error rate only. The cheque number was asserted on the Marathi page `mr_clean.pdf` only. For users: a
  number misread on a real Hindi scan is stored wrongly, a search for the right number does not find the page,
  and quote verification cannot notice it, because it checks quotes against the stored text.
- **How to reproduce (before the fix):** build the backend image of a commit before the fix and run
  `make ocr-smoke`, or `python -m verdictum.ocr_selftest --fixtures <folder with samples/ocr-smoke>` inside it:
  the JSON record of `hi_clean.pdf` listed `004512` in `missing_tokens` and still passed. With the fix's manifest
  (`enforce_must_contain` true) and the Debian `hin` model, the self-test exits 1 with
  `FAILED hi_clean.pdf: tokens not found: ['004512']`.
- **Workaround:** none needed after the fix. Before it, the number was checked on `mr_clean` only. On real
  documents, a lawyer should still check important numbers against the original.
- **Where it is referenced:** [`samples/ocr-smoke/manifest.json`](../samples/ocr-smoke/manifest.json) (the flag,
  now `true`); [samples/ocr-smoke/README.md](../samples/ocr-smoke/README.md) (phase 2 values);
  [testing.md §3.3](testing.md#33-real-tesseract-tests-and-the-ocr-proof) (measured numbers, "The Hindi model
  compared") and [§13](testing.md#13-gaps-and-next-steps);
  [deployment.md §5.9](deployment.md#59-ocr-languages-and-language-packs);
  [development.md §9](development.md#9-ocr-tesseract-on-a-developer-machine) (the Hindi model on a developer
  machine); [ADR 0007](adr/0007-tesseract-ocr-with-vision-fallback.md) (amendment of 2026-11-03) and
  [ADR 0015](adr/0015-legal-profiles-and-per-document-content-language.md);
  [design/indic/README.md](design/indic/README.md) (phase 4 OCR calibration);
  [design/indic/USER_DECISIONS.md](design/indic/USER_DECISIONS.md#answers-after-phases-4-and-5-2026-10-27) (Q5);
  the comment above `LOW_CONFIDENCE_THRESHOLDS` in `backend/verdictum/languages.py`; the project
  [README](../README.md#status-and-roadmap). Pinned by
  `backend/tests/test_ocr_selftest.py::test_the_committed_phase_2_manifest_gates_on_the_measured_thresholds`,
  `test_the_image_installs_and_checks_the_four_models_and_imports_the_self_test`,
  `test_ci_installs_the_models_and_runs_the_self_test_in_the_built_image` and
  `samples/source/tests/test_samples_in.py::test_ocr_smoke_manifest_has_the_phase_2_thresholds`.
- **Fix attempt (2026-10-28, branch `fix/ob1-hindi-ocr-proof`; did not fix it):** step 1 of the proposed fix.
  The three pages were regenerated in a scratch folder with `build_ocr_smoke` of `build_in.py` (Chrome
  156.0.8078.48, the pinned Noto Serif Devanagari v2.006) and read in the api image (Tesseract 5.3.0, Debian
  "fast" models) with `python -m verdictum.ocr_selftest --report-only` in a read-only container without network.
  The unchanged generator first rebuilt the committed `hi_clean.pdf`, `mr_clean.pdf` and `mr_degraded.pdf` byte
  for byte, and the committed pages read as recorded above (`004542`, gate CER 0.0058, confidence 91.8). Every
  variant rendered each source line as one line. One run per variant (the reading of a page is deterministic;
  seven identical runs on 2026-10-27); the Hindi page's reading of line 3 and its gate CER:
  * body 13 pt: `004522`, gate CER 0.0232; 14 pt: `00452`, 0.0189; 16 pt: `004522`, 0.0247; 17 pt: `00452`,
    0.0232; 18 pt: `00452`, 0.0247; 20 pt: `00452`, 0.0145 (confidence 91.1 to 91.7);
  * body 15 pt with the Latin text and digits set in Times New Roman (`font-family: "Times New Roman", "Noto
    Serif Devanagari", serif`): `00452`, gate CER 0.0174; the same with Arial: `00452`, 0.0189.

  In every variant the Latin digit `1` is lost or misread (`2`, `4`, dropped), and `138` on line 14 reads as `38`
  or `738`; the Marathi pages kept all their tokens in every variant. The cause is the Hindi model's reading of the
  Latin `1`, not the size or the typeface of the page, and every variant reads the page worse overall than the
  committed one (gate CER 0.0145 to 0.0247 against 0.0058). So nothing was committed except this record: the
  pages, `manifest.json` (`enforce_must_contain` stays `false` for `hi_clean.pdf`) and the numbers in the other
  documents are unchanged. Left to decide: whether the fix is a model change measured on this number (the
  `tessdata_best` `hin` model or the `script/Devanagari` model; whether they read `004512` was never recorded),
  or whether the defect stays accepted as deferred.
- **Measurement (2026-11-03, (b) of the product owner's answer; no cost):** in the api image (Tesseract 5.3.0,
  read-only container without network), `python -m verdictum.ocr_selftest --report-only --tessdata-dir DIR` and a
  scratch script that runs the self-test's own `run_fixture` read the proof pages with copies of the image's
  tessdata in which only `hin.traineddata` was replaced. A `script/Devanagari` model saved as `hin.traineddata`
  reads exactly as `script/Devanagari+eng` (same text and confidence). Every run was identical. On `hi_clean`:
  * Debian "fast" `hin` (the same file as tessdata_fast 4.1.0): line 3 `004542`, line 14 `738`, gate CER 0.0058,
    confidence 91.8;
  * `tessdata_best` `hin`: `00452`, `738`, 0.0073, 91.7; with the `tessdata_best` `eng` as well: `004572`, `38`,
    0.0102, 91.3; `tessdata` 4.0.0 `hin`: `00452`, `738`, 0.0073, 91.1;
  * `tessdata_best` `script/Devanagari`: `004512`, `138`, every token found, 0.0058, 94.2 (one of the two `₹`
    read, as with the Debian model); `tessdata_fast` `script/Devanagari`: `004512`, `138`, every token found,
    0.0044, 93.8 (no `₹` read).

  On 16 further degraded renders of `hi_clean` the Debian model read neither number; both script models read
  `004512` in all 16 and `138` in 15. The `tessdata_best` script model had the lower gate CER than the Debian model
  in 11 of 16 (median 0.0037 against 0.0109), the `tessdata_fast` one the higher in 11 of 16. Used for Marathi as
  well, both script models read `mr_clean` worse (0.0046 and 0.0153 against 0.0015), so Marathi keeps its model.
  The `tessdata_best` script model was chosen: it reads every token, reads the rest of the text better on degraded
  copies and keeps one `₹`, for about 27 MB more and about 1.1 to 1.2 times the time per Hindi page. Details:
  [testing.md §3.3](testing.md#33-real-tesseract-tests-and-the-ocr-proof).
- **Proposed fix:** done as described: the model change measured on this number (the next step of 2026-10-28,
  after step 1, another body size or typeface, had not fixed it). Not done, because it would hide the defect:
  changing the ground truth or dropping `004512` from `must_contain`. The hi/mr threshold 83 was kept; the sweep
  of 2026-10-27 used the Debian `hin` model and stays the record of how 83 was chosen, and a small sample with the
  new model (16 renders) was still separated at 83.
- **Revisit:** whenever the OCR proof pages or the Tesseract models change, and when real Hindi scans can be
  measured ([testing.md §13](testing.md#13-gaps-and-next-steps)).

### OB-6: A run whose job was taken over still wrote the job's final state

- **Status:** Fixed (2026-11-02, pull request #46). Found and fixed in the work on follow-up
  [FU-17](follow-ups.md#fu-17-keep-the-job-lock-fresh-during-one-long-ai-call). `run_job` in
  `backend/verdictum/jobs.py` now writes a run's final state with one conditional update that matches only while
  the job is still `running` with the worker id and attempt number the run started with; otherwise it leaves the
  row to the run that took the job over, skips the failure hook, logs `job lock lost` (job id and kind only) and
  returns `lost`. Checked with `test_jobs.py::test_a_run_that_lost_its_job_leaves_it_to_the_run_that_took_it_over`
  (three cases), which failed before the fix as described below and passes after it; the rest of `test_jobs.py`
  and the job tests of analysis, drafting, ingestion and the budget alerts pass unchanged.
- **Found:** 2026-11-02, in the review of the FU-17 change (what happens to the first run after a stale-lock
  re-queue).
- **Area:** the job queue (`backend/verdictum/jobs.py`, `run_job`).
- **Severity:** Low. It needs a run that stops making progress for longer than 15 minutes and then carries on (for
  example a paused machine, or a database outage during which the heartbeat cannot write), while another worker
  loop re-queues and claims the job again. Since FU-17 a long AI call alone no longer causes it.
- **Description:** `run_job` wrote the end of a run (succeeded, queued for a retry, or failed with the failure
  hook) to the job row by its id alone. In the test, the first run's job is re-queued by `requeue_stale` and
  claimed again by `worker-2` (attempt 2) while the first run is still going; when the first run then ended, the
  row of the second, still running attempt became `succeeded` (locked by nobody), `queued` with a 120-second
  backoff (so a third run could start), or `failed` with the failure hook marking the domain row failed, instead of
  staying `running` for `worker-2`.
- **Impact:** a wrong job status in the administrators' job list, a possible third run of the same job (and its AI
  calls), or a document, analysis or draft shown as failed while the second run was still working on it.
- **How to reproduce (before the fix):** `cd backend && .venv/Scripts/python -m pytest tests/test_jobs.py -k
  lost_its_job` failed with `('succeeded', None, 2, None)`, `('queued', None, 2, None)` and `('failed', None, 2,
  None)` instead of `('running', 'worker-2', 2, <claim time>)`.
- **Workaround:** none needed after the fix; before it, one worker loop.
- **Where it is referenced:**
  [follow-ups.md FU-17](follow-ups.md#fu-17-keep-the-job-lock-fresh-during-one-long-ai-call);
  [ai-pipeline.md §16](ai-pipeline.md#16-known-limitations-and-next-steps) ("Job lock for long AI jobs").
- **Proposed fix:** done as described. What the first run's handler had already committed stays (handlers are
  idempotent); stopping a run as soon as it loses its job was not built, because the AI call it waits for has been
  made (and billed) by then anyway.
- **Revisit:** not needed.

### OB-5: A long analysis or draft job was re-queued while it was still running

- **Status:** Fixed (2026-11-02, pull request #43). Found and fixed in the same change (follow-up
  [FU-6](follow-ups.md#fu-6-keep-the-job-lock-fresh-during-long-analysis-and-draft-jobs)): analysis jobs refresh
  their lock before and after their AI call, and draft and revision jobs with every committed section
  (`jobs.refresh_lock` in `backend/verdictum/jobs.py`). Checked with the two tests below, which failed before the fix
  and pass after it, and with `test_a_dead_draft_job_is_still_requeued_and_resumed` and
  `test_a_dead_analysis_job_is_still_requeued_and_rerun`: a job whose worker died is still re-queued after 15
  minutes.
- **Found:** 2026-11-02, by the first test of follow-up FU-6.
- **Area:** the job queue (`backend/verdictum/jobs.py`) and the `analysis.run`, `draft.generate` and `draft.revise`
  jobs.
- **Severity:** Medium. It happens only with more than one worker loop (several worker processes, or the embedded
  worker next to the worker service): a job that ran longer than 15 minutes could then run twice, generating and
  billing sections or the analysis call twice, with two runs writing to one draft (the draft version
  compare-and-swap kept a second version from being stored).
- **Description:** every worker runs `requeue_stale` before it claims a job, and it re-queues a `running` job whose
  `locked_at` is older than 15 minutes (`STALE_AFTER`). Only the ingestion job refreshed its lock. In
  `backend/tests/test_drafts_jobs.py::test_a_long_draft_that_keeps_writing_sections_is_not_requeued` every AI section
  takes 10 minutes on the test clock, and a second worker's `requeue_stale` runs after each section. Before the fix
  the second check re-queued the job, 20 minutes after it was claimed, while the first run was still writing
  sections: the counts were `[0, 1, 0, 0, …]` instead of all zeros, and the log said `stale job recovered` with the
  status `queued` (`last_error` `stale_lock: re-queued`). In
  `backend/tests/test_analysis_job.py::test_a_long_analysis_job_that_makes_progress_is_not_requeued` (preparation,
  the AI call and the source check take 10 minutes each) the counts were `[0, 1, 0]`.
- **Impact:** double cost and two runs of one job.
- **How to reproduce (before the fix):** `cd backend && .venv/Scripts/python -m pytest
  tests/test_drafts_jobs.py tests/test_analysis_job.py -k "long_draft or long_analysis"` failed with the counts
  above.
- **Workaround:** none needed after the fix; before it, run exactly one worker loop (no embedded worker next to the
  worker service).
- **Where it is referenced:**
  [follow-ups.md FU-6](follow-ups.md#fu-6-keep-the-job-lock-fresh-during-long-analysis-and-draft-jobs);
  [ai-costs.md §3, "Retries"](ai-costs.md#retries).
- **Proposed fix:** done as described. One AI call that itself runs longer than 15 minutes was not covered by this
  fix; that was follow-up [FU-17](follow-ups.md#fu-17-keep-the-job-lock-fresh-during-one-long-ai-call), done the
  same day (pull request #46: a heartbeat keeps the lock fresh during every AI call of a job).
- **Revisit:** not needed; FU-17 covered the rest.

### OB-4: VERDICTUM_USD_INR_RATE in .env does not reach the Docker stack

- **Status:** Fixed (2026-10-30, branch `fix/ob4-usd-inr-rate-compose`). `docker-compose.yml` passes
  `VERDICTUM_USD_INR_RATE: ${VERDICTUM_USD_INR_RATE:-95.95}` in `x-verdictum-env`. Checked with
  `docker compose config` and `VERDICTUM_USD_INR_RATE=90`: `api`, `worker` and `seed` get `"90"`. The new test
  `test_compose_passes_every_setting_to_the_containers` (`backend/tests/test_config.py`) compares the fields of
  `Settings` with the variables of `x-verdictum-env`; it failed with `['usd_inr_rate']` before the fix.
- **Found:** 2026-10-29, in the documentation check before the handover to a new session.
- **Area:** the compose stack (`docker-compose.yml`), the rupee display of the English, Hindi and Marathi interface.
- **Severity:** Medium. Amounts are stored and billed correctly in US$, but a deployment that sets its own rate
  shows rupee amounts at the wrong rate.
- **Description:** `VERDICTUM_USD_INR_RATE` (`usd_inr_rate` in `backend/verdictum/config.py`, added on
  2026-10-28) is in `.env.example` and
  [deployment.md §5.1](deployment.md#51-application-settings-settings-prefix-verdictum_), but not in the
  `x-verdictum-env` block of `docker-compose.yml`, and the services have no `env_file`. Compose passes only the
  variables listed in that block, and `Settings` reads no `.env` file itself (`env_file=None`). A rate set in
  `.env` therefore never reaches `api`, which always serves the code default 95.95 as `usd_inr_rate` in
  `GET /api/meta`.
- **Impact:** an operator cannot change the rupee rate of a Docker deployment; the interface keeps showing amounts
  at 95.95 rupees per US$.
- **How to reproduce:** `grep -n USD_INR docker-compose.yml` finds nothing, while every other setting of
  `Settings` is listed there. With `VERDICTUM_USD_INR_RATE=90` in `.env`, `docker compose config` shows no such
  variable for `api`.
- **Workaround:** none needed after the fix; before it, only editing `docker-compose.yml`.
- **Where it is referenced** (updated with the fix):
  [deployment.md §5.1](deployment.md#51-application-settings-settings-prefix-verdictum_)
  (the "Compose" cell of the row), [development.md §13.6](development.md#136-adding-or-changing-a-setting),
  [operations.md §5](operations.md#5-ai-usage-costs-and-budgets) (the "Currency on screen" row), the open items
  of the [project README](../README.md#status-and-roadmap).
- **Proposed fix:** add `VERDICTUM_USD_INR_RATE: ${VERDICTUM_USD_INR_RATE:-95.95}` to `x-verdictum-env` after
  `VERDICTUM_OCR_VISION_FALLBACK`, set the "Compose" cell of deployment.md back to `95.95`, restore the `.env`
  sentence of the operations.md row, drop the README item, and consider a test that compares the fields of
  `Settings` with the variables of `x-verdictum-env`.
- **Revisit:** not needed; the test guards every future setting.

### OB-2: Long file names in the documents list break in the middle of a word

- **Status:** Fixed (2026-10-28, branch `fix/ob2-ob3-documents-drafts`). The two screenshots named below, one of
  them shown in the README, were retaken on 2026-10-28 and now break the names after the underscores. The
  Hungarian set stays locked.
- **Found:** 2026-10-27, when the English and Indian screenshot sets were captured again after the UI test
  campaign.
- **Area:** frontend, documents list (`frontend/src/features/documents/DocumentsTable.tsx`).
- **Severity:** Low (cosmetic; no wrong result).
- **Description:** at a 1440 px wide window the file name column wrapped long names at any character, for example
  `02_atadas_atveteli_jegyzokonyv.doc|x` in `docs/images/screenshots-en/05-documents.png` (shown in the README)
  and `03_cheque_return_memo_scanned.pd|f` in `docs/images/screenshots-in/en/03-documents.png`. The new Language
  column and the "Blocks: N" cell take width, and the file name used `overflowWrap: 'anywhere'`.
- **Impact:** the extension or the last letters of a name landed on their own line, which reads badly.
- **How to reproduce:** open a case's Documents tab at 1440 x 900 with the demo data.
- **Workaround:** none was needed; the full name was shown and the link worked.
- **Where it is referenced:** this file only.
- **Fix:** the shared component `frontend/src/components/FileName.tsx` renders a file name with a `<wbr>` after
  every `_`, `-` and `.`, except the dot before the extension, so the extension stays with the last word
  (`02_atadas_atveteli_` / `jegyzokonyv.docx`). The text is exactly the file name, so the link text and the
  accessible names (the `aria-label` of the list link) do not change. The documents list uses it with
  `overflow-wrap: break-word` instead of `anywhere`: a name without these characters is not broken inside; the
  column becomes as wide as the name, and the table scrolls sideways when it no longer fits. The same component
  shows the file name in the document viewer's title, the search hits, the source drawer heading and the source
  chip tooltip. Not changed: the upload panel (it cuts a long name with an ellipsis and shows it in full on hover),
  the breadcrumbs and the source lines under a Q&A answer (plain text labels).
- **How it was checked:** `src/components/__tests__/FileName.test.tsx` (the rendered text equals the file name;
  break opportunities only after `_`, `-` and `.`, none before the extension and none in a name without these
  characters; the accessible name of a link and of a heading around it is unchanged) and a new test in
  `src/features/documents/__tests__/DocumentsTab.test.tsx` (the list link: text, break positions, `aria-label`,
  `break-word`); the full frontend suite, `tsc` and ESLint. In headless Chromium (Playwright), a 242 px wide first
  column of a 960 px table with the old styling wrapped `02_atadas_atveteli_jegyzokonyv.do` / `cx`; with the fix it
  wrapped `02_atadas_atveteli_` / `jegyzokonyv.docx` and `03_cheque_return_memo_` / `scanned.pdf`, and a
  54-character name without separators widened the column to 392 px instead of breaking. The running app at
  1440 x 900 is checked when the screenshots are retaken.
- **Revisit:** none.

### OB-3: Draft source chips are not marked when the cited document was deleted

- **Status:** Fixed (2026-10-28, branch `fix/ob2-ob3-documents-drafts`).
- **Found:** 2026-10-27, in the UI test campaign, while fixing the deleted-document sources of analyses and
  answers.
- **Area:** frontend, draft editor (`frontend/src/features/drafts/ParagraphCard.tsx`).
- **Severity:** Low (the drawer already showed the deleted-document view when the chip was opened).
- **Description:** in analyses and answers, a source of a deleted document is greyed and counted in the review
  banner (`frontend/src/features/analysis/deletedSources.ts`). The draft editor's source chips did not use it, so a
  chip of a deleted document looked like any other until it was opened.
- **Impact:** a lawyer reviewing a draft saw the deleted source only after opening it.
- **How to reproduce:** delete a document that a draft cites, then open the draft: its chips looked unchanged;
  opening one showed "Document deleted".
- **Workaround:** none is needed any more.
- **Where it is referenced:** this file; [ai-pipeline.md](ai-pipeline.md) (review banner and draft review panel) and
  [api.md](api.md) (`PATCH /api/documents/{id}`, the deleted-document view) describe the fixed behaviour.
- **Fix:** the draft editor (`DraftEditor.tsx`) loads the case's document list with the same query as the
  Documents, Analysis and Q&A tabs (`useCaseDocuments`, shared cache) and passes the ids through
  `CaseDocumentIdsContext`. `ParagraphCard` marks a chip with `isDeletedSource` of `deletedSources.ts`, so it looks
  as in analyses and answers: grey, the "document deleted" icon, "Document deleted" in the tooltip and the
  accessible name, and the drawer shows the stored quote without a request. The review panel adds a line with the
  number of paragraphs that cite a deleted document (`countDeletedSourceParagraphs` in `draftUtils.ts`, new key
  `drafts:review.deleted_sources`); the version's own counters and the flagged-paragraph navigation do not change,
  as in the analysis review banner. As in analyses, a cited document missing from a list that was loaded before
  the shown version reached the browser is checked against a reloaded list before it is marked; this extra request
  is made only when a cited document is missing. For this, the draft detail now seeds the version cache only once
  per version (`useDraft`), so the time a version arrived is not moved by every poll.
- **How it was checked:** `src/pages/__tests__/DraftEditorPage.test.tsx` (four new tests: grey chips, the review
  panel line and unchanged counters, the drawer's stored quote without a chunk request and one list request; no
  mark and no second request when every cited document is in the case; a list older than the shown version is
  loaded again before a document is called deleted; nothing is marked while the list cannot be loaded) and
  `src/features/drafts/__tests__/draftUtils.test.ts` (the paragraph count); the full frontend suite, `tsc` and
  ESLint.
- **Revisit:** none.

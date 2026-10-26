# Verdictum – Indian sample case (cheque dishonour, section 138 NI Act)

> **Fictional data — any resemblance to real persons, companies or banks is coincidental.**
> Every page and document carries a visible notice in its language:
> „Fictional sample document – Verdictum demo” / „काल्पनिक नमूना दस्तावेज़ – Verdictum डेमो” /
> „काल्पनिक नमुना दस्तऐवज – Verdictum डेमो”.

These five documents form the demo case of the India legal profile (`legal_profile = in`). They are the
inputs for the IN demo firm (the demo seed loads them; without this folder it skips the India set and refuses
`--only in`), the Hindi/Marathi ingestion, search and verification tests, and the IN screenshots
([docs/screenshots.md](../../docs/screenshots.md#indian-demo-firm-india-legal-profile)). As in the Hungarian set
(`samples/`), the documents deliberately contain evidence gaps and contradictions, so that the guided AI analysis
has something real to find. The Hindi and Marathi texts are machine-authored and need review by a native
speaker. The legal statements in the demo outputs are marked "verify" and need review by an advocate. Both
reviews were agreed with the product owner on 2026-10-21 and were still pending on 2026-10-27. Hindi sentences
end with the danda `।`, Marathi sentences with the full stop `.` (product owner, 2026-10-21); `case_facts_in.py`
and `verify_samples.py --set in` enforce it.

## The case

**Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)**, reference
`DA/2026/0138`, case type `cheque_dishonour`, stage `pre_litigation`, case language `en`.

| | |
|---|---|
| Client (complainant / payee) | Mulshi Valley Building Supplies Pvt. Ltd., Pirangut, Taluka Mulshi, Pune |
| Opposing party (accused / drawer) | Vikram Kulkarni, proprietor of Kalpit Constructions, Pune |
| Law firm | Deshpande & Associates, Advocates (Adv. Meera Deshpande), Pune |
| Amount | ₹ 4,50,000 (three invoices: ₹ 1,62,000 + ₹ 1,48,500 + ₹ 1,39,500) |

1. **10, 17 and 24 July 2026:** TMT steel and cement are delivered to the drawer's site, Kalpit Residency,
   Hinjewadi (fictional), under invoices MV/2026-27/0411, 0418 and 0426. On 24.07.2026 the site supervisor
   Rajesh Yadav signs a Hindi goods receipt: everything arrived „अच्छी हालत में” (in good condition).
2. **The cheque:** Cheque No. 004512 dated 10.08.2026 for ₹ 4,50,000/- is drawn on Udaharan Sahakari Bank
   Ltd. (fictional), Hinjewadi Branch. It is presented on 12.08.2026 through Namuna Urban Co-operative Bank
   Ltd. (fictional), Kothrud Branch, and returned unpaid on 14.08.2026 („अपुरा निधी / Funds Insufficient”).
   The payee receives the return memo on 17.08.2026.
3. **The notice:** the statutory notice under s.138(b) is sent on 10.09.2026 and received on 14.09.2026. The
   15-day period ends on 29.09.2026, and the cause of action arises on 30.09.2026. The complaint is due within
   one month (s.142(1)(b)): 29.10.2026 on the conservative reading, or 30.10.2026 when the first day is
   excluded. Both dates are to be verified.
4. **The reply:** the drawer's Marathi reply of 22.09.2026, through Adv. S. More (fictional), does the
   following:
   * admits that the notice was received;
   * calls the cheque a blank security cheque;
   * alleges a cash payment of ₹ 50,000 on 20.08.2026, without a receipt;
   * complains about the steel quality;
   * denies the supervisor's authority and denies the debt.

## Documents (upload in this order; `manifest.json` → `upload_order`)

| # | File | Kind | Language | Content |
|---|---|---|---|---|
| 1 | `01_legal_notice_s138_en.pdf` | text PDF (Chrome, Times New Roman) | en | The statutory notice of 10.09.2026 (2 pages) |
| 2 | `02_delivery_receipt_hi.docx` | DOCX | hi | Hindi goods receipt (माल प्राप्ति पावती) with a table of deliveries; dates partly in Devanagari digits (`दिनांक २४.०७.२०२६`), `बिल क्रमांक MV/2026-27/0426`, `₹4,50,000` (1 page in Word) |
| 3 | `03_cheque_return_memo_scanned.pdf` | **scanned, image-only PDF**, 300 DPI | mr | Bilingual Marathi/English bank return memo (धनादेश परत ज्ञापन / Cheque Return Memo); OCR with `mar+eng` |
| 4 | `04_reply_notice_mr.docx` | DOCX | mr | The drawer's reply of 22.09.2026, with negations (नाही, नव्हता), Devanagari digits (`धनादेश क्रमांक ००४५१२`), abbreviations (दि., रु., क्र., ॲड., श्री.), sentence ends with the full stop `.` (Marathi usage; no danda) and an eyelash ra (`होणाऱ्या`) (2 pages in Word) |
| 5 | `05_statement_of_account_en.docx` | DOCX | en | The client's ledger: three invoices, the deposited and returned cheque, „No cash receipt recorded” (1 page in Word) |

**Why the Marathi reply is a DOCX** (design critic B-M1): PDFium returns Chrome-printed Devanagari with spaces
inside words, and occasionally a repeated syllable. On this machine (with the first build's font) it returned
„तोंडी” as „तोंडीतोंडी” and „नोंदवली” as „नोंदवनोंली”. A Devanagari text-layer PDF would make quotes, search and language detection depend
on that defect. DOCX text extracts exactly. The defect itself is handled by ingestion and tested with a
dedicated fixture, `backend/tests/fixtures/ingestion/deva/deva_text_layer_mr.pdf`. That fixture's text avoids
the repeated-syllable words, so it differs from its source by spacing only. **No ground truth, verbatim
sentence or demo quote is ever taken from a Devanagari PDF text layer.**

`manifest.json` has the structure of `samples/manifest.json` (`schema_version` 1). It adds the following:

* `case.legal_profile`, `case.content_language` and `case.description` (EN);
* `documents[].content_language`;
* `notice` in `en`, `hi` and `mr`;
* `title` (EN) in place of `title_hu`;
* amounts in `INR`;
* the embedded fonts in `generator.tool_versions`.

Verbatim sentences are located per extractor:

* python-docx paragraph or cell text for DOCX;
* PDFium page text (whitespace collapsed) for the Latin PDF;
* the ground truth `source/in/ocr_ground_truth/03_cheque_return_memo_scanned.txt` (the rendered source lines)
  for the scan.

## OCR languages and how Verdictum reads the set

Each document is uploaded with its content language (`documents[].content_language`; the upload form asks for
it). The content language is never set automatically: Verdictum detects the language and script of the
extracted text, and when they disagree with the chosen language, the document only gets the warning
`language_mismatch`. The text layer of the notice (01) and the three DOCX files (02, 04, 05) are read directly.
Only the return memo (03) has no text layer, so Tesseract reads it with the models of its language, `mar+eng`
(a Hindi scan would get `hin+eng`, an English one `eng`, a Hungarian one `hun+eng`). The deployment's
allow-list `VERDICTUM_OCR_LANGUAGES` (default `hun+eng+hin+mar`) must contain the primary model; otherwise
Tesseract is not used for the document, and its pages without a text layer get the warning
`ocr_language_unavailable` (unless AI vision reads them). A Hindi or Marathi PDF with a suspect text
layer (fragmented, or in a legacy font such as Shree-Lipi or Kruti Dev) is read again with Tesseract only, never
with AI vision. New India-profile firms have AI vision off, so the demo reads the memo with Tesseract alone.

Measured on 2026-10-27 in the Docker stack (Tesseract 5.3.0 with the Debian "fast" models, offline demo seed):

* the memo reads with a mean confidence of 91.9, above 83, the low-confidence threshold for Hindi and Marathi
  pages (pending the product owner's confirmation), so it gets no warning; its character error rate against the
  ground truth is 0.0074, and its page label is `पृष्ठ 1`;
* the OCR text has small recognition errors, which the screenshots show: the IFSC `FICT0NUC021` reads as
  `FICTONUCG2?`, and the rupee sign `₹` as `रे`;
* search across the five documents: `धनादेश` finds 03 and 04; `004512` and `००४५१२` both find 01, 03, 04
  and 05; `cheque` finds 01, 03 and 05; `पावती` finds 02 and 04; `४,५०,०००` finds all five.

## Deliberate evidentiary features (`evidentiary_features` in the manifest)

| ID | What the analysis should find |
|---|---|
| `notice_service_tracking_missing` | No India Post tracking report, but the reply admits receipt on 14.09.2026. |
| `cash_payment_unproven` | The alleged ₹ 50,000 cash payment has no receipt, and the ledger records none. |
| `security_cheque_defence` | The "blank security cheque" defence, although the liability crystallised on delivery (Sripati Singh v. State of Jharkhand, 2021 – verify). |
| `quality_complaint_contradicted` | The quality complaint is contradicted by the Hindi receipt („अच्छी हालत में”). |
| `return_memo_scan_only` | The return memo is only a scan; the original is needed. |
| `invoices_not_in_file` | The invoices themselves are not in the file. |
| `supervisor_authority` | The site supervisor's authority to acknowledge delivery is denied and not documented. |
| `notice_amount_if_cash_proved` | If the cash payment were proved, the notice demanded more than the amount then due (Rahul Builders, 2008; Dashrathbhai, 2022 – verify). |

## Organisation-name collision check (design 5.1)

Done on **2026-10-20, before any file was generated**. Web searches covered each organisation name, the name
plus "Pune", and company-registry aggregators (Tofler, Zauba Corp, InstaFinancials, D&B listings). The RBI list
of urban co-operative banks and the MCA company-name search were checked only through web search; their
interactive portals were not queried directly.

**Pending manual check (decided 2026-10-21, owned by the product owner's team):** search the official
registers by hand, the MCA company and LLP master data for the company names and the RBI lists of banks
(scheduled, urban co-operative and other co-operative banks) for the bank names, and record the date and result
here:

* Mulshi Valley Building Supplies Pvt. Ltd. (MCA);
* Kalpit Constructions (MCA; in the story an unregistered proprietorship);
* Deshpande & Associates, Advocates (MCA, LLP);
* Namuna Motors (MCA);
* Udaharan Sahakari Bank Ltd. (RBI);
* Namuna Urban Co-operative Bank Ltd. (RBI).

Until then the web-search record below is the collision check of record.

| Role | Name | Searches | Result | Decision |
|---|---|---|---|---|
| demo law firm | Deshpande & Associates, Advocates | `"Deshpande & Associates" advocates Pune`, `"Deshpande and Associates" Pune law firm`, `"Deshpande & Associates" India` | No firm of that name. Individual advocates named Deshpande practise in Pune; a „Rahul Deshpande & Associates” (Goa, consultancy) is a different name. | **kept** (fallback „Kalpit Legal Chambers” also has no match) |
| client (payee) | Mulshi Valley Building Supplies Pvt. Ltd. | `"Mulshi Valley Building Supplies"`, registry aggregators | No match. Only unrelated „Valley Building Supplies” companies in Canada, and Mulshi Dam. | **kept** |
| drawer's business | Kulkarni Constructions (first choice) | `"Kulkarni Constructions" Pune`, `… Maharashtra contractor`, `… Hinjewadi builder` | No firm of exactly that name. Kulkarni-led builders exist under other names (D S Kulkarni Developers, V R Kulkarni and Associates, Kulkarni Schemes, and small contractors in Solapur, Bhusawal and Chhatrapati Sambhajinagar). | **replaced** by the pre-agreed fallback „Kalpit Constructions” (no match), see below |
| drawer's site | Kalpit Residency, Hinjewadi (fictional) | `"Kalpit Residency" Hinjewadi` | No match. Similar names exist elsewhere: Shree Kalp Residency (Chakan), Kalpataru Residency (Hyderabad), Kapil Residency (Balewadi). | kept |
| drawee bank | Udaharan Sahakari Bank Ltd. (fictional), Hinjewadi Branch | `"Udaharan Sahakari Bank"` | No match. | kept |
| collecting bank | Namuna Urban Co-operative Bank Ltd. (fictional), Kothrud Branch | `"Namuna Urban Co-operative Bank"` | No match. | kept |
| consumer-case defendant | Namuna Motors (fictional) | `"Namuna Motors"` | No match. Nagarjuna Motors and Nassau Motor Company are different names. | kept |

The firm slug and e-mail domain therefore stay `deshpande-advocates` / `deshpande-advocates.example`.
The drawer's business appears in a negative story (a dishonoured cheque), and "Kulkarni Constructions" is
generic enough that an unregistered proprietorship of that name may exist somewhere. It was therefore replaced
by the fallback **„Kalpit Constructions”** (Hindi „कल्पित कंस्ट्रक्शन्स”, Marathi „कल्पित कन्स्ट्रक्शन्स”, e-mail
domain `kalpit-constructions.example`; `DRAWER_BUSINESS` in `source/in/case_facts_in.py`) before the set was
regenerated. The drawer himself is still the fictional person Vikram Kulkarni.

## Why these fixtures are safe

* **No real identifiers.** These rules are enforced by `verify_samples.py --set in`:
  * PAN-like values have the invalid 4th character `X`;
  * GSTIN-like values fail the real check character;
  * IFSC-like codes start with `FICT`;
  * account numbers are suffixed "(fictional)";
  * there are no 12-digit numbers (nothing Aadhaar-like) and no phone numbers;
  * only `.example` e-mail addresses are used;
  * the only PIN code is 411000, which is not a real Pune PIN (verify).
* **No active content.** The same PDF and DOCX checks as the HU set apply: no JavaScript, actions, forms,
  annotations, macros, external relationships or ZIP bombs.
* **Isolated generator.** As in the HU set, rendering is offline (CSP `default-src 'none'`), uses a throw-away
  Chrome profile and HTML-escapes every value.

## Fonts and tool chain (design 5.4)

* Headless Chrome shapes Devanagari with HarfBuzz. `templates/base_in.css` does **not** disable ligatures,
  because conjuncts, the reph and matras need GSUB shaping. The Latin-only notice (01) disables them itself.
* Devanagari font: **Noto Serif Devanagari** v2.006 (SIL Open Font License 1.1), and nothing else. The font
  stack is `"Noto Serif Devanagari", serif`; no proprietary Devanagari font (such as Nirmala UI) is listed, so
  Chrome cannot fall back to one, and `build_in.py` stops if one is embedded.
  * Source: the official release
    <https://github.com/notofonts/devanagari/releases/download/NotoSerifDevanagari-v2.006/NotoSerifDevanagari-v2.006.zip>
    (zip SHA-256 `b823456dfaf6ef8b438eeb906da42effe01927add1e3416ecc86c99c5f1cf098`), files `full/ttf/`:

    | File | SHA-256 |
    |---|---|
    | `NotoSerifDevanagari-Regular.ttf` | `e3aafe3baf7d8601b2c895fd10ee74ad6b108dad0f7617c3211f6fc7d7d2aada` |
    | `NotoSerifDevanagari-Bold.ttf` | `4e0bcf1dced06476ca166344e6e6b56288ff47e89b7d03326578d559e7437387` |

  * The font is not installed system-wide. `build_in.py --devanagari-font-dir <folder>` checks both files
    against these hashes (pinned in `DEVANAGARI_FONT_FILES`) and inlines them into the HTML as `@font-face`
    `data:` URLs; the Devanagari templates allow only `font-src data:`. Subsets are embedded in the PDFs, as
    the OFL permits. The embedded fonts are recorded in `manifest.json` → `generator.tool_versions.embedded_fonts`,
    the font source and hashes in `generator.devanagari_font`.
  * PDFium also repeats a syllable in some bold Noto text before rasterising (the memo's „अपुरा” as
    „अपुरापुरा”). The build's text-layer check ignores such repeats only; any other difference stops the build.
* DOCX (python-docx):
  * Devanagari uses the complex-script slot: `w:rFonts w:cs="Noto Serif Devanagari"`, `w:szCs`, `w:bCs` (the
    font is named, not embedded; Word substitutes a Devanagari font where it is not installed);
  * language tags `w:lang w:val="en-IN" w:bidi="hi-IN"/"mr-IN"`;
  * ZIPs are normalised (fixed timestamps), so the builds are byte-reproducible.
* Scans: `simulate_scan` from `build_samples.py`, with the memo's own parameters. These are 300 DPI,
  rotation 0.3°, blur 0.3, half the noise of the HU invoice, seed 20260814 and JPEG quality 80, so Tesseract
  `mar+eng` can read the memo without AI vision. Pillow only adds noise; it never draws Devanagari.

## Regeneration

Run from the repository root, with the venv of `samples/README.md` and Chrome. Generation is a manual
Windows step; CI only verifies the committed bytes.

```powershell
samples/.venv/Scripts/python samples/source/in/build_in.py --chrome "C:\Program Files\Google\Chrome\Application\chrome.exe" `
    --devanagari-font-dir <folder with the two Noto Serif Devanagari TTFs above>
samples/.venv/Scripts/python samples/source/verify_samples.py --set in
samples/.venv/Scripts/python samples/source/verify_samples.py --set ocr-smoke
samples/.venv/Scripts/python samples/source/verify_samples.py --set in --word    # DOCX page counts via MS Word
samples/.venv/Scripts/python -m pytest samples/source/tests -q
```

Two consecutive builds on Windows 10 with Chrome 155.0.8059.80 and Noto Serif Devanagari v2.006 gave identical
bytes for all 16 outputs. After the Marathi full-stop change (2026-10-21) the set was rebuilt three times with
Chrome 155.0.8059.86: the runs gave identical bytes, only the Marathi outputs changed (04, `mr_clean` and
`mr_degraded` with their ground truth, the fragmentation fixture with its source, and the two manifests), and every
other output stayed byte-identical to the 155.0.8059.80 build.
A different Chrome version or font can shift line breaks. In that case, rebuild and commit the refreshed
manifests.

`build_in.py` also writes the following:

* the OCR proof fixtures in `samples/ocr-smoke/` (see its README);
* the fragmentation fixture `backend/tests/fixtures/ingestion/deva/deva_text_layer_mr.pdf` with its
  `.source.txt`;
* the memo ground truth.

The demo fixtures `backend/verdictum/ai/demo/fixtures/in_sample_case_*.json` quote these documents verbatim.
Every quote comes from the DOCX text or the Latin PDF, never from the scan. After a content change, re-check
the fixtures with `pytest samples/source/tests`.

## Files

```
samples/in/
  01_…05_*                       the five documents (committed outputs)
  manifest.json                  generated: facts, verbatim sentences and locations, hashes, fonts
  README.md                      this file
samples/source/in/
  case_facts_in.py               single source of truth (names, dates, amounts, every quoted sentence)
  manifest_spec_in.py            titles, descriptions, key facts, verbatim sentences, evidentiary features
  docx_documents_in.py           python-docx builders for 02, 04 and 05
  ocr_smoke_sources.py           source lines and scan parameters of the OCR proof fixtures
  templates/*.html, base_in.css  notice, memo, OCR proof page, fragmentation fixture (print CSS)
  build_in.py                    build pipeline (Chrome → PDF, scans, DOCX, manifests, fixtures)
  verify_in.py                   checks behind verify_samples.py --set in / --set ocr-smoke
  ocr_ground_truth/              the memo's source lines
```

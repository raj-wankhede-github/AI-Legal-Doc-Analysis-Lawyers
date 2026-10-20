# Verdictum – Indian sample case (cheque dishonour, section 138 NI Act)

> **Fictional data — any resemblance to real persons, companies or banks is coincidental.**
> Every page and document carries a visible notice in its language:
> „Fictional sample document – Verdictum demo” / „काल्पनिक नमूना दस्तावेज़ – Verdictum डेमो” /
> „काल्पनिक नमुना दस्तऐवज – Verdictum डेमो”.

These five documents form the demo case of the India legal profile (`legal_profile = in`). They are the
inputs for the IN demo firm, the Hindi/Marathi ingestion, search and verification tests, and the IN
screenshots. As in the Hungarian set (`samples/`), the documents deliberately contain evidence gaps and
contradictions, so that the guided AI analysis has something real to find. The Hindi and Marathi texts are
machine-authored and need review by a native speaker. The legal statements in the demo outputs are marked
"verify" and need review by an advocate.

## The case

**Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)**, reference
`DA/2026/0138`, case type `cheque_dishonour`, stage `pre_litigation`, case language `en`.

| | |
|---|---|
| Client (complainant / payee) | Mulshi Valley Building Supplies Pvt. Ltd., Pirangut, Taluka Mulshi, Pune |
| Opposing party (accused / drawer) | Vikram Kulkarni, proprietor of Kulkarni Constructions, Pune |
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
| 4 | `04_reply_notice_mr.docx` | DOCX | mr | The drawer's reply of 22.09.2026, with negations (नाही, नव्हता), Devanagari digits (`धनादेश क्रमांक ००४५१२`), abbreviations (दि., रु., क्र., ॲड., श्री.), danda sentence ends and an eyelash ra (`होणाऱ्या`) (2 pages in Word) |
| 5 | `05_statement_of_account_en.docx` | DOCX | en | The client's ledger: three invoices, the deposited and returned cheque, „No cash receipt recorded” (1 page in Word) |

**Why the Marathi reply is a DOCX** (design critic B-M1): PDFium returns Chrome-printed Devanagari with spaces
inside words, and occasionally a repeated syllable. On this machine it returned „तोंडी” as „तोंडीतोंडी” and
„नोंदवली” as „नोंदवनोंली”. A Devanagari text-layer PDF would make quotes, search and language detection depend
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

| Role | Name | Searches | Result | Decision |
|---|---|---|---|---|
| demo law firm | Deshpande & Associates, Advocates | `"Deshpande & Associates" advocates Pune`, `"Deshpande and Associates" Pune law firm`, `"Deshpande & Associates" India` | No firm of that name. Individual advocates named Deshpande practise in Pune; a „Rahul Deshpande & Associates” (Goa, consultancy) is a different name. | **kept** (fallback „Kalpit Legal Chambers” also has no match) |
| client (payee) | Mulshi Valley Building Supplies Pvt. Ltd. | `"Mulshi Valley Building Supplies"`, registry aggregators | No match. Only unrelated „Valley Building Supplies” companies in Canada, and Mulshi Dam. | **kept** |
| drawer's business | Kulkarni Constructions | `"Kulkarni Constructions" Pune`, `… Maharashtra contractor`, `… Hinjewadi builder` | No firm of exactly that name. Kulkarni-led builders exist under other names (D S Kulkarni Developers, V R Kulkarni and Associates, Kulkarni Schemes, and small contractors in Solapur, Bhusawal and Chhatrapati Sambhajinagar). | **kept**; the name is generic, see the open question below (fallback „Kalpit Constructions”: no match either) |
| drawer's site | Kalpit Residency, Hinjewadi (fictional) | `"Kalpit Residency" Hinjewadi` | No match. Similar names exist elsewhere: Shree Kalp Residency (Chakan), Kalpataru Residency (Hyderabad), Kapil Residency (Balewadi). | kept |
| drawee bank | Udaharan Sahakari Bank Ltd. (fictional), Hinjewadi Branch | `"Udaharan Sahakari Bank"` | No match. | kept |
| collecting bank | Namuna Urban Co-operative Bank Ltd. (fictional), Kothrud Branch | `"Namuna Urban Co-operative Bank"` | No match. | kept |
| consumer-case defendant | Namuna Motors (fictional) | `"Namuna Motors"` | No match. Nagarjuna Motors and Nassau Motor Company are different names. | kept |

The firm slug and e-mail domain therefore stay `deshpande-advocates` / `deshpande-advocates.example`.
**Open question:** "Kulkarni Constructions" is the drawer's business, in a negative story (a dishonoured
cheque), and the name is generic enough that an unregistered proprietorship of that name may exist somewhere.
Switching to the fallback „Kalpit Constructions” takes one line in `source/in/case_facts_in.py`
(`DRAWER_BUSINESS`) plus a rebuild, and the WP9 seed constants follow.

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
* Font stack: `Noto Serif Devanagari, Noto Sans Devanagari, Nirmala UI, Lohit Devanagari`.
  * Noto Serif Devanagari (OFL) is recommended.
  * This set was generated with **Nirmala UI**, the only Devanagari font on the build machine. Its OS/2
    `fsType` is 0x0008 (editable embedding), so embedding a subset is allowed. The embedded fonts are recorded
    in `manifest.json` → `generator.tool_versions.embedded_fonts`.
* DOCX (python-docx):
  * Devanagari uses the complex-script slot: `w:rFonts w:cs="Nirmala UI"`, `w:szCs`, `w:bCs`;
  * language tags `w:lang w:val="en-IN" w:bidi="hi-IN"/"mr-IN"`;
  * ZIPs are normalised (fixed timestamps), so the builds are byte-reproducible.
* Scans: `simulate_scan` from `build_samples.py`, with the memo's own parameters. These are 300 DPI,
  rotation 0.3°, blur 0.3, half the noise of the HU invoice, seed 20260814 and JPEG quality 80, so Tesseract
  `mar+eng` can read the memo without AI vision. Pillow only adds noise; it never draws Devanagari.

## Regeneration

Run from the repository root, with the venv of `samples/README.md` and Chrome. Generation is a manual
Windows step; CI only verifies the committed bytes.

```powershell
samples/.venv/Scripts/python samples/source/in/build_in.py --chrome "C:\Program Files\Google\Chrome\Application\chrome.exe"
samples/.venv/Scripts/python samples/source/verify_samples.py --set in
samples/.venv/Scripts/python samples/source/verify_samples.py --set ocr-smoke
samples/.venv/Scripts/python samples/source/verify_samples.py --set in --word    # DOCX page counts via MS Word
samples/.venv/Scripts/python -m pytest samples/source/tests -q
```

Two consecutive builds on Windows 10 with Chrome 155 and Nirmala UI gave identical bytes for all 16 outputs.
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

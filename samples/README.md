# Verdictum – minta ügyiratok / sample case documents

> **Fiktív adatok – a valós személyekkel, cégekkel való bármilyen egyezés a véletlen műve.**
> **Fictional data — any resemblance to real persons or companies is coincidental.**

**HU –** Ez a mappa egy teljesen kitalált, anonimizált magyar polgári/gazdasági jogvita öt iratát
tartalmazza. Ezek adják a Verdictum bemutató ügyét, az end-to-end tesztek bemeneteit és a README
képernyőképeinek tartalmát. Az iratok szándékosan tartalmaznak bizonyítási hiányosságokat és
ellentmondásokat, hogy az AI-elemzés (tényállás, jogi kérdések, bizonyítékok) érdemi
megállapításokat tehessen.

**EN –** This folder holds five documents of an entirely fictional, anonymised Hungarian commercial
dispute. They drive the Verdictum demo case, the end-to-end tests and the README screenshots. The
documents deliberately contain evidence gaps and contradictions so that the guided AI analysis
(facts → issues → evidence) has something real to find.

**India profile:** the fictional Indian demo case (English, Hindi and Marathi documents, a cheque dishonour
under section 138 NI Act) is in [`in/`](in/README.md). The Devanagari OCR proof fixtures are in
[`ocr-smoke/`](ocr-smoke/README.md).

## Az ügy / The case

**Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — vállalkozási díj megfizetése**

| | |
|---|---|
| Ügyfél / client | **Építő-Mester Kft.** – Vállalkozó (contractor) |
| Ellenérdekű fél / opposing party | **Lakóház Beruházó Zrt.** – Megrendelő (customer) |
| Ügyvédi iroda / law firm | Kovács & Társai Ügyvédi Iroda (dr. Kovács Anna), ügyszám KT/2026/0412 |
| Tárgy / subject | 12 lakásos társasház szerkezetkész kivitelezése, Mintakert Lakópark, 1117 Budapest |
| Vitatott összeg / amount | végszámla bruttó **43 116 500 Ft** + késedelmi kamat + 40 € behajtási költségátalány |
| Javasolt besorolás / suggested taxonomy | `gazdasagi` · `peren_kivuli` |

**HU –** A Vállalkozó elkészítette a munkát, az átadás-átvétel 2026. július 14-én a hiánypótlási
lista teljesítésének feltételével megtörtént. A Megrendelő 14 napos késedelemre hivatkozva 3 395 000 Ft
kötbért számított be és visszatartja a fizetést. A Vállalkozó szerint a kiviteli tervek 17 napot
késtek, így a határidő 2026. július 17-ig meghosszabbodott, és pótmunkát is követel, írásbeli
megrendelés nélkül.

**EN –** The contractor finished the shell-and-core works. The customer accepted them on 14 July 2026,
on condition that three minor defects were fixed. The customer now claims the works were 14 days
late, sets off a 3 395 000 Ft delay penalty and withholds payment. The contractor says the approved
plans arrived 17 days late, which extended the deadline to 17 July 2026. It also claims extra work
that was agreed only orally on site.

## Dokumentumok / Documents

Upload them in this order (also `manifest.json` → `upload_order`), so that passage refs `D1…D5` are stable.

| # | Fájl / file | Típus / kind | Cím / title (HU) | Oldal / pages | Content (EN) |
|---|---|---|---|---|---|
| 1 | `01_vallalkozasi_szerzodes.pdf` | text PDF | Vállalkozási szerződés (LB-VSZ-2026/004) | 4 | Contract dated 2026-02-10. Net 48 500 000 Ft + 27% VAT, 30/70 advance/final invoicing, payment 30 days from receipt of the invoice, deadline 2026-06-30 extended day-for-day if the plans (due 2026-03-01) arrive late, delay penalty of 0.5%/day (max 10%), extra work only on a written order, 15-day defect fixing, 36-month warranty |
| 2 | `02_atadas_atveteli_jegyzokonyv.docx` | DOCX | Műszaki átadás-átvételi jegyzőkönyv | 2 (Word, A4) | Handover minutes of 2026-07-14. Conditional acceptance, a table of 3 defects due 2026-07-31, persons present (including the technical inspector), signed by both parties |
| 3 | `03_vegszamla_szkennelt.pdf` | **scanned, image-only PDF** | Végszámla EM-2026/0147 | 1 | Final invoice issued 2026-07-15, performance date 2026-07-14, due 2026-08-14. Net 33 950 000 + VAT 9 166 500 = gross 43 116 500 Ft. No text layer, so OCR is required |
| 4 | `04_levelezes.docx` | DOCX | E-mail levelezés (export) | 3 (Word, A4) | Three e-mails: 08-20 penalty set-off and withholding; 08-25 extended deadline, defects fixed, extra work of 2 400 000 Ft; 08-27 customer disputes the plan-delivery date without proof |
| 5 | `05_fizetesi_felszolitas.pdf` | text PDF | Ügyvédi fizetési felszólítás | 2 | Letter dated 2026-09-10 demanding, within 8 days, 43 116 500 Ft + interest under Ptk. 6:155. § from 2026-08-15 + the 40 EUR debt-collection lump sum; otherwise court proceedings |

`manifest.json` describes every file: kind, Hungarian title, English description, page count, size,
sha256, structured `key_facts`, and 6–12 `verbatim_sentences` per document. Each sentence has a
`verbatim_locations` entry giving its page (PDF) or paragraph/table cell (DOCX). The manifest also
holds the case timeline and the evidentiary features below. The build checks every sentence
against the extracted text before it writes the manifest.

* **PDF:** the sentence is a substring of the pypdf page text once whitespace runs are collapsed
  to single spaces (pypdfium2 confirms it). `exact_raw: true` means the raw text matches
  character for character as well. Otherwise the raw text has a `\n` where the line wraps.
* **DOCX:** the sentence is an exact substring of the python-docx `Paragraph.text` or table-cell text.
* **Scanned invoice:** the PDF has no text layer. Its sentences match
  `source/ocr_ground_truth/03_vegszamla_szkennelt.txt`, which is the text of the page before it
  was rasterised. Real OCR output will contain recognition errors, so match it with the app's
  fuzzy verification.

## Szándékos bizonyítási hiányosságok / Deliberate evidentiary features

| ID | HU | EN |
|---|---|---|
| `plans_delivery_date_unproven` | Egyetlen irat sem igazolja, mikor adták át a jóváhagyott kiviteli terveket. A Vállalkozó szerint 03.18-án, a Megrendelő szerint 02.26-án. A szerződés 3.2. pontja átvételi elismervényt és e-építésinapló-bejegyzést ír elő, de egyik sincs az iratok között. | No document proves when the approved plans were delivered. The contractor says 18 March, the customer says 26 February. Clause 3.2 requires a written acknowledgement and a log entry, and neither is in the file. |
| `no_written_extra_work_order` | A 2 400 000 Ft-os pótmunkára nincs írásbeli megrendelés („a helyszínen szóban egyeztetve”). Az 5.2–5.3. pont ezt kifejezetten kizárja. | There is no written order for the 2 400 000 Ft extra work, which was "agreed orally on site". Clauses 5.2–5.3 explicitly exclude oral orders. |
| `defect_remediation_unproven` | Nincs jegyzőkönyv a hiánypótlás elvégzéséről. A Vállalkozó szerint 07.29-ig javított, de a 7.5. pont szerinti közös bejárásról nincs irat. | No minutes prove that the defects were fixed. The contractor says they were fixed by 29 July, but the joint inspection required by clause 7.5 is not documented. |
| `invoice_receipt_date_unknown` | Nem ismert, mikor kapta meg a Megrendelő a végszámlát. A fizetési határidő a kézhezvételtől számít, ezért a kamat kezdőnapja (08.15.) bizonytalan. | The invoice receipt date is unknown. Payment is due 30 days after receipt, so the interest start date (15 August) is uncertain. |
| `deadline_contradiction` | Ellentmondás: a Megrendelő szerint 14 nap késedelem és 3 395 000 Ft kötbér; a Vállalkozó szerint a határidő 07.17-ig meghosszabbodott, tehát határidőben teljesített. | Contradiction: the customer claims 14 days' delay and a 3 395 000 Ft penalty. The contractor says the deadline was extended to 17 July, so it delivered on time. |

Subtler points for a careful analysis (`secondary_observations` in the manifest):

* the handover minutes do not reserve a penalty claim;
* completion was reported on 8 July, between the original and the extended deadline;
* the penalty was declared by e-mail;
* the contract annexes are not provided;
* the customer withholds payment over minor defects, although the contract says minor defects are no ground to refuse acceptance.

## Miért biztonságos teszteszközök? / Why these fixtures are safe

* **No real identifiers.**
  * Tax numbers (adószám) and bank accounts deliberately fail the Hungarian 9-7-3-1 check-digit rule.
  * Company registration numbers use the unassigned `99xxxx` range.
  * The bank, "Minta Bank Zrt.", does not exist.
  * Every e-mail and web address uses the reserved `.example` TLD (RFC 2606).
  * No phone numbers appear anywhere.
* **Visible marking.** Every page footer reads „Fiktív mintadokumentum – kizárólag bemutató és
  tesztelési célra.” The PDF and DOCX metadata also identify the generator.
* **No active content.** The verifier checks the PDFs for JavaScript, actions, forms, annotations,
  links and embedded files. It checks the DOCX files for macros, ActiveX/OLE objects, external
  relationships and ZIP-bomb ratios. That makes all five files *positive controls* for the upload
  validator: they must be accepted.
* **Isolated generator.** Templates are rendered offline (CSP `default-src 'none'`) in a headless
  Chrome with a throw-away profile. Template values are HTML- or CSS-escaped, and unknown
  placeholders are errors.

## Ismert egyszerűsítések / Known simplifications

* **ÁFA / VAT:** the brief asks for normal 27% VAT, so the samples use it. In practice, permit-bound
  construction work between VAT-registered businesses is normally invoiced under the domestic
  reverse-charge rule (fordított adózás, Áfa tv. 142. §).

## Újragenerálás / Regeneration

Requirements:
* Python 3.12;
* Google Chrome or Chromium (auto-detected, or set `--chrome PATH` / `CHROME_PATH`);
* the Times New Roman and Arial fonts. On Linux, the metric-compatible Liberation fonts work, but the line breaks may differ.

Run from the repository root:

```powershell
# Windows (PowerShell)
python -m venv samples/.venv
samples/.venv/Scripts/python -m pip install -r samples/source/requirements.txt
samples/.venv/Scripts/python samples/source/build_samples.py          # rebuild all 5 files + manifest.json
samples/.venv/Scripts/python samples/source/verify_samples.py         # verification only (exit 1 on failure)
samples/.venv/Scripts/python samples/source/verify_samples.py --word  # + DOCX page counts via MS Word
samples/.venv/Scripts/python -m pytest samples/source/tests -q        # generator/verifier tests
```

```bash
# Linux / macOS
python3 -m venv samples/.venv && samples/.venv/bin/pip install -r samples/source/requirements.txt
samples/.venv/bin/python samples/source/build_samples.py && samples/.venv/bin/python -m pytest samples/source/tests -q
```

How reproducible the outputs are: with the same Chrome version, fonts and pinned libraries, a
rebuild is byte-identical, text PDFs included. This was checked with two consecutive builds on
Windows 10 and Chrome 155. Several things make that possible:
* fixed PDF/DOCX metadata dates;
* fixed ZIP timestamps;
* a seeded noise generator for the scan.

A different Chrome version or font set can shift line breaks. If so, rebuild and commit the
refreshed `manifest.json`. `build_samples.py` always rewrites the hashes and fails if a verbatim
sentence no longer matches.

The Indian set and the Devanagari OCR proof pages have their own generator,
`samples/source/in/build_in.py`, which also needs the Noto Serif Devanagari font files; see
[`in/README.md`](in/README.md#regeneration). `pytest samples/source/tests` checks both sets (CI runs
it with `VERDICTUM_SAMPLES_STRICT=1`, so missing generator tooling fails instead of skipping).

Optional OCR legibility check (Windows built-in OCR, no installation needed):
`samples/source/ocr_check_windows.ps1`. Even the English-only engine reads every line, identifier,
date and amount of the simulated scan. The application runs Tesseract only on pages without a
usable text layer, with the models of the document's language: this Hungarian invoice with
`hun+eng` (English documents with `eng`, Hindi ones with `hin+eng`, Marathi ones with `mar+eng`,
such as the Indian return memo in [`in/`](in/README.md)).

## Fájlok / Files

```
samples/
  01_…05_*                     the five documents (committed outputs)
  manifest.json                generated: facts, verbatim sentences, locations, hashes
  README.md                    this file
  in/                          the Indian sample case (English, Hindi, Marathi), see in/README.md
  ocr-smoke/                   Devanagari OCR proof pages for the OCR self-test, see ocr-smoke/README.md
  source/
    in/                        generator and checks of the Indian set and the OCR proof pages
    case_facts.py              single source of truth (parties, dates, amounts, number words)
    templates/*.html, base.css contract, invoice and letter (print CSS)
    docx_documents.py          python-docx builders for the handover minutes and the e-mail export
    manifest_spec.py           titles, descriptions, verbatim sentences, evidentiary features
    build_samples.py           build pipeline (Chrome → PDF, scan simulation, DOCX, manifest)
    verify_samples.py          verification (also imported by the build and the tests)
    ocr_ground_truth/          text of the invoice page before rasterisation
    ocr_check_windows.ps1      optional legibility check
    tests/                     pytest suite (test_samples.py: this set; test_samples_in.py: in/, ocr-smoke/)
    requirements.txt           pinned generator tooling (not an application dependency)
```

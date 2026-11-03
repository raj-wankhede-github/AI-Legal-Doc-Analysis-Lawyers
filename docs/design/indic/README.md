# Hindi, Marathi and the India legal profile: design and status

This folder holds the working design of the multilingual feature, as approved on 2026-10-20:

| File | What it is |
|---|---|
| [DESIGN.md](DESIGN.md) | The design (revision 2 plus the approval rules in §0.6): decisions D1 to D20, schema and migration, API and frontend changes, Indian legal content, the demo case, the test plan and the work packages. |
| [WORK_PACKAGES.json](WORK_PACKAGES.json) | The machine-readable list of the 14 work packages in 5 waves (matches DESIGN.md §7). |
| [USER_DECISIONS.md](USER_DECISIONS.md) | The product owner's binding decisions (OCR per document, vision fallback defaults, no auto-detect), the answers after phase 2 (2026-10-21: expert review, register check, sentence ends), the answers after the phase 2 review (2026-10-26: Devanagari digits in search, Shree-Lipi, word-list review) and the answers after phases 4 and 5 (2026-10-27: the hi/mr threshold 83 and Shree-Lipi confirmed, the Hindi proof page's misread cheque number deferred). |

DESIGN.md is a planning document. Where it disagrees with the code or with the documentation in `docs/`, the
code and `docs/` are right. Line numbers in it refer to commit `b87e2e7`.

## Status (2026-10-27)

Each wave is one phase: it is merged into `main` through a pull request when CI is green.

| Phase | Work packages | Status |
|---|---|---|
| 1 | WP1a core contracts (language registry, text utilities, migration `0002`), WP2a/WP2b Hindi and Marathi UI, WP3 Indian legal content, WP4 Indian samples | Merged (PR #5) |
| 2 | WP1b per-document OCR, labels, detection and documents API; WP6 Devanagari search and quote verification; WP7 India prompts and AI services; WP8 legal profile, admin settings and default installation | Merged (PR #6 and #7); its code review was done at the start of phase 3 (fixes merged as PR #9, see "Phase 2 review fixes" below) |
| 3 | WP5 Docker and CI (hin/mar packs in CI, OCR self-test); WP9 Indian demo firm and demo provider; WP10 frontend (upload language, change document language, firm profile settings) | Merged (PR #10) |
| – | Answers after the phase 2 review (D10, D11): Devanagari digits in search also find Latin digits, Shree-Lipi legacy-font detection | Merged (PR #15, 2026-10-27; see "Answers after the phase 2 review" below) |
| 4 | WP11 OCR calibration (per-language thresholds, `tessdata_best` comparison), functional Playwright run, Indian screenshot set | Merged (PR #16, 2026-10-27; the product owner confirmed the hi/mr threshold the same day, see "Phase 4 OCR calibration" below) |
| 5 | WP12 documentation pass, ADR for the multilingual model, final `CLAUDE.md` | Merged (PR #17, 2026-10-27; see "Phase 5 documentation" below) |

## Decisions made after revision 3

- **Font of the Devanagari samples:** Noto Serif Devanagari v2.006 (SIL OFL 1.1), pinned by SHA-256 in
  `samples/source/in/build_in.py`, replaces Nirmala UI, which may not be redistributed. The DOCX export still
  *names* Nirmala UI as the complex-script font (named, not embedded).
- **Fictional business name:** "Kulkarni Constructions" became "Kalpit Constructions"; the person "Vikram
  Kulkarni" is unchanged.
- **OCR allow-list default:** `hun+eng+hin+mar` in the configuration, the Docker image, Compose and
  `.env.example`. Each document is still read only with its own language's models (`hun+eng`, `eng`, `hin+eng`,
  `mar+eng`).
- **Real-Tesseract re-read test:** checks a character error rate of at most 5% (measured 2.1%) and at least two
  exact sentences, because real OCR reads an occasional word wrongly. The measurement was taken before the Marathi
  full-stop rule below, when the fixture's sentences still ended with dandas that the Debian "fast" Marathi model
  read as `|`; with the full-stop fixture it measured 1.7% (2026-10-21, Tesseract 5.3.0 in
  `python:3.12-slim-bookworm`).
- **Sentence ends (2026-10-21, [USER_DECISIONS](USER_DECISIONS.md#answers-after-phase-2-2026-10-21) Q6):** Marathi
  ends sentences with the full stop `.`, Hindi with the danda `।`. Every Marathi text of the repository follows it:
  the Marathi reply (04), the Marathi OCR proof pages, the fragmentation fixture (all regenerated), the demo quotes
  and the Marathi text in the tests (in mixed Hindi/Marathi test probes a danda ends a Hindi word); the India
  system prompt (`system_legal_analyst_in`, version `2026-10-21.1`) states the rule. The chunker still ends a
  sentence at a danda (Hindi, and older Marathi documents).
- **Hindi OCR danda:** for documents of content language `hi` only, Tesseract page text gets a
  `|` that follows a Devanagari letter or sign and precedes whitespace, the line end or a closing quote or bracket
  turned back into `।` (`||` into `॥`; the spaces before it are removed), in `extract_pdf.ocr_page_text` with
  `text.scripts.restore_ocr_danda`. Vision text is stored as returned (changed after the phase 2 review,
  2026-10-26): the `ocr_transcribe_generic` prompt writes the danda itself and separates table cells with
  `" | "`, so every two-column row of a vision table would otherwise have got a false sentence end. A line with two or more bars looks like a table row (with or without borders)
  and stays as read, so a cell separator never becomes a false sentence end; the price is that a prose line with
  two OCR'd sentence ends keeps its bars, and a borderless two-column row with a single bar gets a danda (both
  pinned by tests). Marathi, English and Hungarian OCR text and every text layer stay as read. The step is a
  safeguard: on the Hindi proof page `hi_clean` the real `hin` model (Tesseract 5.3.0, Debian "fast") read all 12
  dandas as `।` and produced no `|`, so the step changed nothing there (2026-10-21). The bars came from the `mar`
  model on the earlier Marathi fixtures; a vision model can produce them too.
- **Phase 2 review fixes (2026-10-26).** Where these differ from DESIGN.md, the code and `docs/` are right:
  - *Fragmented text layers (D8, D10):* a one-cluster token followed directly by a period (the chunker's
    abbreviation rule: `रा.`, `लि.`, `अ.क्र.`) or a listed abbreviation before a number is not a fragment, and
    `दी`, `हूँ`/`हूं` and `ई` are short words. Exact Marathi cause titles measured up to 0.25 before and were
    re-read or warned about; the calibration test now checks the Indian sample texts block by block (at most
    0.05). The Chrome-printed fixture still measures 0.385.
  - *Legacy-font layers (D10):* besides fewer than 3 English or Hungarian function words, at least 10 % of the
    Latin tokens must switch from a lowercase to an uppercase letter inside the token (Kruti Dev glyph codes such
    as `eSa`, `dYfir`). Tabular English annexures (statements of account, bank statements, invoices) have hardly
    any function words and were taken for Kruti Dev before. Legacy fonts without such glyph codes are no longer
    recognised by this check; Shree-Lipi layers have their own, primary check since the answers below.
  - *Negating-prefix guard (D12):* the prefix अन् merged into a first vowel (`उचित`/`अनुचित`, `अधिकृत`/`अनधिकृत`),
    the prefix before the light stem or the word without its final vowel sign (`दोषी`/`निर्दोष`), `गैर` written
    apart (a Hindi negation word), and the Marathi negations `नसल्याचे`/`नसल्याचा`/`नसल्याची`, `नसल्यामुळे`,
    `नसताना` (native review pending, like every word list).
  - *Search (D11):* a query of exclusions only finds nothing in a case with non-Hungarian documents (before, on
    PostgreSQL, every English passage without the word); a Hungarian-only case keeps the earlier statement.
  - *Defaults (D16):* a deactivated category no longer blocks installing the defaults or a profile switch (the
    template is installed, the category stays inactive); new categories are sorted after the existing ones; in an
    India-profile firm, editing `label_en` of a Hungarian category no longer overwrites its Hungarian label.
- **Phase 3 (2026-10-26).** Where these differ from DESIGN.md, the code and `docs/` are right:
  - *Missing Tesseract pack (D5):* the design expected Tesseract to fail when an allowed model is missing. Tesseract
    5.3.0 does not: with `mar+eng` and no `mar` model it prints `Failed loading language 'mar'`, exits 0 and reads the
    page with `eng` alone (Latin-letter garbage, confidence about 40, warning `ocr_low_confidence`; vision re-reads it
    where enabled). The worker's `ocr.language_pack_missing` log and the OCR self-test catch it; the ingestion code
    is unchanged (an open question for the product owner).
  - *Demo fixtures (Appendix C):* the Indian `missing_optional_notes` live in `in_sample_case_documents.json`, and
    the Hungarian note in `sample_case_documents.json`; `in_sample_case_notes.json` is gone. The Hungarian demo
    outputs are pinned by golden snapshots (`backend/tests/golden/`) recorded before the change. A sample case is
    recognised only in the fixture set of the firm's own profile (D15): a Hungarian firm with the Indian samples
    gets the Hungarian heuristics, as before phase 3, and an India firm with the Hungarian samples the India
    heuristics. The India heuristics also read the currency word before the number (`रुपये ४,५०,०००/-`,
    `Rupees 1,25,000/-`).
  - *Frontend (3.3, D17):* draft paragraphs carry the draft's language (`generation.output_language`, stored for
    non-Hungarian drafts) as `lang`; source quotes in the drawer do not yet (the chunk API has no language). The
    template language column, filter and picker badge appear only when the firm's profile has several output
    languages, so a Hungarian firm sees no change there.
  - *Source drawer (A-S2):* when a cited passage returns 404, the drawer looks the document up. Only a document
    that still exists (processed again) gets the stored quote and the page link; a deleted document takes its
    passages with it and keeps the not-found error, as before phase 3.
- **Answers after the phase 2 review (2026-10-26, [USER_DECISIONS](USER_DECISIONS.md#answers-after-the-phase-2-review-2026-10-26)).**
  Where these differ from DESIGN.md (D10, D11), the code and `docs/` are right:
  - *Search (D11), Q1:* digits are script-neutral. In the English and Hungarian branches a query with
    Devanagari digits runs in both digit forms, as typed and with Latin digits (query side only, no migration), so
    `००४५१२` finds `004512` in every language and still finds `००४५१२` written in an English passage; a query
    without Devanagari digits keeps its statement and results byte for byte (golden snapshot
    `backend/tests/golden/search_without_devanagari_digits.json`).
  - *Legacy fonts (D10), Q2:* Shree-Lipi (Shree-Dev glyph codes: symbols such as `_`, `§`, `©`, `«` next to
    letters, in at least 15 % of the tokens and at least 4 different ones) is the primary check, also on a page
    with English lines; the Kruti Dev check stays as the second signal. The fixtures are Shree-Dev-0714
    encodings of the real sample sentences (`backend/tests/fixtures/ingestion/shree_lipi.py`, which holds only
    the codes the fixtures use, because neither public layout source states a licence); a real Shree-Lipi PDF
    from a Maharashtra firm should replace them when available.
  - *Word lists, Q3:* the lists added in the phase 2 review go to the planned native-speaker review.
- **Phase 4 OCR calibration (2026-10-27, WP11).** Where these differ from DESIGN.md (5.3, D6, Q3), the code
  and `docs/` are right:
  - *OCR proof (5.3 phase 2):* measured in the api image (Tesseract 5.3.0, Debian "fast" models, identical in
    every run): gate CER `hi_clean` 0.0058, `mr_clean` 0.0015, `mr_degraded` 0.0061; so `max_cer` is 0.03 for
    both clean pages. `enforce_must_contain` is true for `mr_clean` only: `hi_clean` reads the cheque number
    `004512` as `004542` (deferred by the product owner on 2026-10-27, open bug
    [OB-1](../../open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number)). *Later (2026-11-03):* OB-1
    is fixed; the image reads Hindi with the `tessdata_best` `script/Devanagari` model under the name `hin`,
    `hi_clean` reads every token (gate CER 0.0058, confidence 94.2) and its tokens are enforced too.
  - *Thresholds (D6):* the degraded page is read within the 5 % target (confidence 92.7, between the clean
    pages' 91.8 and 94.2), so no threshold puts it below without also flagging the clean demo memo (91.9).
    hi and mr were calibrated instead on further degraded renders of the two clean proof pages (22 settings,
    5 seeded noise draws each, 220 readings): 83. The mean confidence does not separate the readings within
    the 5 % target from worse ones (they overlap between 83.4 and 88.4, and a reading that lost a whole line
    still scored 87.2); 83 misclassifies the fewest: none of the 152 readings within 5 % is flagged, 8 of the
    68 worse ones (gate CER 0.05 to 0.10) are not. (A first sweep with one unseeded noise draw per setting
    had suggested a clean gap from 80.6 to 85.4; other draws do not keep it.) The same threshold is the bar a
    Tesseract re-read must reach to replace a broken Hindi or Marathi text layer (D10; the Shree-Lipi test
    page and the committed Chrome-printed fixture re-read at about 94), while the viewer's page badge turns
    orange only below 60 (D6). Confirmed by the product owner on 2026-10-27; Hungarian and English stay at 60.
  - *`tessdata_best` (Q3):* not better on the clean pages (gate CER 0.0102 and 0.0031), 0.15 points better on
    the degraded page, about 1.3 to 1.6 times slower and about 33 MB larger; the image keeps the Debian models.
- **Phase 5 documentation (2026-10-27, WP12).** Where these differ from DESIGN.md (§8, Q13), the code and
  `docs/` are right:
  - *Status:* the documentation does not describe the India profile as work on a feature branch, as §8 planned
    for `README.md`. The profile was built in phases, each merged into `main` through its own pull request; the
    table above is the status of record.
  - *ADR:* [ADR 0015](../../adr/0015-legal-profiles-and-per-document-content-language.md) is Accepted, not
    Proposed. It is dated 2026-10-20, the day this design was approved, and was written down after the
    implementation. ADRs 0002, 0005, 0006, 0007, 0009, 0012 and 0014 got a dated section "Amendment (2026-10-20,
    ADR 0015)"; their original text is unchanged.
  - *Numbers:* the documentation takes its numbers from the code, from commands run on 2026-10-27 and from the
    phase 4 measurements, not from the estimates in DESIGN.md. The headline test counts are the local ones:
    2,228 backend tests in 72 modules (on SQLite 2,167 passed and 61 skipped), 780 frontend tests in 53 files
    and 94 sample tests; the CI run of PR #16 has the same totals. The hi/mr threshold 83 is given as confirmed
    by the product owner (2026-10-27, see the answers below).
  - *Bedrock in India (Q13):* `VERDICTUM_BEDROCK_REGION=ap-south-1` does not keep inference in India. As of
    2026-10-27, Anthropic's Bedrock page lists only the global endpoint type, with routing across regions, for
    Mumbai and Hyderabad. The documentation says so (verify with AWS) and keeps `eu-central-1` as the default
    ([deployment.md](../../deployment.md)).
  - *DPDP:* the documentation gives the status of the DPDP Act 2023 and the DPDP Rules 2025 with approximate
    dates, tagged "verify", and makes no compliance claim
    ([security.md](../../security.md#india-dpdp-act-2023-and-dpdp-rules-2025)).
  - *Screenshots:* the Indian gallery (19 images: 13 English, 3 Hindi, 3 Marathi) is in
    [screenshots.md](../../screenshots.md#indian-demo-firm-india-legal-profile), captioned from the images
    themselves, including the real recognition errors of the scanned memo.
- **Answers after phases 4 and 5 (2026-10-27, [USER_DECISIONS](USER_DECISIONS.md#answers-after-phases-4-and-5-2026-10-27)).**
  - *ADR 0015* stays Accepted.
  - *Tagline:* the README tagline and the opening product sentences of `docs/` name law firms in Hungary and
    India; the Hungarian profile is still described as the first one.
  - *Thresholds (D6, D10):* the hi/mr threshold 83 is confirmed, and so is the rule that a Tesseract re-read
    below it does not replace a fragmented, Shree-Lipi or Kruti Dev text layer (the layer is kept with
    `text_layer_suspect`).
  - *Legacy fonts (D10):* Shree-Lipi as the primary check and Kruti Dev as the second signal is confirmed.
  - *OCR proof:* the misread cheque number on `hi_clean` stays for now and is open bug
    [OB-1](../../open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number), to be revisited. *Later
    (2026-11-03):* fixed with the `tessdata_best` `script/Devanagari` model for Hindi.
- **Open manual check (product owner's team):** the fictional company and bank names against the MCA company
  register and the RBI bank lists (`samples/in/README.md`).

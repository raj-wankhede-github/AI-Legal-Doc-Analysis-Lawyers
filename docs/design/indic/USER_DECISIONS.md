# User decisions (2026-10-20) — binding for the design and implementation

Approved by the user ("go with your recommendations for all three"), on top of the OCR design summary given in chat.

## OCR design approved in chat
1. OCR language is per document. Firms get allowed document languages plus a default: HU firm = hu, en; IN firm = en, hi, mr. The upload dialog picks the language from the firm's list, defaulting from the case, then the firm. `VERDICTUM_OCR_LANGUAGES` becomes the deployment-wide upper bound / allow-list (`hun+eng+hin+mar` in Docker).
2. At most two Tesseract languages per document, taken from a fixed mapping and never from user input: hu → `hun+eng` (unchanged), en → `eng`, hi → `hin+eng`, mr → `mar+eng`.
3. Docker installs Debian `tesseract-ocr-hin` and `tesseract-ocr-mar` (tessdata "fast").
4. Vision fallback:
   - The flow is the same as today.
   - Low-confidence threshold per language. All languages start at 60; calibrate hi/mr on the samples.
   - The vision prompt becomes language-aware: keep Devanagari exactly (matras, halant, nukta, danda, Devanagari digits); no translation or transliteration; language-appropriate or neutral markers instead of the Hungarian `[olvashatatlan]`/`[üres oldal]`. Check every consumer of those markers.
   - Per-firm on/off switch.
   - Demo mode keeps it off.
5. Devanagari text handling:
   - NFC normalisation is kept, and ZWJ/ZWNJ removal is kept, applied identically to chunks and quotes.
   - Stored text keeps Devanagari digits as written; search and the quote-number guard fold ०–९ to 0–9.
   - The danda `।` and double danda `॥` end sentences in chunking.
   - Page labels are stored in the document language (`पृष्ठ N` for hi/mr) and displayed in the UI language.
6. Language detection extended to hi/mr (script + marker words). A mismatch with the chosen language gives a document warning plus a "re-run OCR as …" action. The language never switches silently.
7. Proof: fictional scanned Marathi + Hindi pages (clean) and one degraded page, with ground truth. CI checks `tesseract --list-langs` contains hin and mar, and runs a CER test inside the built api image (e.g. CER ≤ 5% on clean scans).

## The three open questions — user chose the recommendations
- **Q1 Model quality:** start with the standard Debian (fast) models. Measure "best" models on the Devanagari samples, and switch only if measurably better (then download pinned by SHA-256 in the Dockerfile).
- **Q2 Vision fallback default for new IN firms:** OFF by default. The firm admin switches it on; the monthly AI budget still applies. Reasons: cost, and page images leaving the server (DPDP Act 2023). Existing HU behaviour: keep today's effective behaviour for existing HU firms (backfill so nothing changes for them).
- **Q3 Auto-detect at upload:** NO auto-detect option for now. Explicit language choice only, plus the mismatch warning from point 6.

## Other user statements
- Hindi and Marathi must be fully selectable UI languages (not greyed out). The UI language is only the interface translation, independent of document language.
- Do not write code until the user approves the full design.

## Approval (2026-10-20, later): "approved, go with your recommendation on new hungarian firms"
- Q23: new HU firms default to vision fallback ON (today's behaviour); new IN firms OFF.
- Test with sample Hindi, English and Marathi documents; test locally on Docker.
- Work in phases: test each phase, commit, push to GitHub, and merge into main (PR per phase, merge when CI is green). Do not build everything first and test at the end.
- Update README.md, docs/architecture.md, CLAUDE.md (create it; none exists) and other docs where relevant.
- Collect questions for the user and ask them at the end; meanwhile apply the recommended default and keep building, so the code can be adjusted after the answers.

## Answers after phase 2 (2026-10-21)
The product owner answered the open questions collected after phase 2:
- **Q1 MT badge and native review of the Hindi/Marathi UI:** keep the default. The *MT* badge stays and the review is recorded as "native review pending".
- **Q2 "Lawyer":** keep the default, Hindi अधिवक्ता, Marathi वकील.
- **Q3 Badge text:** no answer; the default stays (the badge reads "MT" in every UI language, with a tooltip).
- **Q4 Expert review:** yes. An Indian advocate and Hindi and Marathi native speakers will review the templates, prompts, taxonomy and word lists before a client demo. The "verify" tags and the starter-template flags stay until that review is done. It includes the case-number format of the Marathi s.138 complaint and the statute name 'परक्राम्य संलेख अधिनियम, 1881' (by a Maharashtra advocate).
- **Q5 Official registers:** yes. A manual check of the MCA company register and the RBI bank lists for the fictional names is an open task for the product owner's team (listed in `samples/in/README.md`); the recorded web-search collision check stays.
- **Q6 Sentence ends:** "In Marathi we use '.' (same as English) and in Hindi we use '।' (danda) for full stop." All Marathi text the repository writes (samples, fixtures, app texts, tests) ends sentences with '.', Hindi text with '।'; the India system prompt states the rule. The chunker still ends a sentence at a danda (Hindi, and older Marathi documents). Hindi OCR text gets a '|' read for a danda turned back into '।' (`text.scripts.restore_ocr_danda`); Marathi OCR text is left as read.
- **Q7 DOCX complex-script font:** keep Nirmala UI (named, not embedded).
- **Q8 PDFium repeated-syllable tolerance in the sample text-layer check:** the default is fine for now.
- **Q9 Search and Q&A defaults:** the defaults are fine: the 20% bilingual mismatch tolerance, the minimum Hindi/Marathi stem length, a Devanagari-digit query also finding English documents, and Q&A answers in the case language.
  - *Note (phase 2 review, 2026-10-26):* as first implemented, a Devanagari-digit query found English passages in the Q&A passage ranking only (it folds the digits of every passage); search folded Devanagari digits only in Hindi and Marathi passages. The product owner confirmed the default the same day ([answers after the phase 2 review](#answers-after-the-phase-2-review-2026-10-26), Q1), and search now finds the number in English and Hungarian passages too.

## Answers after the phase 2 review (2026-10-26)
The product owner answered the questions collected in the phase 2 review:
- **Q1 Devanagari digits in search:** "A search typed with Devanagari digits (१२३) should ALSO find English documents." Digits are script-neutral, so this holds for Hungarian passages as well. Implemented on the query side: in the English and Hungarian search branches a query with Devanagari digits runs in both digit forms, as typed and with Latin digits (`services/search.digit_forms`, `text.scripts.fold_deva_digits`), on PostgreSQL and SQLite; Hindi and Marathi passages were already folded on both sides. "Also" is kept literally: the typed form still finds Devanagari digits written in an English or Hungarian passage (as before the change), the Latin form adds the numbers those passages write with Latin digits, and an excluded number is excluded in both forms. No migration and no re-index: PostgreSQL matches `websearch_to_tsquery(q) || websearch_to_tsquery(q_latin)`, a constant `tsquery` that the unchanged GIN expression indexes serve. A query without Devanagari digits runs exactly the statement it ran before and gets the same results, the Hungarian-only statement included (pinned by a golden snapshot recorded before the change); so `004512` still does not find `००४५१२` in an English or Hungarian passage (that would need folding on the passage side). A mixed query keeps each language's word matching.
- **Q2 Legacy fonts:** "keep default as Shree-Lipi": the target firms are mostly in Maharashtra. *Interpretation* (the implementing team's; the answer does not spell it out): Shree-Lipi becomes the primary legacy-font check for Hindi and Marathi text layers, and the existing Kruti Dev glyph-code check stays as a second signal. A page flagged by either is `legacy_font`; the re-read flow is unchanged (Tesseract only, never vision; the OCR text replaces the layer only when it is mostly Devanagari). The check is calibrated on synthetic Shree-Dev-0714 layers of the real sample sentences; English annexures and statements of account, accented Latin-1 text and every sample text layer are not flagged (`docs/building-blocks.md`, `services/ingestion/extract_pdf.py`). A real Shree-Lipi PDF from a Maharashtra firm should be added as a test fixture when available.
- **Q3 New Hindi and Marathi word lists:** the lists added or extended in the phase 2 review (the `MR_NEGATIONS` additions, `गैर` in `HI_NEGATIONS`, `DEVA_SHORT_WORDS`, `DEVA_SENTENCE_FINAL_WORDS` and the chunker abbreviations `DEVA_ABBREVIATIONS`, all in `text/lexicon.py`) go to the planned native-speaker review (Q4 of 2026-10-21). Until then they keep the module's "verify" note (native review pending), like every word list there.

# ADR 0015: Legal profiles and a content language per document

- **Status:** Accepted
- **Date:** 2026-10-20
- **Amends:** [ADR 0002](0002-postgresql-system-of-record-fts-and-job-queue.md),
  [ADR 0005](0005-grounding-structured-outputs-quote-verification-citations.md),
  [ADR 0006](0006-full-context-first-passage-selection.md), [ADR 0007](0007-tesseract-ocr-with-vision-fallback.md),
  [ADR 0009](0009-frontend-react-mantine-tanstack-i18next.md), [ADR 0012](0012-offline-demo-provider.md) and
  [ADR 0014](0014-section-based-drafting-with-immutable-versions.md) (each has an "Amendment (2026-10-20, ADR 0015)"
  section)

This record was written down on 2026-10-27, after the implementation. Decisions taken while it was built
(2026-10-21 to 2026-10-27) carry their own date. The design, the product owner's decisions and the status of each
phase are in [design/indic/README.md](../design/indic/README.md).

## Context

Until 2026-10-20 Verdictum processed one legal language, Hungarian, with settings that applied to the whole
deployment:

- one Tesseract string for every scanned page (`VERDICTUM_OCR_LANGUAGES`, default `hun+eng`);
- one text-search configuration (`hungarian`) and one GIN index (`ix_chunks_fts`);
- Hungarian prompts, schema descriptions, page labels (`3. oldal`), missing-data markers (`[[HIÁNYZÓ: …]]`),
  dates and DOCX labels;
- an interface in English and Hungarian ([ADR 0009](0009-frontend-react-mantine-tanstack-i18next.md)).

The product owner asked for Hindi and Marathi documents, scans included, and for Indian law firms as a second
market (cheque-dishonour, recovery, bail and consumer matters; most target firms are in Maharashtra). An Indian case
file mixes languages: the India demo case holds an English legal notice, a Hindi delivery receipt, a scanned
Marathi cheque-return memo, a Marathi reply and an English statement of account. Devanagari text also needs its own
OCR models, search tokenisation, digit folding (`०`–`९`), sentence ends (the danda `।`) and negation checks in quote
verification.

Constraints:

- **Hungarian behaviour unchanged.** Existing firms keep the same OCR string, labels, search statement, prompts,
  schema and demo output, byte for byte.
- **Tenant isolation.** No new table outside Row-Level Security, and no behaviour that a request or a database row
  can redefine ([ADR 0004](0004-tenant-isolation-app-level-and-rls.md)).
- **Prompt caching.** The system prompt and the passage bundle stay stable per firm and case
  ([ADR 0006](0006-full-context-first-passage-selection.md)).
- **Verbatim verification.** Stored text keeps what the document says, Devanagari digits included; only comparison
  and search keys may be folded ([ADR 0005](0005-grounding-structured-outputs-quote-verification-citations.md)).
- **Page images stay on the server by default for Indian firms.** Vision OCR is charged per page and sends page
  images to the AI provider; the product owner cited the Digital Personal Data Protection Act, 2023 (verify with
  Indian counsel) and decided that new Indian firms start with it off.

## Decision

The vocabulary is fixed in `backend/verdictum/languages.py`: a **legal profile** (`hu`, `in`) is the jurisdiction
pack of a firm; a **content language** (`hu`, `en`, `hi`, `mr`) is the language of a document's text; the
**output language** is the language the AI writes in; the **UI locale** only changes the interface.

1. **A legal profile per firm.** `firms.legal_profile` stores the code (CHECK `hu`/`in`). What a code means lives
   in a code registry (`languages.PROFILES`), so it cannot be changed through the database or the API:

   | | `hu` | `in` |
   |---|---|---|
   | Document languages | `hu`, `en` | `en`, `hi`, `mr` |
   | Output languages | `hu` | `en`, `hi`, `mr` |
   | Default content language | `hu` | `en` |
   | Time zone (dates, `{{today}}`) | `Europe/Budapest` | `Asia/Kolkata` |
   | Prompt files | the Hungarian ones | the `_in` ones |
   | Vision OCR for new firms | on | off |

2. **A content language per case and per document, with a defaults chain.** `cases.content_language` is one of the
   profile's output languages (default: the firm's `default_content_language`). `documents.content_language` is
   chosen at upload (multipart field `language`, one of the profile's document languages, else 422
   `validation_error` with the field code `invalid_language`); without it the document gets the case language when
   the profile allows it for documents, else the firm default, else the profile default. Ingestion never changes it
   and nothing detects it automatically (the product owner's decision): the detected language is stored apart
   (`documents.language`) and a disagreement gives the warning `language_mismatch`.
   `PATCH /api/documents/{document_id}` changes the language and processes the document again (409 while the
   document is uploaded or processing, or when a concurrent request got there first; audited
   `document.language_changed`). `chunks.language` copies the document's language.
3. **OCR models from a fixed table, within the deployment allow-list.** `languages.TESSERACT_LANGUAGES`: `hu`
   `hun+eng` (as before), `en` `eng`, `hi` `hin+eng`, `mr` `mar+eng`; at most two models per document and never
   from user input. `VERDICTUM_OCR_LANGUAGES` becomes an allow-list (default `hun+eng+hin+mar`): when a language's
   primary model is not allowed, Tesseract is not used for the document and its pages without text get
   `ocr_language_unavailable` unless vision reads them. The low-confidence threshold is per language
   (`LOW_CONFIDENCE_THRESHOLDS`): every language started at 60; on 2026-10-27 `hi` and `mr` were calibrated to 83
   (confirmed by the product owner the same day), `hu` and `en` stay at 60. The vision fallback needs the deployment
   switch and the firm's switch (`firms.ocr_vision_fallback`); for non-Hungarian documents it uses the
   `ocr_transcribe_generic` prompt with a language hint taken from a constant. Hindi Tesseract text gets a `|` read
   for a danda turned back into `।` (2026-10-21). Details: the amendment of
   [ADR 0007](0007-tesseract-ocr-with-vision-fallback.md#amendment-2026-10-20-adr-0015).
4. **Page labels in the document language**, always with Latin digits: `3. oldal`, `Page 3`, `पृष्ठ 3`
   (`languages.PAGE_LABEL_TEMPLATES`). Prompts and citations use the stored label; the UI shows it in the UI
   language. DOCX block labels (`¶ a–b`) do not depend on the language.
5. **A search profile per chunk language** (`services/search.py`): `hungarian` for `hu` (unchanged), `english` for
   `en`, and `deva` for `hi` and `mr`: the `simple` configuration over `translate(text, …)`, which folds Devanagari
   digits, the danda, chandrabindu, the nukta and the nukta letters, with each query word matched as the prefix of
   a light stem (`text.lexicon.deva_stem`) and Hindi and Marathi stopwords skipped. Migration `0002` adds two
   partial GIN indexes (`ix_chunks_fts_en`, `ix_chunks_fts_deva`) next to the unchanged `ix_chunks_fts`. Regconfig
   names, the `translate` arguments and the language predicates are SQL constants, never bound parameters. A case
   whose ready documents are all Hungarian runs exactly the earlier statement. Since 2026-10-26 a query with
   Devanagari digits runs in both digit forms in the `hungarian` and `english` branches (`००४५१२` also as
   `004512`), on the query side only; a query without Devanagari digits is unchanged byte for byte, so `004512`
   still does not find `००४५१२` written in an English or Hungarian passage. Details: the amendment of
   [ADR 0002](0002-postgresql-system-of-record-fts-and-job-queue.md#amendment-2026-10-20-adr-0015). On 2026-10-27,
   independently of this record, the `hungarian` and `english` branches also began to match by stem prefix on the
   `simple` vector (migration `0003`), so a Hungarian-only case no longer runs exactly the earlier statement
   ([ADR 0002, amendment of 2026-10-27](0002-postgresql-system-of-record-fts-and-job-queue.md#amendment-2026-10-27-prefix-match-in-the-hungarian-and-english-search)).
6. **Script-scoped folding in quote verification** (`ai/verification.py`; this changes step 3 of
   [ADR 0005](0005-grounding-structured-outputs-quote-verification-citations.md)). Devanagari spelling variants that
   look the same to a reader (digits, nukta, chandrabindu, nukta letters) are folded on both sides
   (`text.scripts.fold_match`); Hungarian and English text contains none of them, so its results are unchanged.
   Hindi and Marathi negation words count like `nem`, and a negating-prefix guard stops a fuzzy match from
   verifying an antonym (`वैध`/`अवैध`, `उचित`/`अनुचित`, `दोषी`/`निर्दोष`). Stored text is never folded.
7. **Suspect Devanagari text layers are read again with Tesseract only, never with vision**
   (`services/ingestion/extract_pdf.py`). A `hi` or `mr` PDF page whose text layer is fragmented (spaces inside
   words, as Chrome prints Devanagari) or written in a legacy 8-bit font is re-read with the document's Tesseract
   models: no paid call, and no image leaves the server. Since 2026-10-26 Shree-Lipi (Shree-Dev glyph codes) is the
   primary legacy-font check, also on pages with English lines, and the Kruti Dev check is the second signal. The
   reading replaces the layer only when its confidence reaches the language threshold (83 for `hi` and `mr`)
   and it is better; otherwise the layer is kept and the document gets `text_layer_suspect` (the threshold and
   this rule were confirmed by the product owner on 2026-10-27).
8. **Separate prompt files and schema descriptions for the India profile.** `languages.prompt_id` appends `_in`
   for India-profile firms. Eight prompt files are new: seven `_in` files (version `2026-10-21.1`) and
   `ocr_transcribe_generic` (`2026-10-20.1`). The Hungarian prompt files are unchanged and pinned by SHA-256 in
   `backend/tests/test_ai_prompts.py`. The output models stay single classes with one validation; only their
   descriptions are replaced for `in` (`ai/schemas/overrides.py`), so a Hungarian firm sends exactly the schema it
   always did.
9. **Output-language rules** (`languages.output_language_for`). `hu` profile: always Hungarian. `in` profile:
   drafting writes in the template language when the profile allows it, else in the case language; analysis and
   Q&A write in the case language, whatever the language of the question; the fallback is English (the offline
   demo provider writes India analyses in English whatever the case language, design D15). Uncertainty
   and missing-data markers follow the output language (`(to be verified)`, `(सत्यापन आवश्यक)`,
   `(पडताळणी आवश्यक)`; `[[MISSING: …]]` outside Hungarian, where
   [ADR 0014](0014-section-based-drafting-with-immutable-versions.md) names only `[[HIÁNYZÓ: …]]`).
10. **A non-destructive profile switch with idempotent defaults.** Changing `legal_profile` in
    `PATCH /api/admin/settings` keeps every case, category and template, installs the new profile's missing
    default categories and templates, moves a default content language the new profile does not allow to the
    profile default, and switches vision OCR off when the firm moves to `in` (unless the same request sets it); it
    never switches vision on. `services/legal_profiles.install_profile_defaults` matches categories by kind and
    key and templates by name, and never rewrites or deletes anything; it also runs from
    `POST /api/admin/settings/install-defaults` and `create-admin --install-defaults`. Audited as
    `firm.legal_profile_changed` and `firm.defaults_installed`. The India defaults are 24 categories and 9 starter
    templates (`templates.is_starter`; statutory references marked "verify"). `taxonomy_items` gains `label_hi`
    and `label_mr`; `label_hu` stays NOT NULL and mirrors `label_en` for India-profile categories.
11. **Hindi and Marathi UI locales**, machine-translated and marked with an *MT* badge until a native speaker
    reviews them (amendments of [ADR 0009](0009-frontend-react-mantine-tanstack-i18next.md)). The UI locale never
    changes a content or output language.
12. **The demo provider has an India sample case** (`samples/in`, `ai/demo/fixtures/in_sample_case_*.json`),
    recognised only for India-profile firms; the Hungarian demo output is pinned by golden snapshots
    (`backend/tests/golden/`, [ADR 0012](0012-offline-demo-provider.md)).
13. **Migration `0002`** adds the columns with their CHECKs and backfills existing rows to today's behaviour
    (firms: profile `hu`, default language `hu`, vision switch on; cases, documents and chunks: `hu`). It adds no
    table, so the RLS policies and grants are unchanged. On PostgreSQL its first statement refuses a database whose
    server encoding is not UTF-8, before anything changes.

## Consequences

**Easier**

- Hungarian documents in Hungarian-profile firms are processed as before: the same OCR string, thresholds,
  labels, search statement (until the deliberate prefix-match fix of 2026-10-27, decision 5), prompts, schema,
  demo output and DOCX export, pinned by prompt hashes, golden
  snapshots and the Hungarian-only search statement test. What these firms gain is optional: a document can be
  marked as English (`eng` OCR, `Page N` labels, `english` search), and the firm settings offer the profile and
  vision switches and the install-defaults action.
- Mixed cases work: each document is read, labelled and searched in its own language, for example an English
  annexure in a Marathi case. OCR still uses one or two models per page.
- Behaviour lives in code: rows store codes, the registry defines what they mean, and every value that reaches
  Tesseract, a prompt or SQL comes from a constant.
- Adding a language is a registry entry, an OCR model, a search profile, the migration CHECKs and the locale
  bundles ([building-blocks.md](../building-blocks.md)); a third profile is a registry entry (the backend's
  `languages.PROFILES` and the frontend's `LEGAL_PROFILE_SPECS`), a migration that widens `ck_firms_legal_profile`,
  its prompt files, schema overrides, taxonomy and templates; its taxonomy labels would move to a JSON column (new
  ADR).
- A firm can switch profile or reinstall its defaults without losing work.

**Harder**

- Three full-text indexes on `chunks` instead of one (the Hungarian index still covers every row), and more write
  work per chunk. Migration `0002` runs in one transaction and holds exclusive locks (reads included) on the seven
  tables it alters, `chunks` among them, until it commits; its two plain `CREATE INDEX` builds on `chunks` are the
  long part, so a large database needs a maintenance window. Under RLS the vectors are still computed per row
  ([ADR 0002](0002-postgresql-system-of-record-fts-and-job-queue.md)), and `translate()` adds CPU on Devanagari
  rows.
- Devanagari search comes without stemming accuracy guarantees: `simple` plus a light suffix stripper, with word
  lists that still await a native speaker's review.
- Review obligations: Hindi and Marathi native speakers (UI texts, word lists, Hindi and Marathi templates) and an
  Indian advocate (prompts, categories, templates, demo fixtures) must review the content before it is used with
  clients in India; the "verify" tags, the *MT* badge and the starter-template notices stay until then.
- Vision costs money for scans: Devanagari scans that Tesseract reads poorly need vision for good text, and the
  threshold of 83 sends more Hindi and Marathi pages there, each a paid call. New India-profile firms start with
  vision off, so their administrator (and the operator, for the deployment switch) must turn it on.
- The Devanagari token estimate (one token per code point) is conservative, so large Hindi or Marathi cases are
  truncated earlier until it is calibrated.
- Users choose each document's language; a wrong choice gives `language_mismatch` and needs a re-run.
- Migration `0002` needs a UTF-8 database; its downgrade loses the profiles, languages and starter flags and moves
  Hindi and Marathi users to English.
- `label_hu` holds an English label for India-profile categories (a documented compromise).
- Search scores of different languages are not comparable, so the ranking of a mixed case is approximate.

## Alternatives considered

- **One combined `hun+eng+hin+mar` string for every page.** Every model adds recognition time to every page, and
  models for another script compete with the right one, which lowers accuracy.
- **An OCR language per firm.** Too coarse for mixed cases (an English contract in a Hungarian firm, an English
  annexure in a Marathi case).
- **Automatic language detection at upload.** Rejected by the product owner; detection only warns.
- **PostgreSQL's Snowball `hindi` configuration.** Its stemming is aggressive (`में` becomes `म`), which gives false
  hits on legal terms; it has no stopword list and no Marathi counterpart. One shared `deva` branch keeps Hindi and
  Marathi consistent.
- **A stored `tsvector` column.** It is the real cure for computing vectors per row under RLS, but it is
  PostgreSQL-only DDL that the `create_all` test schemas cannot express, and it changes the Hungarian path.
  Deferred until search gets slow.
- **Placeholders inside the Hungarian prompts.** Would change the Hungarian prompt files and their versions.
  Separate `_in` files leave them untouched.
- **A nullable `label_hu`.** Would ripple through the schema, the admin API and the Hungarian UI fallback;
  mirroring `label_en` keeps them valid.
- **Devanagari text-layer PDFs as demo sources and OCR ground truth.** PDFium splits Chrome-printed Devanagari words,
  so the extracted text is not a reliable reference. The Hindi and Marathi demo documents are DOCX files plus one
  scanned PDF, and the ground truth comes from the source strings.
- **`tessdata_best` models** (measured 2026-10-27). Not better on the clean proof pages, 0.15 percentage points of
  character error rate better on the degraded page, about 1.3 to 1.6 times slower and about 33 MB larger. The
  image keeps the Debian "fast" models. *Later change (2026-11-03):* for Hindi only, the image now uses the
  `tessdata_best` `script/Devanagari` model under the name `hin`, because every `hin` model misread the cheque
  number of the Hindi proof page (open bug OB-1; [ADR 0007](0007-tesseract-ocr-with-vision-fallback.md),
  amendment of 2026-11-03).

## Revisit when

- A native speaker evaluates Devanagari search (for example 50 queries) and finds misses or false hits of the light
  stemmer.
- OCR measurements on real Indian scans exist: thresholds, `tessdata_best`, `mar+eng` against `mar+hin+eng`.
- The Devanagari token estimate is calibrated with the token-counting API (change `estimate_tokens` only).
- A real Shree-Lipi PDF from a Maharashtra firm is available as a test fixture.
- A third legal profile is planned (taxonomy labels would move to a JSON column in a new ADR).
- p95 search latency on large mixed cases exceeds 500 ms (a stored `tsvector` column per language, in a new ADR).

## Amendment (2026-12-11)

The India defaults grow to 37 categories (10 case types, 10 procedural stages, 17 objectives) and 25 starter
templates: sixteen English court papers for the Debts Recovery Tribunal are added
(`backend/verdictum/legal_content/in_drt_templates.py`). An India firm created earlier gets them through *Install
missing defaults* or `create-admin --install-defaults`; nothing it already has changes.

## References

- `backend/verdictum/languages.py`, `backend/verdictum/text/` (`scripts.py`, `lexicon.py`),
  `backend/verdictum/legal_content/`, `backend/verdictum/services/legal_profiles.py`,
  `backend/verdictum/services/ingestion/` (`pipeline.py`, `extract_pdf.py`, `ocr.py`),
  `backend/verdictum/services/search.py`, `backend/verdictum/ai/verification.py`, `backend/verdictum/ai/context.py`,
  `backend/verdictum/ai/schemas/overrides.py`, `backend/verdictum/ai/prompts/*_in.md`,
  `backend/verdictum/ai/prompts/ocr_transcribe_generic.md`,
  `backend/alembic/versions/0002_languages_and_legal_profile.py`
- Frontend: `frontend/src/i18n/`, `frontend/src/features/documents/` (`UploadPanel.tsx`, `ChangeLanguage.tsx`),
  `frontend/src/features/admin/FirmSettingsCard.tsx`
- Tests: `backend/tests/test_languages.py`, `test_text_scripts.py`, `test_text_lexicon.py`,
  `test_ingestion_extract.py`, `test_ingestion_pipeline.py`, `test_search_service.py`, `test_ai_verification.py`,
  `test_ai_prompts.py`, `test_ai_schema_overrides_in.py`, `test_legal_profiles.py`, `test_legal_content_in.py`,
  `test_documents_api.py`, `test_ocr_selftest.py`, `test_postgres_document_language.py`, `test_postgres_profiles.py`,
  `test_migrations.py`
- [design/indic/README.md](../design/indic/README.md) (design, decisions and status per phase),
  [design/indic/USER_DECISIONS.md](../design/indic/USER_DECISIONS.md), [data-model.md](../data-model.md),
  [building-blocks.md](../building-blocks.md), [ai-pipeline.md](../ai-pipeline.md),
  [translations.md](../translations.md), [testing.md](../testing.md)

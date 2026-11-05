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
  - *Note (2026-10-27):* the product owner confirmed this interpretation ([answers after phases 4 and 5](#answers-after-phases-4-and-5-2026-10-27), Q6).
- **Q3 New Hindi and Marathi word lists:** the lists added or extended in the phase 2 review (the `MR_NEGATIONS` additions, `गैर` in `HI_NEGATIONS`, `DEVA_SHORT_WORDS`, `DEVA_SENTENCE_FINAL_WORDS` and the chunker abbreviations `DEVA_ABBREVIATIONS`, all in `text/lexicon.py`) go to the planned native-speaker review (Q4 of 2026-10-21). Until then they keep the module's "verify" note (native review pending), like every word list there.

## Answers after phases 4 and 5 (2026-10-27)
The product owner answered the open questions collected after phases 4 and 5 (until then the recommended defaults applied):
- **Q1 Status of ADR 0015** ("Accepted", or "Proposed" as the plan said): "Yes." *Interpretation* (the implementing team's; the answer does not name one of the two): the applied default stands, and ADR 0015 stays Accepted.
- **Q2 README tagline** (it still said "for Hungarian law firms"; add India?): "yes add India please." The tagline now reads "Secure, multi-tenant legal document analysis and drafting for law firms in Hungary and India." The opening product sentences of `docs/README.md`, `docs/vision.md` and `docs/architecture.md` name both countries too; the Hungarian profile is still described as the first one.
- **Q3 Hindi/Marathi OCR threshold:** "Yes 83 is fine." The threshold 83 for `hi` and `mr` (`languages.LOW_CONFIDENCE_THRESHOLDS`) is confirmed, and the documentation no longer calls it pending. Its limits stay documented: it was calibrated on synthetic proof pages, and in that sweep mean confidence missed 8 of the 68 poor readings (`docs/testing.md` §3.3).
- **Q4 Re-read of a legacy-font page below the threshold** (should a Tesseract re-read that scores below 83 still replace the old text layer? The applied default was no): "keep default". A Tesseract re-read below the language threshold does not replace a Shree-Lipi, Kruti Dev or fragmented layer; the layer is kept and the document gets `text_layer_suspect`.
- **Q5 Hindi proof page that misreads the cheque number** (try once to fix it? It had been left as it is): "thats ok for now, but note it down somewhere in any of the file for open bug. Create md file for open bugs if not already there. We will revisit this later to fix it." `samples/ocr-smoke/hi_clean.pdf` stays as it is (`enforce_must_contain` false). The defect is open bug OB-1 in the new [docs/open-bugs.md](../../open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number), with the proposed fix, to be revisited.
- **Q6 Legacy-font check:** "Yes. this is exactly what i want." Shree-Lipi first, with the Kruti Dev check kept as the second signal, as interpreted in the [answers after the phase 2 review](#answers-after-the-phase-2-review-2026-10-26) (Q2), is confirmed.

## Answers during the UI feature audit (2026-10-27)
The product owner answered the questions raised while the UI audit fixed the confirmed bugs ("keep everything else to default"):
- **Q1 OCR page badge threshold** (the design said the page badge stays at 60 for every language; a confirmed bug report asked for the per-language thresholds): "keep 83 please." The page badge uses `languages.LOW_CONFIDENCE_THRESHOLDS`, so 83 for Hindi and Marathi pages and 60 for Hungarian and English. The 60 in DESIGN D6 is kept there as the historical record.
- **Q2 Browser tab titles** (neutral titles such as "Case details – Verdictum", or the case title): "keep neutral titles for now." Case, document and draft pages keep neutral tab titles, so case titles and file names do not end up in browser history or on shared screens.
- **Q3 Throttled invitation acceptance** (it answered `too_many_attempts`, which the SPA words as a locked account, although no account exists yet): "please work on fix since this is small." `POST /api/invitations/{token}/accept` now answers `429 rate_limited` ("Too many requests in a short time. Please wait and try again."); `too_many_attempts` stays on login and MFA verification only.
- **Q4 Documents still uploading or processing** (only ready and failed documents opened the viewer): "those should open the viewer too. It should show "processing" and refresh itself when ready." Every file name in the documents list opens the viewer; for a document still `uploaded` or `processing` it shows the processing notice and polls until the document is ready.
- **Q5 Dashboard counts** (an optional `mine=true` filter on `GET /api/cases`, or a separate statistics endpoint): "yes please do the needful for small API addition." The optional `mine=true` filter stays.

## Answers on rupee amounts (2026-10-28)
The product owner's request: "the default amount should be in rupees not in USD in English page (same for Marathi and Hindi as well)."
- **Which interface languages show rupees:** "English, Hindi and Marathi always see ₹ in the interface. Hungarian language selected see US$."
- **How amounts are converted:** "Fixed rate setting (Recommended)". One configurable rate per deployment, `VERDICTUM_USD_INR_RATE` (default 95.95, the last USD/INR quote found on 2026-10-28, dated 2026-09-16; verify). Costs stay stored, billed and exported in US$; screens in English, Hindi and Marathi show ₹; the budget is typed in whole rupees and saved in US$; no database change; the usage page and the budget setting show the rate. Details: [ADR 0009, amendment of 2026-10-28](../../adr/0009-frontend-react-mantine-tanstack-i18next.md#amendment-2026-10-28-amounts-in-rupees-in-the-english-hindi-and-marathi-interface).

## Answers on AI models, effort and costs (2026-10-28)
The product owner first asked for a cost estimate of a sample workload and then, when the estimate was redone, said:

> "use these effort as usual please. do not change all to HIGH."

After the cost research (which named three errors in `ai/pricing.py` and proposed a model per feature, separate efforts for revision and scanned-page reading, and a 1-hour Q&A cache), he asked, verbatim:

> "Start the code changes as small stacked PRs. I'd do them in this order:
> 1. Fix the three pricing.py errors, so cost reports stay right. - please do it.
> 2. A model setting per feature, with Haiku's fallback turned off - keep a setting for admin ONLY to change the model and effort for each feature. So if one model is not giving expected output, the firm (organization) ADMIN can change the model and effort so that it gets applied to all lawyers thereafter. Audit logs should say that model/effort was changed stating previous model/effort and new model/effort for respective feature.
> 3. Separate effort settings for revision and scanned-page reading. - YES
> 4. The 1-hour Q&A cache. - YES
> After all this update README.md about new admin settings (not visible to any lawyer login) to change the model/effort per feature. Also tell me if firm cost is reached, will the lawyer be able to send question/answer, or do analysis etc? What error does lawyer gets in this case?
> work on all of this in parallel if possible.
> Update ai-costs.md accordingly and other md files wherever applicable."

What was done, one stacked PR each:
- **Efforts:** the usual efforts stay the defaults: analysis, draft generation and revision `high`, Q&A `medium`, vision OCR `low`. Nothing was changed to `high` everywhere; the `high` Q&A figures in `docs/ai-costs.md` are a comparison only.
- **1. Prices** (`ai/pricing.py`): the Sonnet 5.5 cache read is $0.10 (not $0.20), Haiku 5.5 calls with a prompt above 100,000 tokens (cache reads and writes included) are priced at five times the rates, and Claude Sonnet 5 (Sonnet 5.5's server-side fallback model) has its own row ($2 / $10). Prices checked against Anthropic's live pricing page on 2026-10-28; where the bundled API reference said $0.20 for the Sonnet 5.5 cache read, the live page ($0.10) was followed.
- **3. Separate efforts:** `VERDICTUM_AI_EFFORT_REVISE` (default `high`, as revision used the draft effort before) and `VERDICTUM_AI_EFFORT_OCR` (default `low`, as fixed in code before).
- **2. Model and effort per feature:** deployment defaults `VERDICTUM_AI_MODEL_ANALYSIS`, `_DRAFT`, `_REVISE`, `_QA`, `_OCR` (empty: `VERDICTUM_ANTHROPIC_MODEL`), and a firm override under *Admin > Settings > AI model and effort per feature*: Claude Opus 5.5, Sonnet 5.5 or Haiku 5.5 with an effort from `low` to `max`. Only firm administrators see and change it (lawyers and assistants get `403` on the API and do not see the card); it applies to new AI work of every user of the firm, while a running job keeps its model; each changed feature is audited as `firm.ai_model_settings_changed` with the previous and new model and effort. Haiku 5.5 requests are sent without the server-side fallback, which it does not have. Migration `0004`.
- **4. 1-hour Q&A cache:** `VERDICTUM_AI_QA_CACHE_TTL=1h` (default; `5m` restores the 5-minute cache). Analysis, drafting and revision keep the 5-minute cache.
- **Budget question:** answered in [docs/ai-costs.md, "When the firm's AI budget is used up"](../../ai-costs.md#when-the-firms-ai-budget-is-used-up). In short: once the month's spend reaches the budget, a lawyer can no longer ask questions, run analysis steps, generate drafts or revise with AI (`402 ai_budget_exceeded`, shown as "The firm's monthly AI budget has been used up. Please contact your administrator." in English); everything that does not call Claude keeps working, vision OCR is skipped silently, and running jobs finish.
- **Not done (not asked):** the Batch API and any change of the default model. The recommended and budget model mixes of the research are documented as estimates in `docs/ai-costs.md` §5.5; a firm administrator applies one only after testing it on real cases.

## Working instructions (2026-10-28)

On merging the pull requests the product owner asked for, verbatim:

> "merge all the PRs as well yourself if you are raising it after CI passes. Do not wait for me to merge."

On where follow-ups go, verbatim:

> "All the follow-ups features goes into its own md file"

Since then: pull requests raised by the agent are merged by the agent once all five CI jobs pass (merge commits,
bottom-up, upper stacked pull requests retargeted to `main` first). Follow-ups are in
[docs/follow-ups.md](../../follow-ups.md) (FU-n), defects in [docs/open-bugs.md](../../open-bugs.md) (OB-n).

## CI and GitHub Actions minutes (2026-11-02)

After the free Actions minutes of October ran out (about 2,011 job-minutes in 102 runs), the product owner chose
all four proposed savings, verbatim:

> "Please do 1,2,3,4 in single PR please so that we save free minutes from Github."

What that means (`.github/workflows/ci.yml`;
[development.md §14.1](../../development.md#141-branches-pull-requests-and-merging)):
1. A change that touches only `docs/` or top-level `*.md` files runs the `Changes` and `Docs check` jobs only.
2. The backend SQLite suite runs in parallel (pytest-xdist).
3. The full suite on PostgreSQL runs on pushes to `main` and on manual runs, not on pull requests; pull requests
   keep the PostgreSQL-only tests (migrations, RLS, roles) in the `Backend` job.
4. Fewer pushes per pull request: the commit that only records a pull request number carries `[skip ci]`.

## Batch API, FU-9 and OB-1 (2026-11-03)

The product owner's answers on follow-ups FU-8 and FU-9 and on defect OB-1, verbatim:

> "FU-8 - Yes please implement it. Let the setting be for admin and email will be sent to lawyer once the draft is ready. Implement only for draft and not for analysis. I do not want to spend money as of now, please test it yourself. do not ask me for money."

> "FU-9 - skip for now."

> "OB-1 - implement (b) now, then decide (c) from the result yourself."

Later the same day, on follow-up FU-20 (a section that the model declines in a batch), verbatim:

> "please implement FU-20 as well."

What that means:
- **FU-8 (Batch API):** only draft generation can use the Message Batches API (half price, slower); the guided
  analysis, *Revise with AI*, Q&A and vision OCR stay on the normal Messages API. Only a firm administrator can turn
  it on (*Admin > Settings*); it is off by default. When a draft prepared in batch mode is ready, or could not be
  finished, the lawyer who started it gets an e-mail (when e-mail is configured). Tested without any paid call:
  with the offline demo provider, fake SDK clients and the real SDK on a mock transport.
- **FU-9:** stays open; the native-speaker review of the Hindi and Marathi texts is not done for now.
- **OB-1:** option (b) first; whether (c) follows is decided from its result.
- **FU-20:** a section that the model declines in a batch is written once more by a direct request with the
  server-side fallback, at the normal price, when the model has the fallback; both calls are recorded.

## Switch account (2026-11-04)

The product owner asked for a *Switch account* section in the profile drop-down at the top right, so that one
browser can be signed in to several accounts at once (also of different firms, for example the Hungarian and the
Indian demo firm) and switch between them without signing out. The owner answered four questions; each question,
then the option chosen, verbatim:

1. Scope: **"Whole browser (Recommended)"**. The option: one active account per browser; switching moves all tabs to
   it (open tabs reload as the new account), like GitHub. Not per tab.
2. Idle expiry of a background account: **"Kept alive by use"**. The option: using any account in the browser keeps
   the other signed-in accounts alive too; the 12-hour absolute limit still applies.
3. Maximum: **"3 accounts"** signed in at once in one browser.
4. Sign out: **"Both options (Recommended)"**. The option: "Sign out" ends only the current account and switches to
   the next signed-in one; "Sign out of all accounts" ends every account in this browser.

What that means ([ADR 0017](../../adr/0017-multiple-signed-in-accounts-per-browser.md),
[API §2.2](../../api.md#22-authentication-and-account-apiauth)):
- **Whole browser:** the browser has one active account (`vd_session`); up to two others wait in the background
  (`vd_accounts`). Every tab follows a switch; a tab that still shows the previous account gets `409 account_changed`
  instead of acting as the new one, then reloads as the account signed in.
- **Kept alive by use:** whenever the active account's session is refreshed (at most once a minute), the background
  accounts' sessions are refreshed too; an expired or revoked one is never revived, and each still ends at its
  12-hour absolute limit.
- **3 accounts:** *Add another account* is disabled at three; the server refuses a fourth with
  `409 account_limit_reached` before it checks the password.
- **Both options:** *Sign out* ends the current account and the next signed-in one takes over; *Sign out of all
  accounts* ends every account of the browser.
- **Not done:** per-tab accounts (the owner chose the whole browser), a firm setting that forbids several accounts
  per browser (not asked), and new screenshots (the Hungarian set is locked).

## Functional Playwright suite (2026-11-04)

The product owner's request, verbatim (the list in the middle was pasted into the request):

> "go ahead with the playwright e2e suite."

> "add a small functional Playwright suite of about 10 journeys:
>   - sign-in, including two-step verification
>   - uploading a PDF, a Word file and a scan until they are processed
>   - search
>   - the facts analysis step
>   - Q&A with the source drawer
>   - drafting, editing a version and downloading the Word file
>   - the switcher across two tabs, including the stale-tab case
>   - the "AI budget used up" screen
>   - an admin-only page refused to a lawyer
>   - a language switch"

> "also update README and other md files that playwright is implement for so and so features.
> Also add in follow up or new feature that what additional features in application can be used for playwright."

What that means ([ADR 0018](../../adr/0018-functional-end-to-end-tests-with-playwright.md),
[testing.md §6.1](../../testing.md#61-functional-browser-journeys-playwright)):
- Ten journeys in `frontend/e2e/functional/`, one per item of the list, run by `npm run e2e` against a running,
  freshly seeded stack with the offline demo provider (no paid API call).
- The features the suite could cover next are follow-up
  [FU-23](../../follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite).
- **Not done:** running the suite in CI. It costs GitHub Actions minutes (the owner's choice of 2026-11-02 above)
  and needs a change of `.github/` in a pull request of its own, so it waits for the owner's OK
  ([FU-24](../../follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)). The owner chose "weekly and by
  hand" on 2026-11-05 ([below](#browser-journeys-in-ci-2026-11-05)).

## Browser journeys in CI (2026-11-05)

Asked when the functional Playwright journeys should run in CI (FU-24: on every push to `main` with code, about 400
minutes a month; nightly when `main` changed, about 300; weekly and by hand, about 50 to 80; or not yet), the
product owner answered, verbatim:

> "Weekly and by hand please. does this cover FU-24 as well?"

What that means (`.github/workflows/browser-journeys.yml`;
[testing.md §10](../../testing.md#10-ci-pipeline)):
- A workflow of its own, *Browser journeys*, runs the ten journeys against the Docker Compose stack with the demo
  seed: weekly on Monday at 03:17 UTC on `main`, and by hand (*Run workflow*, any branch). It does not run on other
  pushes or pull requests, so `ci.yml` and its minutes are unchanged.
- It also runs on a pull request that changes the workflow file itself, so a change to it is tried before it is
  merged (a few runs a year at most).
- It completes [FU-24](../../follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci) (yes, to the owner's
  question).

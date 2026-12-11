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
  merged (a few runs a year at most). (Changed on 2026-11-17: the journeys run on every pull request that changes
  code, see "Tests and a browser journey for every change" below.)
- It completes [FU-24](../../follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci) (yes, to the owner's
  question).

## More browser journeys (FU-23, 2026-11-05)

The product owner's request, verbatim:

> "once FU-24 is done, please start with FU-23 and cover maximum of features available in the application. Ask me
> questions at the end (if there is any) and keep default as per your judgement. Make sure its changeable easily if
> i had to change it once i answer to your questions."

Asked ten questions while the journeys were being written (the option marked as the default was the one already
taken), the product owner answered, verbatim:

> "here are my answers: 1a, 2b, 3a, 4b, 5a, 6b, 7a, 8a, 9 - fine as of now, 10 - fine for now."

The questions and the options chosen:
1. The four application defects the journeys found (after Sign out, the next account to sign in was sent to the
   previous account's page; accepting an invitation sent one more invitation lookup; the document viewer's
   not-found page led to a second not-found page; retrying a job that no longer exists closed the dialog
   silently): **a**, fix all four in the same pull request, with their tests, and change the journeys that
   asserted the old behaviour.
2. Users cannot make new recovery codes: **b**, build it now (an endpoint, a button on Account security, and a
   journey step).
3. Templates can only be deactivated, so journeys 36 and 38 leave inactive test templates behind: **a**, accept the
   leftovers and add a follow-up for deleting templates that no draft uses.
4. The expired invitation link: **b**, add a test-only command that expires an invitation, and the journey step.
5. The lockout journey in Firefox and WebKit: **a**, run it in Chromium only.
6. Shared test users (journeys 12 to 17 and 19 share one invited lawyer; journey 21 uses firm B's admin): **b**,
   every journey makes its own fresh user, so a run needs a test stack with `VERDICTUM_RATE_LIMIT_ENABLED=false`.
7. Journey 38 switches batch drafting on for the whole of firm A for a few minutes: **a**, keep it in the default
   run and the weekly CI run.
8. Firm B keeps the India categories and starter templates after journey 20, and one renamed inactive template per
   run: **a**, accept it.
9. The longer timeouts of journeys 35, 37 (5 minutes) and 38 (6 minutes): "fine as of now".
10. The AI work split between firm A's admin and firm A's lawyer: "fine for now".

Asked five more questions after the last group of journeys (India, languages, phone, accessibility), the product
owner answered, verbatim:

> "11a, 12b, 13a, 14b, 15a"

11. The accessibility checker axe-core (`@axe-core/playwright`, MPL-2.0): **a**, install it as a development
    dependency, so journeys 47 and 48 run its WCAG 2.0 to 2.2 A and AA rules (colour contrast included) besides
    their own checks.
12. Which axe impacts fail those journeys: **b**, critical, serious and moderate (minor ones are only reported).
13. Firefox and WebKit: **a**, by hand only (`npm run e2e:browsers`); the weekly CI run stays Chromium only.
14. The phone size: **b**, 390 × 844 and also a small phone, 360 × 740.
15. The fifth defect (without Tesseract, an unreadable scanned page never shows its explanation): **a**, fix it in
    the same pull request.

Asked four more questions raised while the defects were fixed and the new features were built, the product owner
answered, verbatim:

> "16a, 17b, 18a, 19a"

16. A link typed or pasted into a tab after its account signed out: **a**, only the account that signed out follows
    it (any other account lands on the dashboard); a link opened in a new tab is followed by any account, as before.
17. Back after a sign-out: **b**, the tab's own sign-out also covers a later page load reached with Back or Forward,
    which then reaches the sign-in page without a return address (a link typed or pasted in keeps it, as in 16).
18. Making new recovery codes: **a**, the user's other sessions stay signed in.
19. The test-only command `expire-invitation`: **a**, allowed in every deployment (it only lets a pending invitation
    expire, which is less than an administrator's Revoke, and it is audited).

Asked four more questions on 2026-11-06, raised by the runs in three browsers and the review, the product owner
answered, verbatim:

> "20a, 21b, 22a, 23a"

20. The blank page after *Sign out* followed at once by Back: **a**, keep the fix in the same pull request.
21. Journey 14 tried all eight old recovery codes at sign-in, which made 20 two-step attempts for its fresh user (21
    when the authenticator code needs its retry), the limit per user: **b**, try seven of them, which leaves room
    for that retry.
22. Journey 28 also leaves one inactive test template per run: **a**, accept it, as in 3a.
23. The weekly CI run of all 47 journeys, about 30 to 40 minutes instead of 5 (about 130 to 170 of the 2,000 free
    minutes a month): **a**, keep it weekly.

What that means
([FU-23](../../follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite), [testing.md
§6.1](../../testing.md#61-functional-browser-journeys-playwright); where each answer can be changed:
[frontend/e2e/README.md, Defaults you can change](../../../frontend/e2e/README.md#defaults-you-can-change)):
- **The request:** 37 more journeys, 47 in all (11 to 19 accounts and sign-in, 20 to 29 administration, 30 to 38
  cases, documents, analysis and drafting, 40 to 48 India, languages, phone width and accessibility), in one pull
  request (#61). The questions were collected while the work went on, each with a default applied meanwhile and
  changeable in one line, as asked.
- **1a:** the four defects are fixed with their tests: the sign-out
  ([OB-8](../../open-bugs.md#ob-8-after-sign-out-the-next-account-to-sign-in-was-sent-to-the-previous-accounts-page)),
  the extra invitation lookup
  ([OB-10](../../open-bugs.md#ob-10-accepting-an-invitation-sent-one-more-invitation-lookup)), the second not-found
  page
  ([OB-11](../../open-bugs.md#ob-11-the-document-viewers-not-found-page-for-an-inaccessible-case-led-to-a-second-not-found-page))
  and the silent retry
  ([OB-12](../../open-bugs.md#ob-12-retrying-a-job-that-no-longer-exists-closed-the-dialog-silently)); journeys 11,
  19, 27 and 28 assert the new behaviour.
- **2b:** `POST /api/auth/mfa/recovery-codes` (the password and a code; ten new codes replace every old one, shown
  once; audited as `auth.mfa.recovery_codes_regenerated` with counts only; [api.md
  §2.2](../../api.md#22-authentication-and-account-apiauth)), the button *Make new recovery codes* on *Account
  security*, also when the firm requires two-step verification, and the steps of journey 14.
- **3a:** journeys 36 and 38 keep leaving one inactive test template each per run, and so does journey 28 since its
  cross-tenant write probes target objects of its own (a review finding of the same pull request); deleting a template
  that no draft uses is [FU-25](../../follow-ups.md#fu-25-delete-a-template-that-no-draft-uses), done on
  2026-11-12 (pull request #65): since then the three journeys delete their templates permanently at the end.
- **4b:** the test-only command `python -m verdictum.cli expire-invitation` ([development.md
  §7.2](../../development.md#72-testing-aid-expire-an-invitation)), audited as `invitation.expired`, and journey 11's
  step for an expired link, which runs through the environment variable `E2E_CLI` and is skipped with an annotation
  without it.
- **5a:** journey 15 skips itself outside the Chromium project `functional`.
- **6b:** `SHARE_ACCOUNT_USER = false`: journeys 12 to 17 and 19 each invite a fresh lawyer, and journey 21 a fresh
  administrator. The test stacks therefore run with `VERDICTUM_RATE_LIMIT_ENABLED=false` (never production; the
  per-account lockout stays on), the weekly CI run too since pull request #62. With the setting `true` the suite still
  fits a stack with the limits on, one run per 15 minutes.
- **7a:** journey 38 stays in the default run and the weekly CI run.
- **8a:** firm B keeps the India categories and starter templates of journey 20 and one inactive renamed template per
  run.
- **9 and 10:** unchanged: the timeouts of journeys 35, 37 (5 minutes) and 38 (6 minutes), and the AI work of 35 as
  firm A's lawyer and of 37 and 38 as firm A's admin.
- **11a:** `@axe-core/playwright` 4.14.0 (MPL-2.0, development only; [third-party.md](../../third-party.md)) runs in
  journeys 47 and 48. Its findings were fixed in the application where small and safe
  ([OB-14](../../open-bugs.md#ob-14-an-open-dialog-or-drawer-gave-the-page-a-second-banner-landmark),
  [OB-15](../../open-bugs.md#ob-15-three-texts-were-below-the-contrast-ratio-of-wcag-aa)); four were allow-listed at
  first with their reasons as open defects ([OB-16 to OB-19](../../open-bugs.md#closed), all fixed on 2026-11-12 in
  pull request #64).
- **12b:** `FAIL_IMPACTS` is critical, serious and moderate.
- **13a:** the projects `functional-firefox` and `functional-webkit` have `default: false`; `npm run e2e:browsers`
  runs all three engines by hand; the weekly CI run stays Chromium only.
- **14b:** journeys 45 and 46 run at 390 × 844 and at 360 × 740 (`PHONE_SIZES`), four tests.
- **15a:** the explanation of an unreadable scanned page shows without Tesseract too
  ([OB-13](../../open-bugs.md#ob-13-without-tesseract-an-unreadable-scanned-page-never-showed-its-explanation));
  journeys 02 and 40 assert it. An empty page whose OCR run failed lacked it until 2026-11-12
  ([OB-20](../../open-bugs.md#ob-20-an-empty-scanned-page-whose-ocr-run-failed-gets-no-explanation), fixed in pull
  request #64).
- **16a:** after a sign-out, a link typed or pasted into the tab is followed only by the account that signed out; any
  other account lands on its dashboard. A link opened in a new tab is followed by any account, as before.
- **17b:** the tab's own sign-out also covers a later page load reached with Back or Forward (`SIGNED_OUT_HERE_KEY` in
  `frontend/src/api/auth.ts`), which reaches the sign-in page without a return address
  ([OB-9](../../open-bugs.md#ob-9-back-after-a-sign-out-still-reached-the-sign-in-page-with-the-previous-page-as-its-return-address));
  journey 19 asserts both 16a and 17b.
- **18a:** making new recovery codes keeps the user's other sessions signed in and does not rotate the current one;
  journey 14 checks it with a second browser.
- **19a:** `expire-invitation` is available in every deployment, like `create-admin`; its help and the documentation
  call it a testing aid ([security.md](../../security.md#invitations-and-account-recovery)).
- **20a:** the redirects of `RequireAuth` are keyed by the location and the sign-out's move to the sign-in page is
  not held back by a transition
  ([OB-21](../../open-bugs.md#ob-21-back-pressed-right-after-sign-out-left-a-blank-page-at-the-previous-pages-address));
  journey 19 presses Back at once and checks it in Chromium, Firefox and WebKit.
- **21b:** `OLD_CODES_TRIED_AT_SIGN_IN` is 7 with a fresh user (the first six old codes and the last), so journey 14
  makes at most 20 two-step attempts; 2 with a shared user, as before.
- **22a:** journey 28 keeps its own inactive test template per run (see 3a; since FU-25, 2026-11-12, it deletes it
  permanently instead).
- **23a:** the workflow *Browser journeys* stays weekly (Monday) and runs all 47 journeys; pull request #62 raises its
  time limit from 30 to 60 minutes. Its first run of the 47 took 16 minutes (about 64 to 80 minutes a month), less
  than the estimate in the question.
- **Not done:** the gaps the journeys still leave are follow-ups FU-26 to FU-32 (a visual comparison of key screens,
  the batch-draft e-mail in a mail catcher, Safari on macOS, the second lockout and the 4-hour cap, the firm's AI
  vision switch, upload refusals that need special files, AI output on a Hindi case) and the rows of [testing.md
  §13](../../testing.md#13-gaps-and-next-steps).

## Open bugs OB-16 to OB-20 and follow-ups FU-25 to FU-32 (2026-11-12)

On the open defects OB-16 to OB-20 and follow-ups FU-25 to FU-32, and on the choice that OB-16 left to the owner (a
person icon instead of the initials in the user menu's avatar, or an accessible name that starts with the
initials), the product owner answered, verbatim:

> "yes please start with the 5 bugs in single PR but with different commits. OB-16 go with the person icon. Then
> merge PR and then start with FU-25 to FU 32 all in single PR but with multiple commits (1 commit for each FU)."

What that means:
- **One pull request per group, one commit per item:** pull request #64 fixes OB-16 to OB-20, each defect in a
  commit of its own, and is merged by the agent once CI is green (the working instruction of 2026-10-28 above).
  Then one more pull request takes follow-ups FU-25 to FU-32, one commit for each follow-up.
- **OB-16:** the header's user menu shows a person icon (Tabler `IconUser`) in its avatar instead of the initials,
  so its visible text is the name and the firm (with a space between them, which axe also needed), and they start
  its accessible name (WCAG 2.5.3 *Label in Name*); the accessibility journeys no longer allow-list it
  ([OB-16](../../open-bugs.md#ob-16-the-user-menus-visible-text-starts-with-initials-that-its-accessible-name-leaves-out)).
  The avatar keeps the colour that the name picks and stays hidden from assistive technology. The other avatars
  (the account switcher, the phone drawer, *Continue as* on the sign-in page) keep their initials: their buttons
  are named by the text they show. The screenshot sets show the initials until they are next refreshed, and the
  Hungarian set stays locked.

## Follow-up FU-33 (2026-11-13)

After pull request #65 (FU-25 to FU-32) was merged, the product owner asked, verbatim:

> "implement FU-33 as well."

What that means:
- **FU-33, Linux baselines of the key screens and a CI run**
  ([follow-ups.md](../../follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)): one pull request that
  changes `.github/workflows/browser-journeys.yml`, the CI change this follow-up is about. The workflow compares the
  five key screens of the Playwright project `visual` with their Linux baselines before the journeys, in the weekly
  run, a run by hand and a pull request that changes the workflow (the schedule of 2026-11-05 and the answer "23a"
  stay as they are). A run by hand can also run the screens only or write new Linux baselines (the input `run`). The
  Linux baselines are written on the CI runner and committed next to the Windows ones, and the runner image is pinned
  (`ubuntu-26.04`) so that the baselines keep matching it.

## Hearing diary and calendar (2026-11-16)

The product owner asked, verbatim:

> "i want option in UI where i can save my open cases where i am allowed to manually save case details, next
> hearing, add next hearing and past hearing dates to the calendar. I mostly want this for Indian cases only."

Asked four questions, the owner chose, verbatim (the options' labels):

> Calendar: "In-app + .ics (Recommended)"; firms: "Indian firms only (Recommended)"; extra case details: "Court and
> case number, Judge and court hall, Filing date, Opposing advocate"; e-mail reminders: "E-mail a day before".

What that means:
- **India profile only:** the court details, the hearing diary, the *Calendar* page and the reminders appear only in
  firms with the India legal profile (`in`). A Hungarian firm behaves exactly as before: its forms and pages do not
  change, the new case fields of the API stay empty (`null`) there, and the hearing endpoints answer 404.
- **Court details of a case:** court or forum, case number and year, the 16-character CNR number of eCourts, judge or
  bench, court hall, filing date and the opposing advocate, typed by hand (no eCourts lookup; since FU-47 a manual
  *Check on eCourts* aid opens the official page, see below).
- **Hearing diary:** each case keeps its hearings (date, optional time, purpose, outcome); the next one is shown on
  the case and in the cases list, past ones keep their outcome.
- **Calendar:** a *Calendar* page in Verdictum shows the hearings of the user's cases by month, and *Add to my
  calendar* downloads an `.ics` file (one hearing, or all upcoming ones) for Google, Outlook or a phone. No
  subscription link (changed later the same day: each user may create a private subscription link, FU-48; see
  "UI scan, OB-22 to OB-26 and FU-34 to FU-48" below; and later still: each user's calendar holds the cases they
  added, FU-50, see "Answers after FU-34 to FU-48" below).
- **E-mail reminders:** the day before a hearing the worker e-mails the members of its case (when e-mail is
  configured; changed later the same day: also on the morning of the hearing, at hours the firm's administrator
  sets, and to the members who added the case to their calendar, FU-50 and FU-51, see below).

## UI scan, OB-22 to OB-26 and FU-34 to FU-48 (2026-11-16)

The product owner asked, verbatim, for a scan of the interface:

> "run analysis on the UI (load via docker and then load the UI on chrome) and scan for bugs and good add-on features
> to add. bugs go in open-bugs.md and features in follow-ups.md"

Then, on the entries that scan recorded (OB-22 to OB-26, FU-34 to FU-44), verbatim:

> "resolve all bugs OB-22 to OB-26 all in separate commit but single push with single PR on a branch and merge with
> main. in parallel also work on add-on features FU-34 to FU-44 all in separate commit but single push with single PR
> on a branch and merge with main. Fu-41 and OB-26 are related."

> "ask any questions that you have at the end for me. Make best possible decision yourself which can be changed later
> when you ask me question (at the end)."

> "also do the follow-ups FU-45 to FU-48"

What that means:
- **The scan** recorded five defects and eleven add-on features (pull request #67).
- **The defects** were fixed in pull request #70, one commit each, pushed once and merged once CI was green.
- **The follow-ups FU-34 to FU-48** are one pull request, one commit each, pushed once; FU-45 to FU-48 (the
  follow-ups of the hearing diary) joined it.
- **OB-26 and FU-41:** OB-26 first made the profile's e-mail hint true (pull request #70: nobody could change an
  address yet); FU-41 then let administrators change addresses and gave the hint its final text.
- **FU-48** replaces the "No subscription link" of the hearing-diary decision above: each user may create a private
  subscription link of their upcoming hearings (the downloads stay as they were).
- **FU-47** keeps the "no eCourts lookup" in the sense of an automatic lookup: only a manual *Check on eCourts* aid
  was built (it copies the CNR and opens the official page). No official public eCourts interface exists and the
  case-status pages ask for a CAPTCHA, so an automatic lookup needs the owner's decision (a paid provider, its cost,
  sending case numbers to it); FU-47 stays open.
- **Defaults the agent chose**, to be confirmed or changed by the owner, are in the closing notes of each follow-up in
  [follow-ups.md](../../follow-ups.md#done): among them, a copied template starts inactive, the AI usage CSV has one
  row per call, the search across cases shows the best 30 hits, the viewer flows PDF lines by default, and the CLI
  testing aid `queue-hearing-reminders` is available in every deployment, like `expire-invitation`.

## Answers after FU-34 to FU-48 (2026-11-16, night)

The agent's questions at the end of the work on OB-22 to OB-26 and FU-34 to FU-48, and the product owner's answers,
verbatim (the question first, the answer after the arrow):

> "1. FU-47: do you want an automatic eCourts lookup? eCourts has no public API and asks for a CAPTCHA on every
> lookup, so it would need a paid provider, with a cost and case numbers sent to them. My default is the manual button
> only. -> default is fine for now."

> "2. FU-48: do you want an independent security review of the calendar link before real client use? Anyone holding
> the link sees the hearings' case titles. The link is protected: only a hash of it is stored, it can be revoked and it
> is rate-limited. -> individual login should store in its own calendar. if another lawyer needs same case, he/she has
> to add it."

> "3. OB-27: should I switch the Marathi e-mails to आपण now, or wait for the native-speaker review (FU-9)? -> switch
> now. dont wait for FU-9 review."

> "4. FU-49: may I fix the journey count in .github/workflows/browser-journeys.yml in a small separate PR? -> yes
> please fix."

> "5. queue-hearing-reminders: this testing command queues tomorrow's reminders at once. Should it stay in every
> deployment, like expire-invitation? My default is yes. -> keep default"

> "6. FU-46: I built only the on/off switch. Do you also want a "morning of the hearing" reminder, or a reminder time
> per firm? -> yes also need morning of the hearing reminder and also reminder per firm for the admin."

> "7. Other defaults to confirm:
>  - A copied template starts inactive. -> this is fine.
>  - The usage CSV has one row per AI call, with no per-case summary. -> thats fine.
>  - Search across cases covers only your member cases (admins too) and shows the best 30 hits. -> thats fine.
>  - The viewer shows running text by default. -> ok.
>  - An e-mail change signs the user out everywhere and notifies both the old and the new address. -> ok.
>  - The Q&A export button appears after a case's first question. -> thats fine."

And, in the same message:

> "Also create new snapshots for english UI and update README.md. Also create a video for demo on Desktop/ver.mp4"

What that means:
- **FU-47:** the manual *Check on eCourts* aid stays the only eCourts feature for now; FU-47 stays open for an
  automatic lookup, which needs the owner's go-ahead (a provider, its cost, case numbers sent to it). (Changed on
  2026-11-17: FU-47 was built without an automatic lookup and at no cost, see "FU-47: details from eCourts at no
  cost" below; the paid lookup is FU-52.)
- **Personal calendars (FU-50):** each user's calendar holds the cases that user added, not every case they are a member
  of: the *Calendar* page, *Add upcoming hearings to my calendar* (`.ics`) and the subscription link of FU-48. Adding a
  hearing puts its case into the calendar of the user who added it; another lawyer of the same case adds the case on its
  *Hearings* tab. The case's own pages (its *Hearings* tab, the next hearing in the cases list) still show every member
  all its hearings. The agent's default, confirmed by the owner on 2026-11-17 (see below): the e-mail reminders follow
  the personal calendar too (a member who has not added the case gets none). No independent security review was asked
  for; the link's residual risk now covers only the cases its owner added.
- **OB-27:** the Marathi e-mails use the formal आपण now; FU-9's native review still covers them.
- **FU-49:** fixed in a pull request of its own (#72).
- **`queue-hearing-reminders`** stays available in every deployment, like `expire-invitation`.
- **Reminders (FU-51):** besides the evening before, a reminder on the morning of the hearing; a firm administrator
  sets the hours of both for the firm (Admin > Settings), and each user can switch each one off.
- **Confirmed as built:** a copied template starts inactive; the AI usage CSV has one row per AI call and no per-case
  summary; the search across cases covers the caller's member cases (administrators too) and shows the best 30 hits;
  the document viewer shows running text by default; an e-mail change signs the user out everywhere and notifies the
  old and the new address; the Q&A export button appears once a case has its first question.
- **English screenshots and README:** the English screenshot sets (`docs/images/screenshots-en/` of the Hungarian demo
  firm and `docs/images/screenshots-in/en/` of the Indian one) are captured anew and the README updated; the Hungarian
  set stays locked. The demo video is a file on the owner's desktop, not part of the repository.

## Answers after OB-27, FU-50 and FU-51 (2026-11-17)

The agent's questions at the end of the work on OB-27, FU-49 to FU-51 and the English screenshots, and the product
owner's answers, verbatim (the question first, the answer after the arrow):

> "1. Reminders and personal calendars: a member who hasn't added a case to their calendar gets no reminders for it.
> Is that right, or should every member of a case still get them? -> correct. they get no reminder."

> "2. New cases: creating a case doesn't put it in your calendar; only adding a hearing does. OK? -> yes"

> "3. Morning reminder: it is on by default for every firm and user, with the hour ranges above. Keep it on, or off
> until someone switches it on? -> keep it on."

> "4. OB-28: fix the case-list width now, or leave it for later? -> fix now."

> "5. Older Hindi and Marathi screenshots: the rest of them (from 28 Oct) still show the old user-menu initials and
> lighter colours. Should I recapture those too, or leave them, since you asked for English? -> no. dont recapture."

The hour ranges of question 3 were those of the agent's report: the evening reminder between 14:00 and 22:00 (default
18:00), the morning reminder between 05:00 and 11:00 (default 08:00).

What that means:
- **Reminders (FU-50):** the evening and morning e-mail reminders go only to the members who have the case in their
  own calendar; a member who has not added it gets none.
- **New cases:** creating a case does not put it into its creator's calendar; adding a hearing puts the case into the
  calendar of the user who added the hearing.
- **Morning reminder (FU-51):** on by default for every firm (`firms.hearing_morning_reminders`) and every user
  (`users.hearing_reminders_morning`), with the hour ranges above.
- **OB-28:** fixed at once (pull request #76): the user's role moved under each case's title in the case list.
- **Hindi and Marathi screenshots:** the images of 2026-10-28 stay as they are, with the initials in the user menu's
  avatar, the lighter colours and the case list's role column; only the English sets are captured anew.

## FU-47: details from eCourts at no cost (2026-11-17)

The product owner's messages of 2026-11-17 on FU-47, verbatim, each after the agent's report before it:

> "please add FU-47 from follow up as well. See if its doable without adding extra cost for me as i am already paying
> heavily for LLM API calls to Anthropic."

The agent reported that a fully automatic lookup is not possible for free (no free official eCourts interface; a CAPTCHA
on every lookup, which Verdictum must not get around; the paid providers charge per lookup, e.g. ₹1.50 per CNR lookup
plus GST at eCourtsIndia) and proposed a free version: the lawyer copies the eCourts page and Verdictum reads it in the
browser and proposes the details.

> "yes go ahead with the free paste version but check if below is possible and come back to me with answer instead of
> starting implementation.
> apart from copying the CNR number, instead of opening the ecourts website in new tab, open within verdictum page so
> that as soon as captcha is entered by user, the details are copied automatically and user dont have to manage
> multiple browser tabs."

The agent answered that eCourts forbids being shown inside another site (`X-Frame-Options: SAMEORIGIN` on both case
status sites) and that browsers never let one site read another's page, and offered option A (the paste version with a
clipboard button) or option B (A plus a small eCourts window and a *Send to Verdictum* bookmark that sends the page's
text back after the CAPTCHA).

> "go with option B.
> Also tell me if automatic Bookmark is possible if the user forgets to bookmark verdictum?"

> "can you explain why bookmark is required."

The agent answered that browsers do not let a website add a bookmark (only an extension may), that the bookmark is
the only way short of an extension to run a few lines on the eCourts page, and that without it the lawyer copies the
page (Ctrl+A, Ctrl+C) and clicks *Read copied text*.

What that means:
- **FU-47 (done, pull request #78):** *Check on eCourts* opens the official page in a small window; the *Send to
  Verdictum* bookmark, the clipboard or a paste brings the page's text back; Verdictum reads it in the browser and
  proposes the court details and the next date for the lawyer to tick and apply. No cost: no API, no AI call, no
  provider.
- **No automatic lookup and no extension:** an automatic lookup would need a paid provider (FU-52, open and deferred);
  an extension needs installs, upkeep and a store fee.
- **No automatic bookmark:** browsers do not allow it; the dialog shows the one-time setup until the bookmark has
  delivered once in that browser, and the clipboard and the paste box always work without it.

## Tests and a browser journey for every change (2026-11-17)

The product owner, verbatim:

> "make it a rule that every feature added should have a test included along with playwright. every code change should
> trigger this test/playwright."

Before it took effect, the agent reported the cost: a run of the workflow *Browser journeys* takes about 19 minutes,
and at the month's pace (33 pull requests merged from 1 to 17 November) running it on every code pull request adds
about 850 to 950 GitHub Actions minutes a month to the 2,000 free minutes of the private repository; when they run out,
GitHub stops the workflows (without a payment method and a spending limit it charges nothing), and paid Linux minutes
cost about ₹0.77 each.

What that means:
- **Every feature** ships with unit tests (pytest, Vitest) and a functional Playwright journey, or a step of an
  existing one, that drives it in the browser; a feature without a screen of its own gets a journey step that checks
  its visible effect (an e-mail in the mail catcher, a page, an audit entry). `CLAUDE.md` holds the rule.
- **Every code change** runs the affected unit tests and the full functional journeys on a freshly seeded stack before
  its push; the workflow *Browser journeys* runs on every pull request that changes code (anything outside `docs/` and
  top-level `*.md` files), as well as weekly and by hand (pull request #79). This replaces the choice of 2026-11-05
  ("Weekly and by hand please"). A docs-only pull request does not run it; a push to `main` does not either (the pull
  request ran it on the same code).

## Court papers of a DRT practice: templates, filing copy, Word and PDF (2026-12-10)

The product owner's messages of 2026-12-10, verbatim (the folder of a real practice is named only as "[the
advocate's folder]": its name, the clients and the cases stay out of the repository):

> "take reference documents required for the tests from folder: [the advocate's folder] … SA Drafting. VP Drafting …
> IA Draft … Service Affidavit … Stay Application … Praecipe … Vakalatnama … Undertaking … These are the actual
> documents that lawyers use. Only take as reference and create drafting based on this. See what else you can take
> reference from here to be good at drafting the document and export in PDF and WORD both."

> "VP means Vakil Patra"

> "its her entire work in that one single folder, make verdictum such that she can use it right out of the box
> without any bugs in the app."

> "please ignore hungarian for now. We dont need it and i have plans to remove it later."

The choices the owner picked from the agent's options, each as offered:
- **Scope:** "8 papers + SA set (Recommended)": the securitisation application (s.17 SARFAESI), Vakil Patra,
  interlocutory application, stay application, praecipe, service affidavit and undertaking, plus the companions of the
  securitisation application: synopsis and list of dates, affidavit in support, memorandum of address and docket.
- **Languages:** "English only (Recommended)" (her filed papers are all in English; the Marathi documents in the
  folder are the scanned supporting documents and orders).
- **PDF:** "LibreOffice converts Word (Recommended)": the PDF is the Word file converted, so both look the same.
- **Filing copy:** "Clean copy + warning (Recommended)": a second export next to the review copy, without the AI notice,
  section headings or sources list; before the download Verdictum lists the unfilled `[[MISSING: …]]` fields and the
  unverified paragraphs (a warning, not a block), and the missing fields stay visible in red in the file.
- **Where it runs:** "this is her own PC but she uses different user on this PC. SHe will be using verdictum inside
  this very laptop." **AI:** "Local models only". **Order:** "Her folder first (Recommended)".

What that means:
- **Templates:** the India profile gets court-paper starter templates for these papers, in English, written from the
  structure and conventions of the papers in the folder (no text, name, case or amount of them is copied). Hungarian
  templates and behaviour stay as they are.
- **The advocate's details** (name, designation, enrolment number, phone, e-mail, office address) are kept per user on
  *Account security* and printed by the templates; the case's court details fill the cause title.
- **Export:** Word and PDF, each as the review copy (as before) or the filing copy; PDF through LibreOffice on the
  server.
- **Later:** her other file types, a test run on her whole folder, her matter register in the hearing diary and her
  setup on this laptop are separate pull requests ([follow-ups](../../follow-ups.md)).

## Marathi OCR: va read as ba (2026-12-11)

The product owner's messages of 2026-12-11, verbatim, after comparing the OCR readings of real Marathi court scans of
a pilot user with the pages (read locally; no page, text or name of them is in the repository):

> "व is treated as ब in marathi in most of the cases, can you fix it?"

After the agent's measurement (the owner corrected five pages by hand and settled the doubtful letters in a blind
check) and its proposal, a second Tesseract reading of Marathi pages that only decides ब against व:

> "yes please build fix as its own PR."

What that means:
- Scanned Marathi pages are read a second time with the `tessdata_best` `mar` model (`mar_best` in the image), and
  only a ब of the main reading that this model reads as व is corrected (`VERDICTUM_OCR_CROSS_CHECK`, on by default;
  [OB-33](../../open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)).
- One pull request of its own, with its tests, a fictional OCR proof page (`samples/ocr-smoke/mr_inkspread.pdf`) and
  browser journey 52. Hungarian, English and Hindi OCR are unchanged.

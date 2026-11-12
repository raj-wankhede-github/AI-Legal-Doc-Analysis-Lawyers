# AI costs: what costs money, which model, and an estimate

This is the single place for the question "what does the AI in Verdictum cost?". It lists which actions call Claude
and cost money, which model and effort each one uses, what happens on failures, retries and budgets, the official
prices, and a cost estimate for a sample workload. The technical details behind it are in
[ai-pipeline.md](ai-pipeline.md) (sections 3, 5, 13 and 14) and the day-to-day budget tasks in
[operations.md §5](operations.md#5-ai-usage-costs-and-budgets).

Checked against the code and the Anthropic price list on **2026-10-28**, after the changes of that day: the corrected
price table, the model and effort per feature (with the firm administrator's override), the separate efforts for
revision and vision OCR, and the 1-hour Q&A cache. Updated on **2026-11-02** for the output cap per feature and the
streaming of long requests ([FU-4](follow-ups.md#fu-4-raise-or-split-the-16000-token-output-cap)), the passage budget of
Claude Haiku 5.5 ([FU-5](follow-ups.md#fu-5-a-smaller-passage-budget-when-haiku-55-is-chosen)), the job lock of long
analysis and draft jobs ([FU-6](follow-ups.md#fu-6-keep-the-job-lock-fresh-during-long-analysis-and-draft-jobs)) and the
pricing of refusals ([FU-7](follow-ups.md#fu-7-count-refused-attempts-only-when-anthropic-bills-them)). Updated on
**2026-11-03** for batch drafting ([FU-8](follow-ups.md#fu-8-use-the-batch-api-for-analysis-and-drafting-at-half-price),
section 5.6). The estimates in section 5 are arithmetic from measured prompt sizes and assumed output sizes, not a
measurement against the live API; section 6 says how to replace them with real numbers.

## Contents

1. [Summary: what costs money and what is free](#1-summary-what-costs-money-and-what-is-free)
2. [Model and effort per feature](#2-model-and-effort-per-feature)
3. [Calls, failures, retries, caching and budgets](#3-calls-failures-retries-caching-and-budgets), including
   [When the firm's AI budget is used up](#when-the-firms-ai-budget-is-used-up)
4. [Prices](#4-prices)
5. [Cost estimate for a sample workload](#5-cost-estimate-for-a-sample-workload), including
   [Model options per feature and their cost](#55-model-options-per-feature-and-their-cost) and
   [Batch drafting](#56-batch-drafting)
6. [Cost drivers and how to get real numbers](#6-cost-drivers-and-how-to-get-real-numbers)

## 1. Summary: what costs money and what is free

AI costs money only when `VERDICTUM_LLM_PROVIDER` is `anthropic` (Claude API) or `bedrock` (Amazon Bedrock). The
default is `demo`, an offline provider that answers from fixtures: it makes no network call, reports 0 tokens and
costs $0 (`backend/verdictum/ai/demo/`, `backend/verdictum/ai/pricing.py`).

With a real provider, only these actions call Claude:

- **Asking a question** in the Q&A tab: one call per question. Asking the same question again is a new paid call;
  answers are not reused.
- **Running a guided analysis step** (facts, issues, evidence), including "Run again" with lawyer guidance: one call
  per step and click. A full analysis is three clicks and three calls.
- **Generating a draft** from a template: one call per AI section. Fixed-text sections are free. Where a firm
  administrator switched batch drafting on, the same calls go through the Message Batches API at half price and
  the draft is ready within 24 hours instead of minutes (section 5.6).
- **Revising a draft with AI**: one call per revised section. With no section selected, all AI sections of the
  current version are revised.
- **Vision OCR fallback** (Claude reads the image of a scanned page): one call per qualifying page. It is off by
  default (see section 2).
- **Admin "retry failed job"** on an analysis, draft or ingest job: it repeats the calls of that job (a draft resumes
  after its last finished section).

Everything else is free, because it runs locally or only reads the database:

- document upload, the PDF text layer, DOCX extraction, language detection and chunking;
- Tesseract OCR of scanned pages;
- full-text search, and the passage selection that builds the AI prompts;
- viewing analysis results, Q&A history, drafts and versions, and the frontend's polling of them;
- quote verification of analysis results and citation mapping of Q&A answers (local string and fuzzy matching);
- manual draft edits ("Save as new version"), rename, status changes and delete;
- version compare (a word diff in the browser) and the Word (DOCX) export;
- creating and editing templates (a template only decides how many paid calls a later draft makes);
- the admin usage and cost page, the budget setting and `/api/meta`.

The only code that calls the provider is in `backend/verdictum/services/analysis.py`,
`backend/verdictum/services/qa.py`, `backend/verdictum/services/drafting.py` and
`backend/verdictum/services/ingestion/pipeline.py` (vision OCR). There are no embeddings or other paid APIs.

## 2. Model and effort per feature

Out of the box every feature uses one model: `VERDICTUM_ANTHROPIC_MODEL`, default **`claude-opus-5-5`** (Claude
Opus 5.5). On Bedrock the request goes to `anthropic.claude-opus-5-5`. Since 2026-10-28 the model and the effort can
differ per feature, at two levels (`backend/verdictum/ai/model_choice.py`):

- **Deployment default per feature.** `VERDICTUM_AI_MODEL_ANALYSIS`, `_DRAFT`, `_REVISE`, `_QA` and `_OCR` set the
  model of one feature; empty (the default) means `VERDICTUM_ANTHROPIC_MODEL`. The effort comes from the five
  `VERDICTUM_AI_EFFORT_*` settings below. Both apply to every firm of the deployment and are changed in `.env`
  ([Operations §5](operations.md#5-ai-usage-costs-and-budgets)).
- **Firm choice, set by a firm administrator.** Under *Admin > Settings > AI model and effort per feature* an
  administrator picks, per feature, Claude Opus 5.5, Sonnet 5.5 or Haiku 5.5 and an effort (all three accept `low`
  to `max`), or keeps the deployment default. The choice applies to every lawyer and assistant of that firm for new
  AI work; a job that has started keeps the model and effort it began with, also through its automatic retries, so
  all sections of one draft use one model (only an administrator's retry of a failed job takes the current choice).
  Lawyers and assistants neither see nor change it, and every change is in the audit log
  (`firm.ai_model_settings_changed`, with the previous and new model and effort).
  API: `GET`/`PATCH /api/admin/ai-settings` ([API §2.11](api.md#211-administration-apiadmin)).

Until an operator or a firm administrator changes them, every feature runs on Opus 5.5 with the usual efforts below
(the product owner, 2026-10-28: "use these effort as usual please. do not change all to HIGH."). What a cheaper
model per feature would save is estimated in [section 5.5](#55-model-options-per-feature-and-their-cost).

Each usage row records the model that answered and is priced with that model's row in
`backend/verdictum/ai/pricing.py`, so the usage page shows the cost of the mix a firm chose. A cheaper model lowers
the cost per call roughly in proportion to its price (section 4); whether its answers are good enough is a question
of quality, not of cost, and should be tested on real cases first (section 6). Two points for Claude Haiku 5.5:

- Its list price is five times higher for every token of a call whose prompt is above 100,000 tokens (cache reads and
  writes included). So that a large case does not cross that line, a call on Haiku 5.5 gets at most 80,000 estimated
  tokens of case passages instead of the deployment's context budget (since 2026-11-02,
  [FU-5](follow-ups.md#fu-5-a-smaller-passage-budget-when-haiku-55-is-chosen); "Context budget" below). On a large case
  Haiku 5.5 therefore sees fewer passages than the other models.
- It has no server-side refusal fallback, so Verdictum sends no fallback request for it (see below).

Effort per feature: five deployment settings (`backend/verdictum/config.py`), one per feature, each `low`,
`medium`, `high`, `xhigh` or `max`. A firm's choice above replaces them for that firm:

- **Analysis** (facts, issues, evidence): `high`, setting `VERDICTUM_AI_EFFORT_ANALYSIS`.
- **Draft generation**: `high`, setting `VERDICTUM_AI_EFFORT_DRAFT`.
- **AI revision** ("Revise with AI"): `high`, setting `VERDICTUM_AI_EFFORT_REVISE`. Before this setting existed,
  revision used the draft effort; the default keeps that behaviour.
- **Q&A**: `medium`, setting `VERDICTUM_AI_EFFORT_QA`.
- **Vision OCR** (scanned pages): `low`, setting `VERDICTUM_AI_EFFORT_OCR`. Before this setting existed, the effort
  was fixed at `low` in code; the default keeps that behaviour.

Other settings that affect cost:

- **Thinking.** No thinking parameter and no temperature are sent. On Opus 5.5 adaptive thinking is always on, and
  the effort decides how much Claude thinks (Sonnet 5.5 and Haiku 5.5 also think adaptively by default). Thinking
  tokens are billed as output tokens.
- **Maximum output.** The `max_tokens` of a call, thinking and visible answer together. Since 2026-11-02 each feature
  has its own cap ([FU-4](follow-ups.md#fu-4-raise-or-split-the-16000-token-output-cap)):
  `VERDICTUM_AI_MAX_OUTPUT_TOKENS_ANALYSIS`, `_DRAFT`, `_REVISE`, `_QA` and `_OCR`, and an empty one means the global
  `VERDICTUM_AI_MAX_OUTPUT_TOKENS` (16,000). **Analysis defaults to 32,000**, a deliberate default: in the high case of
  section 5 the facts and issues steps need about 19,000 and 18,000 output tokens, which the old cap of 16,000 cut off.
  Every other feature keeps 16,000. On Opus 5.5 ($20 per million output tokens) that caps the output part of one call at
  $0.64 for analysis and $0.32 for the others. A call whose `max_tokens` is above 21,333 is streamed, as the Anthropic
  SDK requires (an analysis call with the default cap is); streaming changes nothing in the price. A call that reaches
  its cap stops with `max_tokens`, fails with `ai_output_truncated` and is still charged. *Admin > Usage and costs*
  shows the share of such calls per feature (*Cut-off answers by feature*), and the administrator's model card warns at
  the efforts `xhigh` and `max`, which think longer, that an answer can be cut off at the feature's cap, and shows that
  cap.
- **Context budget.** `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`, default 150,000 tokens of case passages per call; a call on
  Claude Haiku 5.5 gets at most 80,000 ([FU-5](follow-ups.md#fu-5-a-smaller-passage-budget-when-haiku-55-is-chosen)). A
  larger case is cut down to the passages that rank highest for the step, section or question. The budget each job or
  question used is logged with its model (`analysis.context_budget`, `draft.context_budget`, `qa.context_budget`; no
  document text).
- **Q&A cache lifetime.** `VERDICTUM_AI_QA_CACHE_TTL`, default `1h`: Q&A keeps the case's documents in the prompt
  cache for an hour instead of 5 minutes (section 3). `5m` goes back to the 5-minute cache.
- **Server-side refusal fallback** (Claude API only, `VERDICTUM_AI_FALLBACKS`, default on). If Opus 5.5 refuses,
  Anthropic retries the request within the same call on its recommended fallback model. The fallback attempt is charged
  at its own model's price (`claude-opus-5` and `claude-opus-4-8` are priced at $5 / $25 per million tokens in
  `backend/verdictum/ai/pricing.py`). Anthropic bills the refused attempt as well only when it arrived mid-stream or its
  category is one of the billed ones (`bio`, `frontier_llm`, `reasoning_extraction`, as of September 2026; *How refusals
  are billed* on the same page). Since 2026-11-02 Verdictum records it the same way
  ([FU-7](follow-ups.md#fu-7-count-refused-attempts-only-when-anthropic-bills-them)): a refused attempt that produced no
  output is priced at $0 unless its category is one of those three (`BILLED_REFUSAL_CATEGORIES` in `pricing.py`, with
  its source and date), and an attempt that declined after producing output is charged at its tokens. The category of an
  attempt that declined before a fallback attempt is read from the `fallback` block of the response; when the response
  does not tell, the attempt is charged. Sonnet 5.5 requests use the fallback too. Haiku 5.5 has none ("Claude Haiku 5.5
  has neither server-side fallback nor fallback credit", Anthropic, *Refusals and fallback*), so its requests are sent
  without it and a refusal stays a refusal. Bedrock has no fallback. On every model, a refusal of the category
  `general_harms` (a usage-policy area outside the named ones) has no recommended fallback model, so it stands even with
  the fallback on (same page, read 2026-10-28).
- **Vision OCR switches.** Both must hold: `VERDICTUM_OCR_VISION_FALLBACK=true` (default `false`) and the firm's
  switch *AI vision for low-confidence scans* is on (on for new Hungarian-profile firms, off for India-profile
  firms). It then runs only for a page with fewer than 25 text-layer characters where Tesseract is missing, failed
  or is not confident enough. Vision calls have no prompt caching. With the `demo` provider (since 2026-11-12,
  [FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)) the same pages get a simulated reading,
  a fixed demo text per language, recorded as an `ocr.vision` call of 0 tokens at $0 (no budget alert); before, the
  demo provider never ran vision.

## 3. Calls, failures, retries, caching and budgets

### Calls per action

- **Q&A**: exactly 1 call per question, answered in the same HTTP response.
- **Analysis step**: 1 call per click. The issues step contains the facts result, and the evidence step contains
  both earlier results, so their prompts are larger, but there is no extra call.
- **Draft**: 1 call per AI section, one after another; a template has at most 20 sections. The starter templates
  have 4 to 10 AI sections, 6.7 on average (87 AI sections in 13 templates, in
  `backend/verdictum/services/template_library.py` and `backend/verdictum/legal_content/in_templates.py`).
- **Revision**: 1 call per revised section, at most one per AI section of the draft.
- **Vision OCR**: 1 call per qualifying page, again each time the document is processed (language change, ingest
  retry, admin retry).

### Failures and what is charged

Every provider call writes one usage row, successful or not (`backend/verdictum/services/usage.py`), and the cost on
it follows the provider's response:

- **Charged:** a truncated answer (the feature's output cap was reached: 32,000 tokens for analysis and 16,000
  for the other features by default), invalid JSON, and an answer whose local post-processing failed (quote
  verification or citation mapping raised; recorded as `error`). The tokens were used, so they are paid even
  though no result is stored.
- **Refusals:** since 2026-11-02 Verdictum records a refusal as Anthropic bills it
  ([FU-7](follow-ups.md#fu-7-count-refused-attempts-only-when-anthropic-bills-them)). A refusal that arrives before any
  output is charged only in the categories `bio`, `frontier_llm` and `reasoning_extraction` (as of September 2026,
  *Refusals and fallback*, "How refusals are billed"); in any other category, or without one, it costs $0 in the usage
  report and against the budget. A refusal after some output (possible in a streamed request) is charged at its tokens.
  On Amazon Bedrock a refusal is still charged at its tokens, because AWS bills by its own terms. With the server-side
  fallback, each attempt follows this rule and the fallback attempt is charged at its own model's price.
- **Not charged ($0):** network errors, timeouts, rate limits (429), server errors (5xx) and authentication errors,
  because no answer came back.
- **Drafting** commits the usage after each section, so a draft that fails later keeps the cost of the sections it
  already wrote. An optional section whose call was refused or truncated becomes a "missing" placeholder, and that
  call is still charged.
- **Vision OCR** commits the usage per page and never fails the job: on any AI error the page keeps its Tesseract or
  text-layer result.

### Retries

- The Anthropic SDK retries transient errors up to 3 times inside one call (600-second timeout). Those failed
  attempts got no answer and cost nothing.
- Background jobs (analysis, draft, revision) get up to 3 attempts in total after a transient AI error, so at most
  2 retries, with a backoff of 60 s and then 120 s (`backend/verdictum/jobs.py`). A retry makes a new paid call
  only because the earlier attempt got no answer, so nothing is charged twice. A draft or revision resumes after
  its last finished section.
- The frontend never retries an AI request on its own.
- An admin retry of a failed job repeats its calls and does not check the budget.
- **Long jobs keep their lock** (since 2026-11-02,
  [FU-6](follow-ups.md#fu-6-keep-the-job-lock-fresh-during-long-analysis-and-draft-jobs)). Every worker re-queues a
  running job whose lock is older than 15 minutes (`STALE_AFTER` in `backend/verdictum/jobs.py`) before it claims one.
  Analysis jobs therefore refresh their lock before and after their AI call, and draft and revision jobs with every
  finished section (`jobs.refresh_lock`). A test first confirmed the double run: a draft whose sections took 10 minutes
  each, and an analysis job that took 30 minutes, were re-queued by a second worker while they were still running
  ([OB-5](open-bugs.md#ob-5-a-long-analysis-or-draft-job-was-re-queued-while-it-was-still-running), fixed). Now a job
  that keeps making progress is not re-queued, and a job whose worker died still is. One AI call can itself run
  longer than 15 minutes (when the SDK retries an attempt that timed out), so since the same day a heartbeat keeps the
  lock fresh every minute while each AI call of a job runs, the vision OCR calls of ingestion included
  (`jobs.lock_heartbeat`; [FU-17](follow-ups.md#fu-17-keep-the-job-lock-fresh-during-one-long-ai-call) and
  [FU-19](follow-ups.md#fu-19-keep-the-job-lock-fresh-during-one-vision-ocr-call), done): another worker no longer
  re-queues the job and repeats the call. A call is made twice only if the worker as a whole stops for longer than
  15 minutes (for example a paused machine) and another worker loop takes the job over.

### Prompt caching

Verdictum marks two cache breakpoints per call (details in
[ai-pipeline.md §5](ai-pipeline.md#5-prompt-caching)):

- Analysis, drafting and revision cache the system prompt and the passage bundle for **5 minutes**; the
  instruction is not cached.
- Q&A caches the system prompt and the document blocks for **1 hour** (`VERDICTUM_AI_QA_CACHE_TTL=1h`, the
  default; `5m` switches Q&A back to 5 minutes); the question is not cached.
- Vision OCR has no caching.
- Batch drafting (section 5.6) caches the system prompt and the passage bundle for **1 hour**: its sections are
  submitted one after another, each when the previous batch has ended, so they are usually more than 5 minutes
  apart, and a 5-minute entry would be gone before the next section reads it.

A 5-minute cache write costs 1.25 times the normal input price, a 1-hour cache write 2 times, and a cache read
0.05 times (on Opus 5.5). Every read restarts the entry's lifetime at no extra cost. Reads only happen within the
lifetime, counted from the start of the previous call that wrote or read the entry, and only when the prefix is
byte-identical, which means:

- **Drafting**: the first AI section writes the cache, the following sections read it, as long as the case fits the
  150,000-token budget. Above the budget each section picks its own passages and every call writes.
- **Revision**: the first revised section writes, the others read.
- **Q&A**: a follow-up question on the same case within an hour of the previous one reads the cache, if the case
  fits the budget. A question asked on its own pays the write. Why 1 hour: a lawyer reads an answer and checks its
  sources before the next question, so questions are often more than 5 minutes apart, and with the 5-minute cache
  each of them would pay a new write.
- **Analysis**: each step most likely writes its own cache entry and gets no read. Anthropic's structured-outputs
  documentation says "Changing the `output_config.format` parameter will invalidate any prompt cache", and the
  facts, issues and evidence steps send different JSON schemas. A read is then only expected when the same step is
  run again within 5 minutes. For a one-off analysis step, caching therefore costs about 25% more on the cached part
  than no caching. This has not been measured against the live API yet (see section 6).
- A change of effort also invalidates the cache, so Q&A (medium) never shares a cache entry with analysis or
  drafting (high). A revision shares the drafting bundle prefix only while it runs with the same model and effort
  as draft generation (both Opus 5.5 at `high` by default); the cache is kept per model, so a firm that puts two
  features on different models gets no shared entry between them.

**When the 1-hour Q&A cache pays off.** On the sample-sized case of section 5 (a cached prefix of 11,200 tokens on
Opus 5.5) a 5-minute write costs $0.056, a 1-hour write $0.0896 and a read $0.00224, per question:

- **Questions more than 5 minutes but less than an hour apart** (the case it is made for): with the 5-minute
  cache every question pays a new write; with the 1-hour cache only the first one does. For 1,000 questions in
  sessions of 5 this saves **$36.29 (₹3,482)**: $80.00 instead of $43.71 typical (low $62.00 instead of $25.71,
  high $122.00 instead of $85.71). The separate AI cost research of 2026-10-28 (not in this repository) found the
  same saving and gave it as ₹3,452, at the market rate of ₹95.11 per US$ instead of the app's 95.95.
- **Questions less than 5 minutes apart**: both caches give 1 write and 4 reads per session of 5, but the 1-hour
  write is $0.0336 dearer, so 1,000 questions cost **$6.72 (₹645) more**.
- **A question with no follow-up within the hour**: it pays the dearer write and gets no read, $0.0336 more per
  question ($33.60 per 1,000 such questions).
- **A case above the 150,000-token budget**: each question selects its own passages, so a follow-up question
  rarely reads the documents from the cache on either lifetime, and the 1-hour write makes such a question about
  $0.45 dearer (section 6).

So the 1-hour cache pays off only when follow-up questions usually come 5 to 60 minutes apart. Anthropic's pricing
page puts it the same way from the other side: caching "pays off after one cache read for the 5-minute duration
(1.25x write), or after two cache reads for the 1-hour duration (2x write)". To go back, set
`VERDICTUM_AI_QA_CACHE_TTL=5m`; the usage report shows whether follow-up questions read the cache (section 6).

### Budget and rate limit

- Each firm has a monthly AI budget in US$ (Admin > Settings). Empty means unlimited; **`0` disables all AI**,
  including the free demo provider, because a spend of 0 already reaches a budget of 0.
- The budget is checked when analysis, Q&A, drafting or revision is **requested**, and before every vision OCR page.
  Once the month's spend reaches the budget, new requests get `402 ai_budget_exceeded`, and vision OCR is skipped
  silently.
- It is a **soft limit**: queued and running jobs, their automatic retries, all sections of a draft that has started,
  and admin job retries are not checked again and can go over the budget.
- Each user may start at most **30 AI requests per hour** (analysis, Q&A, draft and revise share this limit; a draft
  with many sections counts as one request). Vision OCR is not counted.
- **Demo seed rows.** The demo seed (`backend/verdictum/seed/`) writes illustrative usage rows labelled
  `claude-opus-5-5 (illustrative)` and priced at Opus 5.5 rates. No API was called for them, but rows in the current
  month count towards the demo firms' budgets ($50 for the Hungarian firm, $30 for the Indian one).

### When the firm's AI budget is used up

The product owner asked on 2026-10-28: "if firm cost is reached, will the lawyer be able to send question/answer, or
do analysis etc? What error does lawyer gets in this case?" The answer, checked in the code:

**When it applies.** `check_budget` (`backend/verdictum/services/usage.py`) refuses new AI work once the firm's spend
in the current calendar month (UTC; the sum of `cost_usd` of all its usage rows, failed calls included) is **equal
to or above** the monthly budget. Without a budget (empty) it never refuses. A budget of `0` refuses every AI
request from the first one, so it switches AI off for the firm. The month restarts at 00:00 UTC on the 1st (05:30
in India, 01:00 or 02:00 in Hungary), and the requests work again without anyone doing anything.

**Blocked for the lawyer** (and in the same way for an assistant, or an administrator who is a member of the case):

- asking a question in the Q&A tab (`POST /api/cases/{case_id}/qa`);
- running or re-running a guided analysis step: facts, issues or evidence (`POST /api/cases/{case_id}/analyses`);
- generating a new draft from a template (`POST /api/cases/{case_id}/drafts`);
- *Revise with AI* on a draft (`POST /api/drafts/{draft_id}/revise`).

Each of these answers **HTTP `402 Payment Required` with the error code `ai_budget_exceeded`** before anything is
queued or sent to Claude, so the refused request costs nothing. The check comes after sign-in, CSRF, the AI rate
limit and the case access check (a lawyer who may not edit the case gets that error instead), and before the
other checks of the request. The refused request still counts towards the 30 AI requests per hour, because the
rate limit is counted first. The response carries the English developer text "The firm's monthly AI budget has
been reached. A firm administrator can raise it."; the web app never shows it and shows the translation of the
code instead (`frontend/src/i18n/locales/*/errors.json`, key `ai_budget_exceeded`).

**What the lawyer sees before clicking.** `GET /api/auth/me` carries `firm.ai_available`, computed by the same rule
(`budget_exceeded` in `services/usage.py`, which `check_budget` uses), for every role and without amounts. While it
is `false`, each place that starts AI work shows an orange notice, and its button stays visible but disabled, with
the same text as its tooltip (on hover, keyboard focus or touch):

- **Q&A tab:** above the question field; *Send question* (and Ctrl + Enter) is disabled, the question can still be
  typed.
- **Analysis tab:** in the run form of each step; *Run analysis* / *Run again* is disabled.
- **Drafts tab:** under the heading, and again at the top of the *New draft* dialog (which still opens, so the
  templates can be browsed); *Generate draft* is disabled.
- **Draft editor:** in the *Revise with AI* box; *Start revision* is disabled, the feedback can still be written.

The notice text in each interface language (`common:ai_paused`):

- English: "AI features are paused until an administrator raises the firm's AI budget."
- Hungarian: "Az MI-funkciók szünetelnek, amíg egy adminisztrátor meg nem emeli az iroda MI-költségkeretét."
- Hindi: "जब तक कोई प्रशासक फ़र्म का AI बजट नहीं बढ़ाता, तब तक AI सुविधाएँ रोकी गई हैं।"
- Marathi: "प्रशासक फर्मचे AI अंदाजपत्रक वाढवत नाहीत तोपर्यंत AI वैशिष्ट्ये थांबवलेली आहेत."

Viewers, who cannot start AI work anyway, see their usual read-only notes instead. The flag is only a hint: the
server check above is unchanged, so a request sent anyway (from an older page, or by a direct API call) still gets
`402`. The web app loads `me` when it starts, when the window regains focus after a minute, and **after any
`402 ai_budget_exceeded`**, so the notice appears without a page reload once a request has been refused; after an
administrator raises the budget, the buttons work again with the next load of `me` (at the latest on the next window
focus after a minute, or a page reload).

**What the lawyer sees when a request is refused.** A red box titled *An error occurred* with this text in the
lawyer's interface language, and below it a small *Reference ID* line (the request id, for support):

- English: "The firm's monthly AI budget has been used up. Please contact your administrator."
- Hungarian: *Hiba történt* / "Az iroda havi MI-költségkerete elfogyott. Forduljon az adminisztrátorhoz."
- Hindi: *एक त्रुटि हुई* / "फ़र्म का मासिक AI बजट समाप्त हो गया है। कृपया अपने प्रशासक से संपर्क करें।"
- Marathi: *त्रुटी आली* / "फर्मचे मासिक AI अंदाजपत्रक संपले आहे. कृपया आपल्या प्रशासकांशी संपर्क साधा."

(The Hindi and Marathi texts are machine translations awaiting native review, see
[translations.md](translations.md).) The box appears where the action was started:

- **Q&A tab:** under the conversation, just above the question field; the question is put back into the field, so
  it can be sent again later.
- **Analysis tab:** under the *Run analysis* / *Run again* button of the step.
- **New draft dialog:** inside the dialog, which stays open.
- **Draft editor, *Revise with AI*:** inside the revision box, just above the *Start revision* button.

The refusal also reloads `me`, so the notice and the disabled buttons described above appear at once. The lawyer
has no budget amounts of their own; the usage page is for administrators only (follow-up
[FU-1](follow-ups.md#fu-1-tell-lawyers-before-they-click-that-the-ai-budget-is-used-up), done on 2026-10-30 in pull
request #39, added the notice before the click).

**Still works for the lawyer**, because none of it calls Claude:

- signing in, the dashboard, cases and case teams;
- uploading documents and their processing: the PDF text layer, DOCX extraction and Tesseract OCR of scanned pages;
- full-text search, the source drawer, and reading earlier analysis results, Q&A history, drafts and versions;
- manual draft edits (*Save as new version*), flags, status changes, version compare and the Word (DOCX) export;
- templates.

**Vision OCR** (Claude reading a scanned page, if it is switched on) checks the budget before every page. Once the
budget is used up it is **skipped silently**: the page keeps its Tesseract or text-layer result, the document is
processed as usual, and only the server log notes "AI budget exhausted; vision OCR skipped". The lawyer gets no
error.

**Work that is already running finishes.** The budget is a soft limit: it is checked when work is requested, not
during it. Queued and running analysis, draft and revision jobs, their automatic retries, all sections of a draft
that has started, and an administrator's retry of a failed job are not checked again, are charged, and can take the
month's spend above the budget.

**What the administrator sees.** Under *Admin > Usage and costs* the budget card (*Monthly AI budget – current
month*) shows the spend against the budget as a progress bar, which turns red at 90%, and, once the budget is used
up, the red line "The budget is used up – new AI work is refused." With a budget of 0 it says "AI features are
disabled (the budget is 0)." (`GET /api/admin/usage`, field `budget.exceeded`). The administrator's dashboard
also has the tile *AI cost this month* with the share of the budget used; lawyers do not get it.

Since 2026-10-30 every page also shows firm administrators a notice above its content
(`frontend/src/features/admin/AdminBudgetNotice.tsx`, from the `budget` part of the same report):

- from 90% of the budget (where the bar turns red), in orange: *The monthly AI budget is nearly used up*, with the
  share used and the amounts ("90% of this month's AI budget is used (₹4,317.75 of ₹4,797.50). Once it is used
  up, new AI work is refused for the whole firm.");
- once the budget is used up, in red: *The monthly AI budget is used up*, with the amounts and "New AI work
  (questions, analysis steps, drafts and revisions) is refused for the whole firm until the budget is raised or the
  next month begins (UTC)."

Both link to *Usage and costs* and *Change budget* (Admin > Settings). The amounts are in rupees in the English,
Hindi and Marathi interface and in US$ in the Hungarian one. There is no notice without a budget, or with a budget
of 0 (AI switched off on purpose; the budget card says so). Lawyers and assistants never see it and never request
the report. The notice follows the spend when the window regains focus, every five minutes while it is visible,
and at once after the budget is saved.

**Audit entry and e-mail.** Since 2026-11-02
([FU-2](follow-ups.md#fu-2-alert-the-firms-administrators-when-the-ai-budget-is-nearly-or-fully-used)) the first
charged AI call that takes the firm's spend in a UTC month to 90% of a budget above 0, and the first that takes it
to 100%, record the moment: one row of `firm_budget_alerts` per threshold and month, and the audit entry
`firm.ai_budget_threshold_reached` (no actor; the threshold, the month, the budget and the spend in US$). It happens
in `record_usage` (`backend/verdictum/services/usage.py`), in the same transaction as the usage row; a lock on the
firm row and a unique key make it happen once even when several requests and jobs reach the budget at the same
time. Each alert queues the job `budget_alert.email`, which e-mails every active administrator of the firm once, in
their interface language, with the spend and the budget (rupees in English, Hindi and Marathi, US$ in Hungarian)
and links to *Usage and costs* and the budget setting. A 90% e-mail that has not gone out when the budget is used up
is replaced by the 100% one. E-mail is off unless the deployment sets `VERDICTUM_SMTP_HOST`
([Deployment §5.10](deployment.md#510-outgoing-e-mail-smtp)); the audit entry is written either way, and the job then
records that nothing was sent. A budget raised later in the month does not alert again for a threshold already
recorded that month; the demo provider costs nothing and never triggers an alert.

To let the firm continue, an administrator raises or empties the budget under *Admin > Settings > AI budget*; the
next request is checked against the new value, with no restart. Switching features to cheaper models (section 2)
lowers future spend but does not unblock the current month by itself.

Tests: `test_ai_usage.py` (`test_budget_blocks_once_reached`, `test_zero_budget_disables_ai`,
`test_budget_error_uses_the_api_envelope`), `test_qa_api.py::test_budget_exceeded`,
`test_analysis_api.py::test_budget_exhausted_returns_402`, `test_drafts_api.py::test_create_checks_the_ai_budget`,
`test_ingestion_pipeline.py::test_vision_skipped_when_budget_is_exhausted`, `test_admin_usage.py::test_budget_block`,
`test_ai_available.py` (the flag of `/api/auth/me` for every role and sign-in path, without amounts, following the
budget, with the 402 kept), `test_postgres_rls.py::test_ai_available_reads_the_firms_own_usage_under_rls`; in the
frontend `components/__tests__/AiPaused.test.tsx`, `api/__tests__/client.test.ts` (the `me` reload after a 402) and
the budget tests of `QATab.test.tsx`, `AnalysisTab.test.tsx`, `DraftsTab.test.tsx` and `DraftEditorPage.test.tsx`.
The audit entry and the e-mail: `test_budget_alerts.py`, `test_postgres_budget_alerts.py` (concurrent requests,
RLS, the job as the application role) and `pages/__tests__/AdminAuditPage.test.tsx`.

## 4. Prices

Official Anthropic list prices for **Claude Opus 5.5**, from https://platform.claude.com/docs/en/about-claude/pricing,
read on **2026-10-28**, in US$ per million tokens (MTok):

- **Input:** $4.00
- **5-minute cache write:** $5.00 (1.25 times input; analysis, drafting and revision)
- **1-hour cache write:** $8.00 (2 times input; Q&A with the default `VERDICTUM_AI_QA_CACHE_TTL=1h`)
- **Cache read (hit):** $0.20 (0.05 times input on Opus 5.5), whichever cache wrote the entry
- **Output:** $20.00. Thinking tokens are billed as output tokens: "You are billed for the full thinking process,
  not the thinking content visible in the response" (Anthropic, *Thinking: steering and cost*).
- **Long context:** no surcharge; Opus 5.5 is billed at the same rate up to its 1M-token context window.
- **Batch API** (Message Batches): every price above at half, input, output, both cache writes and cache reads
  ("All usage is charged at 50 percent of the standard API prices"; Claude Opus 5.5 batch input $2 and batch
  output $10 per MTok; "The pricing discounts from prompt caching and Message Batches can stack",
  https://platform.claude.com/docs/en/build-with-claude/batch-processing, read 2026-11-03). Verdictum uses it only
  for draft generation, and only where a firm administrator switched batch drafting on (section 5.6,
  [FU-8](follow-ups.md#fu-8-use-the-batch-api-for-analysis-and-drafting-at-half-price)). Its usage rows are flagged
  `batch` and priced at half (`BATCH_PRICE_FACTOR` in `pricing.py`). Not on Bedrock.
- **Not used by Verdictum:** fast mode and US-only data residency (1.1 times).
- **Bedrock** is priced on the AWS price page; regional endpoints cost 10% more than global ones. Verdictum
  estimates Bedrock calls with the Anthropic list prices.

`backend/verdictum/ai/pricing.py` uses exactly these numbers for `claude-opus-5-5` (4.00 / 20.00 / 5.00 / 0.20, and
8.00 for the 1-hour write), so the costs shown under Admin > Usage and costs follow the same formula as this
document:

```
cost in US$ = (input × 4 + 5-minute cache write × 5 + 1-hour cache write × 8 + cache read × 0.20
               + output × 20) / 1,000,000            (× 0.5 for a batch call)
```

The API reports a call's cache writes split by lifetime (`usage.cache_creation`), and `pricing.py` prices each
part at its own rate; if a response has no split, all writes are priced at the lifetime the call asked for. The
usage row stores the total of both in its cache-write column; its cost already contains the right rates.

That figure is an estimate computed from list prices, not Anthropic's invoice; Anthropic bills in US$.

### Other models in the price table

Verdictum calls only Opus 5.5 by default (section 2). The other rows of `pricing.py` price the refusal-fallback
models, the Sonnet 5.5 and Haiku 5.5 calls of a firm whose administrator chose them for a feature, and a deployment
that sets `VERDICTUM_ANTHROPIC_MODEL` or a `VERDICTUM_AI_MODEL_*` setting to another model. List prices from the same
page, read on 2026-10-28, in US$ per MTok as input / 5-minute cache write / 1-hour cache write / cache read / output:

- **Claude Sonnet 5.5** (`claude-sonnet-5-5`): $2 / $2.50 / $4 / $0.10 / $10. The cache read is 0.05 times input,
  as on Opus 5.5 (the page's footnote: "Cache hits and refreshes on Claude Opus 5.5 and Claude Sonnet 5.5 are
  priced at 0.05x the base input price").
- **Claude Sonnet 5** (`claude-sonnet-5`), the model Sonnet 5.5's server-side fallback retries on: $2 / $2.50 /
  $4 / $0.20 / $10.
- **Claude Haiku 5.5** (`claude-haiku-5-5`), prompts up to 100,000 tokens: $0.10 / $0.125 / $0.20 / $0.01 / $0.50.
- **Claude Haiku 5.5, prompts over 100,000 tokens:** $0.50 / $0.625 / $1 / $0.05 / $2.50, five times every price. The
  page says: "A request's prompt length counts all of its input tokens, including cache reads and cache writes.
  Each request is priced on its own". `pricing.py` therefore picks the tier for each call (each attempt of a
  fallback) from that call's own usage: when input + cache writes + cache read is above 100,000 tokens, every token
  of the call, output included, is priced at the higher tier. Exactly 100,000 tokens still pays the lower prices;
  output tokens do not count towards the threshold.
- **Claude Opus 5 and Claude Opus 4.8** (`claude-opus-5`, `claude-opus-4-8`), the fallback models of Opus 5.5:
  $5 / $6.25 / $10 / $0.50 / $25.

On every model the 1-hour cache write is 2 times input ("1-hour cache write: 2x base input price" on the pricing
page). A fallback attempt of a Q&A call is priced at the fallback model's rates; its cache writes follow the split
the API reports for that attempt, or the 1-hour rate when the attempt reports none. A firm whose administrator puts
Q&A on Sonnet 5.5 or Haiku 5.5 (section 2) keeps the 1-hour cache and pays that model's 1-hour write price: $4 on
Sonnet 5.5, $0.20 on Haiku 5.5 (or $1 for a call above 100,000 prompt tokens).

Corrected on 2026-10-28. Before that, `pricing.py` priced Sonnet 5.5 cache reads at $0.20 (twice the list price),
priced every Haiku 5.5 call at the lower tier (so a call over 100,000 prompt tokens was recorded at a fifth of its
cost), and had no row for Claude Sonnet 5 (a Sonnet 5 fallback attempt was priced as an unknown model, at the most
expensive known rate, $5 / $25). None of this changes the Opus 5.5 figures of section 5.

## 5. Cost estimate for a sample workload

The workload, as asked by the product owner: **200 analysis-step runs, 250 drafts generated, 300 AI revisions and
1,000 questions answered**, on Claude Opus 5.5 with the usual efforts (analysis high, drafting and revision high,
Q&A medium). Because the first request asked for effort `high` everywhere, one extra line shows the 1,000 questions
at `high`. The defaults in the code are not changed. A firm whose administrator puts features on Sonnet 5.5 or
Haiku 5.5 (section 2) pays according to those models instead.

Every figure below is given as **low / typical / high**, first in US$, then in rupees.

### 5.1 How the numbers are built

**Rupees.** 95.95 rupees per US$, the app's default `VERDICTUM_USD_INR_RATE`: the last USD/INR quote found on
2026-10-28, dated 2026-09-16, marked "verify" in `backend/verdictum/config.py`. The real rate varies, and Anthropic
bills in US$.

**Case size.** Verdictum works per case, not per document, so each run is assumed to be on a typical case the size
of the bundled sample cases: 5 short documents (1 to 4 pages each), about 10,000 tokens of passages. Together with
the system prompt (about 1,200 tokens) that is a **cached prefix of 11,200 tokens**:

- written to the 5-minute cache (analysis, drafting, revision): 11,200 × $5 / 1M = **$0.056**
- written to the 1-hour cache (Q&A): 11,200 × $8 / 1M = **$0.0896**
- read from the cache: 11,200 × $0.20 / 1M = **$0.00224**
- sent without caching it would be: 11,200 × $4 / 1M = $0.0448

**Uncached input per call** (instruction, case details, the JSON schema plus about 300 tokens of format prompt that
the API adds; averages of the Hungarian and Indian sample cases, measured from the prompt files):

- facts step: 2,600 tokens
- issues step: 7,500 tokens (includes the facts result)
- evidence step: 12,000 tokens (includes the facts and issues results)
- draft section: 13,700 tokens (the section instruction with the analysis results, about 10,700, plus earlier
  sections and the schema; analysis results are assumed present, which is the more expensive case)
- revised section: 3,200 tokens
- question: 500 tokens

**Output per call** (visible answer + thinking, low / typical / high). These are assumptions: the visible part is
based on the demo outputs, the thinking part is a guess for the effort level. They are the main uncertainty.

- facts (high): 3,000 + 2,000 / 5,500 + 5,000 / 9,000 + 10,000 = **5,000 / 10,500 / 16,000** (the high case is
  19,000; this estimate of 2026-10-28 cuts it at the 16,000 cap of that day, where such a call ended as truncated,
  was charged and failed the step; with the analysis cap of 32,000 since 2026-11-02 it fits, see section 5.4)
- issues (high): 2,500 + 2,000 / 4,700 + 5,000 / 8,000 + 10,000 = **4,500 / 9,700 / 16,000** (the high case is
  18,000, cut at the cap of 2026-10-28 in the same way)
- evidence (high): 2,000 + 2,000 / 3,200 + 4,000 / 6,000 + 8,000 = **4,000 / 7,200 / 14,000**
- draft section (high): 400 + 1,000 / 800 + 3,000 / 1,800 + 6,000 = **1,400 / 3,800 / 7,800**
- revised section (high): 400 + 800 / 800 + 2,500 / 1,800 + 5,000 = **1,200 / 3,300 / 6,800**
- question (medium): 200 + 0 / 500 + 600 / 1,200 + 2,000 = **200 / 1,100 / 3,200**
- question (high, comparison only): 200 + 500 / 500 + 1,500 / 1,200 + 4,000 = **700 / 2,000 / 5,200**

**Caching per scenario** (see section 3): each analysis step writes the cache; a draft writes on its first AI
section and reads on the other six; a revision of one section writes; questions come in sessions of 5 on the same
case, each within an hour of the previous one, on the default 1-hour Q&A cache (1 write, 4 reads). With the
5-minute cache (`VERDICTUM_AI_QA_CACHE_TTL=5m`) the same holds only if the questions are less than 5 minutes
apart; the figures for that setting are given for comparison.

**Not included:** vision OCR (off by default), refusal-fallback attempts and re-runs of analysis steps. (A
stale-lock double run, listed here before, no longer happens to a job that makes progress since 2026-11-02, section
3.)

### 5.2 Cost per call

Worked example, typical facts step: (11,200 × 5 + 2,600 × 4 + 10,500 × 20) / 1,000,000 = 0.0560 + 0.0104 + 0.2100 =
**$0.2764**.

- Facts step, cache write: $0.1664 / $0.2764 / $0.3864
- Issues step, cache write: $0.1760 / $0.2800 / $0.4060
- Evidence step, cache write: $0.1840 / $0.2480 / $0.3840
- Draft section, cache write: $0.1388 / $0.1868 / $0.2668
- Draft section, cache read: $0.0850 / $0.1330 / $0.2130
- Revised section, cache write: $0.0928 / $0.1348 / $0.2048
- Revised section, cache read: $0.0390 / $0.0810 / $0.1510
- Question at medium, 1-hour cache write (default): $0.0956 / $0.1136 / $0.1556
- Question at medium, 5-minute cache write (`VERDICTUM_AI_QA_CACHE_TTL=5m`): $0.0620 / $0.0800 / $0.1220
- Question at medium, cache read: $0.0082 / $0.0262 / $0.0682
- Question at high, 1-hour cache write: $0.1056 / $0.1316 / $0.1956
- Question at high, 5-minute cache write: $0.0720 / $0.0980 / $0.1620
- Question at high, cache read: $0.0182 / $0.0442 / $0.1082

Per unit of work:

- One full 3-step analysis (facts + issues + evidence): $0.53 / $0.80 / $1.18 (₹51 / ₹77 / ₹113)
- One draft with 7 AI sections (1 write + 6 reads): $0.65 / $0.99 / $1.55 (₹62 / ₹95 / ₹148)
- One revision of all 7 AI sections (1 write + 6 reads): $0.33 / $0.62 / $1.11 (₹31 / ₹60 / ₹107)

### 5.3 The four activities

**Analysis: 200 runs of one analysis step** (200 calls, one per case). Taken as the first step, facts, which is what
"Run analysis" starts:

- 200 × facts write = **$33.28 / $55.28 / $77.28** (₹3,193 / ₹5,304 / ₹7,415)
- if the 200 runs were of the issues step instead: $35.20 / $56.00 / $81.20; of the evidence step: $36.80 / $49.60 /
  $76.80
- if each is a **full 3-step analysis** (600 calls): 200 × $0.5264 / $0.8044 / $1.1764 = **$105.28 / $160.88 /
  $235.28** (₹10,102 / ₹15,436 / ₹22,575)

**Drafting: 250 drafts generated**, 7 AI sections each (1,750 calls), with analysis results present:

- 250 × (1 write + 6 reads) = 250 × $0.6490 / $0.9850 / $1.5450 = **$162.26 / $246.26 / $386.26** (₹15,569 /
  ₹23,629 / ₹37,062)
- with 4 AI sections per draft instead: $98.48 / $146.48 / $226.48; with 10: $226.04 / $346.04 / $546.04

**Revision: 300 AI revisions**, one section each (300 calls):

- 300 × revised-section write = **$27.84 / $40.44 / $61.44** (₹2,671 / ₹3,880 / ₹5,895)
- if each revision has no section selected, so all 7 AI sections are revised (2,100 calls): 300 × $0.3270 /
  $0.6210 / $1.1110 = **$98.11 / $186.31 / $333.31** (₹9,414 / ₹17,877 / ₹31,981)

**Q&A: 1,000 questions answered** at the usual effort, medium, in sessions of 5 on the default 1-hour cache (200
1-hour writes + 800 reads):

- 200 × write + 800 × read = **$25.71 / $43.71 / $85.71** (₹2,467 / ₹4,194 / ₹8,224), whether the questions of a
  session are 2 or 50 minutes apart
- if every question is asked on its own, with no follow-up within the hour (1,000 1-hour writes): $95.60 / $113.60 /
  $155.60 (₹9,173 / ₹10,900 / ₹14,930)
- **with the 5-minute cache** (`VERDICTUM_AI_QA_CACHE_TTL=5m`): sessions of 5 with questions less than 5 minutes
  apart $18.99 / $36.99 / $78.99 (₹1,822 / ₹3,549 / ₹7,579); questions more than 5 minutes apart, or on their own,
  are 1,000 writes: $62.00 / $80.00 / $122.00 (₹5,949 / ₹7,676 / ₹11,706)
- **comparison at effort high**, sessions of 5: $35.71 / $61.71 / $125.71 (₹3,427 / ₹5,921 / ₹12,062); every
  question on its own: $105.60 / $131.60 / $195.60. With the 5-minute cache: $28.99 / $54.99 / $118.99 and $72.00 /
  $98.00 / $162.00

### 5.4 Grand total

- **Total as asked** (200 facts steps + 250 drafts + 300 one-section revisions + 1,000 questions at medium):
  $33.28 + $162.26 + $27.84 + $25.71 = **$249.09** low, $55.28 + $246.26 + $40.44 + $43.71 = **$385.69** typical,
  $77.28 + $386.26 + $61.44 + $85.71 = **$610.69** high, which is **₹23,900 / ₹37,007 / ₹58,596**.
- **Broader reading** (200 full 3-step analyses, all 7 sections revised each time, same drafts and questions):
  **$391.36 / $637.16 / $1,040.56** (₹37,551 / ₹61,136 / ₹99,842).
- With the 1,000 questions at effort high instead of medium, the total as asked becomes $259.09 / $403.69 / $650.69
  (₹24,860 / ₹38,734 / ₹62,434).
- If every question is asked on its own instead of in sessions, add $69.89 (₹6,706) to any total.
- With the analysis cap of 32,000 (since 2026-11-02) the high facts and issues steps are no longer cut off: they
  produce their 19,000 and 18,000 output tokens and succeed, at $0.4464 instead of $0.3864 per facts step and
  $0.4460 instead of $0.4060 per issues step. That adds $12.00 (₹1,151) to the high figure of the total as asked
  ($622.69, ₹59,747) and $20.00 (₹1,919) to the high figure of the broader reading ($1,060.56, ₹101,761); the low
  and typical figures do not change.
- With `VERDICTUM_AI_QA_CACHE_TTL=5m`, each total is $6.72 (₹645) lower if the questions of a session are less than
  5 minutes apart, and $36.29 (₹3,482) higher if they are more than 5 minutes apart (every question then writes).

Rounded: the workload as asked costs about **$390 (about ₹37,000)**, with a plausible range of $250 to $610 for
sample-sized cases. The 30-requests-per-hour limit means 1,750 requests need at least 59 user-hours, so this is a
workload spread over many users or days.

### 5.5 Model options per feature and their cost

Since 2026-10-28 a firm administrator can put each feature on another model (section 2). These figures come from
the separate AI cost research of 2026-10-28 (not in this repository). They are **estimates**, built the same way
as sections 5.1 to 5.4, for the same workload (200 facts steps, 250 drafts of 7 AI sections, 300 one-section
revisions, 1,000 questions in sessions of 5), with these differences and assumptions:

- **Rupees at ₹95.11 per US$**, the market rate of 2026-10-28 (Google Finance), not the app's 95.95. Figures
  without GST.
- **Q&A on the 5-minute cache** with the questions of a session less than 5 minutes apart. With the default 1-hour
  cache the Q&A part is a little higher (lines "on the 1-hour cache" below).
- Sonnet 5.5 and Haiku 5.5 are assumed to think as much as Opus 5.5 at the same effort. If they think 50% more, the
  recommended mix costs $243.38 instead of $212.63 (typical).
- Haiku 5.5 token counts are raised by 30% as a stress case. Anthropic gives that increase against Haiku 4.5;
  Haiku 5.5 uses the same tokenizer as Opus 5.5, so the real counts are likely lower.
- Vision OCR is not in the totals; it is listed separately per 1,000 pages.
- The high figures use the 16,000-token output cap of 2026-10-28. With the analysis cap of 32,000 (since 2026-11-02)
  the high facts step is no longer cut off and produces 3,000 more output tokens: $12.00 more for the 200 facts
  steps on Opus 5.5 (mixes A and B), $6.00 more on Sonnet 5.5 (mix C).

Every figure is **low / typical / high**.

**A. All Opus 5.5, today's default** (analysis high, drafting high, revision high, Q&A medium, OCR low):

- Total: **$242.37 / $378.97 / $603.97** (₹23,052 / ₹36,044 / ₹57,444).
- On the 1-hour Q&A cache at the app's ₹95.95: $249.09 / $385.69 / $610.69 (₹23,900 / ₹37,007 / ₹58,596), the
  total of section 5.4.

**B. Recommended mix:** analysis on Opus 5.5 `high`, drafting on Sonnet 5.5 `high`, revision on Sonnet 5.5
`medium`, Q&A on Sonnet 5.5 `medium`, vision OCR on Haiku 5.5 `low`:

- Total: **$136.03 / $212.63 / $333.13** (₹12,937 / ₹20,223 / ₹31,684), **44% below all Opus**, ₹15,821 a month
  less (typical).
- By feature (typical): analysis $55.28, drafting $123.13, revision $15.72, Q&A $18.50.
- On the 1-hour Q&A cache at the app's ₹95.95: $139.39 / $215.99 / $336.49 (₹13,374 / ₹20,724 / ₹32,286).

**C. Budget mix:** analysis on Sonnet 5.5 `high`, drafting on Sonnet 5.5 `medium`, revision, Q&A and vision OCR on
Haiku 5.5 (`medium`, `medium`, `low`):

- Total: **$86.98 / $121.55 / $183.40** (₹8,273 / ₹11,561 / ₹17,444), **68% below all Opus**, ₹8,663 a month
  less than the recommended mix (typical), with more quality risk.
- By feature (typical): analysis $27.64, drafting $91.63, revision $1.02, Q&A $1.26.
- On the 1-hour Q&A cache at the app's ₹95.95: $87.20 / $121.77 / $183.62 (₹8,367 / ₹11,684 / ₹17,619).

**Per feature, what a cheaper model changes** (typical, for this workload):

- **Analysis**, 200 facts steps: Opus 5.5 high $55.28, Sonnet 5.5 high $27.64.
- **Drafting**, 250 drafts: Opus 5.5 high $246.26, Sonnet 5.5 high $123.13, Sonnet 5.5 medium $91.63. Drafting
  effort high to medium alone saves $63.00 on Opus 5.5 (₹5,992) and $31.50 on Sonnet 5.5 (₹2,996).
- **Revision**, 300 one-section revisions: Opus 5.5 high $40.44, Sonnet 5.5 medium $15.72, Haiku 5.5 medium $1.02.
- **Q&A**, 1,000 questions: Opus 5.5 medium $36.99, Sonnet 5.5 medium $18.50, Haiku 5.5 medium $1.26 (5-minute
  cache, sessions less than 5 minutes apart). When questions are 5 to 60 minutes apart, the 1-hour cache saves
  $36.29 on Opus 5.5 (₹3,452 at ₹95.11) and $18.14 on Sonnet 5.5 (₹1,725).
- **Vision OCR**, 1,000 scanned pages at `low`: Opus 5.5 $19.60 / $38.00 / $68.40, Sonnet 5.5 $9.80 / $19.00 /
  $34.20, Haiku 5.5 $0.64 / $1.23 / $2.22. Haiku saves about ₹3,500 per 1,000 pages (₹3.61 per page on Opus 5.5,
  about ₹0.12 on Haiku 5.5, typical).

**Quality and what to watch** (from the same research; none of it measured on real cases yet, see AI-06 in
[requirements-traceability.md](requirements-traceability.md)):

- **Keep analysis on Opus 5.5.** Issues, evidence and every draft build on the facts step.
- **Drafting on Sonnet 5.5** is reasonable. Haiku 5.5 is risky there because its legal writing is weaker.
- **Revision and Q&A on Sonnet 5.5:** check that the citations still support the statements.
- **Vision OCR on Haiku 5.5:** check Devanagari and Hungarian accents (character error rate on the OCR proof pages).
- **Haiku 5.5 and large cases:** a call whose prompt is above 100,000 tokens (cache reads and writes included) pays five
  times every price (section 4). Since 2026-11-02 a call on Haiku 5.5 gets at most 80,000 estimated tokens of case
  passages ([FU-5](follow-ups.md#fu-5-a-smaller-passage-budget-when-haiku-55-is-chosen)), which keeps its prompts below
  that line; the other models keep the deployment's 150,000. The price of that is a smaller view of a large case, so
  check Haiku's answers on large cases.
- **Refusals:** Haiku 5.5 has no server-side fallback, so its refusals fail with `ai_refused`; on every model a
  `general_harms` refusal has no fallback (section 2). Test the criminal-law and bail templates before moving
  drafting.
- **Output cap:** at the high estimate, the facts and issues steps need 19,000 and 18,000 output tokens. Since
  2026-11-02 analysis has its own cap of 32,000 ([FU-4](follow-ups.md#fu-4-raise-or-split-the-16000-token-output-cap)),
  so they fit on any model; the other features keep 16,000. A call that is cut off fails and is still charged, and the
  usage report shows the share of such calls per feature.

Before switching a firm, run the templates on the Hungarian and Indian sample cases with Opus 5.5 and the candidate
model, and compare facts and issues recall, dropped citations, schema-valid, truncated and refused calls, a
lawyer's blind rating per section, the OCR character error rate, and the real tokens and cost per call (section 6).
This comparison is follow-up
[FU-3](follow-ups.md#fu-3-check-sonnet-55-and-haiku-55-per-feature-before-a-firm-moves-off-opus-55).
Batch drafting halves the drafting figures above for a firm whose administrator switches it on (section 5.6); it
has no server-side fallback (a section declined in its batch is written once more by a direct call, section
5.6). The analysis has no batch mode, by the product owner's decision of 2026-11-03.

### 5.6 Batch drafting

Since 2026-11-03 a firm administrator can let draft generation use the Message Batches API (*Admin > Settings >
Batch drafting*, [FU-8](follow-ups.md#fu-8-use-the-batch-api-for-analysis-and-drafting-at-half-price)). Each AI
section is then one batch of one request, submitted when the previous section's batch has ended; every token costs
half (section 4), and the system prompt and the passage bundle are cached for 1 hour instead of 5 minutes (section
3). The same assumptions as sections 5.1 and 5.2, on Opus 5.5, low / typical / high:

- **Section, 1-hour cache write**, at half price: (11,200 × 8 + 13,700 × 4 + output × 20) / 1M / 2 = $0.0862 /
  $0.1102 / $0.1502.
- **Section, cache read**, at half price: (11,200 × 0.20 + 13,700 × 4 + output × 20) / 1M / 2 = $0.0425 / $0.0665 /
  $0.1065.
- **One draft with 7 AI sections** (1 write + 6 reads, the sections less than an hour apart): **$0.34 / $0.51 /
  $0.79** (₹33 / ₹49 / ₹76), against $0.65 / $0.99 / $1.55 in the normal mode: **47% to 49% less**.
- **250 drafts:** **$85.33 / $127.33 / $197.33** (₹8,187 / ₹12,217 / ₹18,934), against $162.26 / $246.26 / $386.26;
  $118.93 (₹11,411) less in the typical case.
- **If every section's batch takes longer than an hour**, the cache is gone each time and every section writes:
  $0.60 / $0.77 / $1.05 per draft, still 22% to 32% less than the normal mode (250 drafts: $150.85 / $192.85 /
  $262.85). With the 5-minute cache every section would write in practice, which is why batch requests use the
  1-hour one.

What it costs besides money: a draft takes up to 24 hours (usually under an hour per section, so a draft of 7 AI
sections can take a few hours); a batch has no server-side refusal fallback, so a section the model declines in its
batch is written once more by a direct call with the fallback, at the normal price, when the model has one (Opus 5.5 and
Sonnet 5.5 on the Claude API;
[FU-20](follow-ups.md#fu-20-retry-a-section-refused-in-a-batch-on-the-normal-api-with-the-server-side-fallback)): that
section then costs its batch refusal at half price (when Anthropic bills the refusal) plus one normal call (section
5.2, typical: $0.1330 when it reads the cache, $0.1868 when it writes it); on Haiku 5.5 the refusal stands; and batch
requests are not covered by zero data retention
([security.md](security.md#batch-requests-and-zero-data-retention)). A request that expires (24 hours) or errors is not
billed, and Verdictum submits it again within the job's attempts. The firm's budget is checked when the draft is
started, as in the normal mode. Revisions and the analysis always use the normal mode. In the usage report a batch call
is marked *Batch*; its latency is the time from submission to result.

## 6. Cost drivers and how to get real numbers

### What moves the cost

- **Case size.** Every call re-sends the case passages, up to the 150,000-token budget. Bigger documents raise every
  call:
  - A case of 10-page documents (a bundle of about 50,000 tokens instead of 10,000) adds about $0.20 to every cache
    write and about $0.008 to every cache read.
  - A case at the 150,000-token cap makes the cached part alone $0.756 per call. Above the cap each step, section
    and question selects its own passages, so every call writes and there are no reads: a typical facts step costs
    about $0.98, a question about $1.23 on the 1-hour cache ($0.78 with `VERDICTUM_AI_QA_CACHE_TTL=5m`), and a
    7-section draft about $6.21 (7 writes of $0.887). On such cases a follow-up question rarely sends the same
    passages, so the 1-hour cache mostly adds the dearer write; a deployment whose cases are mostly above the cap
    is cheaper with `VERDICTUM_AI_QA_CACHE_TTL=5m`.
- **Thinking.** Output costs five times as much as input, and at effort `high` thinking is usually most of the
  output. It is the largest uncertainty in this estimate: the typical analysis step assumes 4,000 to 5,000
  thinking tokens ($0.08 to $0.10 per call).
- **Caching.** Reads cost 5% of input, 5-minute writes 125% and 1-hour writes (Q&A) 200%. Drafting and Q&A
  sessions gain the most; one-off analysis steps and isolated questions pay the write premium.
- **Number of AI sections** in a template (4 to 10 in the starter templates) and whether a revision covers one
  section or all of them.
- **Analysis results in drafts.** Without an analysis run, a draft section's instruction is about 8,700 tokens
  smaller, which saves about $0.035 per section.

### Replacing the estimate with real numbers

1. Run a small pilot on real cases with `VERDICTUM_LLM_PROVIDER=anthropic` (for example 10 analyses, 10 drafts, 10
   revisions and 50 questions), with a modest monthly budget set.
2. Open **Admin > Usage and costs** for the pilot period. The breakdown by purpose (`analysis.facts`,
   `analysis.issues`, `analysis.evidence`, `qa`, `draft.generate`, `draft.revise`, `ocr.vision`) gives the cost and
   number of calls; cost divided by calls is the real cost per call. The same data is in `GET /api/admin/usage`.
3. Check the cache columns: `cache_read_input_tokens` above 0 on the second and later draft sections confirms the
   drafting cache, and on issues or evidence steps it would show that the analysis steps do share a cache after all.
   On `qa` calls it shows how often a follow-up question reads the 1-hour cache; if most `qa` calls only write,
   questions are rarely followed up within the hour and `VERDICTUM_AI_QA_CACHE_TTL=5m` is cheaper.
4. Compare the totals with the **Anthropic Console** (usage and cost pages), which shows what Anthropic actually
   bills. On Bedrock, compare with the AWS bill.
5. Replace the per-call figures of section 5.2 with the measured ones and repeat the arithmetic of section 5.3:
   count × cost per call, per activity.

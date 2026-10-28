# AI costs: what costs money, which model, and an estimate

This is the single place for the question "what does the AI in Verdictum cost?". It lists which actions call Claude
and cost money, which model and effort each one uses, what happens on failures, retries and budgets, the official
prices, and a cost estimate for a sample workload. The technical details behind it are in
[ai-pipeline.md](ai-pipeline.md) (sections 3, 5, 13 and 14) and the day-to-day budget tasks in
[operations.md §5](operations.md#5-ai-usage-costs-and-budgets).

Checked against the code on `main` and the Anthropic price list on **2026-10-28**. The estimate in section 5 is
arithmetic from measured prompt sizes and assumed output sizes, not a measurement against the live API; section 6
says how to replace it with real numbers.

## Contents

1. [Summary: what costs money and what is free](#1-summary-what-costs-money-and-what-is-free)
2. [Model and effort per feature](#2-model-and-effort-per-feature)
3. [Calls, failures, retries, caching and budgets](#3-calls-failures-retries-caching-and-budgets)
4. [Prices](#4-prices)
5. [Cost estimate for a sample workload](#5-cost-estimate-for-a-sample-workload)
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
- **Generating a draft** from a template: one call per AI section. Fixed-text sections are free.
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
- **Firm choice, set by a firm administrator.** Under *Settings > AI model and effort per feature* an administrator
  picks, per feature, Claude Opus 5.5, Sonnet 5.5 or Haiku 5.5 and an effort (all three accept `low` to `max`), or
  keeps the deployment default. The choice applies to every lawyer and assistant of that firm for new AI work; a job
  that has started keeps the model and effort it began with, also through its automatic retries, so all sections of
  one draft use one model (only an administrator's retry of a failed job takes the current choice). Lawyers
  and assistants neither see nor change it, and every change is in the audit log (`firm.ai_model_settings_changed`,
  with the previous and new model and effort). API: `GET`/`PATCH /api/admin/ai-settings`
  ([API §2.11](api.md#211-administration-apiadmin)).

Each usage row records the model that answered and is priced with that model's row in
`backend/verdictum/ai/pricing.py`, so the usage page shows the cost of the mix a firm chose. A cheaper model lowers
the cost per call roughly in proportion to its price (section 4); whether its answers are good enough is a question
of quality, not of cost, and should be tested on real cases first (section 6). Two points for Claude Haiku 5.5:

- Its list price is five times higher for every token of a call whose prompt is above 100,000 tokens (cache reads
  and writes included). With the default 150,000-token context budget a large case crosses that line.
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
- **Maximum output.** `VERDICTUM_AI_MAX_OUTPUT_TOKENS`, default 16,000 tokens per call for every feature, thinking
  and visible answer together. At $20 per million output tokens that caps the output part of one call at $0.32.
- **Context budget.** `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`, default 150,000 tokens of case passages per call. A larger
  case is cut down to the passages that rank highest for the step, section or question.
- **Server-side refusal fallback** (Claude API only, `VERDICTUM_AI_FALLBACKS`, default on). If Opus 5.5 refuses,
  Anthropic retries the request within the same call on its recommended fallback model. Both attempts are charged,
  each at its own model's price (`claude-opus-5` and `claude-opus-4-8` are priced at $5 / $25 per million tokens in
  `backend/verdictum/ai/pricing.py`). Sonnet 5.5 requests use the fallback too. Haiku 5.5 has none ("Claude Haiku
  5.5 has no server-side fallback", Anthropic, *Refusals and fallback*), so its requests are sent without it and a
  refusal stays a refusal. Bedrock has no fallback.
- **Vision OCR switches.** All three must hold: `VERDICTUM_OCR_VISION_FALLBACK=true` (default `false`), the firm's
  switch *AI vision for low-confidence scans* is on (on for new Hungarian-profile firms, off for India-profile
  firms), and the provider is not `demo`. It then runs only for a page with fewer than 25 text-layer characters
  where Tesseract is missing, failed or is not confident enough. Vision calls have no prompt caching.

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

- **Charged:** a refusal, a truncated answer (the 16,000-token limit was reached), invalid JSON, and an answer whose
  local post-processing failed (quote verification or citation mapping raised; recorded as `error`). The tokens
  were used, so they are paid even though no result is stored.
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
- **Possible double billing, not tested:** analysis and draft jobs do not refresh their job lock, and the worker
  re-queues a running job whose lock is older than 15 minutes (`STALE_AFTER` in `backend/verdictum/jobs.py`). A very
  long draft could therefore be picked up a second time and some sections billed twice.

### Prompt caching

Verdictum marks two 5-minute cache breakpoints per call (details in
[ai-pipeline.md §5](ai-pipeline.md#5-prompt-caching)):

- Analysis, drafting and revision cache the system prompt and the passage bundle; the instruction is not cached.
- Q&A caches the system prompt and the document blocks; the question is not cached.
- Vision OCR has no caching.

A cache write costs 1.25 times the normal input price, a cache read 0.05 times. Reads only happen within 5 minutes
and only when the prefix is byte-identical, which means:

- **Drafting**: the first AI section writes the cache, the following sections read it, as long as the case fits the
  150,000-token budget. Above the budget each section picks its own passages and every call writes.
- **Revision**: the first revised section writes, the others read.
- **Q&A**: a follow-up question on the same case within 5 minutes reads the cache, if the case fits the budget. A
  question asked on its own pays the write.
- **Analysis**: each step most likely writes its own cache entry and gets no read. Anthropic's structured-outputs
  documentation says "Changing the `output_config.format` parameter will invalidate any prompt cache", and the
  facts, issues and evidence steps send different JSON schemas. A read is then only expected when the same step is
  run again within 5 minutes. For a one-off analysis step, caching therefore costs about 25% more on the cached part
  than no caching. This has not been measured against the live API yet (see section 6).
- A change of effort also invalidates the cache, so Q&A (medium) never shares a cache entry with analysis or
  drafting (high). A revision shares the drafting bundle prefix only while it runs with the same model and effort
  as draft generation (both Opus 5.5 at `high` by default); the cache is kept per model, so a firm that puts two
  features on different models gets no shared entry between them.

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
- **Demo seed rows.** The demo seed (`backend/verdictum/seed.py`) writes illustrative usage rows labelled
  `claude-opus-5-5 (illustrative)` and priced at Opus 5.5 rates. No API was called for them, but rows in the current
  month count towards the demo firms' budgets ($50 for the Hungarian firm, $30 for the Indian one).

## 4. Prices

Official Anthropic list prices for **Claude Opus 5.5**, from https://platform.claude.com/docs/en/about-claude/pricing,
read on **2026-10-28**, in US$ per million tokens (MTok):

- **Input:** $4.00
- **5-minute cache write:** $5.00 (1.25 times input; the only cache duration Verdictum uses)
- **Cache read (hit):** $0.20 (0.05 times input on Opus 5.5)
- **Output:** $20.00. Thinking tokens are billed as output tokens: "You are billed for the full thinking process,
  not the thinking content visible in the response" (Anthropic, *Thinking: steering and cost*).
- **Long context:** no surcharge; Opus 5.5 is billed at the same rate up to its 1M-token context window.
- **Not used by Verdictum:** the 1-hour cache ($8), the Batch API (half price, but Verdictum has no batch code), fast
  mode and US-only data residency (1.1 times).
- **Bedrock** is priced on the AWS price page; regional endpoints cost 10% more than global ones. Verdictum
  estimates Bedrock calls with the Anthropic list prices.

`backend/verdictum/ai/pricing.py` uses exactly these numbers for `claude-opus-5-5` (4.00 / 20.00 / 5.00 / 0.20), so
the costs shown under Admin > Usage and costs follow the same formula as this document:

```
cost in US$ = (input × 4 + cache write × 5 + cache read × 0.20 + output × 20) / 1,000,000
```

That figure is an estimate computed from list prices, not Anthropic's invoice; Anthropic bills in US$.

### Other models in the price table

Verdictum calls only Opus 5.5 by default (section 2). The other rows of `pricing.py` price the refusal-fallback
models, the Sonnet 5.5 and Haiku 5.5 calls of a firm whose administrator chose them for a feature, and a deployment
that sets `VERDICTUM_ANTHROPIC_MODEL` or a `VERDICTUM_AI_MODEL_*` setting to another model. List prices from the same
page, read on 2026-10-28, in US$ per MTok as input / 5-minute cache write / cache read / output:

- **Claude Sonnet 5.5** (`claude-sonnet-5-5`): $2 / $2.50 / $0.10 / $10. The cache read is 0.05 times input, as on
  Opus 5.5 (the page's footnote: "Cache hits and refreshes on Claude Opus 5.5 and Claude Sonnet 5.5 are priced at
  0.05x the base input price").
- **Claude Sonnet 5** (`claude-sonnet-5`), the model Sonnet 5.5's server-side fallback retries on: $2 / $2.50 /
  $0.20 / $10.
- **Claude Haiku 5.5** (`claude-haiku-5-5`), prompts up to 100,000 tokens: $0.10 / $0.125 / $0.01 / $0.50.
- **Claude Haiku 5.5, prompts over 100,000 tokens:** $0.50 / $0.625 / $0.05 / $2.50, five times every price. The
  page says: "A request's prompt length counts all of its input tokens, including cache reads and cache writes.
  Each request is priced on its own". `pricing.py` therefore picks the tier for each call (each attempt of a
  fallback) from that call's own usage: when input + cache write + cache read is above 100,000 tokens, every token
  of the call, output included, is priced at the higher tier. Exactly 100,000 tokens still pays the lower prices;
  output tokens do not count towards the threshold.
- **Claude Opus 5 and Claude Opus 4.8** (`claude-opus-5`, `claude-opus-4-8`), the fallback models of Opus 5.5:
  $5 / $6.25 / $0.50 / $25.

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

- written to the cache: 11,200 × $5 / 1M = **$0.056**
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

- facts (high): 3,000 + 2,000 / 5,500 + 5,000 / 9,000 + 10,000 = **5,000 / 10,500 / 16,000** (the high case would be
  19,000 and is cut at the 16,000 cap; such a call ends as truncated, is charged and fails the step)
- issues (high): 2,500 + 2,000 / 4,700 + 5,000 / 8,000 + 10,000 = **4,500 / 9,700 / 16,000** (the high case would be
  18,000 and is cut at the cap)
- evidence (high): 2,000 + 2,000 / 3,200 + 4,000 / 6,000 + 8,000 = **4,000 / 7,200 / 14,000**
- draft section (high): 400 + 1,000 / 800 + 3,000 / 1,800 + 6,000 = **1,400 / 3,800 / 7,800**
- revised section (high): 400 + 800 / 800 + 2,500 / 1,800 + 5,000 = **1,200 / 3,300 / 6,800**
- question (medium): 200 + 0 / 500 + 600 / 1,200 + 2,000 = **200 / 1,100 / 3,200**
- question (high, comparison only): 200 + 500 / 500 + 1,500 / 1,200 + 4,000 = **700 / 2,000 / 5,200**

**Caching per scenario** (see section 3): each analysis step writes the cache; a draft writes on its first AI
section and reads on the other six; a revision of one section writes; questions come in sessions of 5 on the same
case within 5 minutes (1 write, 4 reads).

**Not included:** vision OCR (off by default), refusal-fallback attempts, the possible stale-lock double run, and
re-runs of analysis steps.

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
- Question at medium, cache write: $0.0620 / $0.0800 / $0.1220
- Question at medium, cache read: $0.0082 / $0.0262 / $0.0682
- Question at high, cache write: $0.0720 / $0.0980 / $0.1620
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

**Q&A: 1,000 questions answered** at the usual effort, medium, in sessions of 5 (200 writes + 800 reads):

- 200 × write + 800 × read = **$18.99 / $36.99 / $78.99** (₹1,822 / ₹3,549 / ₹7,579)
- if every question is asked on its own (1,000 writes): $62.00 / $80.00 / $122.00 (₹5,949 / ₹7,676 / ₹11,706)
- **comparison at effort high**, sessions of 5: $28.99 / $54.99 / $118.99 (₹2,782 / ₹5,276 / ₹11,417); every question
  on its own: $72.00 / $98.00 / $162.00

### 5.4 Grand total

- **Total as asked** (200 facts steps + 250 drafts + 300 one-section revisions + 1,000 questions at medium):
  $33.28 + $162.26 + $27.84 + $18.99 = **$242.37** low, $55.28 + $246.26 + $40.44 + $36.99 = **$378.97** typical,
  $77.28 + $386.26 + $61.44 + $78.99 = **$603.97** high, which is **₹23,256 / ₹36,362 / ₹57,951**.
- **Broader reading** (200 full 3-step analyses, all 7 sections revised each time, same drafts and questions):
  **$384.64 / $630.44 / $1,033.84** (₹36,907 / ₹60,491 / ₹99,197).
- With the 1,000 questions at effort high instead of medium, the total as asked becomes $252.37 / $396.97 / $643.97
  (₹24,215 / ₹38,089 / ₹61,789).
- If every question is asked on its own instead of in sessions, add $43.01 (₹4,127) to any total.

Rounded: the workload as asked costs about **$380 (about ₹36,000)**, with a plausible range of $240 to $600 for
sample-sized cases. The 30-requests-per-hour limit means 1,750 requests need at least 59 user-hours, so this is a
workload spread over many users or days.

## 6. Cost drivers and how to get real numbers

### What moves the cost

- **Case size.** Every call re-sends the case passages, up to the 150,000-token budget. Bigger documents raise every
  call:
  - A case of 10-page documents (a bundle of about 50,000 tokens instead of 10,000) adds about $0.20 to every cache
    write and about $0.008 to every cache read.
  - A case at the 150,000-token cap makes the cached part alone $0.756 per call. Above the cap each step, section
    and question selects its own passages, so every call writes and there are no reads: a typical facts step costs
    about $0.98, a question about $0.78, and a 7-section draft about $6.21 (7 writes of $0.887).
- **Thinking.** Output costs five times as much as input, and at effort `high` thinking is usually most of the
  output. It is the largest uncertainty in this estimate: the typical analysis step assumes 4,000 to 5,000
  thinking tokens ($0.08 to $0.10 per call).
- **Caching.** Reads cost 5% of input, writes 125%. Drafting and Q&A sessions gain the most; one-off analysis steps
  and isolated questions pay the write premium.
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
4. Compare the totals with the **Anthropic Console** (usage and cost pages), which shows what Anthropic actually
   bills. On Bedrock, compare with the AWS bill.
5. Replace the per-call figures of section 5.2 with the measured ones and repeat the arithmetic of section 5.3:
   count × cost per call, per activity.

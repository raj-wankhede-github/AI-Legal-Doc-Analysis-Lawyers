# ADR 0016: Batch drafting through the Message Batches API, with jobs that wait

- **Status:** Accepted
- **Date:** 2026-11-03

## Context

Anthropic's Message Batches API charges half the normal price for every token of a request (input, output,
cache writes and reads), in exchange for asynchronous processing: "most batches completing within 1 hour",
results "after 24 hours" at the latest, then the request expires
([Batch processing](https://platform.claude.com/docs/en/build-with-claude/batch-processing), read 2026-11-03).
A batch request cannot use the server-side refusal fallback, and the Batch API is not eligible for zero data
retention (29-day retention). Amazon Bedrock has its own, S3-based batch inference, not this API.

The product owner chose on 2026-11-03
([USER_DECISIONS.md](../design/indic/USER_DECISIONS.md#batch-api-fu-9-and-ob-1-2026-11-03)): batches for **draft
generation only**, switched on per firm by an **administrator**, and an **e-mail to the lawyer** when the draft is
ready. Follow-up [FU-8](../follow-ups.md#fu-8-use-the-batch-api-for-analysis-and-drafting-at-half-price).

Draft generation writes the AI sections one after another (each prompt contains the sections before it), so a
draft cannot be one batch: it needs one batch round per AI section. A worker must not be blocked for hours, and the
job lock of [ADR 0002](0002-postgresql-system-of-record-fts-and-job-queue.md) is re-queued as stale after 15
minutes.

## Decision

- **Firm setting, deployment switch.** `firms.ai_batch_drafting` (migration `0006`, off by default), changed only
  through `PATCH /api/admin/ai-settings` (`batch_drafting`, audited as `firm.ai_batch_drafting_changed`).
  `VERDICTUM_AI_BATCH_ENABLED` (default on) lets the operator forbid it; it cannot be switched on with the Bedrock
  provider. A new draft's pending request records the mode (`"batch": true`); it is kept through automatic retries
  and resolved again on an administrator's retry, like the model and effort.
- **One batch of one request per AI section.** `AnthropicProvider.submit_structured_batch` sends exactly the
  parameters of the direct call (same prompts, schema, effort and output cap), without `fallbacks` or its beta,
  never streamed, with both cache breakpoints on the 1-hour lifetime: the sections of a batch draft are usually
  more than 5 minutes apart, so the 5-minute cache would be written again for every section and never read.
- **Jobs that wait.** A handler may raise `JobDeferred(delay)`: the runner commits the handler's work, puts the job
  back to `queued` with `run_after = now + delay` (`VERDICTUM_AI_BATCH_POLL_SECONDS`, default 60) and does not count
  the attempt. The generation job stores the pending batch in the draft's partial results (batch id, `custom_id`,
  provider, model, submission time and the passage selection's chunk ids), and the batch id on the job. Each later
  run checks the batch; once it has ended, the result goes through the steps of a direct answer (verification,
  flags, markers, usage at half price) and the next section is submitted.
- **Failures.** An expired request or a server error of the request is submitted again as a normal retry of the job
  (within its attempts); a refusal has no server-side fallback in a batch, so a section the model declined in its batch
  is written once more by a direct call with the fallback, at the normal price, when the model has the fallback (Claude
  Opus 5.5 and Sonnet 5.5 on the Claude API; FU-20, the product owner's choice of 2026-11-03); otherwise, or when the
  direct call is refused too, it is handled like a refused direct call; an unreachable Batch API keeps the batch
  pending, up to 25 hours after submission. A deleted draft's batch is canceled at the job's next run.
- **Prices.** `LLMUsage.batch` and `ai_usage.batch` (migration `0006`); `pricing.cost` multiplies the whole cost by
  `BATCH_PRICE_FACTOR` (0.5). The budget check at draft creation is unchanged.
- **E-mail.** A `draft.email` job, queued in the transaction that stores the draft (or marks it failed), mails the
  lawyer who started it in their interface language, with ids only (`services/draft_emails.py`).
- **Demo provider.** Simulates batches offline (the result is computed at submission and collected at the first
  check), so the feature can be shown and tested without Claude.

## Consequences

**Easier**

- Drafting costs about half (section 5.6 of [ai-costs.md](../ai-costs.md#56-batch-drafting)); no worker or job
  lock is held while a batch runs.
- The direct path is unchanged: with the setting off (the default) requests, prompts and outputs are byte for byte
  the same, and the Hungarian golden snapshots did not change.

**Harder**

- A draft takes up to 24 hours (usually under an hour per section, so a draft of 7 AI sections can take several
  hours); lawyers rely on the e-mail or the page.
- No refusal fallback and no zero data retention for batch requests: the administrator's card says so. A
  section declined in its batch costs its batch refusal (half price) plus one direct call at the normal price.
- A worker that dies between the submission and the commit that records it can submit a section a second time
  (the same small window as a direct call that completes after a crash).

## Alternatives considered

- **All sections of a draft in one batch.** Rejected: each section's prompt contains the sections written before
  it; generating them independently would change the drafts.
- **Keep the job running and sleep.** Rejected: it would hold a worker and need a lock heartbeat for up to 24
  hours.
- **Bedrock batch inference.** Not implemented: a different, S3-based API; Bedrock deployments keep the normal path.
- **Batches for the analysis.** Not implemented, by the product owner's decision of 2026-11-03.

# ADR 0011: Claude through a provider abstraction, with an Amazon Bedrock EU option

- **Status:** Accepted
- **Date:** 2026-10-17

## Context

Verdictum uses Claude for guided analysis, question answering, drafting and (optionally) vision OCR. Firms differ
in where they are willing to send privileged text: some accept Anthropic's Claude API under its terms, others want
processing inside an AWS account they control, in an EU region. Development, automated tests and sales demos
must work without any API key or network access ([ADR 0012](0012-offline-demo-provider.md)).

The product relies on specific API capabilities: structured outputs, document citations, effort control, prompt
caching, refusal handling and per-call usage including cache tokens. Generic multi-provider libraries tend to
lag behind such features or hide them.

## Decision

**One protocol, three implementations.** `LLMProvider` in `backend/verdictum/ai/provider.py` defines three
synchronous operations:

| Operation | Used by |
|---|---|
| `generate_structured(purpose, system, bundle, instruction, output_model, effort, max_tokens)` | analysis steps, draft sections, revisions |
| `answer_with_citations(purpose, system, documents, question, effort)` | Q&A |
| `transcribe_page_image(png_bytes, language_hint)` | vision OCR fallback |

`get_provider` selects the implementation from `VERDICTUM_LLM_PROVIDER`:

| Value | Implementation | Client |
|---|---|---|
| `demo` (default) | `DemoProvider` (`backend/verdictum/ai/demo/`) | none, offline |
| `anthropic` | `AnthropicProvider` (`backend/verdictum/ai/anthropic_provider.py`) | `anthropic.Anthropic` with `VERDICTUM_ANTHROPIC_API_KEY` (or `ANTHROPIC_API_KEY`) |
| `bedrock` | the same class, platform `bedrock` | `anthropic.AnthropicBedrockMantle` in `VERDICTUM_BEDROCK_REGION` (default `eu-central-1`), model id `anthropic.<VERDICTUM_ANTHROPIC_MODEL>`, AWS credentials from the environment |

**Request conventions** (implemented in `AnthropicProvider`):

- Model `VERDICTUM_ANTHROPIC_MODEL`, default `claude-opus-5-5`.
- Effort set explicitly per use: analysis `VERDICTUM_AI_EFFORT_ANALYSIS` (`high`), drafting
  `VERDICTUM_AI_EFFORT_DRAFT` (`high`), Q&A `VERDICTUM_AI_EFFORT_QA` (`medium`), vision OCR `low`. Since
  2026-10-28 revision has its own `VERDICTUM_AI_EFFORT_REVISE` (`high`) and vision OCR `VERDICTUM_AI_EFFORT_OCR`
  (`low`).
- No sampling parameters, no `thinking` parameter, no assistant prefill and **no tools**.
- The system prompt and the passage bundle carry `cache_control: ephemeral` and come before the volatile
  instruction, so repeated calls on the same case hit the prompt cache.
- `stop_reason` is checked before any content is read: `refusal` → `AIRefusalError`; `max_tokens` or a context
  window overflow → `AITruncatedError`; both carry usage so the call is still billed.
- On the Claude API, `VERDICTUM_AI_FALLBACKS=true` (default) sends requests through the server-side refusal
  fallback beta (`server-side-fallback-2026-07-01`, `fallbacks="default"`); usage of every attempt is priced at
  its own model's rate. Not available on Bedrock.
- SDK client with `max_retries=3` and a 600 s timeout; SDK exceptions are mapped onto one error hierarchy
  (`ai_unavailable` retryable; `ai_refused`, `ai_output_truncated`, `ai_misconfigured`, `ai_request_failed` not).
  Messages never contain document text; the API key is never logged.

**Accounting.** Every call, successful or not, writes an `ai_usage` row (purpose, provider, model, input, output,
cache-write and cache-read tokens, cost in USD from `backend/verdictum/ai/pricing.py`, latency, status, provider
request id). Unknown models are priced at the most expensive known rate, so budgets over-count rather than
under-count.

## Consequences

**Easier**

- Switching between the Claude API and Bedrock is a configuration change; services do not change.
- Tests inject fake SDK clients or use the demo provider; no test touches the network.
- The full feature set of the API is available without waiting for a framework to support it; the
  implementation is about 500 lines and covered by `test_ai_anthropic_provider.py`.
- Firms can keep processing in an EU AWS region under their own account.

**Harder**

- The protocol is shaped by Claude's capabilities (citations, effort); adding a non-Claude model would need an
  adapter for citations and structured outputs.
- Bedrock has no refusal fallback in this implementation, and Bedrock pricing can differ from first-party
  prices; the price table must then be adjusted (`set_price`, currently in code only).
- The Bedrock path is not usable out of the box: SigV4 signing needs `boto3`/`botocore`, which are not in the
  backend dependencies or the image, and the path has only been tested with a fake client, never against AWS
  ([ai-pipeline.md §2](../ai-pipeline.md#2-provider-abstraction)).
- Calls are non-streaming; output above roughly 21k tokens would require switching to streaming first.
- Q&A runs synchronously in the API process, so the API container needs outbound HTTPS as well as the worker.

## Amendment (2026-10-28): model and effort per feature, chosen per firm

The decision above fixed one model for the whole deployment (`VERDICTUM_ANTHROPIC_MODEL`). Since 2026-10-28 the
model and the effort are chosen per AI feature (`analysis`, `draft`, `revise`, `qa`, `ocr`), so that a firm whose
results are not good enough on one model, or which wants to spend less on simpler work, can change it without a
deployment change:

- **Deployment default:** `VERDICTUM_AI_MODEL_<FEATURE>` (empty: `VERDICTUM_ANTHROPIC_MODEL`) and
  `VERDICTUM_AI_EFFORT_<FEATURE>`.
- **Firm choice:** a firm administrator picks, per feature, Claude Opus 5.5, Sonnet 5.5 or Haiku 5.5 and an effort
  that model accepts, or keeps the default (`firms.ai_model_settings`, migration `0004`,
  `PATCH /api/admin/ai-settings`). It applies to every lawyer and assistant of the firm, they cannot see or change
  it, and each change is audited (`firm.ai_model_settings_changed`).
- **One resolver:** `backend/verdictum/ai/model_choice.py::resolve`. Each job or request resolves once; the
  provider is built for that model (`get_provider(settings, model=…)`), so a draft's sections share one model.
- **Fallback per model:** the server-side refusal fallback is sent only for models that have it on the Claude API
  (Opus 5.5 and Sonnet 5.5). Claude Haiku 5.5 has none (Anthropic, *Refusals and fallback*, read 2026-10-28), so
  its requests go out without the beta and its refusals fail with `ai_refused`.

Not changed: the allow-list is code, not configuration; Bedrock still has no fallback; prices stay in
`ai/pricing.py`, and every usage row is priced by the model that answered.

The same day, Q&A moved to the 1-hour prompt cache (`VERDICTUM_AI_QA_CACHE_TTL=1h`, the default; its two
breakpoints send `{"type": "ephemeral", "ttl": "1h"}`), because lawyers often ask follow-up questions more than
5 minutes apart. Analysis, drafting and revision keep the 5-minute cache. Costs:
[AI costs §3](../ai-costs.md#prompt-caching).

## Alternatives considered

- **LangChain, LlamaIndex or LiteLLM.** Faster to start, but hide prompts, lag behind API features and add a large
  dependency tree to a security-sensitive product. Rejected.
- **Calling the SDK directly from services.** Less code, but no single place for error mapping, usage accounting,
  caching layout and test fakes. Rejected.
- **Google Vertex AI as a third platform.** Not implemented; the same pattern would apply if a client needs it.

## Revisit when

- A client requires a different platform (for example Vertex AI) or a non-Claude model.
- Long outputs are needed: switch to streaming requests.
- Bedrock refusals become a practical problem: wire the SDK's client-side fallback middleware.

## References

- `backend/verdictum/ai/provider.py`, `ai/anthropic_provider.py`, `ai/model_choice.py`, `ai/pricing.py`, `ai/prompts/`,
  `backend/verdictum/services/usage.py`, `backend/verdictum/config.py`
- Tests: `backend/tests/test_ai_provider.py`, `test_ai_anthropic_provider.py`, `test_ai_pricing.py`,
  `test_ai_usage.py`
- [ai-pipeline.md](../ai-pipeline.md), [deployment.md](../deployment.md) (choosing Claude API or Bedrock),
  [third-party.md](../third-party.md)

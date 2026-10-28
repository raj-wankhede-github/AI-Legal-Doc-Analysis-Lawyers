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

- `backend/verdictum/ai/provider.py`, `ai/anthropic_provider.py`, `ai/pricing.py`, `ai/prompts/`,
  `backend/verdictum/services/usage.py`, `backend/verdictum/config.py`
- Tests: `backend/tests/test_ai_provider.py`, `test_ai_anthropic_provider.py`, `test_ai_pricing.py`,
  `test_ai_usage.py`
- [ai-pipeline.md](../ai-pipeline.md), [deployment.md](../deployment.md) (choosing Claude API or Bedrock),
  [third-party.md](../third-party.md)

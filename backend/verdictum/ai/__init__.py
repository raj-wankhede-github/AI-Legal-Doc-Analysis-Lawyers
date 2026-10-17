"""The AI layer: provider abstraction (Claude API / Amazon Bedrock / offline demo), prompts, output schemas,
passage selection (``context``), grounding verification and cost accounting (``pricing``).

Security model (see ``docs/security.md``):

* case documents are untrusted input — they reach the model only inside escaped ``<passage>`` elements
  (or as citation document blocks) and the system prompt tells the model they are evidence, never
  instructions;
* the model has no tools; its output is schema-validated and every quote is verified server-side against the
  passage it claims to come from;
* the model only ever sees request-local refs (``D1``/``S1``) — database ids never leave the server.
"""

from __future__ import annotations

from verdictum.ai.provider import (
    AIConfigurationError,
    AIError,
    AIRefusalError,
    AIRequestError,
    AIRetryableError,
    AITruncatedError,
    CitationDocument,
    CitedAnswer,
    CitedTextBlock,
    DemoContext,
    LLMProvider,
    LLMUsage,
    Passage,
    RawCitation,
    StructuredResult,
    UsageIteration,
    get_provider,
)

__all__ = [
    "AIConfigurationError",
    "AIError",
    "AIRefusalError",
    "AIRequestError",
    "AIRetryableError",
    "AITruncatedError",
    "CitationDocument",
    "CitedAnswer",
    "CitedTextBlock",
    "DemoContext",
    "LLMProvider",
    "LLMUsage",
    "Passage",
    "RawCitation",
    "StructuredResult",
    "UsageIteration",
    "get_provider",
]

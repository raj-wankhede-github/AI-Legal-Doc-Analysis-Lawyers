"""Shared building blocks of the AI output schemas.

The Pydantic models in ``verdictum.ai.schemas`` are converted to the JSON schema Claude must follow
(structured outputs). Two rules keep that conversion lossless and robust:

* field descriptions are prompt text — they tell the model what good output looks like;
* no length/range constraints and no defaults: the API cannot enforce them (the SDK moves them into the
  description), so a validator would reject output the model was allowed to produce. Limits are stated in the
  descriptions instead and enforced downstream (verification caps quote matching, the UI clamps text).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class OutputModel(BaseModel):
    """Base class of every model output schema. Unknown keys are ignored (structured outputs send none)."""

    model_config = ConfigDict(extra="ignore")


class SourceRef(OutputModel):
    """Evidence for a statement: a passage ref plus a verbatim excerpt of that passage."""

    ref: str = Field(
        description=(
            "Ref of the passage that supports the statement, exactly as given in the case documents, "
            'e.g. "S12". Use only refs that appear in the provided passages.'
        )
    )
    quote: str = Field(
        description=(
            "Verbatim excerpt copied character-for-character from that passage (keep spelling, accents, "
            "numbers and punctuation; do not translate, paraphrase or join separate passages). Choose the "
            "shortest contiguous excerpt that proves the statement, at most 300 characters."
        )
    )


SOURCES_DESCRIPTION = (
    "Passages supporting this item, each with a verbatim quote. Leave the list empty only if no passage "
    "supports the item — never invent a ref or a quote."
)

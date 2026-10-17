"""API schemas of question answering with citations (spec §5 "Q&A with citations")."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from verdictum.schemas.analysis import ContextInfo, clean_multiline
from verdictum.schemas.common import StrictRequest, UserRef

MAX_QUESTION_CHARS = 2000


class QARequest(StrictRequest):
    """``POST /api/cases/{case_id}/qa``."""

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        cleaned = clean_multiline(value)
        if not cleaned:
            raise ValueError("question must not be empty")
        return cleaned


class Citation(BaseModel):
    """A native citation resolved server-side to the cited chunk (the model never sees database ids)."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_no: int
    label: str
    cited_text: str


class AnswerBlock(BaseModel):
    text: str
    citations: list[Citation]


class QAAnswer(BaseModel):
    blocks: list[AnswerBlock]
    context_info: ContextInfo | None = None


class QAExchangeOut(BaseModel):
    id: uuid.UUID
    question: str
    answer: QAAnswer
    has_uncited_content: bool
    created_at: datetime
    created_by: UserRef
    model: str | None

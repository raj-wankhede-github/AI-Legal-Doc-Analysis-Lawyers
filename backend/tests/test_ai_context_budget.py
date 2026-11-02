"""The passage budget follows the feature's model (follow-up FU-5).

Claude Haiku 5.5 gets at most 80,000 estimated tokens of case passages per call, so that its prompts stay at
or below the 100,000 tokens above which every price of the call is five times higher; the other models keep
``VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`` (150,000 by default). Checked for Q&A and analysis end to end, with the
real provider class on a fake SDK client that answers with the size of what it was sent (no network, no cost).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ApiClient
from tests.factories import login, make_case, make_document, make_firm, make_user, run_jobs
from tests.test_ai_anthropic_provider import FACTS_JSON, FakeStream, make_message
from verdictum.ai import model_choice, pricing
from verdictum.ai.anthropic_provider import AnthropicProvider
from verdictum.ai.context import estimate_tokens
from verdictum.config import Settings
from verdictum.models import AIUsage, AnalysisRun, Case, Firm, User
from verdictum.services import analysis as analysis_service
from verdictum.services import qa as qa_service

OPUS = "claude-opus-5-5"
SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
OUTPUT_TOKENS = 500
# 140 pages of four paragraphs of about 1,000 characters: about 190,000 estimated tokens, above every budget.
PAGES = 140


def paragraph(number: int) -> str:
    sentence = (
        f"A {number}. pont szerint a Megrendelő és a Vállalkozó a szerződés {number}. mellékletében "
        "rögzített munkákat a felek által jóváhagyott ütemterv szerint végzi el. "
    )
    return (sentence * 8)[:1000]


def large_case(db: Session) -> tuple[Firm, User, Case]:
    firm = make_firm(db)
    owner = make_user(db, firm)
    case = make_case(db, firm, owner, title="Nagy ügy")
    pages = ["\n\n".join(paragraph(page * 4 + k) for k in range(4)) for page in range(PAGES)]
    make_document(db, case, owner, pages=pages, filename="nagy-ugy.pdf")
    return firm, owner, case


def prompt_tokens(request: dict[str, Any]) -> int:
    """Estimated tokens of everything a request sends as prompt: system, passages, instructions."""
    texts = [block["text"] for block in request["system"]]
    for message in request["messages"]:
        for block in message["content"]:
            if block["type"] == "text":
                texts.append(block["text"])
            elif block["type"] == "document":
                texts.extend([block.get("title", ""), block.get("context", "")])
                texts.extend(item["text"] for item in block["source"]["content"])
    return sum(estimate_tokens(text) for text in texts)


class EchoMessages:
    """Answers each request with ``text``; its usage counts the request's own prompt as uncached input."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: list[dict[str, Any]] = []

    def stream(self, **kwargs: Any) -> FakeStream:
        return FakeStream(self.create(**kwargs))  # above the non-streaming limit (the analysis cap)

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        usage = {
            "input_tokens": prompt_tokens(kwargs),
            "output_tokens": OUTPUT_TOKENS,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        }
        return make_message(text=self.text, model=kwargs["model"], usage=usage)


class EchoClient:
    def __init__(self, text: str) -> None:
        self.messages = EchoMessages(text)
        self.beta = type("Beta", (), {"messages": self.messages})()


def install(monkeypatch: pytest.MonkeyPatch, module: Any, text: str) -> EchoMessages:
    client = EchoClient(text)

    def get_provider(settings: Settings, *, model: str | None = None) -> AnthropicProvider:
        return AnthropicProvider(settings, client=client, model=model)

    monkeypatch.setattr(module, "get_provider", get_provider)
    return client.messages


def lower_tier_cost(prompt: int) -> Decimal:
    """Claude Haiku 5.5 up to 100,000 prompt tokens: $0.10 input and $0.50 output per million tokens."""
    return (Decimal(prompt) * Decimal("0.10") + Decimal(OUTPUT_TOKENS) * Decimal("0.50")) / 1_000_000


# --------------------------------------------------------------------------- the budget per model
@pytest.mark.parametrize(
    ("model", "expected"),
    [
        (HAIKU, 80_000),
        ("anthropic.claude-haiku-5-5", 80_000),  # the Bedrock id
        ("claude-haiku-5-5-20261001", 80_000),  # a dated snapshot
        (OPUS, 150_000),
        (SONNET, 150_000),
        ("claude-haiku-4-5", 150_000),  # one flat price: no reason to send it less
    ],
)
def test_the_passage_budget_follows_the_model(settings: Settings, model: str, expected: int) -> None:
    assert settings.ai_context_token_budget == 150_000
    assert model_choice.context_token_budget(settings, model) == expected


def test_a_smaller_deployment_budget_applies_to_haiku_as_well(settings: Settings) -> None:
    settings.ai_context_token_budget = 50_000
    assert model_choice.context_token_budget(settings, HAIKU) == 50_000
    assert model_choice.context_token_budget(settings, OPUS) == 50_000


def test_the_haiku_budget_leaves_room_below_the_price_threshold() -> None:
    threshold = pricing.HAIKU_5_5_LONG_PROMPT_THRESHOLD
    assert threshold - 20_000 >= model_choice.HAIKU_CONTEXT_TOKEN_BUDGET
    assert pricing.DEFAULT_PRICES[HAIKU].long_prompt_threshold == threshold


# --------------------------------------------------------------------------- Q&A
@pytest.fixture
def as_user(make_client: Callable[..., ApiClient]) -> Callable[[User], ApiClient]:
    def factory(user: User) -> ApiClient:
        client = make_client()
        login(client, user)
        return client

    return factory


def ask_on(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    as_user: Callable[[User], ApiClient],
    settings: Settings,
    model: str,
) -> tuple[dict[str, Any], AIUsage]:
    settings.llm_provider = "anthropic"
    settings.ai_fallbacks = False
    firm, owner, case = large_case(db)
    firm.ai_model_settings = {"qa": {"model": model, "effort": "medium"}}
    db.commit()
    sent = install(monkeypatch, qa_service, "Nincs ilyen adat az iratokban.")
    question = {"question": "Mi a teljesítési határidő?"}
    response = as_user(owner).post(f"/api/cases/{case.id}/qa", json=question)
    assert response.status_code == 200, response.text
    (request,) = sent.calls
    db.expire_all()
    row = db.scalar(select(AIUsage).where(AIUsage.case_id == case.id))
    assert row is not None
    return request, row


def test_a_haiku_question_on_a_large_case_stays_on_the_lower_price_tier(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    as_user: Callable[[User], ApiClient],
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="verdictum.services.qa"):
        request, row = ask_on(db, monkeypatch, as_user, settings, HAIKU)
    prompt = prompt_tokens(request)
    assert request["model"] == HAIKU
    assert 70_000 < prompt <= pricing.HAIKU_5_5_LONG_PROMPT_THRESHOLD
    assert row.input_tokens == prompt
    assert row.cost_usd == lower_tier_cost(prompt).quantize(pricing.COST_QUANTUM)
    budget_logs = [r for r in caplog.records if r.getMessage() == "qa.context_budget"]
    assert [(r.model, r.budget_tokens) for r in budget_logs] == [(HAIKU, 80_000)]  # type: ignore[attr-defined]
    assert "Megrendelő" not in caplog.text  # no document text in the logs


def test_other_models_still_get_the_deployment_budget_for_a_question(
    db: Session, monkeypatch: pytest.MonkeyPatch, as_user: Callable[[User], ApiClient], settings: Settings
) -> None:
    request, _ = ask_on(db, monkeypatch, as_user, settings, SONNET)
    passages = sum(
        estimate_tokens(item["text"])
        for block in request["messages"][0]["content"]
        if block["type"] == "document"
        for item in block["source"]["content"]
    )
    assert 140_000 < passages <= 150_000


# --------------------------------------------------------------------------- analysis
def analyse_on(
    app: FastAPI, db: Session, monkeypatch: pytest.MonkeyPatch, settings: Settings, model: str
) -> tuple[dict[str, Any], AnalysisRun, AIUsage]:
    settings.llm_provider = "anthropic"
    settings.ai_fallbacks = False
    firm, owner, case = large_case(db)
    firm.ai_model_settings = {"analysis": {"model": model, "effort": "high"}}
    run = analysis_service.create_analysis_run(db, case=case, actor=owner, step="facts", instructions=None)
    db.commit()
    sent = install(monkeypatch, analysis_service, json.dumps(FACTS_JSON, ensure_ascii=False))
    assert run_jobs(app) == 1
    (request,) = sent.calls
    db.expire_all()
    stored = db.get(AnalysisRun, run.id)
    row = db.scalar(select(AIUsage).where(AIUsage.case_id == case.id))
    assert stored is not None and stored.status == "succeeded" and row is not None
    return request, stored, row


def test_a_haiku_analysis_step_on_a_large_case_stays_on_the_lower_price_tier(
    app: FastAPI, db: Session, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    request, run, row = analyse_on(app, db, monkeypatch, settings, HAIKU)
    prompt = prompt_tokens(request)
    assert request["model"] == HAIKU and request["max_tokens"] == 32_000  # the analysis output cap (FU-4)
    assert run.context_info is not None
    assert run.context_info["truncated"] is True and run.context_info["estimated_tokens"] <= 80_000
    assert prompt <= pricing.HAIKU_5_5_LONG_PROMPT_THRESHOLD
    assert row.cost_usd == lower_tier_cost(prompt).quantize(pricing.COST_QUANTUM)


def test_other_models_still_get_the_deployment_budget_for_analysis(
    app: FastAPI, db: Session, monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    _, run, _ = analyse_on(app, db, monkeypatch, settings, OPUS)
    assert run.context_info is not None
    assert 140_000 < run.context_info["estimated_tokens"] <= 150_000

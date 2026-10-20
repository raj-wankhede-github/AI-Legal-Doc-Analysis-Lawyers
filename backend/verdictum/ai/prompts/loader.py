"""Versioned prompt files (``verdictum/ai/prompts/*.md``).

Each file starts with front matter::

    ---
    id: analysis_facts
    version: 2026-10-17.1
    purpose: Guided analysis step 1 — extract the facts of the case.
    placeholders: case_metadata, lawyer_guidance, context_note
    ---
    Prompt text with $case_metadata style placeholders …

``id`` must equal the file name, ``version`` is ``YYYY-MM-DD.N`` (bump it whenever the text changes — runs
store ``Prompt.ref`` = ``"id@version"`` so every result is traceable to the exact prompt), and
``placeholders`` must list exactly the ``$identifiers`` used in the body (checked at load time, so a typo
fails fast in tests).

:meth:`Prompt.render` substitutes values with :meth:`string.Template.safe_substitute` and **XML-escapes them
by default** (``&``, ``<``, ``>``): rendered values include lawyer input and prior model output that quotes
case documents, and must not be able to close the tags that frame them.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from string import Template
from typing import Any

PROMPT_IDS: tuple[str, ...] = (
    "system_legal_analyst",
    "analysis_facts",
    "analysis_issues",
    "analysis_evidence",
    "qa_answer",
    "draft_section",
    "draft_revise",
    "ocr_transcribe",
    # India legal profile (``languages.prompt_id(base, "in")`` adds the suffix) and the vision OCR prompt for
    # every content language other than Hungarian.
    "system_legal_analyst_in",
    "analysis_facts_in",
    "analysis_issues_in",
    "analysis_evidence_in",
    "qa_answer_in",
    "draft_section_in",
    "draft_revise_in",
    "ocr_transcribe_generic",
)

_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_VERSION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.\d+$")
_KEY_RE = re.compile(r"^(?P<key>[a-z_]+):\s*(?P<value>.*)$")
_ALLOWED_KEYS = frozenset({"id", "version", "purpose", "placeholders"})
_REQUIRED_KEYS = ("id", "version", "purpose")
_DELIMITER = "---"


class PromptError(Exception):
    """A prompt file is missing or malformed, or a prompt was rendered with wrong values."""


@dataclass(frozen=True)
class Prompt:
    id: str
    version: str
    text: str
    purpose: str = ""
    placeholders: tuple[str, ...] = ()

    @property
    def ref(self) -> str:
        """``"id@version"`` — store this with every AI result (``AnalysisRun.prompt_version`` etc.)."""
        return f"{self.id}@{self.version}"

    def render(
        self, values: Mapping[str, Any] | None = None, /, *, escape: bool = True, **kwargs: Any
    ) -> str:
        """Fill the placeholders. Every declared placeholder must be given; unknown names are rejected.

        ``None`` renders as an empty string, mappings/lists as compact JSON (``ensure_ascii=False``), anything
        else via ``str()``. With ``escape=True`` (default) ``& < >`` are XML-escaped in every value.
        """
        merged: dict[str, Any] = dict(values or {})
        merged.update(kwargs)
        expected = set(self.placeholders)
        unknown = sorted(set(merged) - expected)
        if unknown:
            raise PromptError(f"prompt {self.id!r} has no placeholder(s) {', '.join(unknown)}")
        missing = sorted(expected - set(merged))
        if missing:
            raise PromptError(f"prompt {self.id!r} is missing value(s) for {', '.join(missing)}")
        rendered = {name: format_value(value, escape=escape) for name, value in merged.items()}
        return Template(self.text).safe_substitute(rendered)


def format_value(value: Any, *, escape: bool = True) -> str:
    """Turn a placeholder value into prompt text (see :meth:`Prompt.render`)."""
    if value is None:
        text = ""
    elif isinstance(value, str):
        text = value
    elif isinstance(value, Mapping | list | tuple):
        text = json.dumps(value, ensure_ascii=False, default=str)
    else:
        text = str(value)
    return html.escape(text, quote=False) if escape else text


def parse_prompt(source: str, *, expected_id: str | None = None) -> Prompt:
    """Parse a prompt file's content. Raises :class:`PromptError` on any structural problem."""
    text = source.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != _DELIMITER:
        raise PromptError("prompt file must start with a '---' front matter block")
    meta: dict[str, str] = {}
    end: int | None = None
    for index, line in enumerate(lines[1:], start=1):
        stripped = line.strip()
        if stripped == _DELIMITER:
            end = index
            break
        if not stripped:
            continue
        match = _KEY_RE.match(stripped)
        if match is None:
            raise PromptError(f"invalid front matter line {index + 1}")
        key, value = match.group("key"), match.group("value").strip()
        if key not in _ALLOWED_KEYS:
            raise PromptError(f"unknown front matter key {key!r}")
        if key in meta:
            raise PromptError(f"duplicate front matter key {key!r}")
        meta[key] = value
    if end is None:
        raise PromptError("front matter block is not closed with '---'")
    for key in _REQUIRED_KEYS:
        if not meta.get(key):
            raise PromptError(f"front matter is missing {key!r}")
    prompt_id = meta["id"]
    if not _ID_RE.fullmatch(prompt_id):
        raise PromptError(f"invalid prompt id {prompt_id!r}")
    if expected_id is not None and prompt_id != expected_id:
        raise PromptError(f"prompt id {prompt_id!r} does not match file name {expected_id!r}")
    if not _VERSION_RE.fullmatch(meta["version"]):
        raise PromptError(f"invalid version {meta['version']!r} (expected YYYY-MM-DD.N)")
    body = "\n".join(lines[end + 1 :]).strip()
    if not body:
        raise PromptError(f"prompt {prompt_id!r} has an empty body")
    declared = tuple(p.strip() for p in meta.get("placeholders", "").split(",") if p.strip())
    if len(set(declared)) != len(declared):
        raise PromptError(f"prompt {prompt_id!r} declares a placeholder twice")
    used = Template(body).get_identifiers()
    if set(declared) != set(used):
        raise PromptError(
            f"prompt {prompt_id!r}: declared placeholders {sorted(declared)} != used {sorted(set(used))}"
        )
    return Prompt(
        id=prompt_id, version=meta["version"], text=body, purpose=meta["purpose"], placeholders=declared
    )


@lru_cache(maxsize=64)
def load_prompt(prompt_id: str) -> Prompt:
    """Load (and cache) ``verdictum/ai/prompts/<prompt_id>.md``."""
    if not _ID_RE.fullmatch(prompt_id):
        # Also blocks path traversal: ids are plain snake_case names, never paths.
        raise PromptError(f"invalid prompt id {prompt_id!r}")
    resource = resources.files("verdictum.ai.prompts").joinpath(f"{prompt_id}.md")
    try:
        source = resource.read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError) as exc:
        raise PromptError(f"prompt {prompt_id!r} not found") from exc
    return parse_prompt(source, expected_id=prompt_id)


def load_all() -> dict[str, Prompt]:
    """Every prompt in :data:`PROMPT_IDS` (used by tests and the docs generator)."""
    return {prompt_id: load_prompt(prompt_id) for prompt_id in PROMPT_IDS}


def clear_cache() -> None:
    load_prompt.cache_clear()

"""Builders of India-profile starter templates, shared by :mod:`~verdictum.legal_content.in_templates` and
:mod:`~verdictum.legal_content.in_drt_templates`.

They return plain data in the shape of ``POST /api/templates`` (:class:`~verdictum.services.template_library.
TemplateSpec`). An AI section's instructions end with :data:`~verdictum.legal_content.GROUNDING_RULE_IN`; a
fixed section's text loses only its surrounding line breaks; a template is a starter whose description starts
with the :data:`~verdictum.legal_content.STARTER_DISCLAIMERS` text of its language.
"""

from __future__ import annotations

from typing import Literal

from verdictum.legal_content import GROUNDING_RULE_IN, STARTER_DISCLAIMERS
from verdictum.services.template_library import SectionSpec, TemplateSpec

TemplateLanguage = Literal["en", "hi", "mr"]


def ai_section(key: str, title: str, instructions: str, *, required: bool = True) -> SectionSpec:
    """An AI section: English ``instructions`` followed by a blank line and the grounding rule."""
    return {
        "key": key,
        "title": title,
        "kind": "ai",
        "instructions": f"{instructions.strip()}\n\n{GROUNDING_RULE_IN}",
        "fixed_text": "",
        "required": required,
    }


def fixed_section(key: str, title: str, text: str, *, required: bool = True) -> SectionSpec:
    """A fixed section: ``text`` printed verbatim into the document (allowlisted placeholders replaced)."""
    return {
        "key": key,
        "title": title,
        "kind": "fixed",
        "instructions": "",
        "fixed_text": text.strip("\n"),
        "required": required,
    }


def starter_template(
    *,
    name: str,
    language: TemplateLanguage,
    description: str,
    case_type: str | None,
    procedural_stage: str | None,
    objective: str | None,
    sections: list[SectionSpec],
) -> TemplateSpec:
    """A starter template of the India profile: the starter notice of ``language``, a blank line, then
    ``description``."""
    return {
        "name": name,
        "description": f"{STARTER_DISCLAIMERS[language]}\n\n{description.strip()}",
        "case_type": case_type,
        "procedural_stage": procedural_stage,
        "objective": objective,
        "language": language,
        "sections": sections,
        "is_starter": True,
    }


__all__ = ["TemplateLanguage", "ai_section", "fixed_section", "starter_template"]

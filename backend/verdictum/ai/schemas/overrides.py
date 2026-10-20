"""Per-profile JSON-schema descriptions (design D14).

The output models stay single classes with one validation. Only the descriptions the model reads differ per
legal profile: :func:`schema_for` builds the schema with ``anthropic.transform_schema`` exactly as before and,
for a profile with overrides (``in``), replaces descriptions on a copy. The Hungarian schema is never touched,
so a HU-profile firm sends Claude exactly the schema it always did.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any, Final

from pydantic import BaseModel

from verdictum.ai.schemas.descriptions_in import IN_DESCRIPTION_OVERRIDES, OBJECT_DESCRIPTION

# Legal profile -> {schema title: {property name or OBJECT_DESCRIPTION: description}}. A profile without an
# entry ("hu") gets the descriptions of the model classes unchanged.
DESCRIPTION_OVERRIDES: Final[Mapping[str, Mapping[str, Mapping[str, str]]]] = {
    "in": IN_DESCRIPTION_OVERRIDES,
}


def _objects(schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """``{title: object schema}`` for the root and every ``$defs`` entry (keyed by class name)."""
    found: dict[str, dict[str, Any]] = {}
    title = schema.get("title")
    if isinstance(title, str):
        found[title] = schema
    definitions = schema.get("$defs")
    if isinstance(definitions, dict):
        for name, definition in definitions.items():
            if isinstance(definition, dict):
                found[name] = definition
    return found


def apply_description_overrides(
    schema: Mapping[str, Any], overrides: Mapping[str, Mapping[str, str]]
) -> dict[str, Any]:
    """A deep copy of ``schema`` whose descriptions are replaced from ``overrides``.

    ``overrides`` maps a schema title (the root ``title`` or a ``$defs`` key, i.e. the class name) to
    ``{property name: description}``; the key :data:`OBJECT_DESCRIPTION` replaces the object's own
    description (its class docstring). Only existing descriptions are replaced: nothing is added, and the
    structure, types, enums and ``required`` lists stay exactly as they are. ``schema`` itself is not
    modified.
    """
    result = copy.deepcopy(dict(schema))
    for title, obj in _objects(result).items():
        for name, description in overrides.get(title, {}).items():
            if name == OBJECT_DESCRIPTION:
                if "description" in obj:
                    obj["description"] = description
                continue
            properties = obj.get("properties")
            if isinstance(properties, dict):
                prop = properties.get(name)
                if isinstance(prop, dict) and "description" in prop:
                    prop["description"] = description
    return result


def schema_for(output_model: type[BaseModel], legal_profile: str = "hu") -> dict[str, Any]:
    """The JSON schema sent for ``output_model`` to a firm of ``legal_profile``.

    ``hu`` (and any profile without overrides): exactly ``anthropic.transform_schema(output_model)``.
    """
    import anthropic  # the SDK is only needed where requests are built (keeps this package import light)

    schema: dict[str, Any] = anthropic.transform_schema(output_model)
    overrides = DESCRIPTION_OVERRIDES.get(legal_profile)
    if overrides is None:
        return schema
    return apply_description_overrides(schema, overrides)


__all__ = ["DESCRIPTION_OVERRIDES", "apply_description_overrides", "schema_for"]

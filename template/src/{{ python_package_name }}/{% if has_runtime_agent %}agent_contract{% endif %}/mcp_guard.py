"""MCP tool-poisoning defence: pin reviewed tool definitions, reject changes and hidden text.

A human reviews each tool's full definition once and commits the pins. At runtime, any tool that
is unpinned, duplicated, or changed since review (including title, annotations, or outputSchema)
is rejected, and every model-visible field is scanned for invisible formatting characters.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

_HASHED_FIELDS: tuple[str, ...] = (
    "name",
    "title",
    "description",
    "inputSchema",
    "outputSchema",
    "annotations",
)


def tool_digest(tool: Mapping[str, Any]) -> str:
    """Stable digest over every model-visible tool field (including title, annotations, schemas)."""
    material = {k: tool.get(k) for k in _HASHED_FIELDS if tool.get(k) is not None}
    for k in ("name", "description", "inputSchema"):
        material.setdefault(k, tool.get(k))
    blob = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def pin_tools(tools: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    pins: dict[str, str] = {}
    for t in tools:
        name = str(t["name"])
        if name in pins:
            raise ValueError(f"duplicate MCP tool name cannot be pinned: {name}")
        pins[name] = tool_digest(t)
    return pins


def hidden_characters(text: str) -> list[str]:
    """Names of invisible format characters (zero-width, bidi controls, tag characters)."""
    return sorted(
        {
            unicodedata.name(ch, f"U+{ord(ch):04X}")
            for ch in text
            if unicodedata.category(ch) == "Cf"
        }
    )


def _strings(value: Any) -> list[str]:
    """Every string in a nested JSON value, keys included: the model reads schema text too."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [s for k, v in value.items() for s in (*_strings(k), *_strings(v))]
    if isinstance(value, list | tuple):
        return [s for v in value for s in _strings(v)]
    return []


def check_tools(tools: Sequence[Mapping[str, Any]], pins: Mapping[str, str]) -> list[str]:
    """Problems with current tools versus the reviewed pins; empty means safe to use."""
    problems: list[str] = []
    seen: set[str] = set()
    for tool in tools:
        name = str(tool.get("name"))
        if name in seen:
            problems.append(f"duplicate tool: {name}")
        seen.add(name)
        if name not in pins:
            problems.append(f"unpinned tool: {name}")
        elif tool_digest(tool) != pins[name]:
            problems.append(f"changed since review: {name}")
        hidden = hidden_characters("".join(_strings(tool)))
        if hidden:
            problems.append(f"hidden characters in {name}: {', '.join(hidden)}")
    return problems

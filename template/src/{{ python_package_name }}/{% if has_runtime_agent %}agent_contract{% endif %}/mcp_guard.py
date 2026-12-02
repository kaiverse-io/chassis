"""MCP tool-poisoning defence: pin reviewed tool definitions, reject changes and hidden text.

A human reviews each tool's description and schema once and commits the pins. At runtime, any
tool that is unpinned, or whose description or schema changed since review (a "rug pull"), is
rejected. Pinning does not judge the first definition; the review does. Descriptions are also
checked for invisible formatting characters, a common way to hide instructions from reviewers.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any


def tool_digest(tool: Mapping[str, Any]) -> str:
    """Stable digest over the parts the model reads: name, description and input schema."""
    material = {k: tool.get(k) for k in ("name", "description", "inputSchema")}
    blob = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def pin_tools(tools: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    return {str(t["name"]): tool_digest(t) for t in tools}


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
    for tool in tools:
        name = str(tool.get("name"))
        if name not in pins:
            problems.append(f"unpinned tool: {name}")
        elif tool_digest(tool) != pins[name]:
            problems.append(f"changed since review: {name}")
        hidden = hidden_characters(
            "".join(_strings([tool.get("name"), tool.get("description"), tool.get("inputSchema")]))
        )
        if hidden:
            problems.append(f"hidden characters in {name}: {', '.join(hidden)}")
    return problems

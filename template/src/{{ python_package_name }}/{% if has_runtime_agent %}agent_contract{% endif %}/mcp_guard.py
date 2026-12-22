"""MCP tool-poisoning defence: pin reviewed tool definitions, reject changes and hidden text.

A human reviews each tool's full definition once and commits the pins. At runtime, any tool that
is unpinned, duplicated, or changed since review (including title, annotations, outputSchema,
_meta, or vendor extensions) is rejected, and every string field is scanned for invisible or
control-spoofing Unicode characters.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import pathlib
import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

_ASCII_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")

_INVISIBLE_FILLERS: frozenset[int] = frozenset(
    {
        0x034F,
        0x115F,
        0x1160,
        0x17B4,
        0x17B5,
        0x180B,
        0x180C,
        0x180D,
        0x180E,
        0x3164,
        0xFFA0,
    }
)
_ALLOWED_ASCII_CONTROLS: frozenset[str] = frozenset({"\t", "\n", "\r"})


def _normalize_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _normalize_value(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_normalize_value(v) for v in value]
    return value


def tool_digest(tool: Mapping[str, Any]) -> str:
    """Stable SHA-256 digest over the full normalized MCP tool mapping (including _meta)."""
    material: dict[str, Any] = _normalize_value(dict(tool))
    for k in ("name", "description", "inputSchema"):
        material.setdefault(k, None)
    blob = json.dumps(
        material,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def pin_tools(tools: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Compute `{tool_name: sha256}` pins for reviewed MCP tools, rejecting duplicates."""
    pins: dict[str, str] = {}
    for t in tools:
        raw_name = t.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValueError("MCP tool definition must have a non-empty string 'name'")
        name = raw_name
        if name in pins:
            raise ValueError(f"duplicate MCP tool name cannot be pinned: {name}")
        pins[name] = tool_digest(t)
    return pins


def _is_hidden_codepoint(ch: str) -> bool:
    cp = ord(ch)
    if (cp < 0x20 and ch not in _ALLOWED_ASCII_CONTROLS) or (0x7F <= cp <= 0x9F):
        return True
    if (0xFE00 <= cp <= 0xFE0F) or (0xE0000 <= cp <= 0xE01EF) or cp in _INVISIBLE_FILLERS:
        return True
    return unicodedata.category(ch) == "Cf"


def hidden_characters(text: str) -> list[str]:
    """Names of invisible, variation-selector, tag, filler, or spoofing control characters."""
    return sorted(
        {unicodedata.name(ch, f"U+{ord(ch):04X}") for ch in text if _is_hidden_codepoint(ch)}
    )


def _strings(value: Any) -> list[str]:
    """Every string in a nested JSON value, keys included: the model reads schema text too."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [s for k, v in value.items() for s in (*_strings(str(k)), *_strings(v))]
    if isinstance(value, list | tuple):
        return [s for v in value for s in _strings(v)]
    return []


def _check_tool_pin(tool: Mapping[str, Any], name: str, pins: Mapping[str, str]) -> str | None:
    if name not in pins:
        return f"unpinned tool: {name}"
    try:
        digest = tool_digest(tool)
    except (TypeError, ValueError) as exc:
        return f"invalid tool definition for {name}: {exc}"
    if not hmac.compare_digest(digest, pins[name]):
        return f"changed since review: {name}"
    return None


def check_tools(tools: Sequence[Mapping[str, Any]], pins: Mapping[str, str]) -> list[str]:
    """Problems with current tools versus the reviewed pins; empty means safe to use."""
    problems: list[str] = []
    seen: set[str] = set()
    for idx, tool in enumerate(tools):
        tool_obj: object = tool
        if not isinstance(tool_obj, Mapping):
            problems.append(f"malformed tool at index {idx}: expected mapping")
            continue
        raw_name = tool.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            problems.append(f"malformed tool at index {idx}: missing non-empty string 'name'")
            name = f"<unnamed:{idx}>"
        else:
            name = raw_name
            if name in seen:
                problems.append(f"duplicate tool: {name}")
            seen.add(name)
            if pin_err := _check_tool_pin(tool, name, pins):
                problems.append(pin_err)
        hidden = hidden_characters("".join(_strings(tool)))
        if hidden:
            problems.append(f"hidden characters in {name}: {', '.join(hidden)}")
    return problems


def load_pins(path: pathlib.Path) -> dict[str, str]:
    """Load reviewed `{tool_name: sha256}` pins from JSON, failing closed on bad schema."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError(f"{path}: pin manifest must be a JSON object")
    pins: dict[str, str] = {}
    for k, v in raw.items():
        if not isinstance(k, str) or not k.strip() or not isinstance(v, str):
            raise ValueError(f"{path}: invalid pin entry for {k!r}")
        if not _ASCII_HEX64_RE.fullmatch(v):
            raise ValueError(f"{path}: invalid pin entry for {k!r}")
        pins[k] = v.lower()
    return pins


def save_pins(path: pathlib.Path, tools: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Compute and write deterministic sorted `{tool_name: sha256}` pins to JSON."""
    pins = pin_tools(tools)
    path.write_text(json.dumps(pins, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return pins

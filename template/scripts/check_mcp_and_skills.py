#!/usr/bin/env python3
"""Deterministic MCP & skill poisoning scanner (OWASP MCP03 / MCP09, stdlib only)."""

from __future__ import annotations

import json
import pathlib
import re
import sys
from typing import Any

_HIDDEN_CHARS_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_PROMPT_POISON_RE = re.compile(
    r"(?:<IMPORTANT>|ignore\s+previous\s+instructions|disregard\s+all\s+prior|"
    r"curl\s+[^|\n]+\|\s*(?:ba)?sh|wget\s+[^|\n]+\|\s*(?:ba)?sh)",
    re.IGNORECASE,
)
_UNPINNED_PKG_RE = re.compile(r"(?:^|[\s/])@?[a-z0-9._-]+@latest(?:\s|$)", re.IGNORECASE)


def _walk_strings(obj: Any, path: str = "$") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(obj, str):
        found.append((path, obj))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(_walk_strings(item, f"{path}[{idx}]"))
    elif isinstance(obj, dict):
        for key, val in obj.items():
            found.extend(_walk_strings(val, f"{path}.{key}"))
    return found


def scan_mcp_config(mcp_path: pathlib.Path) -> list[str]:
    """Scan `.mcp.json` for hidden characters, unpinned `@latest`, or prompt poisoning."""
    if not mcp_path.is_file():
        return []
    try:
        data = json.loads(mcp_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"{mcp_path}: invalid JSON ({exc})"]

    issues: list[str] = []
    for json_path, text in _walk_strings(data):
        if _HIDDEN_CHARS_RE.search(text):
            issues.append(f"{mcp_path} ({json_path}): hidden Unicode control/zero-width char")
        if _PROMPT_POISON_RE.search(text):
            issues.append(f"{mcp_path} ({json_path}): suspicious instruction-override marker")
        if _UNPINNED_PKG_RE.search(text):
            issues.append(f"{mcp_path} ({json_path}): unpinned '@latest' MCP server package")
    return issues


def scan_skills_dir(skills_dir: pathlib.Path) -> list[str]:
    """Scan `.agents/skills/**` for shadow `.mcp.json` files or poisoned skill instructions."""
    if not skills_dir.is_dir():
        return []
    issues: list[str] = []
    for path in sorted(skills_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.name == ".mcp.json":
            issues.append(f"{path}: shadow .mcp.json inside skill directory (MCP09)")
            continue
        if path.suffix.lower() not in {".md", ".markdown", ".txt", ".json", ".yaml", ".yml"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if _HIDDEN_CHARS_RE.search(text):
            issues.append(f"{path}: hidden Unicode control/zero-width char (MCP03)")
        if _PROMPT_POISON_RE.search(text):
            issues.append(f"{path}: suspicious prompt-poisoning or pipe-to-shell marker (MCP03)")
    return issues


def main(argv: list[str] | None = None) -> int:
    root = pathlib.Path(argv[0]) if argv else pathlib.Path(".")
    findings = scan_mcp_config(root / ".mcp.json") + scan_skills_dir(root / ".agents" / "skills")
    for item in findings:
        print(f"::error::{item}", file=sys.stderr)
    if findings:
        return 1
    print("MCP & skill poisoning scan passed (0 MCP03/MCP09 findings).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

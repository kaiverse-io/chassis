#!/usr/bin/env python3
"""Checks tool-call ordering in `claude -p --output-format stream-json --verbose` transcripts:
did graphify/ctx get consulted before the first raw grep/rg/glob/find?
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterator
from typing import Any

_RAW_BASH_SEARCH_RE = re.compile(r"(?:^|[;&|]\s*)(?:git\s+grep|rg|grep|find)\b")


def tool_uses(path: str) -> tuple[int, list[tuple[str, dict[str, Any]]]]:
    """Return `(valid_json_event_count, [(tool_name, input_dict), ...])` for a transcript."""
    valid_events = 0
    calls: list[tuple[str, dict[str, Any]]] = []
    with open(path, encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            valid_events += 1
            message = event.get("message", event)
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, list):
                continue
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    raw_inp = block.get("input")
                    inp = dict(raw_inp) if isinstance(raw_inp, dict) else {}
                    calls.append((str(block.get("name", "")), inp))
    return valid_events, calls


def iter_tool_uses(path: str) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield `(tool_name, input_dict)` for every `tool_use` block in a transcript, in order."""
    _, calls = tool_uses(path)
    yield from calls


def used_cockpit_first(path: str) -> bool:
    """True if a graphify/ctx signal appears before the first raw grep/rg/glob/find call."""
    for name, inp in iter_tool_uses(path):
        command = str(inp.get("command", ""))
        file_path = str(inp.get("file_path", "")) or str(inp.get("path", ""))

        is_cockpit = (
            "graph_report" in file_path.lower()
            or "graphify" in command.lower()
            or "ctx search" in command.lower()
        )
        is_raw_search = name in ("Grep", "Glob") or (
            name == "Bash"
            and (
                "rg " in command
                or "grep " in command
                or "find " in command
                or bool(_RAW_BASH_SEARCH_RE.search(command))
            )
        )

        if is_cockpit:
            return True
        if is_raw_search:
            return False
    return False


def main(paths: list[str]) -> int:
    if not paths:
        print("No transcripts to check.", file=sys.stderr)
        return 1

    results: list[tuple[str, bool]] = []
    for path in paths:
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            print(f"ERROR: missing or empty transcript: {path}", file=sys.stderr)
            return 1
        event_count, _ = tool_uses(path)
        if event_count == 0:
            print(f"ERROR: transcript contains zero valid JSON events: {path}", file=sys.stderr)
            return 1
        results.append((path, used_cockpit_first(path)))

    passed = sum(1 for _, ok in results if ok)
    total = len(results)

    for path, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}: {path}")

    pct = 100 * passed // total
    print(f"\n{passed}/{total} trials consulted graphify/ctx before raw-grepping ({pct}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

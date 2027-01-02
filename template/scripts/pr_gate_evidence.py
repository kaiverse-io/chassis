#!/usr/bin/env python3
"""Markdown helpers and PR-body evidence checks for check_outcomes.py (stdlib only)."""

from __future__ import annotations

import re

_PLACEHOLDERS = frozenset(
    {
        "",
        "tbd",
        "todo",
        "fixme",
        "n/a",
        "na",
        "none",
        "fill me",
        "placeholder",
        "filled",
        "example",
        "...",
        "-",
        "—",
        "???",
        "xxx",
    }
)
_SEP_RE = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_UNCHECKED_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+\.)[ \t]+\[[ \t]*\]", re.MULTILINE)
_WITNESS_RE = re.compile(
    r"^[ \t]*(?:[-*+][ \t]+)?(?:\[[ xX]\][ \t]+)?\**Blind Witness\**:(.*)$",
    re.MULTILINE | re.IGNORECASE,
)
_APPROVE_RE = re.compile(r"APPROVE[ \t]+@?([0-9a-f]{7,40})(?![0-9a-z])", re.IGNORECASE)
_HUMAN_RE = re.compile(r"human-authored(?![\w-])", re.IGNORECASE)


def is_placeholder(val: str) -> bool:
    clean = re.sub(r"[`*_]", "", val).strip()
    if clean.lower() in _PLACEHOLDERS:
        return True
    return len(re.findall(r"[A-Za-z0-9]", clean)) < 2


def strip_comments(text: str) -> str:
    return _HTML_COMMENT_RE.sub("", text)


def section_body(text: str, heading_prefix: str) -> str | None:
    pat = rf"^## {re.escape(heading_prefix)}(?:[^\n]*)\n(.*?)(?=^## |\Z)"
    match = re.search(pat, text, re.MULTILINE | re.DOTALL)
    return match.group(1) if match else None


def _table_lines(section: str) -> list[str]:
    return [ln.strip() for ln in section.splitlines() if ln.strip().startswith("|")]


def table_rows(section: str, *, min_cols: int) -> tuple[bool, list[list[str]]]:
    has_header = False
    has_sep = False
    rows: list[list[str]] = []
    for line in _table_lines(section):
        if _SEP_RE.match(line) and "-" in line:
            has_sep = True
            continue
        cols = [c.strip() for c in line.strip("|").split("|")]
        if not has_header:
            has_header = len(cols) >= min_cols
        elif has_sep:
            rows.append(cols)
    return (has_header and has_sep), rows


def _signs_off(value: str) -> bool:
    if _HUMAN_RE.match(value):
        return True
    approve = _APPROVE_RE.match(value)
    return bool(approve) and len(set(approve.group(1))) > 1


def _witness_errors(section: str) -> list[str]:
    values = [re.sub(r"[`*]", "", v).strip() for v in _WITNESS_RE.findall(section)]
    if any("REQUEST_CHANGES" in v.upper() for v in values):
        return ["::error::Blind Witness verdict is REQUEST_CHANGES; resolve it and re-review."]
    if any(_signs_off(v) for v in values):
        return []
    return [
        "::error::'## Verification & Safety' needs a line "
        "'Blind Witness: APPROVE <reviewed commit SHA>' or 'Blind Witness: human-authored'."
    ]


def verification_errors(body: str) -> list[str]:
    """Reject unchecked boxes and a missing Blind Witness record on any PR."""
    section = strip_comments(section_body(body, "Verification & Safety") or "")
    errors = _witness_errors(section)
    if _UNCHECKED_RE.search(section):
        errors.append("::error::'## Verification & Safety' has unchecked '- [ ]' boxes.")
    return errors


def _complete_row(row: list[str]) -> bool:
    return len(row) >= 5 and not any(is_placeholder(cell) for cell in row[:5])


def scenario_uat_errors(body: str) -> list[str]:
    """Require at least one fully filled 5-column Scenario UAT row on feat: PRs."""
    section = section_body(body, "Scenario UAT")
    if section is None:
        return ["::error::feat: PR body must include '## Scenario UAT'."]
    if "<!--" in section or "-->" in section:
        return ["::error::Scenario UAT section contains HTML comment placeholders."]
    ok, rows = table_rows(section, min_cols=5)
    if ok and any(_complete_row(row) for row in rows):
        return []
    return [
        "::error::'## Scenario UAT' needs a 5-column table with at least one row "
        "whose cells are all real (no N/A, TBD or empty)."
    ]

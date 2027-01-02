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
# One left-to-right scan: whichever of fence, comment or code span opens first wins.
_HIDDEN_RE = re.compile(
    r"^ {0,3}(?P<bt>`{3,})[^`\n]*$(?s:.*?)(?:^ {0,3}(?P=bt)`*[ \t]*$|\Z)"
    r"|^ {0,3}(?P<td>~{3,})[^\n]*$(?s:.*?)(?:^ {0,3}(?P=td)~*[ \t]*$|\Z)"
    r"|<!--(?:-?>|(?s:.*?)-->)"
    r"|^ {0,3}<!--(?s:.*)\Z"
    r"|(?P<span>(?<!`)(?P<tick>`+)(?!`)[^\n]+?(?<!`)(?P=tick)(?!`))",
    re.MULTILINE,
)
_UNCHECKED_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\[[ \t]*\]", re.MULTILINE)
_WITNESS_RE = re.compile(
    r"^([ \t]*)(?:[-*+][ \t]+)?(?:\[[ xX]\][ \t]+)?\**Blind Witness\**:(?:\*\*)?(.*)$",
    re.IGNORECASE,
)
_REJECT_RE = re.compile(r"Blind Witness[*_`]*:.*REQUEST[_ ]CHANGES", re.IGNORECASE)
_SIGNOFF_RE = re.compile(
    r"[`*]*(?:APPROVE[`*]*[ \t]+[`*]*@?(?P<sha>[0-9a-f]{7,40})|human-authored)[`*]*"
    r"(?:[ \t]+\([^()]*\))?",
    re.IGNORECASE,
)
_NEXT_BLOCK_RE = re.compile(r"([ \t]*)(?:(?:[-*+]|\d+[.)])[ \t]|#)")
_UAT_STUB_RE = re.compile(
    r"(?:tbd|todo|fixme|n/a|na|none|fill me|placeholder|xxx|\?\?\?)(?![a-z0-9])", re.IGNORECASE
)


def is_placeholder(val: str) -> bool:
    clean = re.sub(r"[`*_]", "", val).strip()
    if clean.lower() in _PLACEHOLDERS:
        return True
    return len(re.findall(r"[A-Za-z0-9]", clean)) < 2


def _mask(match: re.Match[str]) -> str:
    return match["span"] or re.sub(r"[^\n]", " ", match[0])


def visible(body: str) -> str:
    """Blank out fenced code and HTML comments, keeping every offset of the LF-normalised body."""
    return _HIDDEN_RE.sub(_mask, body.replace("\r\n", "\n"))


def _section_match(text: str, heading_prefix: str) -> re.Match[str] | None:
    pat = rf"^## {re.escape(heading_prefix)}(?:[^\n]*)\n(.*?)(?=^## |\Z)"
    return re.search(pat, text, re.MULTILINE | re.DOTALL)


def section_body(text: str, heading_prefix: str) -> str | None:
    match = _section_match(text, heading_prefix)
    return match.group(1) if match else None


def raw_section(body: str, heading_prefix: str) -> str | None:
    """Return the unmasked text of the section that is visible under this heading."""
    match = _section_match(visible(body), heading_prefix)
    return body.replace("\r\n", "\n")[match.start(1) : match.end(1)] if match else None


def _duplicate_errors(text: str, heading: str) -> list[str]:
    found = re.findall(rf"^## {re.escape(heading)}", text, re.MULTILINE | re.IGNORECASE)
    return [f"::error::Duplicate '## {heading}' sections."] if len(found) > 1 else []


def _table_lines(section: str) -> list[str]:
    return [ln.strip() for ln in section.splitlines() if ln.strip().startswith("|")]


def _split_row(inner: str) -> list[str]:
    return [c.strip() for c in inner.split("|")]


def table_rows(section: str, *, min_cols: int) -> tuple[bool, list[list[str]]]:
    has_header = False
    has_sep = False
    rows: list[list[str]] = []
    for line in _table_lines(section):
        if _SEP_RE.match(line) and "-" in line:
            has_sep = True
            continue
        cols = _split_row(line.strip("|"))
        if not has_header:
            has_header = len(cols) >= min_cols
        elif has_sep:
            rows.append(cols)
    return (has_header and has_sep), rows


def _continues(indent: str, following: str) -> bool:
    if not following.strip():
        return False
    block = _NEXT_BLOCK_RE.match(following)
    return not block or len(block[1]) > len(indent)


def _signs_off(value: str) -> bool:
    match = _SIGNOFF_RE.fullmatch(value.strip())
    if not match:
        return False
    sha = match["sha"]
    return sha is None or len(set(sha.lower())) > 1


def _witness_records(lines: list[str]) -> list[bool]:
    records: list[bool] = []
    for line, following in zip(lines, [*lines, ""][1:], strict=True):
        if match := _WITNESS_RE.match(line):
            records.append(_signs_off(match[2]) and not _continues(match[1], following))
    return records


def _witness_errors(section: str) -> list[str]:
    lines = section.splitlines()
    if any(_REJECT_RE.search(ln) for ln in lines):
        return ["::error::Blind Witness verdict is REQUEST_CHANGES; resolve it and re-review."]
    records = _witness_records(lines)
    if records and all(records):
        return []
    return [
        "::error::'## Verification & Safety' needs single-line records only: "
        "'Blind Witness: APPROVE <reviewed commit SHA>' or 'Blind Witness: human-authored', "
        "optionally followed by a (reviewer note)."
    ]


def verification_errors(body: str) -> list[str]:
    """Reject unchecked boxes and a missing Blind Witness record on any PR."""
    text = visible(body)
    section = section_body(text, "Verification & Safety") or ""
    errors = _duplicate_errors(text, "Verification & Safety") + _witness_errors(section)
    if _UNCHECKED_RE.search(section):
        errors.append("::error::'## Verification & Safety' has unchecked '- [ ]' boxes.")
    return errors


def _cells(line: str) -> list[str]:
    return _split_row(line.removeprefix("|").removesuffix("|"))


def _table_blocks(section: str) -> list[list[list[str]]]:
    blocks: list[list[list[str]]] = [[]]
    for line in (ln.strip() for ln in section.splitlines()):
        if line.startswith("|"):
            blocks[-1].append(_cells(line))
        else:
            blocks.append([])
    return [block for block in blocks if block]


def _real_cell(cell: str) -> bool:
    clean = re.sub(r"[`*_]", "", cell).strip()
    if clean.lower().rstrip(".") in _PLACEHOLDERS or _UAT_STUB_RE.match(clean):
        return False
    return bool(re.search(r"\d|[A-Za-z].*[A-Za-z]", clean))


def _complete_row(row: list[str]) -> bool:
    return len(row) == 5 and all(_real_cell(cell) for cell in row)


def _is_separator(row: list[str]) -> bool:
    return len(row) == 5 and all(re.fullmatch(r":?-+:?", cell) for cell in row)


def _valid_uat_table(block: list[list[str]]) -> bool:
    if len(block) < 3 or len(block[0]) != 5:
        return False
    return _is_separator(block[1]) and any(_complete_row(row) for row in block[2:])


def _has_uat_table(section: str) -> bool:
    return any(_valid_uat_table(block) for block in _table_blocks(section))


def scenario_uat_errors(body: str) -> list[str]:
    """Require at least one fully filled 5-column Scenario UAT row on feat: PRs."""
    raw = raw_section(body, "Scenario UAT")
    if raw is None:
        return ["::error::feat: PR body must include '## Scenario UAT'."]
    if "<!--" in raw or "-->" in raw:
        return ["::error::Scenario UAT section contains HTML comment placeholders."]
    text = visible(body)
    if errors := _duplicate_errors(text, "Scenario UAT"):
        return errors
    if _has_uat_table(section_body(text, "Scenario UAT") or ""):
        return []
    return [
        "::error::'## Scenario UAT' needs a 5-column table with at least one row "
        "whose cells are all real (no N/A, TBD or empty)."
    ]

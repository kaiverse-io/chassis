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
_TOKEN_RE = re.compile(r"<!--|`+|\n")
_TICKS_RE = re.compile(r"`+|\n")
_FENCE_RE = re.compile(
    r" {0,3}(?P<list>(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)+)?(?P<fence>`{3,}(?=[^`\n]*$)|~{3,})[^\n]*",
    re.MULTILINE,
)
_FENCE_CLOSE_RE = re.compile(r"^(?P<indent>[ \t]*)(?P<fence>`{3,}|~{3,})[ \t]*$", re.MULTILINE)
_COMMENT_END_RE = re.compile(r"-->")
_BLANK_LINE_RE = re.compile(r"\n[ \t]*(?=\n)")
_LINE_START_RE = re.compile(r"(?:^|\n) {0,3}\Z")
_UNCHECKED_RE = re.compile(
    r"^[ \t]*(?:>[ \t]*)*(?:(?:[-*+]|\d+[.)])[ \t]+)+\[[ \t]*\]", re.MULTILINE
)
_WITNESS_RE = re.compile(
    r"^([ \t]*)(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)?(?:\[[ xX]\][ \t]+)?"
    r"\**Blind Witness\**:(?:\*\*)?(.*)$",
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
    r"(?:tbd|todo|fixme|n/a|na|none|fill me|placeholder|xxx|\?\?\?)"
    r"(?=[ \t]*(?:\Z|[.,:;!?()/\-\u2013\u2014])|[ \t]+later\b)",
    re.IGNORECASE,
)


def is_placeholder(val: str) -> bool:
    clean = re.sub(r"[`*_]", "", val).strip()
    if clean.lower() in _PLACEHOLDERS:
        return True
    return len(re.findall(r"[A-Za-z0-9]", clean)) < 2


class _ForwardSearch:
    """Memoised search for queries that only move forward, so the total work stays linear."""

    def __init__(self, pattern: re.Pattern[str], text: str) -> None:
        self._pattern, self._text = pattern, text
        self._found = pattern.search(text)

    def __call__(self, pos: int) -> re.Match[str] | None:
        if self._found and self._found.start() < pos:
            self._found = self._pattern.search(self._text, pos)
        return self._found


def _code_span_ends(text: str) -> dict[int, int]:
    """Map each backtick run that opens an inline code span to the end of that span."""
    ends: dict[int, int] = {}
    later: dict[int, int] = {}
    for run in reversed(list(_TICKS_RE.finditer(text))):
        if run[0] == "\n":
            later.clear()
            continue
        width = len(run[0])
        if width in later:
            ends[run.start()] = later[width]
        later[width] = run.end()
    return ends


def _closes_fence(closer: re.Match[str], opener: re.Match[str]) -> bool:
    if not closer["fence"].startswith(opener["fence"]):
        return False
    return bool(opener["list"]) or closer["indent"] in ("", " ", "  ", "   ")


def _fence_end(text: str, opener: re.Match[str]) -> int:
    for closer in _FENCE_CLOSE_RE.finditer(text, opener.end()):
        if _closes_fence(closer, opener):
            return closer.end()
    return len(text)


def _skip_fence(text: str, pos: int, spans: list[tuple[int, int]]) -> int:
    opener = _FENCE_RE.match(text, pos)
    if not opener:
        return pos
    end = _fence_end(text, opener)
    spans.append((pos, end))
    return end


class _Comments:
    def __init__(self, text: str) -> None:
        self._text = text
        self._close = _ForwardSearch(_COMMENT_END_RE, text)
        self._blank = _ForwardSearch(_BLANK_LINE_RE, text)

    def end(self, start: int) -> int | None:
        """Return where the comment opened at start stops, or None if it is literal text."""
        close = self._close(start + 2)
        if _LINE_START_RE.search(self._text[max(0, start - 4) : start]):
            return close.end() if close else len(self._text)
        blank = self._blank(start)
        if close and (not blank or close.start() < blank.start()):
            return close.end()
        return None


def _hidden_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    code_ends, comments = _code_span_ends(text), _Comments(text)
    pos = _skip_fence(text, 0, spans)
    while token := _TOKEN_RE.search(text, pos):
        pos = token.end()
        if token[0] == "\n":
            pos = _skip_fence(text, pos, spans)
        elif token[0] != "<!--":
            pos = code_ends.get(token.start(), pos)
        elif end := comments.end(token.start()):
            spans.append((token.start(), end))
            pos = end
    return spans


def visible(body: str) -> str:
    """Blank out fenced code and HTML comments, keeping every offset of the LF-normalised body."""
    text = body.replace("\r\n", "\n")
    parts: list[str] = []
    done = 0
    for start, end in _hidden_spans(text):
        parts += [text[done:start], re.sub(r"[^\n]", " ", text[start:end])]
        done = end
    return "".join(parts) + text[done:]


def _heading_pattern(heading: str) -> str:
    return rf"^##[ \t]+{re.escape(heading)}(?![A-Za-z0-9])[^\n]*"


def _section_match(text: str, heading_prefix: str) -> re.Match[str] | None:
    pat = rf"{_heading_pattern(heading_prefix)}\n(.*?)(?=^##[ \t]|\Z)"
    return re.search(pat, text, re.MULTILINE | re.DOTALL)


def section_body(text: str, heading_prefix: str) -> str | None:
    match = _section_match(text, heading_prefix)
    return match.group(1) if match else None


def raw_section(body: str, heading_prefix: str) -> str | None:
    """Return the unmasked text of the section that is visible under this heading."""
    match = _section_match(visible(body), heading_prefix)
    return body.replace("\r\n", "\n")[match.start(1) : match.end(1)] if match else None


def _duplicate_errors(text: str, heading: str) -> list[str]:
    found = re.findall(_heading_pattern(heading), text, re.MULTILINE | re.IGNORECASE)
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
    """Split a UAT row; a row with an escaped pipe has no countable cells."""
    if r"\|" in line:
        return []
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


def _has_data_row(block: list[list[str]]) -> bool:
    data = (row for row in block[2:] if row != block[0] and not _is_separator(row))
    return any(_complete_row(row) for row in data)


def _valid_uat_table(block: list[list[str]]) -> bool:
    if len(block) < 3 or len(block[0]) != 5:
        return False
    return _is_separator(block[1]) and _has_data_row(block)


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

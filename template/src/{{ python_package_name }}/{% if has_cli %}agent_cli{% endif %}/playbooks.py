# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Stdlib-only playbook discovery and guide rendering, filtering developer-only docs."""

from __future__ import annotations

import importlib.resources
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .manifest import CommandSpec

_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(?:\s+(.*))?$")
_SUBKEY_RE = re.compile(r"^ +([A-Za-z][A-Za-z0-9_-]*):(?:\s+(.*))?$")
_PLAYBOOK_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_INLINE_COMMENT_RE = re.compile(r"\s+#(?:\s.*|$)")
_BLOCK_SCALAR_RE = re.compile(r"^[>|][+-]?[1-9]?$")


@dataclass(frozen=True)
class Playbook:
    """An operator-visible skill or how-to playbook discovered from repo or wheel data."""

    name: str
    description: str
    audience: str
    source: str
    body: str


def _strip_unquoted_comment(val: str) -> str:
    quote: str | None = None
    idx = 0
    while idx < len(val):
        ch = val[idx]
        if quote == '"' and ch == "\\":
            idx += 2
            continue
        if quote is not None:
            if ch == quote:
                if quote == "'" and idx + 1 < len(val) and val[idx + 1] == "'":
                    idx += 2
                    continue
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch == "#" and (idx == 0 or val[idx - 1].isspace()):
            return val[:idx].strip()
        idx += 1
    return val.strip()


def unquote_frontmatter_scalar(raw: str) -> str:
    """Unquote a single-line YAML frontmatter scalar value."""
    val = _strip_unquoted_comment(raw.strip())
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        try:
            decoded = json.loads(val)
            return str(decoded)
        except ValueError:
            return val[1:-1]
    if len(val) >= 2 and val[0] == "'" and val[-1] == "'":
        return val[1:-1].replace("''", "'")
    return val


def _consume_indented_block(lines: list[str], idx: int, end: int) -> tuple[list[str], int]:
    collected: list[str] = []
    while idx < end and (not lines[idx].strip() or lines[idx].startswith(" ")):
        if lines[idx].strip():
            collected.append(lines[idx])
        idx += 1
    return collected, idx


def _parse_metadata_subkeys(sublines: list[str], meta: dict[str, str]) -> None:
    for line in sublines:
        sub = _SUBKEY_RE.match(line)
        if sub and sub.group(2):
            skey, sval = sub.group(1), unquote_frontmatter_scalar(sub.group(2))
            meta[f"metadata.{skey}"] = sval
            if skey == "audience" and "audience" not in meta:
                meta["audience"] = sval


def _split_flow_items(inner: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    for ch in inner:
        if quote is not None:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in ('"', "'"):
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def _parse_inline_metadata(raw: str, meta: dict[str, str]) -> None:
    for part in _split_flow_items(raw.strip()[1:-1]):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        skey = unquote_frontmatter_scalar(k.strip())
        sval = unquote_frontmatter_scalar(v.strip())
        if skey and sval:
            meta[f"metadata.{skey}"] = sval
            if skey == "audience" and "audience" not in meta:
                meta["audience"] = sval


def _parse_frontmatter_field(
    key: str, raw: str, lines: list[str], idx: int, end: int, meta: dict[str, str]
) -> int:
    if _BLOCK_SCALAR_RE.match(raw):
        block, idx = _consume_indented_block(lines, idx, end)
        sep = "\n" if raw.startswith("|") else " "
        meta[key] = sep.join(ln.strip() for ln in block)
    elif not raw or raw.startswith("#"):
        sublines, idx = _consume_indented_block(lines, idx, end)
        if key == "metadata":
            _parse_metadata_subkeys(sublines, meta)
    elif key == "metadata" and raw.startswith("{"):
        stripped_raw = unquote_frontmatter_scalar(raw)
        if stripped_raw.endswith("}"):
            _parse_inline_metadata(stripped_raw, meta)
    else:
        meta[key] = unquote_frontmatter_scalar(raw)
    return idx


def parse_markdown_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse YAML frontmatter (including nested `metadata.audience`) and body text."""
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return {}, text
    meta: dict[str, str] = {}
    idx = 1
    while idx < end:
        match = _KEY_RE.match(lines[idx])
        idx += 1
        if not match:
            continue
        key, raw = match.group(1), (match.group(2) or "").strip()
        idx = _parse_frontmatter_field(key, raw, lines, idx, end, meta)
    return meta, "\n".join(lines[end + 1 :]).strip()


def _normalize_playbook_name(explicit_name: str | None, fallback_name: str, source: str) -> str:
    if explicit_name is not None and explicit_name.strip():
        candidate = explicit_name.strip()
        if not _PLAYBOOK_NAME_RE.fullmatch(candidate):
            raise ValueError(f"invalid playbook name {candidate!r} in {source}")
        return candidate
    slug = re.sub(r"[^a-z0-9_-]+", "-", fallback_name.strip().lower()).strip("-_")
    if not _PLAYBOOK_NAME_RE.fullmatch(slug):
        raise ValueError(f"invalid playbook name {fallback_name!r} in {source}")
    return slug


def _parse_playbook(text: str, *, fallback_name: str, source: str) -> Playbook | None:
    meta, body = parse_markdown_frontmatter(text)
    audience = (meta.get("audience") or meta.get("metadata.audience") or "operator").strip().lower()
    if audience == "developer":
        return None
    name = _normalize_playbook_name(meta.get("name"), fallback_name, source)
    description = meta.get("description") or _first_heading_or_line(body)
    return Playbook(
        name=name,
        description=description.strip(),
        audience=audience or "operator",
        source=source,
        body=body,
    )


def _first_heading_or_line(body: str) -> str:
    for line in body.splitlines():
        cleaned = line.strip().lstrip("#").strip()
        if cleaned:
            return cleaned
    return ""


def _read_playbook_file(cand: Path, fallback: str) -> Playbook | None:
    try:
        return _parse_playbook(
            cand.read_text(encoding="utf-8", errors="replace"),
            fallback_name=fallback,
            source=cand.as_posix(),
        )
    except (OSError, ValueError):
        return None


def _scan_dir_entry(root: Path, base: Path, cand: Path) -> Playbook | None:
    try:
        rel_parts = cand.relative_to(root).parts
        resolved = cand.resolve()
    except (OSError, ValueError):
        return None
    if cand.is_symlink() or not resolved.is_relative_to(base):
        return None
    if any(part in ("references", "templates") for part in rel_parts[:-1]):
        return None
    fallback = cand.parent.name if cand.name == "SKILL.md" else cand.stem
    return _read_playbook_file(resolved, fallback)


def _scan_filesystem(paths: Sequence[Path]) -> list[Playbook]:
    found: list[Playbook] = []
    for root in paths:
        if not root.exists():
            continue
        base = root.resolve()
        if root.is_file() and root.suffix == ".md":
            if not root.is_symlink() and (item := _read_playbook_file(root, root.stem)):
                found.append(item)
            continue
        for cand in sorted(root.rglob("*.md")):
            if item := _scan_dir_entry(root, base, cand):
                found.append(item)
    return found


def _read_resource_entry(entry: Any, *, package_name: str, subdir: str) -> Playbook | None:
    if entry.is_dir():
        skill = entry.joinpath("SKILL.md")
        if not skill.is_file():
            return None
        return _parse_playbook(
            skill.read_bytes().decode("utf-8", errors="replace"),
            fallback_name=entry.name,
            source=f"{package_name}/{subdir}/{entry.name}/SKILL.md",
        )
    if entry.is_file() and entry.name.endswith(".md"):
        return _parse_playbook(
            entry.read_bytes().decode("utf-8", errors="replace"),
            fallback_name=entry.name[:-3],
            source=f"{package_name}/{subdir}/{entry.name}",
        )
    return None


def _scan_resources(package_name: str) -> list[Playbook]:
    found: list[Playbook] = []
    try:
        pkg_root = importlib.resources.files(package_name)
    except (ModuleNotFoundError, ValueError):
        return found
    for subdir in ("skills", "playbooks"):
        branch = pkg_root.joinpath(subdir)
        if not branch.is_dir():
            continue
        for entry in sorted(branch.iterdir(), key=lambda p: p.name):
            if pb := _read_resource_entry(entry, package_name=package_name, subdir=subdir):
                found.append(pb)
    return found


def list_playbooks(
    *,
    paths: Sequence[Path] = (),
    resource_package: str | None = None,
) -> list[Playbook]:
    """Discover operator playbooks from paths and wheel resources, skipping audience: developer."""
    collected: list[Playbook] = []
    if resource_package:
        collected.extend(_scan_resources(resource_package))
    collected.extend(_scan_filesystem(paths))
    by_name: dict[str, Playbook] = {}
    for pb in collected:
        by_name.setdefault(pb.name, pb)
    return sorted(by_name.values(), key=lambda p: p.name)


def render_guide(
    prog: str,
    *,
    playbooks: Sequence[Playbook],
    commands_summary: Sequence[CommandSpec | Mapping[str, Any]] = (),
) -> str:
    """Render concise operator guide combining commands and discovered playbooks."""
    lines = [f"# {prog} Operator Guide", "", "## Commands", ""]
    if not commands_summary:
        lines.append("(no commands registered)")
    else:
        lines.extend(["| Command | Effect | Summary |", "|---|---|---|"])
        for entry in commands_summary:
            if isinstance(entry, CommandSpec):
                path = entry.path
                effect_val: str = entry.effect
                summary = entry.summary
            else:
                path = str(entry.get("path", ""))
                effect_val = str(entry.get("effect", ""))
                summary = str(entry.get("summary", ""))
            safe_sum = summary.replace("\r", " ").replace("\n", " ").replace("|", "\\|")
            lines.append(f"| `{path}` | `{effect_val}` | {safe_sum} |")
    lines.extend(["", "## Playbooks", ""])
    if not playbooks:
        lines.append("(no operator playbooks found)")
    else:
        for pb in playbooks:
            lines.append(f"- **{pb.name}**: {pb.description}")
    lines.append("")
    return "\n".join(lines)

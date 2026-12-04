# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Fail-closed PreToolUse guard for protected paths and human-only CLI commands."""

from __future__ import annotations

import json
import posixpath
import re
import shlex
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import cliout
from .manifest import CommandSpec

_SHELL_SEPARATORS = frozenset({";", "&&", "||", "|", "&"})
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")


@dataclass(frozen=True)
class GuardConfig:
    """Product-configured guard rules loaded from `[tool.<pkg>.agent_cli]`."""

    protected_paths: tuple[str, ...] = ()
    extra_person_patterns: tuple[str, ...] = ()
    cli_names: tuple[str, ...] = ()
    mcp_descriptions: dict[str, str] | None = None
    parser_factory: str = ""


def _as_str_tuple(raw: Any) -> tuple[str, ...]:
    if isinstance(raw, list | tuple):
        return tuple(str(x) for x in raw if str(x).strip())
    return ()


def _default_package_name() -> str:
    return (__package__ or "").split(".", 1)[0]


def load_guard_config(
    pyproject_path: Path,
    *,
    package_name: str | None = None,
) -> GuardConfig:
    """Load `[tool.<pkg>.agent_cli]` settings from pyproject.toml using stdlib tomllib."""
    if not pyproject_path.is_file():
        return GuardConfig()
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    tool = data.get("tool")
    if not isinstance(tool, Mapping):
        return GuardConfig()
    pkg = package_name or _default_package_name()
    pkg_tbl = tool.get(pkg) if pkg else None
    section = pkg_tbl.get("agent_cli") if isinstance(pkg_tbl, Mapping) else None
    if not isinstance(section, Mapping):
        return GuardConfig()
    raw_desc = section.get("mcp_descriptions")
    mcp_desc = (
        {str(k): str(v) for k, v in raw_desc.items()} if isinstance(raw_desc, Mapping) else None
    )
    return GuardConfig(
        protected_paths=_as_str_tuple(section.get("protected_paths")),
        extra_person_patterns=_as_str_tuple(section.get("extra_person_patterns")),
        cli_names=_as_str_tuple(section.get("cli_names")),
        mcp_descriptions=mcp_desc,
        parser_factory=str(section.get("parser_factory") or "").strip(),
    )


def _normalize_rel(raw: str, repo_root: Path) -> str:
    candidate = raw.strip()
    if not candidate:
        return ""
    path_obj = Path(candidate)
    resolved = path_obj.resolve() if path_obj.is_absolute() else (repo_root / path_obj).resolve()
    root_resolved = repo_root.resolve()
    try:
        return resolved.relative_to(root_resolved).as_posix()
    except ValueError:
        cleaned = posixpath.normpath(candidate.replace("\\", "/").lstrip("./"))
        return cleaned


def _matches_protected(target: str, protected: Sequence[str], repo_root: Path) -> str | None:
    rel = _normalize_rel(target, repo_root)
    if not rel:
        return None
    for entry in protected:
        norm = posixpath.normpath(entry.strip().replace("\\", "/").lstrip("./").rstrip("/"))
        if not norm:
            continue
        if rel == norm or rel.startswith(f"{norm}/"):
            return entry
    return None


def _extract_paths(payload: Mapping[str, Any]) -> list[str]:
    tool_input = payload.get("tool_input")
    source: Mapping[str, Any] = tool_input if isinstance(tool_input, Mapping) else payload
    found: list[str] = []
    for key in ("file_path", "path", "target_file"):
        val = source.get(key)
        if isinstance(val, str) and val.strip():
            found.append(val)
    multi = source.get("paths")
    if isinstance(multi, list | tuple):
        for item in multi:
            if isinstance(item, str) and item.strip():
                found.append(item)
    return found


def _extract_commands(payload: Mapping[str, Any]) -> list[str]:
    tool_input = payload.get("tool_input")
    source: Mapping[str, Any] = tool_input if isinstance(tool_input, Mapping) else payload
    found: list[str] = []
    for key in ("command", "cmd"):
        val = source.get(key)
        if isinstance(val, str) and val.strip():
            found.append(val)
    return found


def _split_segments(command: str) -> list[list[str]]:
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    segments: list[list[str]] = []
    current: list[str] = []
    for tok in tokens:
        if tok in _SHELL_SEPARATORS:
            if current:
                segments.append(current)
                current = []
            continue
        current.append(tok)
    if current:
        segments.append(current)
    return segments


def _strip_wrappers(tokens: Sequence[str], names: set[str]) -> list[str] | None:
    idx = 0
    while idx < len(tokens) and (
        _ENV_ASSIGN_RE.match(tokens[idx]) or tokens[idx] in ("env", "sudo")
    ):
        idx += 1
    if idx >= len(tokens):
        return None
    head = Path(tokens[idx]).name
    if head in names:
        return list(tokens[idx + 1 :])
    if head == "uv" and idx + 2 < len(tokens) and tokens[idx + 1] == "run":
        if Path(tokens[idx + 2]).name in names:
            return list(tokens[idx + 3 :])
    if head in ("python", "python3") and idx + 2 < len(tokens) and tokens[idx + 1] == "-m":
        mod = tokens[idx + 2].split(".", 1)[0]
        if mod in names:
            return list(tokens[idx + 3 :])
    return None


def _positional_tokens(args: Sequence[str]) -> list[str]:
    return [tok for tok in args if not tok.startswith("-")]


def _check_segment(
    tokens: Sequence[str],
    cli_names: set[str],
    person_specs: Sequence[CommandSpec],
) -> str | None:
    if len(tokens) >= 3 and Path(tokens[0]).name in ("sh", "bash", "zsh") and tokens[1] == "-c":
        for inner in _split_segments(tokens[2]):
            hit = _check_segment(inner, cli_names, person_specs)
            if hit:
                return hit
    remainder = _strip_wrappers(tokens, cli_names)
    if remainder is None:
        return None
    positional = _positional_tokens(remainder)
    for spec in person_specs:
        parts = spec.path.split()
        if not parts:
            continue
        if parts[0] in cli_names and len(parts) > 1:
            parts = parts[1:]
        if len(positional) >= len(parts) and positional[: len(parts)] == parts:
            return f"command '{spec.path}' requires a person (effect=person)"
    return None


def evaluate_guard(
    hook_payload: Mapping[str, Any],
    *,
    manifest: Sequence[CommandSpec],
    config: GuardConfig,
    repo_root: Path | None = None,
) -> tuple[bool, str]:
    """Evaluate hook JSON against protected_paths, person commands, and extra patterns.

    Returns (allowed, reason).
    """
    root = repo_root or Path.cwd()
    for target in _extract_paths(hook_payload):
        matched = _matches_protected(target, config.protected_paths, root)
        if matched is not None:
            return False, f"refused write to protected path '{matched}' ({target})"

    cli_names = set(config.cli_names)
    pkg = _default_package_name()
    if pkg:
        cli_names.add(pkg)
        cli_names.add(pkg.replace("_", "-"))
    person_specs = [spec for spec in manifest if spec.effect == "person"]

    for cmd in _extract_commands(hook_payload):
        for pattern in config.extra_person_patterns:
            if re.search(pattern, cmd):
                return False, f"refused command matching extra_person_patterns ({pattern})"
        for seg in _split_segments(cmd):
            reason = _check_segment(seg, cli_names, person_specs)
            if reason is not None:
                return False, reason
    return True, "allowed"


def run_guard_cli(
    stdin_text: str,
    *,
    manifest: Sequence[CommandSpec],
    pyproject_path: Path | None = None,
    cli_names: Sequence[str] = (),
    config: GuardConfig | None = None,
    repo_root: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    """Parse PreToolUse hook JSON from stdin and return (exit_code, response_dict)."""
    try:
        raw = json.loads(stdin_text)
    except ValueError as exc:
        reason = f"invalid hook JSON payload: {exc}"
        return cliout.REFUSED, _deny_payload(reason)
    if not isinstance(raw, Mapping):
        return cliout.REFUSED, _deny_payload("hook payload must be a JSON object")

    loaded = (
        config
        if config is not None
        else (load_guard_config(pyproject_path) if pyproject_path is not None else GuardConfig())
    )
    merged_names = tuple(dict.fromkeys([*loaded.cli_names, *cli_names]))
    effective = GuardConfig(
        protected_paths=loaded.protected_paths,
        extra_person_patterns=loaded.extra_person_patterns,
        cli_names=merged_names,
        mcp_descriptions=loaded.mcp_descriptions,
        parser_factory=loaded.parser_factory,
    )
    allowed, reason = evaluate_guard(raw, manifest=manifest, config=effective, repo_root=repo_root)
    if allowed:
        return cliout.OK, {"ok": True, "exit": cliout.OK, "decision": "allow"}
    return cliout.REFUSED, _deny_payload(reason)


def _deny_payload(reason: str) -> dict[str, Any]:
    return {
        "ok": False,
        "exit": cliout.REFUSED,
        "decision": "deny",
        "reason": reason,
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        },
    }

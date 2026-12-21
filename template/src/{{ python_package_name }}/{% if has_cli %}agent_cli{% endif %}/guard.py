# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Fail-closed PreToolUse guard for protected paths and human-only CLI commands."""

from __future__ import annotations

import json
import posixpath
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import cliout
from ._guard_shell import (
    check_shell_protected_writes,
    extract_shell_c_payload,
    split_segments,
    strip_cli_wrappers,
)
from .manifest import CommandSpec

_PATH_KEYS = (
    "file_path",
    "path",
    "target_file",
    "notebook_path",
    "Path",
    "TargetFile",
    "AbsolutePath",
    "NotebookPath",
)
_PATCH_TEXT_KEYS = ("input", "patch", "diff", "raw_input")
_APPLY_PATCH_LINE_RE = re.compile(
    r"^(?:\*\*\*\s+(?:Update|Delete|Add)\s+File:\s+|\*\*\*\s+Move to:\s+|"
    r"\+\+\+\s+|---\s+|rename\s+(?:from|to)\s+|copy\s+to\s+)(.+)$"
)
_PWD_PREFIX_RE = re.compile(r"^(?:\$\{PWD\}|\$PWD)(?=/|$)")


@dataclass(frozen=True)
class GuardConfig:
    """Product-configured guard rules loaded from `[tool.<pkg>.agent_cli]`."""

    protected_paths: tuple[str, ...] = ()
    extra_person_patterns: tuple[str, ...] = ()
    cli_names: tuple[str, ...] = ()
    mcp_descriptions: dict[str, str] | None = None
    parser_factory: str = ""
    plugin_dirs: tuple[str, ...] = ()


def _as_str_tuple(raw: Any) -> tuple[str, ...]:
    if isinstance(raw, list | tuple):
        return tuple(str(x) for x in raw if str(x).strip())
    return ()


def _default_package_name() -> str:
    return (__package__ or "").split(".", 1)[0]


def load_guard_config(pyproject_path: Path, *, package_name: str | None = None) -> GuardConfig:
    """Load `[tool.<pkg>.agent_cli]` settings from pyproject.toml using stdlib tomllib."""
    if not pyproject_path.is_file():
        return GuardConfig()
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    tool = data.get("tool")
    pkg = package_name or _default_package_name()
    pkg_tbl = tool.get(pkg) if (isinstance(tool, Mapping) and pkg) else None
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
        plugin_dirs=_as_str_tuple(section.get("plugin_dirs")),
    )


def _find_repo_root(start: Path) -> Path:
    resolved = start.resolve()
    for candidate in (resolved, *resolved.parents):
        if (candidate / "pyproject.toml").is_file() or (candidate / ".git").exists():
            return candidate
    return resolved


def _resolve_root(
    payload: Mapping[str, Any],
    explicit_root: Path | None,
    *,
    pyproject_path: Path | None = None,
) -> Path:
    if explicit_root is not None:
        return explicit_root
    if pyproject_path is not None and pyproject_path.is_file():
        return pyproject_path.resolve().parent
    wps = payload.get("workspacePaths")
    first_wp = wps[0] if (isinstance(wps, list | tuple) and wps) else None
    for raw in (payload.get("cwd"), first_wp):
        if isinstance(raw, str) and raw.strip() and (cand := Path(raw.strip())).is_dir():
            return _find_repo_root(cand)
    return _find_repo_root(Path.cwd())


def _normalize_rel(raw: str, repo_root: Path) -> str:
    candidate = raw.strip()
    if not candidate:
        return ""
    if _PWD_PREFIX_RE.match(candidate):
        stripped = _PWD_PREFIX_RE.sub("", candidate).lstrip("/")
        candidate = stripped or "."
    path_obj = Path(candidate)
    base_root = repo_root.resolve()
    resolved = path_obj.resolve() if path_obj.is_absolute() else (base_root / path_obj).resolve()
    try:
        return resolved.relative_to(base_root).as_posix()
    except ValueError:
        if path_obj.is_absolute():
            return ""
        return posixpath.normpath(candidate.replace("\\", "/").lstrip("./"))


def _matches_protected(target: str, protected: Sequence[str], repo_root: Path) -> str | None:
    rel = _normalize_rel(target, repo_root)
    if not rel:
        return None
    rel_low = rel.lower()
    for entry in protected:
        norm = posixpath.normpath(entry.strip().replace("\\", "/").lstrip("./").rstrip("/")).lower()
        if norm and (rel_low == norm or rel_low.startswith(f"{norm}/")):
            return entry
    return None


def _extract_sources(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    sources: list[Mapping[str, Any]] = [payload]
    if isinstance(ti := payload.get("tool_input"), Mapping):
        sources.insert(0, ti)
    if isinstance(tc := payload.get("toolCall"), Mapping) and isinstance(
        args := tc.get("args"), Mapping
    ):
        sources.insert(0, args)
    return sources


def _extract_patch_paths(text: str) -> list[str]:
    paths: list[str] = []
    for line in text.splitlines():
        if match := _APPLY_PATCH_LINE_RE.match(line.strip()):
            target = match.group(1).split("\t", 1)[0].strip()
            if len(target) >= 2 and target[0] == '"' and target[-1] == '"':
                target = target[1:-1]
            if target.startswith(("a/", "b/")):
                target = target[2:]
            if target and target != "/dev/null":
                paths.append(target)
    return paths


def _extract_paths(payload: Mapping[str, Any]) -> list[str]:
    found: list[str] = []
    raw_ti = payload.get("tool_input")
    if isinstance(raw_ti, str) and raw_ti.strip():
        found.extend(_extract_patch_paths(raw_ti))
    for source in _extract_sources(payload):
        for key in _PATH_KEYS:
            if isinstance(val := source.get(key), str) and val.strip():
                found.append(val)
        if isinstance(multi := source.get("paths"), list | tuple):
            found.extend(item for item in multi if isinstance(item, str) and item.strip())
        for pkey in _PATCH_TEXT_KEYS:
            if isinstance(patch_txt := source.get(pkey), str) and patch_txt.strip():
                found.extend(_extract_patch_paths(patch_txt))
    return found


def _extract_commands(payload: Mapping[str, Any]) -> list[str]:
    return [
        val
        for source in _extract_sources(payload)
        for key in ("command", "cmd", "CommandLine", "Command")
        if isinstance(val := source.get(key), str) and val.strip()
    ]


def _consume_subcommand(
    tokens: Sequence[str], idx: int, known_next: set[str]
) -> tuple[str | None, int]:
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "--":
            idx += 1
            break
        if not tok.startswith("-"):
            return tok, idx + 1
        takes_val = (
            "=" not in tok
            and idx + 1 < len(tokens)
            and not tokens[idx + 1].startswith("-")
            and tokens[idx + 1] not in known_next
        )
        idx += 2 if takes_val else 1
    if idx < len(tokens) and not tokens[idx].startswith("-"):
        return tokens[idx], idx + 1
    return None, idx


def _matches_person_spec(
    remainder: Sequence[str],
    parts: Sequence[str],
    known_by_prefix: Mapping[tuple[str, ...], set[str]],
) -> bool:
    idx = 0
    prefix: tuple[str, ...] = ()
    for part in parts:
        verb, idx = _consume_subcommand(remainder, idx, known_by_prefix.get(prefix, set()))
        if verb != part:
            return False
        prefix = (*prefix, part)
    return True


def _check_segment(
    tokens: Sequence[str],
    cli_names: set[str],
    person_specs: Sequence[tuple[CommandSpec, list[str]]],
    known_by_prefix: Mapping[tuple[str, ...], set[str]],
    protected_paths: Sequence[str],
    repo_root: Path,
) -> str | None:
    write_hit = check_shell_protected_writes(
        tokens,
        protected_paths,
        cli_names,
        lambda target: _matches_protected(target, protected_paths, repo_root),
    )
    if write_hit:
        return write_hit
    if shell_payload := extract_shell_c_payload(tokens):
        for inner in split_segments(shell_payload):
            if hit := _check_segment(
                inner, cli_names, person_specs, known_by_prefix, protected_paths, repo_root
            ):
                return hit
    remainder = strip_cli_wrappers(tokens, cli_names)
    if remainder is None:
        return None
    for spec, parts in person_specs:
        if parts and _matches_person_spec(remainder, parts, known_by_prefix):
            return f"command '{spec.path}' requires a person (effect=person)"
    return None


def _build_command_index(
    manifest: Sequence[CommandSpec], cli_names: set[str]
) -> tuple[list[tuple[CommandSpec, list[str]]], dict[tuple[str, ...], set[str]]]:
    known_by_prefix: dict[tuple[str, ...], set[str]] = {}
    person_specs: list[tuple[CommandSpec, list[str]]] = []
    for spec in manifest:
        for path_str in (spec.path, *spec.alias_paths):
            raw_parts = path_str.split()
            parts = (
                raw_parts[1:] if (len(raw_parts) > 1 and raw_parts[0] in cli_names) else raw_parts
            )
            for i, part in enumerate(parts):
                known_by_prefix.setdefault(tuple(parts[:i]), set()).add(part)
            if spec.effect == "person":
                person_specs.append((spec, parts))
    return person_specs, known_by_prefix


def evaluate_guard(
    hook_payload: Mapping[str, Any],
    *,
    manifest: Sequence[CommandSpec],
    config: GuardConfig,
    repo_root: Path | None = None,
) -> tuple[bool, str]:
    """Evaluate hook JSON against protected_paths, person commands, and extra patterns."""
    root = _resolve_root(hook_payload, repo_root)
    for target in _extract_paths(hook_payload):
        if (matched := _matches_protected(target, config.protected_paths, root)) is not None:
            return False, f"refused write to protected path '{matched}' ({target})"

    cli_names = set(config.cli_names)
    if pkg := _default_package_name():
        cli_names.update({pkg, pkg.replace("_", "-")})
    person_specs, known_by_prefix = _build_command_index(manifest, cli_names)

    for cmd in _extract_commands(hook_payload):
        for pattern in config.extra_person_patterns:
            if re.search(pattern, cmd):
                return False, f"refused command matching extra_person_patterns ({pattern})"
        for seg in split_segments(cmd):
            if reason := _check_segment(
                seg, cli_names, person_specs, known_by_prefix, config.protected_paths, root
            ):
                return False, reason
    return True, "allowed"


def _claude_deny(reason: str) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def _format_harness_reply(allowed: bool, reason: str, harness: str) -> tuple[int, dict[str, Any]]:
    if harness == "antigravity":
        return cliout.OK, (
            {"decision": "allow"} if allowed else {"decision": "deny", "reason": reason}
        )
    if harness == "claude":
        return cliout.OK, ({} if allowed else _claude_deny(reason))
    if harness == "cursor":
        if allowed:
            return cliout.OK, {"permission": "allow"}
        return cliout.USAGE, {
            "permission": "deny",
            "user_message": reason,
            "agent_message": reason,
        }
    if harness == "codex":
        code = cliout.OK if allowed else cliout.USAGE
        return code, ({"decision": "allow"} if allowed else {"decision": "deny", "reason": reason})
    if allowed:
        return cliout.OK, {"ok": True, "exit": cliout.OK, "decision": "allow"}
    return cliout.REFUSED, {
        "ok": False,
        "exit": cliout.REFUSED,
        "decision": "deny",
        "reason": reason,
        **_claude_deny(reason),
    }


def run_guard_cli(
    stdin_text: str,
    *,
    manifest: Sequence[CommandSpec],
    pyproject_path: Path | None = None,
    cli_names: Sequence[str] = (),
    config: GuardConfig | None = None,
    repo_root: Path | None = None,
    harness: str = "cli",
) -> tuple[int, dict[str, Any]]:
    """Parse PreToolUse hook JSON from stdin and return (exit_code, response_dict)."""
    try:
        raw = json.loads(stdin_text)
    except ValueError as exc:
        return _format_harness_reply(False, f"invalid hook JSON payload: {exc}", harness)
    if not isinstance(raw, Mapping):
        return _format_harness_reply(False, "hook payload must be a JSON object", harness)

    effective_root = _resolve_root(raw, repo_root, pyproject_path=pyproject_path)
    effective_pyproject = (
        pyproject_path
        if (pyproject_path is not None and pyproject_path.is_file())
        else (effective_root / "pyproject.toml")
    )
    loaded = config if config is not None else load_guard_config(effective_pyproject)
    effective = GuardConfig(
        protected_paths=loaded.protected_paths,
        extra_person_patterns=loaded.extra_person_patterns,
        cli_names=tuple(dict.fromkeys([*loaded.cli_names, *cli_names])),
        mcp_descriptions=loaded.mcp_descriptions,
        parser_factory=loaded.parser_factory,
        plugin_dirs=loaded.plugin_dirs,
    )
    allowed, reason = evaluate_guard(
        raw, manifest=manifest, config=effective, repo_root=effective_root
    )
    return _format_harness_reply(allowed, reason, harness)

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

_SHELL_SEPARATORS = frozenset(";\n\r()|&`") | {"&&", "||"}
_SHELL_EXECUTABLES = frozenset(["sh", "bash", "zsh", "dash", "ksh"])
_PREFIX_WRAPPERS = frozenset(["command", "nohup", "time"])
_REDIRECT_OPS = frozenset([">", ">>", ">|", "&>", "&>>", "1>", "1>>"])
_FILE_MUTATION_BINS = frozenset(["tee", "cp", "mv", "install", "truncate"])
_UV_B1 = ("-q", "--quiet", "-v", "--verbose", "--no-sync", "--isolated", "--frozen", "--locked")
_UV_B2 = ("--offline", "--no-cache", "--managed-python", "--no-managed-python", "--all-extras")
_UV_BOOL_FLAGS = frozenset((*_UV_B1, *_UV_B2, "--no-dev", "--no-default-groups"))
_UV_A1 = ("-p", "--python", "--with", "--with-editable", "--directory", "--project")
_UV_ARG_FLAGS = frozenset((*_UV_A1, "--extra", "--group", "--package", "--env-file", "-C"))
_PY_ARG_FLAGS = frozenset({"-X", "-W"})
_SHELL_ARG_FLAGS = frozenset({"-o", "+o"})
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
_PY_BIN_RE = re.compile(r"^python(?:3(?:\.\d+)?)?$")
_SUBSHELL_RE = re.compile(r"\$\(([^()]+)\)|`([^`]+)`")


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
    )


def _resolve_root(payload: Mapping[str, Any], explicit_root: Path | None) -> Path:
    if explicit_root is not None:
        return explicit_root
    wps = payload.get("workspacePaths")
    first_wp = wps[0] if (isinstance(wps, list | tuple) and wps) else None
    for raw in (payload.get("cwd"), first_wp):
        if isinstance(raw, str) and raw.strip() and (cand := Path(raw.strip())).is_dir():
            return cand
    return Path.cwd()


def _normalize_rel(raw: str, repo_root: Path) -> str:
    candidate = raw.strip()
    if not candidate:
        return ""
    path_obj = Path(candidate)
    resolved = path_obj.resolve() if path_obj.is_absolute() else (repo_root / path_obj).resolve()
    try:
        return resolved.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return posixpath.normpath(candidate.replace("\\", "/").lstrip("./"))


def _matches_protected(target: str, protected: Sequence[str], repo_root: Path) -> str | None:
    rel = _normalize_rel(target, repo_root)
    if not rel:
        return None
    for entry in protected:
        norm = posixpath.normpath(entry.strip().replace("\\", "/").lstrip("./").rstrip("/"))
        if norm and (rel == norm or rel.startswith(f"{norm}/")):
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


def _extract_paths(payload: Mapping[str, Any]) -> list[str]:
    found: list[str] = []
    for source in _extract_sources(payload):
        for key in ("file_path", "path", "target_file", "Path", "TargetFile", "AbsolutePath"):
            if isinstance(val := source.get(key), str) and val.strip():
                found.append(val)
        if isinstance(multi := source.get("paths"), list | tuple):
            found.extend(item for item in multi if isinstance(item, str) and item.strip())
    return found


def _extract_commands(payload: Mapping[str, Any]) -> list[str]:
    return [
        val
        for source in _extract_sources(payload)
        for key in ("command", "cmd", "CommandLine", "Command")
        if isinstance(val := source.get(key), str) and val.strip()
    ]


def _tokenize_shell(command: str) -> list[str]:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";|&()`>")
        lexer.whitespace = " \t"
        return list(lexer)
    except ValueError:
        return re.sub(r"([;\n\r|&()`>])", r" \1 ", command).split()


def _split_segments(command: str, *, depth: int = 0) -> list[list[str]]:
    segments: list[list[str]] = []
    current: list[str] = []
    nested: list[str] = []
    for tok in _tokenize_shell(command):
        if tok in _SHELL_SEPARATORS or (tok and set(tok) <= {";", "|", "&"}):
            if current:
                segments.append(current)
                current = []
            continue
        current.append(tok)
        if depth < 3:
            nested.extend(g1 or g2 for g1, g2 in _SUBSHELL_RE.findall(tok))
    if current:
        segments.append(current)
    for inner in nested:
        segments.extend(_split_segments(inner, depth=depth + 1))
    return segments


def _check_redirect_tokens(
    tokens: Sequence[str], protected: Sequence[str], repo_root: Path
) -> str | None:
    for idx, tok in enumerate(tokens):
        target: str | None = None
        if tok in _REDIRECT_OPS and idx + 1 < len(tokens):
            target = tokens[idx + 1]
        elif tok.startswith((">>", ">")) and len(tok) > 1 and tok not in _REDIRECT_OPS:
            target = tok.lstrip(">")
        if target and (hit := _matches_protected(target, protected, repo_root)) is not None:
            return f"refused shell redirect to protected path '{hit}' ({target})"
    return None


def _check_bin_mutation(
    core: Sequence[str], protected: Sequence[str], repo_root: Path
) -> str | None:
    exe = Path(core[0]).name
    non_flags = [a for a in core[1:] if not a.startswith("-")]
    if exe in _FILE_MUTATION_BINS:
        cands = non_flags if exe in ("tee", "truncate") else non_flags[-1:]
        for cand in cands:
            if (hit := _matches_protected(cand, protected, repo_root)) is not None:
                return f"refused `{exe}` write to protected path '{hit}' ({cand})"
    if exe == "sed" and any(a.startswith("-i") for a in core[1:]):
        for cand in non_flags:
            if (hit := _matches_protected(cand, protected, repo_root)) is not None:
                return f"refused `sed -i` edit to protected path '{hit}' ({cand})"
    if _PY_BIN_RE.match(exe) and "-c" in core[1:]:
        c_idx = core.index("-c")
        snippet = core[c_idx + 1] if c_idx + 1 < len(core) else ""
        has_write = any(w in snippet for w in ("write", "open(", "unlink", "replace"))
        for entry in protected:
            norm = posixpath.normpath(entry.strip().replace("\\", "/").lstrip("./").rstrip("/"))
            if norm and norm in snippet and has_write:
                return f"refused inline python mutation referencing protected path '{entry}'"
    return None


def _check_shell_protected_writes(
    tokens: Sequence[str], protected: Sequence[str], repo_root: Path
) -> str | None:
    if not protected or not tokens:
        return None
    if redir := _check_redirect_tokens(tokens, protected, repo_root):
        return redir
    core = _skip_env_sudo(tokens)
    return _check_bin_mutation(core, protected, repo_root) if core else None


def _skip_env_sudo(tokens: Sequence[str]) -> list[str]:
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if _ENV_ASSIGN_RE.match(tok) or tok in _PREFIX_WRAPPERS:
            idx += 1
        elif tok == "env":
            idx = _skip_flag_run(tokens, idx + 1, {"-u", "-C", "-S"}, {"-i", "-0", "-v"})
        elif tok == "sudo":
            idx = _skip_flag_run(tokens, idx + 1, {"-u", "-g", "-C"}, {"-n", "-E", "-H", "-s"})
        else:
            break
    return list(tokens[idx:])


def _skip_flag_run(
    tokens: Sequence[str], idx: int, arg_flags: set[str], bool_flags: set[str]
) -> int:
    while idx < len(tokens):
        tok = tokens[idx]
        if _ENV_ASSIGN_RE.match(tok) or tok in bool_flags or ("=" in tok and tok.startswith("-")):
            idx += 1
        elif tok in arg_flags and idx + 1 < len(tokens):
            idx += 2
        elif tok.startswith("-") and tok != "--":
            idx += 1
        else:
            break
    return idx


def _skip_uv_run_args(tokens: Sequence[str], idx: int, cli_names: set[str]) -> int:
    while idx < len(tokens) and tokens[idx].startswith("-"):
        tok = tokens[idx]
        if tok == "--":
            return idx + 1
        if "=" in tok or tok in _UV_BOOL_FLAGS:
            idx += 1
        elif (tok in _UV_ARG_FLAGS and idx + 1 < len(tokens)) or (
            idx + 1 < len(tokens)
            and not tokens[idx + 1].startswith("-")
            and Path(tokens[idx + 1]).name not in cli_names
            and not _PY_BIN_RE.match(Path(tokens[idx + 1]).name)
        ):
            idx += 2
        else:
            idx += 1
    return idx


def _strip_python_module(tokens: Sequence[str], idx: int, cli_names: set[str]) -> list[str] | None:
    j = idx + 1
    while j < len(tokens):
        tok = tokens[j]
        if tok == "-m" and j + 1 < len(tokens):
            mod = tokens[j + 1].split(".", 1)[0]
            return list(tokens[j + 2 :]) if mod in cli_names else None
        if not tok.startswith("-") or tok == "--":
            return None
        j += 2 if (tok in _PY_ARG_FLAGS and j + 1 < len(tokens)) else 1
    return None


def _strip_wrappers(tokens: Sequence[str], cli_names: set[str]) -> list[str] | None:
    core = _skip_env_sudo(tokens)
    if not core:
        return None
    head = Path(core[0]).name
    if head in cli_names:
        return core[1:]
    if head == "uv" and len(core) >= 2 and core[1] == "run":
        j = _skip_uv_run_args(core, 2, cli_names)
        if j >= len(core):
            return None
        target = Path(core[j]).name
        if target in cli_names:
            return core[j + 1 :]
        return _strip_python_module(core, j, cli_names) if _PY_BIN_RE.match(target) else None
    return _strip_python_module(core, 0, cli_names) if _PY_BIN_RE.match(head) else None


def _extract_shell_c_payload(tokens: Sequence[str]) -> str | None:
    core = _skip_env_sudo(tokens)
    if not core or Path(core[0]).name not in _SHELL_EXECUTABLES:
        return None
    idx = 1
    while idx < len(core):
        tok = core[idx]
        if tok in _SHELL_ARG_FLAGS and idx + 1 < len(core):
            idx += 2
            continue
        if tok == "--" or not tok.startswith("-"):
            return None
        if not tok.startswith("--") and "c" in tok[1:]:
            return core[idx + 1] if idx + 1 < len(core) else None
        idx += 1
    return None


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
    if write_hit := _check_shell_protected_writes(tokens, protected_paths, repo_root):
        return write_hit
    if shell_payload := _extract_shell_c_payload(tokens):
        for inner in _split_segments(shell_payload):
            if hit := _check_segment(
                inner, cli_names, person_specs, known_by_prefix, protected_paths, repo_root
            ):
                return hit
    remainder = _strip_wrappers(tokens, cli_names)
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
        raw_parts = spec.path.split()
        parts = raw_parts[1:] if (len(raw_parts) > 1 and raw_parts[0] in cli_names) else raw_parts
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
        for seg in _split_segments(cmd):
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
    if harness in ("codex", "cursor"):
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

    effective_root = _resolve_root(raw, repo_root)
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
    )
    allowed, reason = evaluate_guard(
        raw, manifest=manifest, config=effective, repo_root=effective_root
    )
    return _format_harness_reply(allowed, reason, harness)

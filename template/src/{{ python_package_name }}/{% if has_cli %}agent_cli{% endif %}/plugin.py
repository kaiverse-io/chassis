# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Export deterministic harness plugin bundles and verify SHA-256 MANIFEST.json integrity."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .manifest import collect_manifest
from .playbooks import Playbook

HARNESSES: tuple[str, ...] = ("claude", "antigravity", "cursor", "codex")
_MANIFEST_PATHS: dict[str, str] = {
    "claude": ".claude-plugin/plugin.json",
    "antigravity": "plugin.json",
    "cursor": ".cursor-plugin/plugin.json",
    "codex": ".codex-plugin/plugin.json",
}
_ANTIGRAVITY_MATCHER = "run_command|write_to_file|replace_file_content|multi_replace_file_content"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_json(path: Path, data: Any) -> None:
    _write_text(path, json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _render_skill_md(pb: Playbook) -> str:
    desc = json.dumps(pb.description or pb.name, ensure_ascii=False)
    body = pb.body.strip() or f"# {pb.name}\n\n{pb.description}"
    return f"---\nname: {pb.name}\ndescription: {desc}\n---\n\n{body}\n"


def _default_rules(
    *,
    engine_name: str,
    cli_command: str,
    protected_paths: Sequence[str],
    person_commands: Sequence[str],
) -> str:
    lines = [
        f"# {engine_name} Operator Rules",
        "",
        f"- Invoke `{cli_command} <command> --json` for machine-readable output.",
        "- Stop immediately on exit `3` (refused) or exit `4` (needs_person) and escalate.",
    ]
    if person_commands:
        cmds = ", ".join(f"`{cmd}`" for cmd in person_commands)
        lines.append(f"- Human-only commands (`effect=person`): {cmds}.")
    if protected_paths:
        paths = ", ".join(f"`{p}`" for p in protected_paths)
        lines.append(f"- Never edit protected paths directly: {paths}.")
    lines.append("")
    return "\n".join(lines)


def _harness_hooks_payload(harness: str, *, engine_name: str, cli_command: str) -> dict[str, Any]:
    cmd = f"{cli_command} guard --harness {harness}"
    if harness == "antigravity":
        return {
            f"{engine_name}-guard": {
                "PreToolUse": [
                    {
                        "matcher": _ANTIGRAVITY_MATCHER,
                        "hooks": [{"type": "command", "command": cmd}],
                    }
                ]
            }
        }
    if harness == "cursor":
        return {
            "version": 1,
            "hooks": {
                "beforeShellExecution": [{"command": cmd}],
            },
        }
    if harness == "codex":
        return {
            "PreToolUse": [
                {
                    "matcher": "Bash|apply_patch",
                    "hooks": [{"type": "command", "command": cmd}],
                }
            ]
        }
    return {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash|Write|Edit|MultiEdit",
                    "hooks": [{"type": "command", "command": cmd}],
                }
            ]
        }
    }


def _write_bundle(
    root: Path,
    *,
    harness: str,
    engine_name: str,
    version: str,
    parser: argparse.ArgumentParser,
    playbooks: Sequence[Playbook],
    operator_rules: str | None,
    cli_command: str,
    protected_paths: Sequence[str],
    mcp_command: Sequence[str],
) -> Path:
    specs = collect_manifest(parser)
    person_cmds = [spec.path for spec in specs if spec.effect == "person"]

    _write_json(
        root / _MANIFEST_PATHS[harness],
        {
            "name": engine_name,
            "version": version,
            "description": f"{engine_name} operator plugin ({harness})",
            "skills": "./skills",
            "rules": "./rules/AGENTS.md",
            "hooks": "./hooks.json",
            "mcpServers": "./mcp_config.json",
        },
    )
    for pb in playbooks:
        if pb.audience.lower() == "developer":
            continue
        _write_text(root / "skills" / pb.name / "SKILL.md", _render_skill_md(pb))

    rules_text = (
        operator_rules
        if operator_rules is not None
        else _default_rules(
            engine_name=engine_name,
            cli_command=cli_command,
            protected_paths=protected_paths,
            person_commands=person_cmds,
        )
    )
    _write_text(root / "rules" / "AGENTS.md", rules_text)
    _write_json(
        root / "mcp_config.json",
        {
            "mcpServers": {
                engine_name: {
                    "command": mcp_command[0],
                    "args": list(mcp_command[1:]),
                }
            }
        },
    )
    _write_json(
        root / "hooks.json",
        _harness_hooks_payload(harness, engine_name=engine_name, cli_command=cli_command),
    )

    files: dict[str, str] = {}
    for file_path in sorted(root.rglob("*")):
        if not file_path.is_file() or file_path.name == "MANIFEST.json":
            continue
        rel = file_path.relative_to(root).as_posix()
        files[rel] = _sha256(file_path)

    _write_json(
        root / "MANIFEST.json",
        {
            "engine": engine_name,
            "version": version,
            "target": harness,
            "protectedPaths": list(protected_paths),
            "personCommands": person_cmds,
            "files": files,
        },
    )
    return root


def export_plugin(
    out_dir: Path,
    *,
    target: str,
    engine_name: str,
    version: str,
    parser: argparse.ArgumentParser,
    playbooks: Sequence[Playbook] = (),
    operator_rules: str | None = None,
    cli_command: str | None = None,
    protected_paths: Sequence[str] = (),
    mcp_command: Sequence[str] | None = None,
) -> list[Path]:
    """Export plugin bundle(s) for claude, antigravity, cursor, codex, or all."""
    if target != "all" and target not in HARNESSES:
        raise ValueError(f"unsupported target {target!r}; expected one of {(*HARNESSES, 'all')}")
    targets = HARNESSES if target == "all" else (target,)
    cli_cmd = cli_command or engine_name
    mcp_cmd = tuple(mcp_command) if mcp_command is not None else (cli_cmd, "mcp")
    written: list[Path] = []
    for harness in targets:
        dest = (out_dir / harness) if target == "all" else out_dir
        written.append(
            _write_bundle(
                dest,
                harness=harness,
                engine_name=engine_name,
                version=version,
                parser=parser,
                playbooks=playbooks,
                operator_rules=operator_rules,
                cli_command=cli_cmd,
                protected_paths=protected_paths,
                mcp_command=mcp_cmd,
            )
        )
    return written


def verify_plugin_manifest(
    plugin_dir: Path,
    *,
    expected_version: str | None = None,
) -> list[str]:
    """Verify MANIFEST.json SHA-256 digests and version; empty list means intact."""
    manifest_path = plugin_dir / "MANIFEST.json"
    if not manifest_path.is_file():
        return [f"missing MANIFEST.json in {plugin_dir}"]
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [f"invalid MANIFEST.json: {exc}"]
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        return ["MANIFEST.json must be a JSON object with a 'files' mapping"]

    problems: list[str] = []
    if expected_version is not None and data.get("version") != expected_version:
        problems.append(
            f"version mismatch: manifest has {data.get('version')!r}, expected {expected_version!r}"
        )

    expected_files: dict[str, str] = {str(k): str(v) for k, v in data["files"].items()}
    actual_files = {
        p.relative_to(plugin_dir).as_posix(): p
        for p in sorted(plugin_dir.rglob("*"))
        if p.is_file() and p.name != "MANIFEST.json"
    }
    for rel, digest in sorted(expected_files.items()):
        actual = actual_files.get(rel)
        if actual is None:
            problems.append(f"missing: {rel}")
        elif _sha256(actual) != digest:
            problems.append(f"changed: {rel}")
    for rel in sorted(actual_files):
        if rel not in expected_files:
            problems.append(f"unlisted: {rel}")
    return problems

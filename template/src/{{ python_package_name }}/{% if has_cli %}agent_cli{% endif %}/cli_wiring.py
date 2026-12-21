# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Optional subparser wiring helper for standard agent-CLI introspection and export verbs."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import cliout
from .doctor import run_doctor
from .guard import load_guard_config, run_guard_cli
from .manifest import collect_manifest, commands_payload, declare
from .mcp import ToolHandler, build_mcp_server, serve_stdio
from .playbooks import Playbook, list_playbooks, render_guide
from .plugin import HARNESSES, export_plugin


def _add_json_flag(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--json", action="store_true", help="Emit one JSON object on stdout")


def _load_pbs(pb_paths: tuple[Path, ...], package_name: str) -> list[Playbook]:
    return list_playbooks(paths=pb_paths, resource_package=package_name)


def _handle_commands(
    args: argparse.Namespace,
    *,
    root_parser: argparse.ArgumentParser,
    engine_name: str,
) -> int:
    specs = collect_manifest(root_parser, prog=engine_name)
    return cliout.report(
        args,
        commands_payload(root_parser, prog=engine_name),
        cliout.OK,
        [f"{s.path} [{s.effect}] - {s.summary}" for s in specs],
        engine=engine_name,
    )


def _handle_guide(
    args: argparse.Namespace,
    *,
    root_parser: argparse.ArgumentParser,
    engine_name: str,
    pb_paths: tuple[Path, ...],
    package_name: str,
) -> int:
    pbs = _load_pbs(pb_paths, package_name)
    specs = collect_manifest(root_parser, prog=engine_name)
    text = render_guide(engine_name, playbooks=pbs, commands_summary=specs)
    return cliout.report(
        args,
        {"guide": text, "playbooks": [p.name for p in pbs]},
        cliout.OK,
        text.splitlines(),
        engine=engine_name,
    )


def _resolve_doctor_plugin_dirs(
    args: argparse.Namespace,
    *,
    exported_plugin_dirs: Sequence[Path],
    pyproject_path: Path,
    package_name: str,
    root: Path,
) -> Sequence[Path]:
    cli_dirs = getattr(args, "plugin_dirs", None)
    if isinstance(cli_dirs, list) and cli_dirs:
        return [Path(p) for p in cli_dirs]
    if exported_plugin_dirs:
        return exported_plugin_dirs
    cfg = load_guard_config(pyproject_path, package_name=package_name)
    return [p if (p := Path(d)).is_absolute() else (root / p) for d in cfg.plugin_dirs]


def _handle_doctor(
    args: argparse.Namespace,
    *,
    root_parser: argparse.ArgumentParser,
    pyproject_path: Path,
    engine_name: str,
    package_name: str,
    version: str,
    root: Path,
    exported_plugin_dirs: Sequence[Path],
) -> int:
    plugin_dirs = _resolve_doctor_plugin_dirs(
        args,
        exported_plugin_dirs=exported_plugin_dirs,
        pyproject_path=pyproject_path,
        package_name=package_name,
        root=root,
    )
    ok, checks = run_doctor(
        package_name=package_name,
        parser=root_parser,
        exported_plugin_dirs=plugin_dirs,
        expected_version=version,
    )
    code = cliout.OK if ok else cliout.FAILED
    lines = [f"[{'OK' if c.ok else 'FAIL'}] {c.name}: {c.detail}" for c in checks]
    return cliout.report(
        args,
        {"checks": [asdict(c) for c in checks]},
        code,
        lines,
        engine=engine_name,
    )


def _handle_guard(
    args: argparse.Namespace,
    *,
    root_parser: argparse.ArgumentParser,
    pyproject_path: Path,
    engine_name: str,
    package_name: str,
    root: Path,
) -> int:
    harness = str(getattr(args, "harness", "cli") or "cli")
    max_bytes = 1 * 1024 * 1024
    raw_in = sys.stdin.read(max_bytes + 1)
    if len(raw_in.encode("utf-8", errors="replace")) > max_bytes:
        raw_in = ""
    code, payload = run_guard_cli(
        raw_in,
        manifest=collect_manifest(root_parser),
        pyproject_path=pyproject_path,
        cli_names=(engine_name, package_name),
        repo_root=root,
        harness=harness,
    )
    if harness in ("codex", "cursor") and code != cliout.OK:
        cliout.diag(str(payload.get("reason") or payload.get("user_message") or "refused"))
    cliout.emit(payload)
    return code


def _handle_mcp(
    *,
    root_parser: argparse.ArgumentParser,
    handlers: Mapping[str, ToolHandler],
    pyproject_path: Path,
    engine_name: str,
    package_name: str,
    version: str,
    root: Path,
) -> int:
    cfg = load_guard_config(pyproject_path, package_name=package_name)
    server = build_mcp_server(
        root_parser,
        handlers,
        name=engine_name,
        version=version,
        tool_descriptions=cfg.mcp_descriptions,
        schemas_dir=root / "schemas" / "cli",
    )
    return serve_stdio(server)


def _handle_plugin_export(
    args: argparse.Namespace,
    *,
    root_parser: argparse.ArgumentParser,
    pyproject_path: Path,
    engine_name: str,
    package_name: str,
    version: str,
    root: Path,
    pb_paths: tuple[Path, ...],
) -> int:
    cfg = load_guard_config(pyproject_path, package_name=package_name)
    rules_file = root / "docs" / "operator-rules.md"
    rules = rules_file.read_text(encoding="utf-8") if rules_file.is_file() else None
    written = export_plugin(
        args.out,
        target=args.target,
        engine_name=engine_name,
        version=version,
        parser=root_parser,
        playbooks=_load_pbs(pb_paths, package_name),
        operator_rules=rules,
        cli_command=engine_name,
        protected_paths=cfg.protected_paths,
    )
    paths_str = [p.as_posix() for p in written]
    return cliout.report(
        args,
        {"exported": paths_str},
        cliout.OK,
        paths_str,
        engine=engine_name,
    )


def register_standard_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    *,
    root_parser: argparse.ArgumentParser,
    engine_name: str,
    package_name: str,
    version: str = "0.1.0",
    repo_root: Path | None = None,
    mcp_handlers: Mapping[str, ToolHandler] | None = None,
    playbook_paths: Sequence[Path] = (),
    exported_plugin_dirs: Sequence[Path] = (),
) -> None:
    """Register commands, guide, skills list, doctor, guard, mcp, and plugin export."""
    root = repo_root or Path.cwd()
    pyproject_path = root / "pyproject.toml"
    pb_paths = tuple(playbook_paths) or (root / ".agents" / "skills", root / "docs" / "how-to")
    handlers: dict[str, ToolHandler] = dict(mcp_handlers or {})

    cmd_p = declare(
        subparsers.add_parser("commands", help="List CLI commands, effects, and exit codes"),
        effect="read",
    )
    _add_json_flag(cmd_p)
    cmd_p.set_defaults(
        _handler=lambda a: _handle_commands(a, root_parser=root_parser, engine_name=engine_name)
    )

    guide_p = declare(
        subparsers.add_parser("guide", help="Show operator guide with commands and playbooks"),
        effect="read",
    )
    _add_json_flag(guide_p)
    guide_p.set_defaults(
        _handler=lambda a: _handle_guide(
            a,
            root_parser=root_parser,
            engine_name=engine_name,
            pb_paths=pb_paths,
            package_name=package_name,
        )
    )

    skills_parent = subparsers.add_parser("skills", help="Inspect operator playbooks")
    skills_sub = skills_parent.add_subparsers(dest="skills_verb", required=True)
    skills_list = declare(
        skills_sub.add_parser("list", help="List non-developer playbooks"),
        effect="read",
    )
    _add_json_flag(skills_list)
    skills_list.set_defaults(
        _handler=lambda a: _handle_skills_list(a, pb_paths, package_name, engine_name)
    )

    doc_p = declare(
        subparsers.add_parser("doctor", help="Verify package version, manifest, and plugins"),
        effect="read",
    )
    doc_p.add_argument(
        "--plugin-dir",
        dest="plugin_dirs",
        action="append",
        type=Path,
        default=None,
        help="Exported plugin directory to verify (repeatable; defaults to configured plugin_dirs)",
    )
    _add_json_flag(doc_p)
    doc_p.set_defaults(
        _handler=lambda a: _handle_doctor(
            a,
            root_parser=root_parser,
            pyproject_path=pyproject_path,
            engine_name=engine_name,
            package_name=package_name,
            version=version,
            root=root,
            exported_plugin_dirs=exported_plugin_dirs,
        )
    )

    guard_p = declare(
        subparsers.add_parser("guard", help="Evaluate PreToolUse JSON hook payload from stdin"),
        effect="read",
    )
    guard_p.add_argument(
        "--harness",
        choices=("cli", *HARNESSES),
        default="cli",
        help="Emit harness-native hook exit code and stdout schema",
    )
    guard_p.set_defaults(
        _handler=lambda a: _handle_guard(
            a,
            root_parser=root_parser,
            pyproject_path=pyproject_path,
            engine_name=engine_name,
            package_name=package_name,
            root=root,
        )
    )

    mcp_p = declare(
        subparsers.add_parser("mcp", help="Run stdio JSON-RPC 2.0 MCP server"),
        effect="read",
    )
    mcp_p.set_defaults(
        _handler=lambda _a: _handle_mcp(
            root_parser=root_parser,
            handlers=handlers,
            pyproject_path=pyproject_path,
            engine_name=engine_name,
            package_name=package_name,
            version=version,
            root=root,
        )
    )

    plug_parent = subparsers.add_parser("plugin", help="Export harness plugins")
    plug_sub = plug_parent.add_subparsers(dest="plugin_verb", required=True)
    plug_export = declare(
        plug_sub.add_parser("export", help="Export harness plugin bundle(s)"),
        effect="prepare",
    )
    plug_export.add_argument("--for", dest="target", choices=(*HARNESSES, "all"), default="all")
    plug_export.add_argument("--out", required=True, type=Path)
    _add_json_flag(plug_export)
    plug_export.set_defaults(
        _handler=lambda a: _handle_plugin_export(
            a,
            root_parser=root_parser,
            pyproject_path=pyproject_path,
            engine_name=engine_name,
            package_name=package_name,
            version=version,
            root=root,
            pb_paths=pb_paths,
        )
    )


def _handle_skills_list(
    args: argparse.Namespace,
    pb_paths: tuple[Path, ...],
    package_name: str,
    engine_name: str,
) -> int:
    pbs: list[Any] = _load_pbs(pb_paths, package_name)
    return cliout.report(
        args,
        {"playbooks": [asdict(p) for p in pbs]},
        cliout.OK,
        [f"{p.name}: {p.description}" for p in pbs],
        engine=engine_name,
    )

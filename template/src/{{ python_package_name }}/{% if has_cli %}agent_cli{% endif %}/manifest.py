# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Command effect declarations, argparse traversal, and manifest validation."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from typing import Any, Literal

from . import cliout

Effect = Literal["read", "prepare", "local-heavy", "spend", "person"]
VALID_EFFECTS: frozenset[str] = frozenset({"read", "prepare", "local-heavy", "spend", "person"})
MCP_ALLOWED_EFFECTS: frozenset[str] = frozenset({"read", "prepare"})
_SPEC_ATTR = "_agent_cli_spec"


@dataclass(frozen=True)
class _DeclaredSpec:
    effect: Effect
    json: bool
    mcp: bool
    schema: dict[str, Any] | None
    summary: str
    output_schema: dict[str, Any] | None = None


@dataclass(frozen=True)
class CommandSpec:
    """Normalized metadata for a single leaf CLI command."""

    path: str
    summary: str
    effect: Effect
    json: bool
    mcp: bool
    schema: dict[str, Any] | None
    options: tuple[str, ...]
    output_schema: dict[str, Any] | None = None
    alias_paths: tuple[str, ...] = ()


def declare(
    parser: argparse.ArgumentParser,
    *,
    effect: Effect,
    json: bool = True,
    mcp: bool = False,
    schema: dict[str, Any] | None = None,
    summary: str = "",
    output_schema: dict[str, Any] | None = None,
) -> argparse.ArgumentParser:
    """Attach agent-CLI effect and interface metadata to an argparse subparser."""
    if effect not in VALID_EFFECTS:
        raise ValueError(f"invalid effect {effect!r}; expected one of {sorted(VALID_EFFECTS)}")
    spec = _DeclaredSpec(
        effect=effect,
        json=json,
        mcp=mcp,
        schema=dict(schema) if schema is not None else None,
        summary=summary,
        output_schema=dict(output_schema) if output_schema is not None else None,
    )
    parser.set_defaults(**{_SPEC_ATTR: spec})
    return parser


def _direct_declared(parser: argparse.ArgumentParser) -> _DeclaredSpec | None:
    raw = parser.get_default(_SPEC_ATTR)
    return raw if isinstance(raw, _DeclaredSpec) else None


def _subparsers(
    parser: argparse.ArgumentParser,
) -> dict[str, tuple[str, argparse.ArgumentParser, tuple[str, ...]]]:
    found: dict[str, tuple[str, argparse.ArgumentParser, tuple[str, ...]]] = {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            choices_actions = getattr(action, "_choices_actions", ())
            canonical = [str(choice.dest) for choice in choices_actions]
            helps = {str(choice.dest): (choice.help or "") for choice in choices_actions}
            ordered = [*canonical, *(str(k) for k in action.choices if str(k) not in helps)]
            by_id: dict[int, str] = {}
            aliases_by_id: dict[int, list[str]] = {}
            for name in ordered:
                sub = action.choices.get(name)
                if not isinstance(sub, argparse.ArgumentParser):
                    continue
                sid = id(sub)
                if sid not in by_id:
                    by_id[sid] = name
                    aliases_by_id[sid] = []
                    found[name] = (helps.get(name, ""), sub, ())
                elif name != by_id[sid] and name not in aliases_by_id[sid]:
                    aliases_by_id[sid].append(name)
            for sid, cname in by_id.items():
                if aliases_by_id[sid]:
                    htext, sub, _ = found[cname]
                    found[cname] = (htext, sub, tuple(aliases_by_id[sid]))
    return found


def _option_flags(parser: argparse.ArgumentParser) -> tuple[str, ...]:
    flags: list[str] = []
    for action in parser._actions:
        for opt in action.option_strings:
            if opt not in ("-h", "--help") and opt not in flags:
                flags.append(opt)
    return tuple(flags)


def _walk_leaves(
    parser: argparse.ArgumentParser,
    prefix: tuple[str, ...],
    inherited_help: str,
    prefix_aliases: tuple[tuple[str, ...], ...] = ((),),
) -> list[tuple[tuple[str, ...], str, argparse.ArgumentParser, tuple[tuple[str, ...], ...]]]:
    subs = _subparsers(parser)
    if not subs:
        leaf_aliases = tuple(dict.fromkeys(ap for ap in prefix_aliases if ap != prefix))
        return [(prefix, inherited_help or (parser.description or ""), parser, leaf_aliases)]
    leaves: list[
        tuple[tuple[str, ...], str, argparse.ArgumentParser, tuple[tuple[str, ...], ...]]
    ] = []
    for name in sorted(subs):
        sub_help, sub, name_aliases = subs[name]
        next_names = (name, *name_aliases)
        next_aliases = tuple((*ap, nm) for ap in prefix_aliases for nm in next_names)
        leaves.extend(_walk_leaves(sub, (*prefix, name), sub_help, next_aliases))
    return leaves


def _format_path(prog: str, parts: tuple[str, ...]) -> str:
    joined = " ".join(parts)
    if prog and joined:
        return f"{prog} {joined}"
    return prog or joined


def collect_manifest(parser: argparse.ArgumentParser, *, prog: str = "") -> list[CommandSpec]:
    """Return sorted CommandSpec entries for every declared leaf command under parser."""
    specs: list[CommandSpec] = []
    for parts, help_text, leaf, leaf_aliases in _walk_leaves(parser, (), ""):
        declared = _direct_declared(leaf)
        if declared is None:
            continue
        summary = (declared.summary or help_text or "").strip()
        prog_clean = prog.strip()
        specs.append(
            CommandSpec(
                path=_format_path(prog_clean, parts),
                summary=summary,
                effect=declared.effect,
                json=declared.json,
                mcp=declared.mcp,
                schema=dict(declared.schema) if declared.schema is not None else None,
                options=_option_flags(leaf),
                output_schema=(
                    dict(declared.output_schema) if declared.output_schema is not None else None
                ),
                alias_paths=tuple(_format_path(prog_clean, ap) for ap in leaf_aliases),
            )
        )
    return sorted(specs, key=lambda item: item.path)


def validate_manifest(parser: argparse.ArgumentParser) -> list[str]:
    """Validate that every leaf command declares an effect and MCP stays read/prepare only."""
    errors: list[str] = []
    for parts, _help, leaf, _aliases in _walk_leaves(parser, (), ""):
        label = " ".join(parts) or "<root>"
        declared = _direct_declared(leaf)
        if declared is None:
            errors.append(f"command '{label}' is missing agent_cli.manifest.declare(...)")
            continue
        if declared.mcp and declared.effect not in MCP_ALLOWED_EFFECTS:
            errors.append(
                f"command '{label}' has effect '{declared.effect}' and cannot set mcp=True"
            )
    return errors


def commands_payload(parser: argparse.ArgumentParser, *, prog: str = "") -> dict[str, Any]:
    """Build JSON-serializable manifest payload for `<tool> commands --json`."""
    specs = collect_manifest(parser, prog=prog)
    rows: list[dict[str, Any]] = []
    for spec in specs:
        row: dict[str, Any] = asdict(spec)
        row["options"] = list(spec.options)
        rows.append(row)
    return {
        "commands": rows,
        "exit_codes": {str(code): desc for code, desc in cliout.MEANING.items()},
    }

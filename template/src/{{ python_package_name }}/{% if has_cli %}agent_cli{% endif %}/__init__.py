# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Stdlib-only agent-CLI contract: envelopes, effect manifests, guards, MCP, and plugins."""

from __future__ import annotations

from .cli_wiring import register_standard_commands
from .cliout import (
    FAILED,
    MEANING,
    NEEDS_PERSON,
    OK,
    REFUSED,
    USAGE,
    ContractError,
    NeedsPersonError,
    RefusedError,
    diag,
    emit,
    error,
    failure,
    report,
    table,
    wants_json,
)
from .doctor import CheckResult, run_doctor
from .guard import GuardConfig, evaluate_guard, load_guard_config, run_guard_cli
from .manifest import (
    MCP_ALLOWED_EFFECTS,
    VALID_EFFECTS,
    CommandSpec,
    Effect,
    collect_manifest,
    commands_payload,
    declare,
    validate_manifest,
)
from .mcp import PROTOCOL, McpServer, build_mcp_server, serve_stdio
from .playbooks import Playbook, list_playbooks, render_guide
from .plugin import HARNESSES, export_plugin, verify_plugin_manifest

__all__ = [
    "FAILED",
    "HARNESSES",
    "MCP_ALLOWED_EFFECTS",
    "MEANING",
    "NEEDS_PERSON",
    "OK",
    "PROTOCOL",
    "REFUSED",
    "USAGE",
    "VALID_EFFECTS",
    "CheckResult",
    "CommandSpec",
    "ContractError",
    "Effect",
    "GuardConfig",
    "McpServer",
    "NeedsPersonError",
    "Playbook",
    "RefusedError",
    "build_mcp_server",
    "collect_manifest",
    "commands_payload",
    "declare",
    "diag",
    "emit",
    "error",
    "evaluate_guard",
    "export_plugin",
    "failure",
    "list_playbooks",
    "load_guard_config",
    "register_standard_commands",
    "render_guide",
    "report",
    "run_doctor",
    "run_guard_cli",
    "serve_stdio",
    "table",
    "validate_manifest",
    "verify_plugin_manifest",
    "wants_json",
]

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
    EventKind,
    NeedsPersonError,
    RefusedError,
    StreamEmitter,
    diag,
    emit,
    emit_event,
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
from .mcp import PROTOCOL, McpServer, build_mcp_server, load_tool_output_schema, serve_stdio
from .playbooks import Playbook, list_playbooks, render_guide
from .plugin import HARNESSES, export_plugin, verify_plugin_manifest
from .schemas import (
    load_answer_schema,
    resolve_schema_path,
    validate_against_schema,
    validate_schema_document,
    validate_schemas_dir,
)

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
    "EventKind",
    "GuardConfig",
    "McpServer",
    "NeedsPersonError",
    "Playbook",
    "RefusedError",
    "StreamEmitter",
    "build_mcp_server",
    "collect_manifest",
    "commands_payload",
    "declare",
    "diag",
    "emit",
    "emit_event",
    "error",
    "evaluate_guard",
    "export_plugin",
    "failure",
    "list_playbooks",
    "load_answer_schema",
    "load_guard_config",
    "load_tool_output_schema",
    "register_standard_commands",
    "render_guide",
    "report",
    "resolve_schema_path",
    "run_doctor",
    "run_guard_cli",
    "serve_stdio",
    "table",
    "validate_against_schema",
    "validate_manifest",
    "validate_schema_document",
    "validate_schemas_dir",
    "verify_plugin_manifest",
    "wants_json",
]

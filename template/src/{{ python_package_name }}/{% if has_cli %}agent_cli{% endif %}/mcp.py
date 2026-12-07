# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Pure-stdlib stdio JSON-RPC 2.0 MCP server restricted to read/prepare commands."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from .manifest import MCP_ALLOWED_EFFECTS, CommandSpec, collect_manifest
from .schemas import load_answer_schema, resolve_schema_path

PROTOCOL = "2025-06-18"

ToolHandler = Callable[[dict[str, Any]], Any]


@dataclass(frozen=True)
class _ToolEntry:
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    handler: ToolHandler | None


def load_tool_output_schema(
    spec: CommandSpec,
    *,
    schemas_dir: Path | None = None,
    output_schemas: Mapping[str, Mapping[str, Any]] | None = None,
    tool_name: str = "",
) -> dict[str, Any] | None:
    """Resolve an MCP tool's outputSchema from overrides, spec.output_schema, or schemas/cli/."""
    if output_schemas is not None:
        for key in (spec.path, tool_name, spec.path.replace(" ", "-"), spec.path.replace(" ", "_")):
            if key and key in output_schemas:
                return dict(output_schemas[key])
    if spec.output_schema is not None:
        return dict(spec.output_schema)
    target_dir = schemas_dir if schemas_dir is not None else Path("schemas/cli")
    if target_dir.is_dir():
        for candidate in (spec.path, tool_name):
            if not candidate:
                continue
            resolved = resolve_schema_path(candidate, schemas_dir=target_dir)
            if resolved is not None:
                return load_answer_schema(resolved, schemas_dir=target_dir)
    return None


def _tool_name(prefix: str, spec_path: str) -> str:
    slug = spec_path.strip().replace(" ", "_").replace("-", "_")
    return f"{prefix}_{slug}" if prefix else slug


def _resolve_handler(
    handlers: Mapping[str, ToolHandler],
    spec_path: str,
    tool_name: str,
) -> ToolHandler | None:
    if spec_path in handlers:
        return handlers[spec_path]
    if tool_name in handlers:
        return handlers[tool_name]
    return None


def _assert_no_forbidden_handlers(
    specs: list[CommandSpec],
    handlers: Mapping[str, ToolHandler],
    prefix: str,
) -> None:
    by_key: dict[str, CommandSpec] = {}
    for spec in specs:
        by_key[spec.path] = spec
        by_key[_tool_name(prefix, spec.path)] = spec
    for key in handlers:
        matched = by_key.get(key)
        if matched is not None and matched.effect not in MCP_ALLOWED_EFFECTS:
            raise ValueError(
                f"cannot expose '{matched.path}' (effect={matched.effect}) over MCP; "
                f"allowed effects: {sorted(MCP_ALLOWED_EFFECTS)}"
            )


class McpServer:
    """In-memory JSON-RPC 2.0 MCP server handling initialize, ping, and tools/*."""

    def __init__(self, *, name: str, version: str, tools: Mapping[str, _ToolEntry]) -> None:
        self.name = name
        self.version = version
        self._tools = dict(tools)

    @property
    def tool_names(self) -> list[str]:
        """Return registered MCP tool names in deterministic order."""
        return sorted(self._tools)

    def handle(self, message: Mapping[str, Any]) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 message; return None for notifications."""
        method = message.get("method")
        ident = message.get("id")
        if ident is None:
            return None
        if method == "initialize":
            return self._handle_initialize(ident, message.get("params"))
        if method == "ping":
            return {"jsonrpc": "2.0", "id": ident, "result": {}}
        if method == "tools/list":
            return self._handle_list(ident)
        if method == "tools/call":
            return self._handle_call(ident, message.get("params"))
        return {
            "jsonrpc": "2.0",
            "id": ident,
            "error": {"code": -32601, "message": f"method not found: {method}"},
        }

    def _handle_initialize(self, ident: Any, params: Any) -> dict[str, Any]:
        req = params if isinstance(params, Mapping) else {}
        version = str(req.get("protocolVersion") or PROTOCOL)
        return {
            "jsonrpc": "2.0",
            "id": ident,
            "result": {
                "protocolVersion": version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": self.name, "version": self.version},
            },
        }

    def _handle_list(self, ident: Any) -> dict[str, Any]:
        tools: list[dict[str, Any]] = []
        for entry in (self._tools[k] for k in sorted(self._tools)):
            item: dict[str, Any] = {
                "name": entry.name,
                "description": entry.description,
                "inputSchema": entry.input_schema,
            }
            if entry.output_schema is not None:
                item["outputSchema"] = entry.output_schema
            tools.append(item)
        return {"jsonrpc": "2.0", "id": ident, "result": {"tools": tools}}

    def _handle_call(self, ident: Any, params: Any) -> dict[str, Any]:
        if not isinstance(params, Mapping):
            return {
                "jsonrpc": "2.0",
                "id": ident,
                "error": {"code": -32602, "message": "params must be an object"},
            }
        tool_name = str(params.get("name") or "")
        raw_args = params.get("arguments")
        args = {} if raw_args is None else raw_args
        if not isinstance(args, Mapping):
            return _tool_result(ident, "arguments must be an object", is_error=True)
        entry = self._tools.get(tool_name)
        if entry is None:
            return _tool_result(ident, f"unknown tool: {tool_name}", is_error=True)
        if entry.handler is None:
            return _tool_result(ident, f"no handler registered for: {tool_name}", is_error=True)
        try:
            output = entry.handler(dict(args))
        except Exception as exc:  # noqa: BLE001  # MCP tool boundary returns JSON-RPC error text
            return _tool_result(ident, str(exc), is_error=True)
        text = (
            output
            if isinstance(output, str)
            else json.dumps(output, indent=2, ensure_ascii=False, default=str)
        )
        structured = (
            dict(output)
            if (entry.output_schema is not None and isinstance(output, Mapping))
            else None
        )
        return _tool_result(ident, text, is_error=False, structured_content=structured)


def _tool_result(
    ident: Any,
    text: str,
    *,
    is_error: bool,
    structured_content: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }
    if structured_content is not None:
        result["structuredContent"] = structured_content
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def build_mcp_server(
    parser: argparse.ArgumentParser,
    handlers: Mapping[str, ToolHandler],
    *,
    name: str,
    version: str,
    tool_descriptions: Mapping[str, str] | None = None,
    schemas_dir: Path | None = None,
    output_schemas: Mapping[str, Mapping[str, Any]] | None = None,
) -> McpServer:
    """Build an McpServer exposing only read/prepare commands marked mcp=True."""
    specs = collect_manifest(parser)
    _assert_no_forbidden_handlers(specs, handlers, name)
    descriptions = dict(tool_descriptions or {})
    tools: dict[str, _ToolEntry] = {}
    for spec in specs:
        if not spec.mcp:
            continue
        if spec.effect not in MCP_ALLOWED_EFFECTS:
            raise ValueError(
                f"command '{spec.path}' has effect '{spec.effect}' and cannot be exposed via MCP"
            )
        tname = _tool_name(name, spec.path)
        desc = descriptions.get(spec.path) or descriptions.get(tname) or spec.summary or spec.path
        schema = (
            dict(spec.schema) if spec.schema is not None else {"type": "object", "properties": {}}
        )
        out_schema = load_tool_output_schema(
            spec,
            schemas_dir=schemas_dir,
            output_schemas=output_schemas,
            tool_name=tname,
        )
        handler = _resolve_handler(handlers, spec.path, tname)
        tools[tname] = _ToolEntry(
            name=tname,
            description=desc,
            input_schema=schema,
            output_schema=out_schema,
            handler=handler,
        )
    return McpServer(name=name, version=version, tools=tools)


def serve_stdio(
    server: McpServer,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    """Serve MCP JSON-RPC 2.0 line-delimited messages over stdin/stdout."""
    src = stdin or sys.stdin
    dst = stdout or sys.stdout
    for line in src:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            message = json.loads(stripped)
        except ValueError:
            reply: dict[str, Any] | None = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "parse error"},
            }
        else:
            reply = server.handle(message) if isinstance(message, Mapping) else None
        if reply is not None:
            dst.write(json.dumps(reply, ensure_ascii=False) + "\n")
            dst.flush()
    return 0

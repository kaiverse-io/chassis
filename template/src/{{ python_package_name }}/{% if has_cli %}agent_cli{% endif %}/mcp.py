# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Pure-stdlib stdio JSON-RPC 2.0 MCP server restricted to read/prepare commands."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from .manifest import MCP_ALLOWED_EFFECTS, CommandSpec, collect_manifest
from .schemas import load_answer_schema, resolve_schema_path, validate_against_schema

PROTOCOL = "2025-06-18"
MAX_LINE_BYTES = 4 * 1024 * 1024

ToolHandler = Callable[[dict[str, Any]], Any]


@dataclass(frozen=True)
class _ToolEntry:
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    handler: ToolHandler | None


def _rpc_error(ident: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


def _is_valid_rpc_id(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, str | int):
        return True
    return isinstance(value, float) and math.isfinite(value)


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
    pfx = prefix.strip().replace(" ", "_").replace("-", "_")
    slug = spec_path.strip().replace(" ", "_").replace("-", "_")
    return f"{pfx}_{slug}" if pfx else slug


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

    def handle(self, message: Any) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 message; return None for valid notifications."""
        if not isinstance(message, Mapping):
            return _rpc_error(None, -32600, "invalid request: message must be a JSON object")
        has_id = "id" in message
        raw_id = message.get("id")
        if has_id and not _is_valid_rpc_id(raw_id):
            return _rpc_error(None, -32600, "invalid request: id must be a string or number")
        method = message.get("method")
        if message.get("jsonrpc") != "2.0" or not isinstance(method, str) or not method.strip():
            return _rpc_error(raw_id if has_id else None, -32600, "invalid request")
        if not has_id:
            return None
        if method == "initialize":
            return self._handle_initialize(raw_id, message.get("params"))
        if method == "ping":
            return {"jsonrpc": "2.0", "id": raw_id, "result": {}}
        if method == "tools/list":
            return self._handle_list(raw_id)
        if method == "tools/call":
            return self._handle_call(raw_id, message.get("params"))
        return _rpc_error(raw_id, -32601, f"method not found: {method}")

    def _handle_initialize(self, ident: Any, params: Any) -> dict[str, Any]:
        del params
        return {
            "jsonrpc": "2.0",
            "id": ident,
            "result": {
                "protocolVersion": PROTOCOL,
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

    def _validate_call_params(
        self, ident: Any, params: Any
    ) -> tuple[_ToolEntry, dict[str, Any]] | dict[str, Any]:
        if not isinstance(params, Mapping):
            return _rpc_error(ident, -32602, "params must be an object")
        raw_name = params.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            return _rpc_error(ident, -32602, "params.name must be a non-empty string")
        raw_args = params.get("arguments")
        args = {} if raw_args is None else raw_args
        if not isinstance(args, Mapping):
            return _rpc_error(ident, -32602, "arguments must be an object")
        entry = self._tools.get(raw_name)
        if entry is None:
            return _tool_result(ident, f"unknown tool: {raw_name}", is_error=True)
        if entry.handler is None:
            return _tool_result(ident, f"no handler registered for: {raw_name}", is_error=True)
        arg_dict = dict(args)
        if in_errors := validate_against_schema(arg_dict, entry.input_schema):
            return _rpc_error(ident, -32602, f"invalid arguments: {'; '.join(in_errors)}")
        return entry, arg_dict

    def _handle_call(self, ident: Any, params: Any) -> dict[str, Any]:
        validated = self._validate_call_params(ident, params)
        if isinstance(validated, dict):
            return validated
        entry, arg_dict = validated
        if entry.handler is None:
            return _tool_result(ident, f"no handler registered for: {entry.name}", is_error=True)
        try:
            output = entry.handler(arg_dict)
        except Exception as exc:  # noqa: BLE001 -- MCP tool boundary returns JSON-RPC error text
            return _tool_result(ident, str(exc), is_error=True)
        structured: dict[str, Any] | None = None
        if entry.output_schema is not None:
            normalized = json.loads(json.dumps(output, default=str))
            out_errors = validate_against_schema(normalized, entry.output_schema)
            if out_errors:
                return _tool_result(
                    ident,
                    f"tool output failed outputSchema: {'; '.join(out_errors)}",
                    is_error=True,
                )
            if isinstance(normalized, Mapping):
                structured = dict(normalized)
        text = (
            output
            if isinstance(output, str)
            else json.dumps(output, indent=2, ensure_ascii=False, default=str)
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
        if tname in tools:
            raise ValueError(
                f"duplicate MCP tool name {tname!r} generated for command {spec.path!r}"
            )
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


def _drain_oversized_line(src: TextIO, initial: str) -> None:
    cur = initial
    while not cur.endswith("\n"):
        cur = src.readline(65536)
        if not cur:
            break


def serve_stdio(
    server: McpServer,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    max_line_bytes: int = MAX_LINE_BYTES,
) -> int:
    """Serve MCP JSON-RPC 2.0 line-delimited messages over stdin/stdout."""
    if max_line_bytes <= 0:
        raise ValueError("max_line_bytes must be positive")
    src = stdin or sys.stdin
    dst = stdout or sys.stdout
    while True:
        line = src.readline(max_line_bytes + 2)
        if not line:
            break
        trimmed = line.rstrip("\r\n")
        if len(trimmed.encode("utf-8")) > max_line_bytes or (
            not line.endswith("\n") and len(line) > max_line_bytes
        ):
            _drain_oversized_line(src, line)
            reply: dict[str, Any] | None = _rpc_error(
                None, -32600, f"request exceeds {max_line_bytes} bytes"
            )
        else:
            stripped = trimmed.strip()
            if not stripped:
                continue
            try:
                message = json.loads(stripped)
            except ValueError:
                reply = _rpc_error(None, -32700, "parse error")
            else:
                reply = server.handle(message)
        if reply is not None:
            dst.write(json.dumps(reply, ensure_ascii=False, default=str) + "\n")
            dst.flush()
    return 0

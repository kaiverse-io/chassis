"""OpenTelemetry GenAI attribute names, span/metric/event builders, and MCP trace context.

Pinned to open-telemetry/semantic-conventions-genai v0.1.0 (published 2026-11-21).
- Merged upstream: PR #219 (gen_ai.conversation.id never synthesized), PR #220 / SEP-414
  (unprefixed traceparent/tracestate/baggage in MCP params._meta).
- Closed unmerged: PR #262 (gen_ai.run_guardrail.* / gen_ai.security.finding) -> guardrail
  events therefore use the explicit non-OTel namespace ``chassis.security.finding`` /
  ``chassis.guardrail.*`` until standardized upstream.
- Still open: #309 (causal span linking).

No OpenTelemetry dependency is imported here; pass returned dicts to your exporter/SDK.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

SEMCONV_VERSION = "semantic-conventions-genai v0.1.0 (Development)"

OPERATION_NAME = "gen_ai.operation.name"
PROVIDER_NAME = "gen_ai.provider.name"
REQUEST_MODEL = "gen_ai.request.model"
RESPONSE_MODEL = "gen_ai.response.model"
RESPONSE_ID = "gen_ai.response.id"
RESPONSE_FINISH_REASONS = "gen_ai.response.finish_reasons"
INPUT_TOKENS = "gen_ai.usage.input_tokens"
OUTPUT_TOKENS = "gen_ai.usage.output_tokens"
REASONING_OUTPUT_TOKENS = "gen_ai.usage.reasoning.output_tokens"
CACHE_READ_INPUT_TOKENS = "gen_ai.usage.cache_read.input_tokens"
CACHE_WRITE_INPUT_TOKENS = "gen_ai.usage.cache_write.input_tokens"
CONVERSATION_ID = "gen_ai.conversation.id"
ERROR_TYPE = "error.type"
ERROR_TYPE_OTHER = "_OTHER"

AGENT_ID = "gen_ai.agent.id"
AGENT_NAME = "gen_ai.agent.name"
AGENT_DESCRIPTION = "gen_ai.agent.description"
AGENT_VERSION = "gen_ai.agent.version"
TOOL_NAME = "gen_ai.tool.name"
TOOL_CALL_ID = "gen_ai.tool.call.id"
TOOL_TYPE = "gen_ai.tool.type"
TOOL_DESCRIPTION = "gen_ai.tool.description"
SKILL_NAME = "gen_ai.skill.name"
SKILL_RESOURCE_NAME = "gen_ai.skill.resource.name"
TRANSFER_MODE = "gen_ai.transfer.mode"
TRANSFER_TARGET_NAME = "gen_ai.transfer.target.name"

SPAN_CLIENT_INFERENCE = "gen_ai.client.inference"
SPAN_CLIENT_INVOKE_AGENT = "gen_ai.client.invoke_agent"
SPAN_INVOKE_AGENT_INTERNAL = "gen_ai.invoke_agent.internal"
SPAN_EXECUTE_TOOL = "gen_ai.execute_tool"
SPAN_PLAN_INTERNAL = "gen_ai.plan.internal"

METRIC_INVOKE_AGENT_DURATION = "gen_ai.invoke_agent.duration"
METRIC_INVOKE_AGENT_INFERENCE_CALLS = "gen_ai.invoke_agent.inference_calls"
METRIC_INVOKE_AGENT_TOOL_CALLS = "gen_ai.invoke_agent.tool_calls"
METRIC_EXECUTE_TOOL_DURATION = "gen_ai.execute_tool.duration"
METRIC_CLIENT_INFERENCE_DURATION = "gen_ai.client.inference.duration"
METRIC_CLIENT_INVOKE_AGENT_DURATION = "gen_ai.client.invoke_agent.duration"

EVALUATION_RESULT_EVENT = "gen_ai.evaluation.result"
EVAL_NAME = "gen_ai.evaluation.name"
EVAL_SCORE_VALUE = "gen_ai.evaluation.score.value"
EVAL_SCORE_LABEL = "gen_ai.evaluation.score.label"
EVAL_EXPLANATION = "gen_ai.evaluation.explanation"

# Explicit non-OTel namespace because upstream PR #262 was closed without merge.
GUARDRAIL_FINDING_EVENT = "chassis.security.finding"
GUARDRAIL_NAME = "chassis.guardrail.name"
GUARDRAIL_OUTCOME = "chassis.guardrail.outcome"
GUARDRAIL_CATEGORY = "chassis.guardrail.category"
GUARDRAIL_SEVERITY = "chassis.guardrail.severity"

SERVICE_VERSION = "service.version"
VCS_REVISION = "vcs.revision"
VCS_DIRTY = "vcs.dirty"
CONTAINER_IMAGE_ID = "container.image.id"
DEPLOYMENT_REVISION = "deployment.revision"
AGENT_DEFINITION_SHA256 = "agent.definition_sha256"
AGENT_TOOLS_SHA256 = "agent.tools_sha256"
AGENT_POLICY_SHA256 = "agent.policy_sha256"

_TRACEPARENT_RE = re.compile(r"^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")
ToolSubtype = Literal["load_skill", "read_skill_resource", "command", "transfer"]
SpanKind = Literal["CLIENT", "INTERNAL"]


@dataclass(frozen=True)
class SpanSpec:
    """Typed span blueprint emitted without importing an OpenTelemetry SDK."""

    name: str
    kind: SpanKind
    attributes: dict[str, str | int | float | bool | list[str]]


def _validate_conversation_id(conversation_id: str | None) -> str | None:
    if conversation_id is None:
        return None
    if not conversation_id.strip():
        raise ValueError("gen_ai.conversation.id must be non-empty when provided (PR #219)")
    return conversation_id


def _set_if(
    attrs: dict[str, str | int | float | bool | list[str]],
    key: str,
    val: str | int | float | bool | list[str] | None,
) -> None:
    if val is not None:
        attrs[key] = val


def _apply_error(
    attrs: dict[str, str | int | float | bool | list[str]],
    *,
    error_type: str | None,
    failed: bool,
) -> None:
    if error_type is not None:
        attrs[ERROR_TYPE] = error_type.strip() or ERROR_TYPE_OTHER
    elif failed:
        attrs[ERROR_TYPE] = ERROR_TYPE_OTHER


def usage_attributes(
    *,
    operation: str,
    provider: str,
    request_model: str,
    input_tokens: int,
    output_tokens: int,
    reasoning_tokens: int | None = None,
    response_model: str | None = None,
    cache_read_tokens: int | None = None,
    cache_write_tokens: int | None = None,
) -> dict[str, str | int]:
    """Attributes for one model call. Record dollar cost outside ``gen_ai.*``."""
    attrs: dict[str, str | int] = {
        OPERATION_NAME: operation,
        PROVIDER_NAME: provider,
        REQUEST_MODEL: request_model,
        INPUT_TOKENS: input_tokens,
        OUTPUT_TOKENS: output_tokens,
    }
    if reasoning_tokens is not None:
        attrs[REASONING_OUTPUT_TOKENS] = reasoning_tokens
    if response_model is not None:
        attrs[RESPONSE_MODEL] = response_model
    if cache_read_tokens is not None:
        attrs[CACHE_READ_INPUT_TOKENS] = cache_read_tokens
    if cache_write_tokens is not None:
        attrs[CACHE_WRITE_INPUT_TOKENS] = cache_write_tokens
    return attrs


def provenance_attributes(
    *,
    service_version: str,
    vcs_revision: str,
    vcs_dirty: bool = False,
    container_image_id: str | None = None,
    deployment_revision: str | None = None,
    definition_sha256: str | None = None,
    tools_sha256: str | None = None,
    policy_sha256: str | None = None,
) -> dict[str, str | bool]:
    """Build-time, container, and agent-state provenance attributes."""
    attrs: dict[str, str | bool] = {
        SERVICE_VERSION: service_version,
        VCS_REVISION: vcs_revision,
        VCS_DIRTY: vcs_dirty,
    }
    for key, val in (
        (CONTAINER_IMAGE_ID, container_image_id),
        (DEPLOYMENT_REVISION, deployment_revision),
        (AGENT_DEFINITION_SHA256, definition_sha256),
        (AGENT_TOOLS_SHA256, tools_sha256),
        (AGENT_POLICY_SHA256, policy_sha256),
    ):
        if val is not None:
            attrs[key] = val
    return attrs


def client_inference_span(
    *,
    provider: str,
    request_model: str,
    operation: str = "chat",
    response_id: str | None = None,
    response_model: str | None = None,
    finish_reasons: Sequence[str] | None = None,
    conversation_id: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    error_type: str | None = None,
    failed: bool = False,
) -> SpanSpec:
    """Build a ``gen_ai.client.inference`` (CLIENT) span specification."""
    attrs: dict[str, str | int | float | bool | list[str]] = {
        OPERATION_NAME: operation,
        PROVIDER_NAME: provider,
        REQUEST_MODEL: request_model,
    }
    _set_if(attrs, RESPONSE_ID, response_id)
    _set_if(attrs, RESPONSE_MODEL, response_model)
    _set_if(attrs, CONVERSATION_ID, _validate_conversation_id(conversation_id))
    _set_if(attrs, INPUT_TOKENS, input_tokens)
    _set_if(attrs, OUTPUT_TOKENS, output_tokens)
    if finish_reasons is not None:
        attrs[RESPONSE_FINISH_REASONS] = list(finish_reasons)
    _apply_error(attrs, error_type=error_type, failed=failed)
    return SpanSpec(name=SPAN_CLIENT_INFERENCE, kind="CLIENT", attributes=attrs)


def invoke_agent_span(
    *,
    agent_name: str,
    agent_id: str | None = None,
    agent_version: str | None = None,
    agent_description: str | None = None,
    conversation_id: str | None = None,
    internal: bool = True,
    error_type: str | None = None,
    failed: bool = False,
) -> SpanSpec:
    """Build ``gen_ai.invoke_agent.internal`` (INTERNAL) or ``gen_ai.client.invoke_agent``."""
    attrs: dict[str, str | int | float | bool | list[str]] = {
        OPERATION_NAME: "invoke_agent",
        AGENT_NAME: agent_name,
    }
    _set_if(attrs, AGENT_ID, agent_id)
    _set_if(attrs, AGENT_VERSION, agent_version)
    _set_if(attrs, AGENT_DESCRIPTION, agent_description)
    _set_if(attrs, CONVERSATION_ID, _validate_conversation_id(conversation_id))
    _apply_error(attrs, error_type=error_type, failed=failed)
    span_name = SPAN_INVOKE_AGENT_INTERNAL if internal else SPAN_CLIENT_INVOKE_AGENT
    span_kind: SpanKind = "INTERNAL" if internal else "CLIENT"
    return SpanSpec(name=span_name, kind=span_kind, attributes=attrs)


def execute_tool_span(
    *,
    tool_name: str,
    call_id: str | None = None,
    tool_type: str | None = None,
    description: str | None = None,
    subtype: ToolSubtype | None = None,
    skill_name: str | None = None,
    skill_resource_name: str | None = None,
    transfer_target: str | None = None,
    transfer_mode: str | None = None,
    conversation_id: str | None = None,
    error_type: str | None = None,
    failed: bool = False,
) -> SpanSpec:
    """Build ``gen_ai.execute_tool`` or ``gen_ai.execute_tool.<subtype>`` (INTERNAL)."""
    attrs: dict[str, str | int | float | bool | list[str]] = {
        OPERATION_NAME: "execute_tool",
        TOOL_NAME: tool_name,
    }
    _set_if(attrs, TOOL_CALL_ID, call_id)
    _set_if(attrs, TOOL_TYPE, tool_type)
    _set_if(attrs, TOOL_DESCRIPTION, description)
    _set_if(attrs, SKILL_NAME, skill_name)
    _set_if(attrs, SKILL_RESOURCE_NAME, skill_resource_name)
    _set_if(attrs, TRANSFER_TARGET_NAME, transfer_target)
    _set_if(attrs, TRANSFER_MODE, transfer_mode)
    _set_if(attrs, CONVERSATION_ID, _validate_conversation_id(conversation_id))
    _apply_error(attrs, error_type=error_type, failed=failed)
    span_name = f"{SPAN_EXECUTE_TOOL}.{subtype}" if subtype else SPAN_EXECUTE_TOOL
    return SpanSpec(name=span_name, kind="INTERNAL", attributes=attrs)


def plan_span(
    *,
    agent_name: str,
    conversation_id: str | None = None,
    error_type: str | None = None,
    failed: bool = False,
) -> SpanSpec:
    """Build ``gen_ai.plan.internal`` (INTERNAL) span specification."""
    attrs: dict[str, str | int | float | bool | list[str]] = {
        OPERATION_NAME: "plan",
        AGENT_NAME: agent_name,
    }
    _set_if(attrs, CONVERSATION_ID, _validate_conversation_id(conversation_id))
    _apply_error(attrs, error_type=error_type, failed=failed)
    return SpanSpec(name=SPAN_PLAN_INTERNAL, kind="INTERNAL", attributes=attrs)


def validate_traceparent(value: str) -> bool:
    """Validate W3C Trace Context ``traceparent`` header strictly."""
    val_obj: object = value
    if not isinstance(val_obj, str):
        return False
    match = _TRACEPARENT_RE.match(val_obj)
    if not match:
        return False
    version, trace_id, parent_id, _flags = match.groups()
    if version == "ff":
        return False
    return trace_id != "0" * 32 and parent_id != "0" * 16


def inject_mcp_trace_context(
    params: Mapping[str, Any],
    *,
    traceparent: str,
    tracestate: str | None = None,
    baggage: str | None = None,
) -> dict[str, Any]:
    """Return a copy of MCP ``params`` with W3C context in ``params._meta`` (SEP-414)."""
    if not validate_traceparent(traceparent):
        raise ValueError(f"invalid W3C traceparent: {traceparent!r}")
    out = dict(params)
    existing_meta = out.get("_meta")
    meta: dict[str, Any] = dict(existing_meta) if isinstance(existing_meta, Mapping) else {}
    meta["traceparent"] = traceparent
    if tracestate and tracestate.strip():
        meta["tracestate"] = tracestate.strip()
    if baggage and baggage.strip():
        meta["baggage"] = baggage.strip()
    out["_meta"] = meta
    return out


def extract_mcp_trace_context(params: Mapping[str, Any]) -> dict[str, str]:
    """Extract validated W3C context from MCP ``params._meta`` (fail-closed -> ``{}``)."""
    meta = params.get("_meta")
    if not isinstance(meta, Mapping):
        return {}
    raw_tp = meta.get("traceparent")
    if not isinstance(raw_tp, str) or not validate_traceparent(raw_tp):
        return {}
    ctx: dict[str, str] = {"traceparent": raw_tp}
    for key in ("tracestate", "baggage"):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            ctx[key] = val.strip()
    return ctx


def metric_record(
    name: str,
    value: int | float,
    unit: str,
    attributes: Mapping[str, str | int | float | bool] | None = None,
) -> dict[str, Any]:
    """Build a serializable metric sample record using OTel GenAI v0.1.0 names and units."""
    return {
        "name": name,
        "value": value,
        "unit": unit,
        "attributes": dict(attributes or {}),
    }


def evaluation_result_event(
    *,
    name: str,
    score_value: float,
    score_label: str,
    explanation: str | None = None,
    response_id: str | None = None,
    definition_sha256: str | None = None,
) -> dict[str, Any]:
    """Build a ``gen_ai.evaluation.result`` event payload."""
    attrs: dict[str, str | float] = {
        EVAL_NAME: name,
        EVAL_SCORE_VALUE: score_value,
        EVAL_SCORE_LABEL: score_label,
    }
    if explanation is not None:
        attrs[EVAL_EXPLANATION] = explanation
    if response_id is not None:
        attrs[RESPONSE_ID] = response_id
    if definition_sha256 is not None:
        attrs[AGENT_DEFINITION_SHA256] = definition_sha256
    return {"name": EVALUATION_RESULT_EVENT, "attributes": attrs}


def guardrail_finding_event(
    *,
    guardrail_name: str,
    outcome: Literal["allow", "block", "warn"],
    category: str,
    severity: Literal["low", "medium", "high", "critical"],
    explanation: str | None = None,
    definition_sha256: str | None = None,
) -> dict[str, Any]:
    """Build a ``chassis.security.finding`` event (non-OTel namespace; PR #262 unmerged)."""
    attrs: dict[str, str] = {
        GUARDRAIL_NAME: guardrail_name,
        GUARDRAIL_OUTCOME: outcome,
        GUARDRAIL_CATEGORY: category,
        GUARDRAIL_SEVERITY: severity,
    }
    if explanation is not None:
        attrs["chassis.guardrail.explanation"] = explanation
    if definition_sha256 is not None:
        attrs[AGENT_DEFINITION_SHA256] = definition_sha256
    return {"name": GUARDRAIL_FINDING_EVENT, "attributes": attrs}

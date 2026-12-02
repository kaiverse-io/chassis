"""OpenTelemetry GenAI attribute names for runtime traces and cost.

Pinned to open-telemetry/semantic-conventions-genai v0.1.0. Every GenAI attribute is still at
*Development* stability upstream, so names can change: bump ``SEMCONV_VERSION`` only after
re-reading the upstream registry, and keep this module the one place that spells them. No
OpenTelemetry dependency is imported here; pass the returned dict to ``span.set_attributes``.
"""

from __future__ import annotations

SEMCONV_VERSION = "semantic-conventions-genai v0.1.0 (Development)"

OPERATION_NAME = "gen_ai.operation.name"
PROVIDER_NAME = "gen_ai.provider.name"
REQUEST_MODEL = "gen_ai.request.model"
RESPONSE_MODEL = "gen_ai.response.model"
INPUT_TOKENS = "gen_ai.usage.input_tokens"
OUTPUT_TOKENS = "gen_ai.usage.output_tokens"
REASONING_OUTPUT_TOKENS = "gen_ai.usage.reasoning.output_tokens"


def usage_attributes(
    *,
    operation: str,
    provider: str,
    request_model: str,
    input_tokens: int,
    output_tokens: int,
    reasoning_tokens: int | None = None,
    response_model: str | None = None,
) -> dict[str, str | int]:
    """Attributes for one model call. Dollar cost has no stable convention: record it from
    these token counts and your price table, as a project attribute, not a ``gen_ai.*`` one."""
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
    return attrs

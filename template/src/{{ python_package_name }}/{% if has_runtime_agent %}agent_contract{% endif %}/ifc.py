"""CaMeL/FIDES-style Information-Flow Control (IFC) taint labels and tool-call guards."""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .ifc_types import (
    _INTEGRITY_GATED_EFFECTS,
    _STATE_KEYS,
    ConfidentialityLevel,
    IFCViolation,
    InformationFlowError,
    TaintedValue,
    TaintMetadata,
    ToolEffect,
    ToolSpec,
    TrustLabel,
    _validate_tool_params,
    hash_tool_args,
    validate_egress_url,
)

__all__ = [
    "ConfidentialityLevel",
    "IFCViolation",
    "InformationFlowError",
    "PolicyClearance",
    "TaintContext",
    "TaintMetadata",
    "TaintedValue",
    "ToolEffect",
    "ToolSpec",
    "TrustLabel",
    "hash_tool_args",
    "mint_clearance",
    "validate_egress_url",
]

_SIGNED_KEYS: frozenset[str] = _STATE_KEYS | {"context_id", "sig"}


@dataclass(frozen=True)
class PolicyClearance:
    """Scoped, bounded-use operator/policy clearance allowing a specific tainted tool call."""

    tool_name: str
    approved_by: str
    reason: str
    allow_integrity_override: bool = True
    allow_confidentiality_override: bool = False
    args_sha256: str | None = None
    context_id: str | None = None
    max_uses: int = 1
    _used_count: int = field(default=0, init=False, repr=False, compare=False)
    _lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if not self.tool_name.strip() or not self.approved_by.strip() or not self.reason.strip():
            raise ValueError("tool_name, approved_by, and reason must be non-empty")
        for flag_name in ("allow_integrity_override", "allow_confidentiality_override"):
            if not isinstance(getattr(self, flag_name), bool):
                raise ValueError(f"{flag_name} must be a bool")
        sha_obj: object = self.args_sha256
        if sha_obj is not None and (not isinstance(sha_obj, str) or not sha_obj.strip()):
            raise ValueError("args_sha256 must be a non-empty digest string when provided")
        ctx_obj: object = self.context_id
        if ctx_obj is not None and (not isinstance(ctx_obj, str) or not ctx_obj.strip()):
            raise ValueError("context_id must be a non-empty string when provided")
        uses_obj: object = self.max_uses
        if isinstance(uses_obj, bool) or not isinstance(uses_obj, int) or uses_obj < 1:
            raise ValueError("max_uses must be an integer >= 1")

    @property
    def remaining_uses(self) -> int:
        """Return remaining permitted invocations before this clearance is exhausted."""
        with self._lock:
            return max(0, self.max_uses - self._used_count)

    @property
    def consumed(self) -> bool:
        """Return True once all permitted uses of this clearance have been spent."""
        with self._lock:
            return self._used_count >= self.max_uses

    def _verify_and_consume(
        self,
        tool_name: str,
        args: Mapping[str, Any] | None,
        *,
        context_id: str | None = None,
        need_integrity: bool = False,
        need_confidentiality: bool = False,
    ) -> None:
        with self._lock:
            if self.tool_name != tool_name:
                raise InformationFlowError(
                    tool_name, f"clearance is scoped to {self.tool_name!r}, not {tool_name!r}"
                )
            if self.context_id is not None and self.context_id != context_id:
                raise InformationFlowError(
                    tool_name, "clearance context_id does not match current TaintContext"
                )
            if self._used_count >= self.max_uses:
                raise InformationFlowError(tool_name, "clearance has already been consumed")
            if self.args_sha256 is not None:
                if args is None:
                    raise InformationFlowError(
                        tool_name, "argument-bound clearance requires tool args"
                    )
                if hash_tool_args(args) != self.args_sha256:
                    raise InformationFlowError(
                        tool_name, "tool args do not match argument-bound clearance"
                    )
            if need_integrity and not self.allow_integrity_override:
                raise InformationFlowError(
                    tool_name, "clearance does not permit integrity override"
                )
            if need_confidentiality and not self.allow_confidentiality_override:
                raise InformationFlowError(
                    tool_name, "clearance does not permit confidentiality override"
                )
            object.__setattr__(self, "_used_count", self._used_count + 1)


def mint_clearance(
    tool_name: str,
    approved_by: str,
    reason: str,
    *,
    args: Mapping[str, Any] | None = None,
    allow_integrity_override: bool = True,
    allow_confidentiality_override: bool = False,
    context_id: str | None = None,
    max_uses: int = 1,
) -> PolicyClearance:
    """Mint a tool- and optionally argument/context-bound clearance with bounded uses."""
    digest = hash_tool_args(args) if args is not None else None
    return PolicyClearance(
        tool_name=tool_name,
        approved_by=approved_by,
        reason=reason,
        allow_integrity_override=allow_integrity_override,
        allow_confidentiality_override=allow_confidentiality_override,
        args_sha256=digest,
        context_id=context_id,
        max_uses=max_uses,
    )


def _sign_state(payload: Mapping[str, Any], hmac_key: bytes) -> str:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hmac.new(hmac_key, blob.encode("utf-8"), hashlib.sha256).hexdigest()


class TaintContext:
    """Monotonic session taint tracker enforcing IFC gates before tool calls."""

    def __init__(
        self, initial: TaintMetadata | None = None, *, context_id: str | None = None
    ) -> None:
        if initial is not None and not isinstance(initial, TaintMetadata):
            raise TypeError("initial must be a TaintMetadata instance or None")
        self._meta = initial or TaintMetadata(
            trust=TrustLabel.TRUSTED_OPERATOR,
            confidentiality=ConfidentialityLevel.PUBLIC,
        )
        self._context_id = (
            context_id.strip()
            if isinstance(context_id, str) and context_id.strip()
            else uuid.uuid4().hex
        )

    @property
    def context_id(self) -> str:
        """Stable identifier binding minted PolicyClearances to this session."""
        return self._context_id

    @property
    def meta(self) -> TaintMetadata:
        """Return the current accumulated session taint metadata."""
        return self._meta

    @property
    def trust(self) -> TrustLabel:
        """Return the current session trust/integrity label."""
        return self._meta.trust

    @property
    def confidentiality(self) -> ConfidentialityLevel:
        """Return the current session confidentiality level."""
        return self._meta.confidentiality

    @property
    def sources(self) -> tuple[str, ...]:
        """Return ordered provenance sources accumulated in this session."""
        return self._meta.sources

    def observe(self, incoming: TaintMetadata) -> TaintMetadata:
        """Fold observed data's taint into the context monotonically."""
        self._meta = self._meta.join(incoming)
        return self._meta

    def to_dict(self, *, hmac_key: bytes | None = None) -> dict[str, Any]:
        """Serialize session taint state (optionally HMAC-SHA256 signed when hmac_key is given)."""
        state = self._meta.to_dict()
        if hmac_key is not None:
            signed_body = {**state, "context_id": self._context_id}
            return {**signed_body, "sig": _sign_state(signed_body, hmac_key)}
        return state

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], *, hmac_key: bytes | None = None) -> TaintContext:
        """Restore session taint state from a checkpoint dict (fails closed on tamper)."""
        if hmac_key is not None:
            raw_obj: object = raw
            if not isinstance(raw_obj, Mapping) or set(raw_obj.keys()) != _SIGNED_KEYS:
                raise ValueError("signed taint state must contain exact signed schema keys")
            sig = raw.get("sig")
            ctx_id = raw.get("context_id")
            if not isinstance(sig, str) or not isinstance(ctx_id, str) or not ctx_id.strip():
                raise ValueError("signed taint state missing valid sig or context_id")
            body = {k: raw[k] for k in (*_STATE_KEYS, "context_id")}
            if not hmac.compare_digest(sig, _sign_state(body, hmac_key)):
                raise ValueError("signed taint state HMAC verification failed")
            return cls(
                initial=TaintMetadata.from_dict({k: raw[k] for k in _STATE_KEYS}),
                context_id=ctx_id,
            )
        return cls(initial=TaintMetadata.from_dict(raw))

    def mint_clearance(
        self,
        tool_name: str,
        approved_by: str,
        reason: str,
        *,
        args: Mapping[str, Any] | None = None,
        allow_integrity_override: bool = True,
        allow_confidentiality_override: bool = False,
        max_uses: int = 1,
    ) -> PolicyClearance:
        """Mint a scoped PolicyClearance bound to this context, tool_name, and optional args."""
        return mint_clearance(
            tool_name,
            approved_by,
            reason,
            args=args,
            allow_integrity_override=allow_integrity_override,
            allow_confidentiality_override=allow_confidentiality_override,
            context_id=self._context_id,
            max_uses=max_uses,
        )

    def check_spec(
        self,
        spec: ToolSpec,
        *,
        arg_metas: Sequence[TaintMetadata] = (),
        args: Mapping[str, Any] | None = None,
        clearance: PolicyClearance | None = None,
    ) -> None:
        """Enforce a ToolSpec against current session and argument taint."""
        self.check_tool_call(
            spec.name,
            effect=spec.effect,
            arg_metas=arg_metas,
            args=args,
            max_confidentiality=spec.max_confidentiality,
            allow_untrusted_local=spec.allow_untrusted_local,
            egress=spec.egress,
            arg_validator=spec.arg_validator,
            clearance=clearance,
        )

    def check_tool_call(
        self,
        tool_name: str,
        *,
        effect: ToolEffect,
        arg_metas: Sequence[TaintMetadata] = (),
        args: Mapping[str, Any] | None = None,
        max_confidentiality: ConfidentialityLevel = ConfidentialityLevel.INTERNAL,
        allow_untrusted_local: bool = False,
        egress: bool = False,
        arg_validator: Callable[[Mapping[str, Any]], None] | None = None,
        clearance: PolicyClearance | None = None,
    ) -> None:
        """Fail closed when tainted context or args violate tool integrity or confidentiality."""
        _validate_tool_params(tool_name, effect, max_confidentiality, allow_untrusted_local)
        effective = self._meta
        for arg_meta in arg_metas:
            effective = effective.join(arg_meta)

        if arg_validator is not None and args is not None:
            arg_validator(args)

        integrity_gated = (effect in _INTEGRITY_GATED_EFFECTS) or egress
        local_opted_in = (
            effect == ToolEffect.LOCAL_MUTATION and allow_untrusted_local and not egress
        )
        need_integrity = (
            integrity_gated
            and effective.trust == TrustLabel.UNTRUSTED_EXTERNAL
            and not local_opted_in
        )
        need_conf = effective.confidentiality > max_confidentiality

        if clearance is not None:
            if not isinstance(clearance, PolicyClearance):
                raise TypeError("clearance must be a PolicyClearance instance")
            clearance._verify_and_consume(
                tool_name,
                args,
                context_id=self._context_id,
                need_integrity=need_integrity,
                need_confidentiality=need_conf,
            )
            return

        if need_integrity:
            raise InformationFlowError(
                tool_name,
                f"cannot run {effect.value} under {effective.trust.value} taint without clearance",
            )
        if need_conf:
            raise InformationFlowError(
                tool_name,
                f"data confidentiality {effective.confidentiality.name} exceeds "
                f"tool max_confidentiality {max_confidentiality.name}",
            )

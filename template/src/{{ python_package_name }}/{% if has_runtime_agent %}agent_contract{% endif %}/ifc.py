"""CaMeL/FIDES-style Information-Flow Control (IFC) taint labels and tool-call guards."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import Any


class TrustLabel(StrEnum):
    """Integrity/provenance lattice ordered from lowest to highest trust."""

    UNTRUSTED_EXTERNAL = "untrusted_external"
    TRUSTED_INTERNAL = "trusted_internal"
    TRUSTED_OPERATOR = "trusted_operator"


class ConfidentialityLevel(IntEnum):
    """Confidentiality lattice ordered from lowest to highest sensitivity."""

    PUBLIC = 0
    INTERNAL = 1
    CONFIDENTIAL = 2
    SECRET = 3


class ToolEffect(StrEnum):
    """Side-effect class of a runtime tool call."""

    READ_ONLY = "read_only"
    LOCAL_MUTATION = "local_mutation"
    EXTERNAL_MUTATION = "external_mutation"
    EXFILTRATION = "exfiltration"


_TRUST_RANK: dict[TrustLabel, int] = {
    TrustLabel.UNTRUSTED_EXTERNAL: 0,
    TrustLabel.TRUSTED_INTERNAL: 1,
    TrustLabel.TRUSTED_OPERATOR: 2,
}
_TRUST_BY_VALUE: dict[str, TrustLabel] = {member.value: member for member in TrustLabel}
_CONF_BY_NAME: dict[str, ConfidentialityLevel] = dict(ConfidentialityLevel.__members__)
_INTEGRITY_GATED_EFFECTS: frozenset[ToolEffect] = frozenset(
    {ToolEffect.LOCAL_MUTATION, ToolEffect.EXTERNAL_MUTATION, ToolEffect.EXFILTRATION}
)
_STATE_KEYS: frozenset[str] = frozenset({"trust", "confidentiality", "sources"})


class InformationFlowError(RuntimeError):
    """Raised when a tool call violates IFC integrity or confidentiality policy."""

    def __init__(self, tool_name: str, reason: str) -> None:
        super().__init__(f"IFC policy blocked {tool_name!r}: {reason}")
        self.tool_name = tool_name
        self.reason = reason


IFCViolation = InformationFlowError


def _canonicalize_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        if not all(isinstance(k, str) for k in value):
            raise ValueError("tool argument mapping keys must be strings")
        return {k: _canonicalize_json(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_canonicalize_json(item) for item in value]
    return value


def hash_tool_args(args: Mapping[str, Any]) -> str:
    """Return canonical SHA-256 hex digest over JSON-serializable tool arguments."""
    if not isinstance(args, Mapping):
        raise TypeError("args must be a mapping")
    blob = json.dumps(
        _canonicalize_json(args),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _parse_sources(raw_sources: Any) -> tuple[str, ...]:
    if not isinstance(raw_sources, list | tuple):
        raise ValueError("sources must be a list or tuple of non-empty strings")
    for src in raw_sources:
        if not isinstance(src, str) or not src.strip():
            raise ValueError("sources must contain only non-empty strings")
    return tuple(dict.fromkeys(raw_sources))


@dataclass(frozen=True)
class TaintMetadata:
    """Immutable IFC security label attached to data or an agent context."""

    trust: TrustLabel
    confidentiality: ConfidentialityLevel
    sources: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        trust_obj: object = self.trust
        conf_obj: object = self.confidentiality
        srcs_obj: object = self.sources
        if not isinstance(trust_obj, TrustLabel):
            raise ValueError(f"invalid trust label: {trust_obj!r}")
        if isinstance(conf_obj, bool) or not isinstance(conf_obj, ConfidentialityLevel):
            raise ValueError(f"invalid confidentiality level: {conf_obj!r}")
        if not isinstance(srcs_obj, tuple) or any(
            not isinstance(src, str) or not src.strip() for src in srcs_obj
        ):
            raise ValueError("sources must be a tuple of non-empty strings")

    def join(self, other: TaintMetadata) -> TaintMetadata:
        """Return least-upper-bound label (lowest trust, highest confidentiality)."""
        if not isinstance(other, TaintMetadata):
            raise TypeError("other must be a TaintMetadata instance")
        trust = self.trust if _TRUST_RANK[self.trust] <= _TRUST_RANK[other.trust] else other.trust
        conf = max(self.confidentiality, other.confidentiality)
        merged_sources = tuple(dict.fromkeys([*self.sources, *other.sources]))
        return TaintMetadata(trust=trust, confidentiality=conf, sources=merged_sources)

    def to_dict(self) -> dict[str, Any]:
        """Serialize label into a strict JSON-compatible dictionary."""
        return {
            "trust": self.trust.value,
            "confidentiality": self.confidentiality.name,
            "sources": list(self.sources),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TaintMetadata:
        """Deserialize and strictly validate a taint dictionary (fail closed)."""
        raw_obj: object = raw
        if not isinstance(raw_obj, Mapping) or set(raw_obj.keys()) != _STATE_KEYS:
            raise ValueError("taint state must contain exactly trust, confidentiality, sources")
        raw_trust = raw["trust"]
        raw_conf = raw["confidentiality"]
        if not isinstance(raw_trust, str) or raw_trust not in _TRUST_BY_VALUE:
            raise ValueError(f"invalid trust value: {raw_trust!r}")
        if not isinstance(raw_conf, str) or raw_conf not in _CONF_BY_NAME:
            raise ValueError(f"invalid confidentiality value: {raw_conf!r}")
        return cls(
            trust=_TRUST_BY_VALUE[raw_trust],
            confidentiality=_CONF_BY_NAME[raw_conf],
            sources=_parse_sources(raw["sources"]),
        )


@dataclass(frozen=True)
class TaintedValue[T]:
    """Data value paired with its IFC taint metadata."""

    value: T
    meta: TaintMetadata

    def __post_init__(self) -> None:
        if not isinstance(self.meta, TaintMetadata):
            raise TypeError("meta must be a TaintMetadata instance")

    def map[U](self, fn: Callable[[T], U]) -> TaintedValue[U]:
        """Transform the wrapped value while preserving its taint metadata."""
        return TaintedValue(value=fn(self.value), meta=self.meta)

    @staticmethod
    def combine[A, B, C](
        left: TaintedValue[A],
        right: TaintedValue[B],
        fn: Callable[[A, B], C],
    ) -> TaintedValue[C]:
        """Combine two tainted values under the lattice join of their labels."""
        return TaintedValue(value=fn(left.value, right.value), meta=left.meta.join(right.meta))


@dataclass(frozen=True)
class ToolSpec:
    """Static IFC policy declaration for a registered runtime tool."""

    name: str
    effect: ToolEffect
    max_confidentiality: ConfidentialityLevel = ConfidentialityLevel.INTERNAL
    allow_untrusted_local: bool = False

    def __post_init__(self) -> None:
        _validate_tool_params(
            self.name, self.effect, self.max_confidentiality, self.allow_untrusted_local
        )
        if self.allow_untrusted_local and self.effect != ToolEffect.LOCAL_MUTATION:
            raise ValueError("allow_untrusted_local is only valid for LOCAL_MUTATION tools")


@dataclass(frozen=True)
class PolicyClearance:
    """Scoped, bounded-use operator/policy clearance allowing a specific tainted tool call."""

    tool_name: str
    approved_by: str
    reason: str
    allow_confidentiality_override: bool = False
    args_sha256: str | None = None
    max_uses: int = 1
    _used_count: int = field(default=0, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.tool_name.strip() or not self.approved_by.strip() or not self.reason.strip():
            raise ValueError("tool_name, approved_by, and reason must be non-empty")
        override_obj: object = self.allow_confidentiality_override
        if not isinstance(override_obj, bool):
            raise ValueError("allow_confidentiality_override must be a bool")
        sha_obj: object = self.args_sha256
        if sha_obj is not None and (not isinstance(sha_obj, str) or not sha_obj.strip()):
            raise ValueError("args_sha256 must be a non-empty digest string when provided")
        uses_obj: object = self.max_uses
        if isinstance(uses_obj, bool) or not isinstance(uses_obj, int) or uses_obj < 1:
            raise ValueError("max_uses must be an integer >= 1")

    @property
    def remaining_uses(self) -> int:
        """Return remaining permitted invocations before this clearance is exhausted."""
        return max(0, self.max_uses - self._used_count)

    @property
    def consumed(self) -> bool:
        """Return True once all permitted uses of this clearance have been spent."""
        return self._used_count >= self.max_uses

    def _verify(self, tool_name: str, args: Mapping[str, Any] | None) -> None:
        if self.tool_name != tool_name:
            raise InformationFlowError(
                tool_name, f"clearance is scoped to {self.tool_name!r}, not {tool_name!r}"
            )
        if self.consumed:
            raise InformationFlowError(tool_name, "clearance has already been consumed")
        if self.args_sha256 is not None:
            if args is None:
                raise InformationFlowError(tool_name, "argument-bound clearance requires tool args")
            if hash_tool_args(args) != self.args_sha256:
                raise InformationFlowError(
                    tool_name, "tool args do not match argument-bound clearance"
                )

    def _consume(self) -> None:
        if self.consumed:
            raise InformationFlowError(self.tool_name, "clearance has already been consumed")
        object.__setattr__(self, "_used_count", self._used_count + 1)


def mint_clearance(
    tool_name: str,
    approved_by: str,
    reason: str,
    *,
    args: Mapping[str, Any] | None = None,
    allow_confidentiality_override: bool = False,
    max_uses: int = 1,
) -> PolicyClearance:
    """Mint a tool- and optionally argument-bound clearance with bounded uses."""
    digest = hash_tool_args(args) if args is not None else None
    return PolicyClearance(
        tool_name=tool_name,
        approved_by=approved_by,
        reason=reason,
        allow_confidentiality_override=allow_confidentiality_override,
        args_sha256=digest,
        max_uses=max_uses,
    )


def _validate_tool_params(
    tool_name: object,
    effect: object,
    max_confidentiality: object,
    allow_untrusted_local: object,
) -> None:
    if not isinstance(tool_name, str) or not tool_name.strip():
        raise ValueError("tool_name must be a non-empty string")
    if not isinstance(effect, ToolEffect):
        raise ValueError(f"invalid tool effect: {effect!r}")
    if isinstance(max_confidentiality, bool) or not isinstance(
        max_confidentiality, ConfidentialityLevel
    ):
        raise ValueError(f"invalid max_confidentiality: {max_confidentiality!r}")
    if not isinstance(allow_untrusted_local, bool):
        raise ValueError("allow_untrusted_local must be a bool")


class TaintContext:
    """Monotonic session taint tracker enforcing IFC gates before tool calls."""

    def __init__(self, initial: TaintMetadata | None = None) -> None:
        if initial is not None and not isinstance(initial, TaintMetadata):
            raise TypeError("initial must be a TaintMetadata instance or None")
        self._meta = initial or TaintMetadata(
            trust=TrustLabel.TRUSTED_OPERATOR,
            confidentiality=ConfidentialityLevel.PUBLIC,
        )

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

    def to_dict(self) -> dict[str, Any]:
        """Serialize session taint state into a JSON-compatible checkpoint dict."""
        return self._meta.to_dict()

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> TaintContext:
        """Restore session taint state from a checkpoint dict (fails closed)."""
        return cls(initial=TaintMetadata.from_dict(raw))

    def mint_clearance(
        self,
        tool_name: str,
        approved_by: str,
        reason: str,
        *,
        args: Mapping[str, Any] | None = None,
        allow_confidentiality_override: bool = False,
        max_uses: int = 1,
    ) -> PolicyClearance:
        """Mint a scoped PolicyClearance bound to tool_name and optional args."""
        return mint_clearance(
            tool_name,
            approved_by,
            reason,
            args=args,
            allow_confidentiality_override=allow_confidentiality_override,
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
        clearance: PolicyClearance | None = None,
    ) -> None:
        """Fail closed when tainted context or args violate tool integrity or confidentiality."""
        _validate_tool_params(tool_name, effect, max_confidentiality, allow_untrusted_local)
        effective = self._meta
        for arg_meta in arg_metas:
            effective = effective.join(arg_meta)

        if clearance is not None:
            if not isinstance(clearance, PolicyClearance):
                raise TypeError("clearance must be a PolicyClearance instance")
            clearance._verify(tool_name, args)

        if effect in _INTEGRITY_GATED_EFFECTS and effective.trust == TrustLabel.UNTRUSTED_EXTERNAL:
            local_opted_in = effect == ToolEffect.LOCAL_MUTATION and allow_untrusted_local
            if not local_opted_in and clearance is None:
                raise InformationFlowError(
                    tool_name,
                    f"UNTRUSTED_EXTERNAL taint cannot invoke {effect.value} tool without clearance",
                )

        if effective.confidentiality > max_confidentiality and not (
            clearance is not None and clearance.allow_confidentiality_override
        ):
            raise InformationFlowError(
                tool_name,
                f"confidentiality {effective.confidentiality.name} exceeds sink cap "
                f"{max_confidentiality.name}",
            )

        if clearance is not None:
            clearance._consume()

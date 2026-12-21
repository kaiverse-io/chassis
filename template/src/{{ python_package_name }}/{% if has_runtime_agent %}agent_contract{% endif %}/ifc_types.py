"""CaMeL/FIDES IFC lattice types, tool specs, canonical hashing, and egress URL checks."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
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
_BLOCKED_HOSTS: frozenset[str] = frozenset({"localhost", "metadata.google.internal"})


class InformationFlowError(RuntimeError):
    """Raised when a tool call violates IFC integrity or confidentiality policy."""

    def __init__(self, tool_name: str, reason: str) -> None:
        super().__init__(f"IFC policy blocked {tool_name!r}: {reason}")
        self.tool_name = tool_name
        self.reason = reason


IFCViolation = InformationFlowError


def validate_egress_url(url: str, *, allowed_hosts: Sequence[str] | None = None) -> None:
    """Validate an outbound URL against SSRF, metadata, private IP, and userinfo bypasses."""
    url_obj: object = url
    if not isinstance(url_obj, str) or not url_obj.strip():
        raise InformationFlowError("url", "egress URL must be a non-empty string")
    parsed = urllib.parse.urlsplit(url_obj.strip())
    if parsed.scheme.lower() != "https":
        raise InformationFlowError("url", f"egress URL scheme must be https, got {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise InformationFlowError("url", "egress URL must not contain embedded credentials")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in _BLOCKED_HOSTS:
        raise InformationFlowError("url", f"egress URL host is forbidden: {host!r}")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and (
        ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_reserved
    ):
        raise InformationFlowError("url", f"egress URL resolves to blocked IP range: {host!r}")
    if allowed_hosts is not None:
        allow = {h.strip().lower().rstrip(".") for h in allowed_hosts if h.strip()}
        if host not in allow:
            raise InformationFlowError("url", f"egress URL host {host!r} not in allowlist")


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
    egress: bool = False
    arg_validator: Callable[[Mapping[str, Any]], None] | None = None

    def __post_init__(self) -> None:
        _validate_tool_params(
            self.name, self.effect, self.max_confidentiality, self.allow_untrusted_local
        )
        egress_obj: object = self.egress
        if not isinstance(egress_obj, bool):
            raise ValueError("egress must be a bool")
        if self.allow_untrusted_local and self.effect != ToolEffect.LOCAL_MUTATION:
            raise ValueError("allow_untrusted_local is only valid for LOCAL_MUTATION tools")

"""CaMeL/FIDES-style Information-Flow Control (IFC) taint labels and tool-call guards."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import IntEnum, StrEnum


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

_HIGH_CONSEQUENCE_EFFECTS: frozenset[ToolEffect] = frozenset(
    {ToolEffect.EXTERNAL_MUTATION, ToolEffect.EXFILTRATION}
)


class InformationFlowError(RuntimeError):
    """Raised when a tool call violates IFC integrity or confidentiality policy."""

    def __init__(self, tool_name: str, reason: str) -> None:
        super().__init__(f"IFC policy blocked {tool_name!r}: {reason}")
        self.tool_name = tool_name
        self.reason = reason


@dataclass(frozen=True)
class TaintMetadata:
    """Immutable IFC security label attached to data or an agent context."""

    trust: TrustLabel
    confidentiality: ConfidentialityLevel
    sources: tuple[str, ...] = ()

    def join(self, other: TaintMetadata) -> TaintMetadata:
        """Return least-upper-bound label (lowest trust, highest confidentiality)."""
        trust = self.trust if _TRUST_RANK[self.trust] <= _TRUST_RANK[other.trust] else other.trust
        conf = max(self.confidentiality, other.confidentiality)
        merged_sources = tuple(dict.fromkeys([*self.sources, *other.sources]))
        return TaintMetadata(trust=trust, confidentiality=conf, sources=merged_sources)


@dataclass(frozen=True)
class TaintedValue[T]:
    """Data value paired with its IFC taint metadata."""

    value: T
    meta: TaintMetadata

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
class PolicyClearance:
    """Explicit operator/policy clearance allowing a specific tainted tool call."""

    tool_name: str
    approved_by: str
    reason: str
    allow_confidentiality_override: bool = False

    def __post_init__(self) -> None:
        if not self.tool_name.strip() or not self.approved_by.strip() or not self.reason.strip():
            raise ValueError("tool_name, approved_by, and reason must be non-empty")


class TaintContext:
    """Monotonic session taint tracker enforcing IFC gates before tool calls."""

    def __init__(self, initial: TaintMetadata | None = None) -> None:
        self._meta = initial or TaintMetadata(
            trust=TrustLabel.TRUSTED_OPERATOR,
            confidentiality=ConfidentialityLevel.PUBLIC,
        )

    @property
    def meta(self) -> TaintMetadata:
        """Return the current accumulated session taint metadata."""
        return self._meta

    def observe(self, incoming: TaintMetadata) -> TaintMetadata:
        """Fold observed data's taint into the context monotonically."""
        self._meta = self._meta.join(incoming)
        return self._meta

    def check_tool_call(
        self,
        tool_name: str,
        *,
        effect: ToolEffect,
        arg_metas: Sequence[TaintMetadata] = (),
        max_confidentiality: ConfidentialityLevel = ConfidentialityLevel.INTERNAL,
        clearance: PolicyClearance | None = None,
    ) -> None:
        """Fail closed when tainted context/args reach a high-consequence tool sink."""
        effective = self._meta
        for arg_meta in arg_metas:
            effective = effective.join(arg_meta)

        if effect not in _HIGH_CONSEQUENCE_EFFECTS:
            return

        has_tool_clearance = clearance is not None and clearance.tool_name == tool_name
        if effective.trust == TrustLabel.UNTRUSTED_EXTERNAL and not has_tool_clearance:
            raise InformationFlowError(
                tool_name,
                "UNTRUSTED_EXTERNAL taint cannot invoke high-consequence tool without clearance",
            )

        if effective.confidentiality > max_confidentiality:
            if not (
                clearance is not None
                and has_tool_clearance
                and clearance.allow_confidentiality_override
            ):
                raise InformationFlowError(
                    tool_name,
                    f"confidentiality {effective.confidentiality.name} exceeds sink cap "
                    f"{max_confidentiality.name}",
                )

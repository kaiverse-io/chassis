"""Turn, token, reasoning, cost, and consecutive-error caps for runtime agent loops."""

from __future__ import annotations

import math
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, TypeGuard

_INT_LIMITS = (
    "max_turns",
    "max_total_tokens",
    "max_reasoning_tokens",
    "max_consecutive_errors",
)


def _is_strict_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _add_usd(current: float, delta: float) -> float:
    return float(Decimal(str(current)) + Decimal(str(delta)))


class PolicyViolation(RuntimeError):  # noqa: N818 -- reads as a domain event, not an error suffix
    """A cap was reached; the loop must stop, not retry."""

    def __init__(self, limit: str, used: float, cap: float) -> None:
        super().__init__(f"policy limit {limit} reached: {used} >= {cap}")
        self.limit = limit


@dataclass(frozen=True)
class Policy:
    """Operator-set ceilings. Frozen so running code cannot raise its own limits."""

    max_turns: int = 25
    max_total_tokens: int = 200_000
    max_reasoning_tokens: int = 50_000
    max_cost_usd: float = 2.0
    max_consecutive_errors: int = 3

    def __post_init__(self) -> None:
        for name in _INT_LIMITS:
            value: object = getattr(self, name)
            if not _is_strict_int(value) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        cost: object = self.max_cost_usd
        if (
            isinstance(cost, bool)
            or not isinstance(cost, int | float)
            or not math.isfinite(cost)
            or cost <= 0
        ):
            raise ValueError("max_cost_usd must be a finite positive number")


class PolicyEngine:
    """Call ``begin_turn()`` before each model call and ``record_turn()`` after it."""

    def __init__(self, policy: Policy | None = None) -> None:
        self.policy = policy or Policy()
        self._lock = threading.Lock()
        self._tripped = False
        self.turns = 0
        self.total_tokens = 0
        self.reasoning_tokens = 0
        self.cost_usd = 0.0
        self.consecutive_errors = 0

    @property
    def tripped(self) -> bool:
        """True once any policy cap or error breaker has tripped (latched permanently)."""
        with self._lock:
            return self._tripped

    def _enforce(self, *, turns: bool = True) -> None:
        if self._tripped:
            raise PolicyViolation("circuit_breaker_tripped", 1, 1)
        p = self.policy
        cost_reached = Decimal(str(self.cost_usd)) >= Decimal(str(p.max_cost_usd))
        limits: list[tuple[str, float, float, bool]] = [
            (
                "max_total_tokens",
                self.total_tokens,
                p.max_total_tokens,
                self.total_tokens >= p.max_total_tokens,
            ),
            (
                "max_reasoning_tokens",
                self.reasoning_tokens,
                p.max_reasoning_tokens,
                self.reasoning_tokens >= p.max_reasoning_tokens,
            ),
            ("max_cost_usd", self.cost_usd, p.max_cost_usd, cost_reached),
            (
                "max_consecutive_errors",
                self.consecutive_errors,
                p.max_consecutive_errors,
                self.consecutive_errors >= p.max_consecutive_errors,
            ),
        ]
        if turns:
            limits.insert(
                0,
                ("max_turns", self.turns, p.max_turns, self.turns >= p.max_turns),
            )
        for limit, used, cap, breached in limits:
            if breached:
                self._tripped = True
                raise PolicyViolation(limit, used, cap)

    def begin_turn(self) -> None:
        """Reserve a turn *before* the model call, or raise if any cap is already reached."""
        with self._lock:
            self._enforce()
            self.turns += 1

    def record_turn(
        self, *, input_tokens: int, output_tokens: int, reasoning_tokens: int = 0, cost_usd: float
    ) -> None:
        """Account for a finished turn. Raises when a token/cost budget is now used up."""
        for tok in (input_tokens, output_tokens, reasoning_tokens):
            if not _is_strict_int(tok) or tok < 0:
                raise ValueError("token usage counts must be non-negative integers")
        raw_cost: object = cost_usd
        if (
            isinstance(raw_cost, bool)
            or not isinstance(raw_cost, int | float)
            or not math.isfinite(raw_cost)
            or raw_cost < 0
        ):
            raise ValueError("cost_usd must be finite and non-negative")
        with self._lock:
            self.total_tokens += input_tokens + output_tokens
            self.reasoning_tokens += reasoning_tokens
            self.cost_usd = _add_usd(self.cost_usd, float(raw_cost))
            self._enforce(turns=False)

    def record_tool_error(self) -> None:
        """Increment consecutive tool/step error breaker (12-Factor Agents F9)."""
        with self._lock:
            if self._tripped:
                raise PolicyViolation("circuit_breaker_tripped", 1, 1)
            self.consecutive_errors += 1
            if self.consecutive_errors >= self.policy.max_consecutive_errors:
                self._tripped = True
                raise PolicyViolation(
                    "max_consecutive_errors",
                    self.consecutive_errors,
                    self.policy.max_consecutive_errors,
                )

    def record_tool_success(self) -> None:
        """Reset consecutive error count only while the circuit breaker has not tripped."""
        with self._lock:
            if not self._tripped:
                self.consecutive_errors = 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize mutable counters for pause/resume and stateless replay (12FA F5/F6/F12)."""
        with self._lock:
            return {
                "turns": self.turns,
                "total_tokens": self.total_tokens,
                "reasoning_tokens": self.reasoning_tokens,
                "cost_usd": self.cost_usd,
                "consecutive_errors": self.consecutive_errors,
                "tripped": self._tripped,
            }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, policy: Policy | None = None) -> PolicyEngine:
        """Restore engine counters against an operator-owned Policy (fail closed on bad state)."""
        data_obj: object = data
        if not isinstance(data_obj, Mapping):
            raise ValueError("snapshot data must be a mapping")
        engine = cls(policy=policy)
        for int_field in ("turns", "total_tokens", "reasoning_tokens", "consecutive_errors"):
            val = data.get(int_field)
            if not _is_strict_int(val) or val < 0:
                raise ValueError(f"invalid snapshot field {int_field}: {val!r}")
            setattr(engine, int_field, val)
        raw_cost = data.get("cost_usd")
        if (
            isinstance(raw_cost, bool)
            or not isinstance(raw_cost, int | float)
            or not math.isfinite(raw_cost)
            or raw_cost < 0
        ):
            raise ValueError(f"invalid snapshot field cost_usd: {raw_cost!r}")
        engine.cost_usd = float(raw_cost)
        raw_tripped = data.get("tripped", False)
        if not isinstance(raw_tripped, bool):
            raise ValueError(f"invalid snapshot field tripped: {raw_tripped!r}")
        engine._tripped = raw_tripped
        engine._enforce()
        return engine

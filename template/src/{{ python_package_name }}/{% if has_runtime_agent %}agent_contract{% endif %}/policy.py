"""Turn, token, reasoning and cost caps for a runtime agent loop (fail closed)."""

from __future__ import annotations

import math
from dataclasses import dataclass


class PolicyViolation(RuntimeError):  # noqa: N818 -- reads as a domain event, not an error suffix
    """A cap was reached; the loop must stop, not retry."""

    def __init__(self, limit: str, used: float, cap: float) -> None:
        super().__init__(f"policy limit {limit} reached: {used} >= {cap}")
        self.limit = limit


@dataclass(frozen=True)
class Policy:
    """Operator-set ceilings. Frozen so running code cannot raise its own limits.

    Defaults are deliberately conservative; the operator raises them in reviewed config
    (CODEOWNERS covers this file), never the agent at runtime.
    """

    max_turns: int = 25
    max_total_tokens: int = 200_000
    max_reasoning_tokens: int = 50_000
    max_cost_usd: float = 2.0

    def __post_init__(self) -> None:
        for name in ("max_turns", "max_total_tokens", "max_reasoning_tokens", "max_cost_usd"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:  # NaN compares False to everything
                raise ValueError(f"{name} must be a finite positive number")


class PolicyEngine:
    """Call ``begin_turn()`` before each model call and ``record_turn()`` after it."""

    def __init__(self, policy: Policy | None = None) -> None:
        self.policy = policy or Policy()
        self.turns = 0
        self.total_tokens = 0
        self.reasoning_tokens = 0
        self.cost_usd = 0.0

    def _enforce(self, *, turns: bool = True) -> None:
        p = self.policy
        limits = [
            ("max_total_tokens", self.total_tokens, p.max_total_tokens),
            ("max_reasoning_tokens", self.reasoning_tokens, p.max_reasoning_tokens),
            ("max_cost_usd", self.cost_usd, p.max_cost_usd),
        ]
        if turns:
            limits.insert(0, ("max_turns", self.turns, p.max_turns))
        for limit, used, cap in limits:
            if used >= cap:
                raise PolicyViolation(limit, used, cap)

    def begin_turn(self) -> None:
        """Reserve a turn *before* the model call, or raise if any cap is already reached.

        The turn is counted here, so a call that times out or fails still consumes it and a retry
        loop cannot run forever. Call ``record_turn()`` once the call returns.
        """
        self._enforce()
        self.turns += 1

    def record_turn(
        self, *, input_tokens: int, output_tokens: int, reasoning_tokens: int = 0, cost_usd: float
    ) -> None:
        """Account for a finished turn. Raises when a token/cost budget is now used up.

        Does not raise for the turn count: the last permitted turn's result is still yours to use,
        and the next ``begin_turn()`` refuses. Usage must be finite and non-negative; a negative
        or NaN figure would otherwise shrink the counters and reopen a cap.
        """
        usage = (input_tokens, output_tokens, reasoning_tokens, cost_usd)
        if any(not math.isfinite(u) or u < 0 for u in usage):
            raise ValueError("usage must be finite and non-negative")
        self.total_tokens += input_tokens + output_tokens
        self.reasoning_tokens += reasoning_tokens
        self.cost_usd += cost_usd
        self._enforce(turns=False)

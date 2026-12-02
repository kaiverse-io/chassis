"""Turn, token, reasoning and cost caps for a runtime agent loop (fail closed)."""

from __future__ import annotations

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
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")


class PolicyEngine:
    """Call ``begin_turn()`` before each model call and ``record_turn()`` after it."""

    def __init__(self, policy: Policy | None = None) -> None:
        self.policy = policy or Policy()
        self.turns = 0
        self.total_tokens = 0
        self.reasoning_tokens = 0
        self.cost_usd = 0.0

    def _enforce(self) -> None:
        p = self.policy
        for limit, used, cap in (
            ("max_turns", self.turns, p.max_turns),
            ("max_total_tokens", self.total_tokens, p.max_total_tokens),
            ("max_reasoning_tokens", self.reasoning_tokens, p.max_reasoning_tokens),
            ("max_cost_usd", self.cost_usd, p.max_cost_usd),
        ):
            if used >= cap:
                raise PolicyViolation(limit, used, cap)

    def begin_turn(self) -> None:
        """Raise before spending anything if a cap is already reached."""
        self._enforce()

    def record_turn(
        self, *, input_tokens: int, output_tokens: int, reasoning_tokens: int = 0, cost_usd: float
    ) -> None:
        """Account for a finished turn; raise if it consumed the last of a budget."""
        self.turns += 1
        self.total_tokens += input_tokens + output_tokens
        self.reasoning_tokens += reasoning_tokens
        self.cost_usd += cost_usd
        self._enforce()

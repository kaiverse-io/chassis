"""Shared eval metrics: pass@k, pass^k, and cost per passing trial.

Stdlib only, so it runs anywhere ``python3`` does. Used by ``evals/dev/`` today and by
``evals/runtime/`` when the project has a runtime agent. Prefer an OSS runner for running the
trials themselves (see evals/README.md); this module only reduces recorded results.

Definitions (n trials of one case, c of them passed, k <= n):

* ``pass@k``  = 1 - C(n-c, k) / C(n, k): probability at least one of k trials passes.
* ``pass^k``  = C(c, k) / C(n, k): probability all k trials pass (tau-bench's reliability
  metric). pass@k hides flakiness; pass^k exposes it.
* cost per passing trial = total spend over *all* trials / number of passing trials, so failed
  attempts are paid for, not hidden.
"""

from __future__ import annotations

from math import comb


def _check(n: int, c: int, k: int) -> None:
    if not 0 <= c <= n:
        raise ValueError(f"passes c={c} must be within 0..n={n}")
    if not 1 <= k <= n:
        raise ValueError(f"k={k} must be within 1..n={n}")


def pass_at_k(n: int, c: int, k: int) -> float:
    """Probability that at least one of k trials passes (unbiased estimator)."""
    _check(n, c, k)
    if n - c < k:
        return 1.0
    return 1.0 - comb(n - c, k) / comb(n, k)


def pass_hat_k(n: int, c: int, k: int) -> float:
    """Probability that all k trials pass (unbiased estimator); the consistency metric."""
    _check(n, c, k)
    return comb(c, k) / comb(n, k)


def per_passing(total: float, passes: int) -> float | None:
    """Total spend (tokens or dollars) over all trials divided by passing trials, or None."""
    return None if passes == 0 else total / passes

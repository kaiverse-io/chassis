#!/usr/bin/env python3
"""Dev-agent skill ablation gate (ADR-013, bucket D).

Reads recorded trials from ``evals/dev/golden/*.json`` and compares each skill's with-skill arm
against its baseline arm. With ``--gate`` it exits 1 when lift is negative, any case regresses,
or the with-skill arm exceeds its declared budget. Fixtures named ``*.example.json`` are ignored.

Fixture (one per skill)::

    {"skill": "dev-coach", "k": 3,
     "budget": {"max_tokens_per_pass": 40000, "max_cost_usd_per_pass": 0.5},   # optional
     "cases": [{"id": "case-001",
                "baseline":   {"trials": [true, false, true], "tokens": [9000, 9100, 8800]},
                "with_skill": {"trials": [true, true, true],  "tokens": [9500, 9400, 9600],
                               "cost_usd": [0.1, 0.1, 0.1]}}]}

``tokens`` and ``cost_usd`` are optional per-trial lists. The v1 single-trial form
(``baseline_pass`` / ``with_skill_pass`` booleans) is still read.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import sys

_spec = importlib.util.spec_from_file_location(
    "evals_metrics", pathlib.Path(__file__).resolve().parents[1] / "metrics.py"
)
if _spec is None or _spec.loader is None:
    raise ImportError("cannot load evals/metrics.py")
metrics = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(metrics)


def _arm(case: dict, name: str, legacy: str) -> dict:
    arm = case.get(name)
    if arm is None:
        return {"trials": [bool(case.get(legacy))]}
    return arm


def _summarise(arms: list[dict], k: int) -> dict:
    rates, at_k, hat_k, passes, tokens, cost = [], [], [], 0, 0.0, 0.0
    for arm in arms:
        trials = [bool(t) for t in arm["trials"]]
        n, c = len(trials), sum(trials)
        if n < k:
            raise ValueError(f"case has {n} trials but k={k}")
        rates.append(c / n)
        at_k.append(metrics.pass_at_k(n, c, k))
        hat_k.append(metrics.pass_hat_k(n, c, k))
        passes += c
        tokens += sum(arm.get("tokens", []))
        cost += sum(arm.get("cost_usd", []))
    count = len(arms)
    return {
        "pass_rate": round(sum(rates) / count, 3),
        f"pass@{k}": round(sum(at_k) / count, 3),
        f"pass^{k}": round(sum(hat_k) / count, 3),
        "tokens_per_pass": metrics.per_passing(tokens, passes) if tokens else None,
        "cost_usd_per_pass": metrics.per_passing(cost, passes) if cost else None,
        "_rates": rates,
    }


def evaluate_fixture(path: pathlib.Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    if not cases:
        raise ValueError(f"{path.name}: no cases")
    k = int(data.get("k", 1))
    base = _summarise([_arm(c, "baseline", "baseline_pass") for c in cases], k)
    skill = _summarise([_arm(c, "with_skill", "with_skill_pass") for c in cases], k)
    base_rates, skill_rates = base.pop("_rates"), skill.pop("_rates")
    regressions = [
        case.get("id", str(i)) for i, case in enumerate(cases) if skill_rates[i] < base_rates[i]
    ]
    lift = round(skill["pass_rate"] - base["pass_rate"], 3)
    problems = []
    if lift < 0:
        problems.append(f"lift {lift} < 0")
    if regressions:
        problems.append(f"regressed cases: {', '.join(regressions)}")
    budget = data.get("budget", {})
    for key, got in (
        ("max_tokens_per_pass", skill["tokens_per_pass"]),
        ("max_cost_usd_per_pass", skill["cost_usd_per_pass"]),
    ):
        if key in budget and (got is None or got > budget[key]):
            problems.append(f"{key} {budget[key]} exceeded (got {got})")
    return {
        "skill": data.get("skill", path.stem),
        "cases": len(cases),
        "k": k,
        "baseline": base,
        "with_skill": skill,
        "lift": lift,
        "regressions": regressions,
        "prune_candidate": lift == 0,  # passes the gate but shows no evidence of value
        "problems": problems,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--gate", action="store_true", help="exit 1 on lift<0/regression/budget")
    parser.add_argument("--dir", default="evals/dev/golden", type=pathlib.Path)
    args = parser.parse_args(argv)
    fixtures = (
        sorted(p for p in args.dir.glob("*.json") if not p.name.endswith(".example.json"))
        if args.dir.is_dir()
        else []
    )
    if not fixtures:
        print(f"::notice::no active ablation fixtures in {args.dir} (only *.example.json): no-op")
        return 0
    results = [evaluate_fixture(p) for p in fixtures]
    json.dump(results, sys.stdout, indent=2)
    sys.stdout.write("\n")
    failed = [r for r in results if r["problems"]]
    for r in failed:
        print(f"::error::{r['skill']}: {'; '.join(r['problems'])}", file=sys.stderr)
    return 1 if (args.gate and failed) else 0


if __name__ == "__main__":
    raise SystemExit(main())

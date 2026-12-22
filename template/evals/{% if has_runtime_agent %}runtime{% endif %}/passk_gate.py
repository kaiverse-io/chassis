#!/usr/bin/env python3
"""Runtime-agent consistency gate: mean pass^k over recorded trials must meet a threshold.

Reads ``evals/runtime/golden/*.json`` (files named ``*.example.json`` are ignored)::

    {"k": 3, "min_pass_hat_k": 0.8,
     "cases": [{"id": "refund-001", "trials": [true, true, false],
                "tokens": [4200, 4100, 4300], "cost_usd": [0.04, 0.04, 0.05]}]}

Trials are *recorded* runs of the real agent (from traces, see README.md), not hand-written.
Exit 1 when mean pass^k is below ``min_pass_hat_k``. No-op with a notice when there are no fixtures.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

_spec = importlib.util.spec_from_file_location(
    "evals_metrics", pathlib.Path(__file__).resolve().parents[1] / "metrics.py"
)
if _spec is None or _spec.loader is None:
    raise ImportError("cannot load evals/metrics.py")
metrics = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(metrics)


def _format_score(value: float, threshold: float) -> str:
    rounded = round(value, 3)
    if rounded == round(threshold, 3):
        return f"{value:.6f}"
    return f"{rounded:.3f}".rstrip("0").rstrip(".")


def _normalize_provenance(raw_prov: Any) -> Any:
    if (
        isinstance(raw_prov, dict)
        and "definition_sha256" not in raw_prov
        and "agent.definition_sha256" in raw_prov
    ):
        return {**raw_prov, "definition_sha256": raw_prov["agent.definition_sha256"]}
    return raw_prov


def evaluate(
    path: pathlib.Path,
    *,
    manifest: pathlib.Path | None = None,
    allow_stale: bool = False,
    require_provenance: bool = False,
    min_floor: float | None = None,
) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases")
    k = metrics.require_strict_int(data.get("k", 1), f"{path.name}: 'k'")
    if k < 1:
        raise ValueError(f"{path.name}: 'k' must be >= 1")
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"{path.name}: 'cases' must be a non-empty list")
    floor = data.get("min_pass_hat_k")
    if isinstance(floor, bool) or not isinstance(floor, int | float) or not 0 < floor <= 1:
        raise ValueError(f"{path.name}: 'min_pass_hat_k' is required and must be in (0, 1]")
    hat, at, passes, tokens, cost = [], [], 0, 0.0, 0.0
    have_tokens = have_cost = True
    for case in cases:
        arm = metrics.read_arm(case, f"{path.name} case {case.get('id')}")
        trials = arm["trials"]
        n, c = len(trials), sum(trials)
        if n < k:
            raise ValueError(f"{path.name} case {case.get('id')} has {n} trials but k={k}")
        hat.append(metrics.pass_hat_k(n, c, k))
        at.append(metrics.pass_at_k(n, c, k))
        passes += c
        have_tokens = have_tokens and arm["tokens"] is not None
        have_cost = have_cost and arm["cost_usd"] is not None
        tokens += sum(arm["tokens"] or [])
        cost += sum(arm["cost_usd"] or [])
    mean_hat = sum(hat) / len(hat)
    problems: list[str] = []
    if min_floor is not None and floor < min_floor:
        problems.append(f"min_pass_hat_k {floor} is below operator floor {min_floor}")
    if mean_hat < floor:
        problems.append(f"pass^{k} {_format_score(mean_hat, float(floor))} below {floor}")
    expected_hashes: dict[str, str] = {}
    if manifest is not None and manifest.is_file():
        expected_hashes["definition_sha256"] = metrics.sha256_file(manifest)
    norm_prov = _normalize_provenance(data.get("provenance"))
    problems.extend(
        metrics.check_provenance(
            norm_prov,
            expected_hashes=expected_hashes,
            allow_stale=allow_stale,
            require_provenance=require_provenance,
            required_hash_keys=("definition_sha256",) if require_provenance else (),
            label=path.name,
        )
    )
    def_sha = (
        norm_prov.get("definition_sha256")
        if isinstance(norm_prov, dict) and isinstance(norm_prov.get("definition_sha256"), str)
        else expected_hashes.get("definition_sha256")
    )
    eval_attrs: dict[str, str | float] = {
        "gen_ai.evaluation.name": "pass_hat_k",
        "gen_ai.evaluation.score.value": round(mean_hat, 6),
        "gen_ai.evaluation.score.label": "pass" if not problems else "fail",
        "gen_ai.evaluation.explanation": "; ".join(problems) if problems else f"pass^{k} met floor",
    }
    if def_sha is not None:
        eval_attrs["agent.definition_sha256"] = def_sha
    return {
        "file": path.name,
        "k": k,
        "cases": len(cases),
        "provenance": data.get("provenance"),
        f"pass^{k}": round(mean_hat, 3),
        f"pass@{k}": round(sum(at) / len(at), 3),
        "tokens_per_pass": metrics.per_passing(tokens, passes) if have_tokens else None,
        "cost_usd_per_pass": metrics.per_passing(cost, passes) if have_cost else None,
        "min_pass_hat_k": floor,
        "problems": problems,
        "ok": not problems,
        "otel_event": {"name": "gen_ai.evaluation.result", "attributes": eval_attrs},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument(
        "--dir", default=REPO_ROOT / "evals" / "runtime" / "golden", type=pathlib.Path
    )
    parser.add_argument("--manifest", default=REPO_ROOT / "MANIFEST.sha256", type=pathlib.Path)
    parser.add_argument(
        "--allow-stale", action="store_true", help="ignore drifted definition_sha256 in provenance"
    )
    parser.add_argument(
        "--require-provenance",
        action="store_true",
        help="fail when provenance, definition_sha256, or golden fixtures are absent",
    )
    parser.add_argument(
        "--min-floor",
        type=float,
        default=None,
        help="operator floor: reject fixtures whose min_pass_hat_k is lower than this value",
    )
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="allow empty golden/ for day-0 scaffolding (unless --require-provenance)",
    )
    args = parser.parse_args(argv)
    if args.min_floor is not None and not 0 < args.min_floor <= 1:
        print("::error::--min-floor must be in (0, 1]", file=sys.stderr)
        return 2
    files = (
        sorted(p for p in args.dir.glob("*.json") if not p.name.endswith(".example.json"))
        if args.dir.is_dir()
        else []
    )
    if not files:
        if args.allow_empty and not args.require_provenance:
            print(f"::notice::no runtime fixtures in {args.dir}: no-op")
            return 0
        print(
            f"::error::no runtime fixtures in {args.dir} (fail closed; use --allow-empty)",
            file=sys.stderr,
        )
        return 1
    results = [
        evaluate(
            p,
            manifest=args.manifest,
            allow_stale=args.allow_stale,
            require_provenance=args.require_provenance,
            min_floor=args.min_floor,
        )
        for p in files
    ]
    json.dump(results, sys.stdout, indent=2)
    sys.stdout.write("\n")
    bad = [r for r in results if not r["ok"]]
    for r in bad:
        print(f"::error::{r['file']}: {'; '.join(r['problems'])}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

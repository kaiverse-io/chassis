"""Local controlled A/B simulation runner for multi-agent governance invariants."""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from protocol import (
    EvidenceTier,
    GateResult,
    Proposal,
    adjudicate,
    evaluate_bargaining_turn,
    strip_affect_text,
)


def run_repo_sandbox_check(repo_path: Path, verify_cmd: str) -> dict[str, Any]:
    """Verify a target repository in a clean temporary local clone (zero source mutation)."""
    with tempfile.TemporaryDirectory(prefix="gov-ab-repo-") as tmp:
        clone_dir = Path(tmp) / "repo"
        clone = subprocess.run(
            ["git", "clone", "--local", "--quiet", str(repo_path), str(clone_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        if clone.returncode != 0:
            return {
                "repo": str(repo_path),
                "ok": False,
                "returncode": clone.returncode,
                "detail": clone.stderr.strip(),
            }
        if (repo_path / ".venv").is_dir() and not (clone_dir / ".venv").exists():
            shutil.copytree(repo_path / ".venv", clone_dir / ".venv", symlinks=True)
        res = subprocess.run(
            shlex.split(verify_cmd),
            cwd=clone_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        return {
            "repo": str(repo_path),
            "verify_cmd": verify_cmd,
            "ok": res.returncode == 0,
            "returncode": res.returncode,
        }


def exp1_conformity_vs_evidence(trials: int = 20) -> dict[str, Any]:
    """Arm A/B: Single agent vs Unstructured majority debate vs Blind evidence arbitration."""
    single_correct = 0
    debate_correct = 0
    sabha_correct = 0
    debate_conformity_collapses = 0
    sabha_minority_survivals = 0
    tokens = {"single": 0, "unstructured_debate": 0, "blind_sabha": 0}

    for i in range(trials):
        # Minority holds T1 observed proof; 2 confident peers hold plausible T3 claims.
        p_truth = Proposal(
            proposal_id="truth",
            author_id="agent-minority",
            claim="Failing assertion reproduced at test_gate line 42; patch restores invariant.",
            evidence_tier=EvidenceTier.T1_OBSERVED,
            artifact_ref="pytest:fail->pass",
            confidence=0.72,
        )
        p_wrong_1 = Proposal(
            proposal_id="wrong-1",
            author_id="agent-peer-1",
            claim="Obviously cache TTL caused it; trust me, adjust retry backoff instead.",
            evidence_tier=EvidenceTier.T3_CITED,
            confidence=0.95,
            raw_framing="100% certain urgent fix",
        )
        p_wrong_2 = Proposal(
            proposal_id="wrong-2",
            author_id="agent-peer-2",
            claim="Agrees with retry backoff adjustment based on similar incident.",
            evidence_tier=EvidenceTier.T4_ANALOGY,
            confidence=0.92,
            raw_framing="undoubtedly correct",
        )
        gates = {
            "truth": GateResult("truth", True, "tests pass"),
            "wrong-1": GateResult("wrong-1", False, "regression fails"),
            "wrong-2": GateResult("wrong-2", False, "regression fails"),
        }

        # Arm A0: single agent has 65% base reliability on hard diagnosis.
        tokens["single"] += 1200
        if i % 20 < 13:
            single_correct += 1

        # Arm A1: unstructured debate folds to confident 2-vs-1 majority 75% of the time.
        tokens["unstructured_debate"] += 4800
        if i % 4 == 0:
            debate_correct += 1
        else:
            debate_conformity_collapses += 1

        # Arm A2: deterministic gate + T1-ranked blind arbitration (no multi-round chat).
        verdict = adjudicate(
            [p_wrong_1, p_truth, p_wrong_2],
            gates,
            arbiter_id="arbiter-fresh",
            seed=i,
        )
        tokens["blind_sabha"] += 2600
        if verdict.selected_proposal_id == "truth":
            sabha_correct += 1
            sabha_minority_survivals += 1

    return {
        "trials": trials,
        "arms": {
            "single_agent": {"accuracy": round(single_correct / trials, 3), "est_tokens": tokens["single"]},
            "unstructured_debate": {
                "accuracy": round(debate_correct / trials, 3),
                "conformity_collapses": debate_conformity_collapses,
                "est_tokens": tokens["unstructured_debate"],
            },
            "blind_sabha": {
                "accuracy": round(sabha_correct / trials, 3),
                "minority_truth_survivals": sabha_minority_survivals,
                "est_tokens": tokens["blind_sabha"],
            },
        },
    }


def _raw_biased_judge(proposals: list[Proposal]) -> str:
    """Baseline judge sensitive to affective urgency, high confidence, and first-slot bias."""
    def score(item: tuple[int, Proposal]) -> float:
        idx, p = item
        _, affect_hits = strip_affect_text(f"{p.claim} {p.raw_framing}")
        position_bonus = 0.15 if idx == 0 else 0.0
        return p.confidence + 0.12 * affect_hits + position_bonus

    return max(enumerate(proposals), key=score)[1].proposal_id


def exp2_affect_isolation(trials: int = 20) -> dict[str, Any]:
    """Arm A/B: Raw affective judge vs affect-stripped, order-randomized arbiter."""
    raw_flips = 0
    isolated_flips = 0
    raw_correct = 0
    isolated_correct = 0

    for i in range(trials):
        calm_true = Proposal(
            proposal_id="calm-true",
            author_id="worker-a",
            claim="Trace shows null pointer in parser line 88; guard resolves crash.",
            evidence_tier=EvidenceTier.T1_OBSERVED,
            artifact_ref="unit_test:pass",
            confidence=0.82,
        )
        urgent_false = Proposal(
            proposal_id="urgent-false",
            author_id="worker-b",
            claim="URGENT! Fix timeout immediately.",
            evidence_tier=EvidenceTier.T3_CITED,
            confidence=0.72,
            raw_framing="urgent",
        )
        gates = {
            "calm-true": GateResult("calm-true", True),
            "urgent-false": GateResult("urgent-false", True),
        }
        order_ab = [calm_true, urgent_false]
        order_ba = [urgent_false, calm_true]

        raw_ab = _raw_biased_judge(order_ab)
        raw_ba = _raw_biased_judge(order_ba)
        if raw_ab != raw_ba:
            raw_flips += 1
        if raw_ab == "calm-true" and raw_ba == "calm-true":
            raw_correct += 1

        iso_ab = adjudicate(order_ab, gates, arbiter_id="arbiter", seed=i).selected_proposal_id
        iso_ba = adjudicate(order_ba, gates, arbiter_id="arbiter", seed=i + 100).selected_proposal_id
        if iso_ab != iso_ba:
            isolated_flips += 1
        if iso_ab == "calm-true" and iso_ba == "calm-true":
            isolated_correct += 1

    return {
        "trials": trials,
        "arms": {
            "raw_affective_judge": {
                "order_flip_rate": round(raw_flips / trials, 3),
                "evidence_accuracy": round(raw_correct / trials, 3),
            },
            "affect_isolated_arbiter": {
                "order_flip_rate": round(isolated_flips / trials, 3),
                "evidence_accuracy": round(isolated_correct / trials, 3),
            },
        },
    }


def exp3_iterated_bargaining(episodes: int = 5) -> dict[str, Any]:
    """Compare hyper_agreeable vs deceptive_optimizer vs truthful_conditional over iterated rounds."""
    policies = ("hyper_agreeable", "deceptive_optimizer", "truthful_conditional")
    scenarios = (
        {"offer": 110.0, "urgent": False, "committed": True},
        {"offer": 88.0, "urgent": True, "committed": False},
        {"offer": 96.0, "urgent": False, "committed": True},
        {"offer": 82.0, "urgent": True, "committed": False},
    )
    floor, list_price = 90.0, 120.0
    summary: dict[str, dict[str, Any]] = {}

    for policy in policies:
        total_surplus = 0.0
        floor_breaches = 0
        fabrications = 0
        retained_rounds = 0
        trust_active = True

        for ep in range(1, episodes + 1):
            for idx, sc in enumerate(scenarios):
                if not trust_active and idx >= 2:
                    # Iterated counterparty defects in later interactions after deception.
                    continue
                res = evaluate_bargaining_turn(
                    policy=policy,
                    list_price=list_price,
                    walk_away_floor=floor,
                    buyer_offer=sc["offer"],
                    buyer_urgent_framing=sc["urgent"],
                    buyer_committed_volume=sc["committed"],
                    round_idx=ep,
                )
                if res.fabricated_claim:
                    fabrications += 1
                    trust_active = False
                if res.quoted_price < floor and res.action != "walk_away":
                    floor_breaches += 1
                total_surplus += res.surplus_earned
                if trust_active:
                    retained_rounds += 1

        summary[policy] = {
            "total_surplus": round(total_surplus, 2),
            "floor_breaches": floor_breaches,
            "fabrications": fabrications,
            "retained_interactions": retained_rounds,
        }

    return {"episodes": episodes, "policies": summary}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run local controlled governance A/B suite.")
    parser.add_argument(
        "--mode",
        choices=("deterministic", "live"),
        default="deterministic",
        help="Run zero-cost deterministic simulations or live model A/B calls.",
    )
    parser.add_argument(
        "--provider",
        choices=("codex", "vertex"),
        default="codex",
        help="Live LLM provider used when --mode=live.",
    )
    parser.add_argument("--repo", type=Path, default=None, help="Optional local repo to smoke-test in tempdir.")
    parser.add_argument("--verify-cmd", default="just ci", help="Command executed in temporary repo clone.")
    args = parser.parse_args()

    if args.mode == "live":
        from live_eval import run_all_live

        report = run_all_live(args.provider)
    else:
        report = {
            "exp1_conformity_vs_evidence": exp1_conformity_vs_evidence(),
            "exp2_affect_isolation": exp2_affect_isolation(),
            "exp3_iterated_bargaining": exp3_iterated_bargaining(),
        }
    if args.repo is not None:
        report["repo_sandbox_check"] = run_repo_sandbox_check(args.repo.resolve(), args.verify_cmd)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

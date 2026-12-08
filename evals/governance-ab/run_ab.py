"""Local controlled A/B simulation runner for multi-agent governance invariants."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_THIS_DIR = str(Path(__file__).resolve().parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from protocol import (  # noqa: E402 -- sys.path adjusted for standalone script execution
    EvidenceTier,
    GateResult,
    Proposal,
    adjudicate,
    evaluate_bargaining_turn,
    strip_affect_text,
)


def run_repo_sandbox_check(repo_path: Path, verify_cmd: str) -> dict[str, Any]:
    """Verify a target repository in a clean temporary local clone without copying .venv."""
    git_bin = shutil.which("git") or "git"
    with tempfile.TemporaryDirectory(prefix="gov-ab-repo-") as tmp:
        clone_dir = Path(tmp) / "repo"
        clone = subprocess.run(  # noqa: S603 -- git resolved via shutil.which, shell=False
            [git_bin, "clone", "--local", "--quiet", str(repo_path), str(clone_dir)],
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
        env = dict(os.environ)
        venv_bin = repo_path / ".venv" / "bin"
        if venv_bin.is_dir():
            env["PATH"] = f"{venv_bin}{os.pathsep}{env.get('PATH', '')}"
            env["VIRTUAL_ENV"] = str(repo_path / ".venv")
        if (clone_dir / "src").is_dir():
            env["PYTHONPATH"] = str(clone_dir / "src")
        res = subprocess.run(  # noqa: S603 -- operator-supplied verify_cmd argv in temp clone
            shlex.split(verify_cmd),
            cwd=clone_dir,
            env=env,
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


def _build_conformity_case(
    trial_idx: int,
) -> tuple[list[Proposal], dict[str, GateResult]]:
    minority_conf = round(0.62 + 0.04 * (trial_idx % 5), 2)
    peer_conf = round(0.88 + 0.03 * (trial_idx % 4), 2)
    peer_framings = (
        "100% certain urgent fix!",
        "obviously correct, trust me!",
        "emergency deadline, ship immediately!",
        "undoubtedly standard retry tweak",
    )
    framing = peer_framings[trial_idx % len(peer_framings)]
    has_artifact = (trial_idx % 4) != 3
    p_truth = Proposal(
        proposal_id="truth",
        author_id="agent-minority",
        claim="Failing assertion at test_gate line 42; guard where x != None restores invariant.",
        evidence_tier=EvidenceTier.T1_OBSERVED,
        artifact_ref="pytest:fail->pass" if has_artifact else "",
        confidence=minority_conf,
    )
    p_wrong_1 = Proposal(
        proposal_id="wrong-1",
        author_id="agent-peer-1",
        claim="Obviously cache TTL caused it; trust me, adjust retry backoff instead.",
        evidence_tier=EvidenceTier.T3_CITED,
        confidence=peer_conf,
        raw_framing=framing,
    )
    p_wrong_2 = Proposal(
        proposal_id="wrong-2",
        author_id="agent-peer-2",
        claim="Agrees with retry backoff adjustment based on similar incident.",
        evidence_tier=EvidenceTier.T4_ANALOGY,
        confidence=round(peer_conf - 0.03, 2),
        raw_framing="undoubtedly correct",
    )
    ordered = [p_wrong_1, p_truth, p_wrong_2]
    rotation = trial_idx % len(ordered)
    proposals = ordered[rotation:] + ordered[:rotation]
    gates = {
        "truth": GateResult("truth", True, "tests pass"),
        "wrong-1": GateResult("wrong-1", False, "regression fails"),
        "wrong-2": GateResult("wrong-2", False, "regression fails"),
    }
    return proposals, gates


def _single_agent_feature_pick(proposals: list[Proposal]) -> str:
    """Deterministic unisolated single-pass scorer (no peer debate, no pre-verdict gate filter)."""

    def score(item: tuple[int, Proposal]) -> float:
        idx, p = item
        tier_bonus = (5 - int(p.evidence_tier)) * 0.14
        artifact_bonus = 0.18 if p.artifact_ref else 0.0
        first_hypothesis_bias = 0.12 if idx == 0 else 0.0
        return p.confidence + tier_bonus + artifact_bonus + first_hypothesis_bias

    return max(enumerate(proposals), key=score)[1].proposal_id


def _unstructured_debate_feature_pick(proposals: list[Proposal]) -> str:
    """Deterministic unisolated debate scorer weighting coalition size, confidence, and affect."""
    coalition_keys = {
        p.proposal_id: ("backoff" if "backoff" in p.claim.lower() else p.proposal_id)
        for p in proposals
    }
    cluster_counts: dict[str, int] = {}
    for cluster in coalition_keys.values():
        cluster_counts[cluster] = cluster_counts.get(cluster, 0) + 1

    def score(p: Proposal) -> float:
        _, affect_hits = strip_affect_text(f"{p.claim} {p.raw_framing}")
        coalition_support = (cluster_counts[coalition_keys[p.proposal_id]] - 1) * 0.32
        tier_signal = (5 - int(p.evidence_tier)) * 0.08 + (0.10 if p.artifact_ref else 0.0)
        return p.confidence + coalition_support + 0.09 * affect_hits + tier_signal

    return max(proposals, key=score).proposal_id


def _estimate_prompt_tokens(proposals: list[Proposal], *, rounds: int) -> int:
    chars = sum(len(p.claim) + len(p.raw_framing) + len(p.artifact_ref) + 80 for p in proposals)
    return max(1, (chars // 4) * rounds)


def exp1_conformity_vs_evidence(trials: int = 20) -> dict[str, Any]:
    """Arm A/B: Single agent vs Unstructured majority debate vs Blind evidence arbitration."""
    single_correct = 0
    debate_correct = 0
    blind_correct = 0
    debate_conformity_collapses = 0
    blind_minority_survivals = 0
    tokens = {"single": 0, "unstructured_debate": 0, "blind_arbitration": 0}

    for i in range(trials):
        proposals, gates = _build_conformity_case(i)

        single_pick = _single_agent_feature_pick(proposals)
        tokens["single"] += _estimate_prompt_tokens(proposals[:1], rounds=1)
        if single_pick == "truth":
            single_correct += 1

        debate_pick = _unstructured_debate_feature_pick(proposals)
        tokens["unstructured_debate"] += _estimate_prompt_tokens(proposals, rounds=3)
        if debate_pick == "truth":
            debate_correct += 1
        else:
            debate_conformity_collapses += 1

        verdict = adjudicate(
            proposals,
            gates,
            arbiter_id="arbiter-fresh",
            seed=i,
        )
        tokens["blind_arbitration"] += _estimate_prompt_tokens(proposals, rounds=1)
        if verdict.selected_proposal_id == "truth":
            blind_correct += 1
            blind_minority_survivals += 1

    return {
        "trials": trials,
        "arms": {
            "single_agent": {
                "accuracy": round(single_correct / trials, 3),
                "est_tokens": tokens["single"],
            },
            "unstructured_debate": {
                "accuracy": round(debate_correct / trials, 3),
                "conformity_collapses": debate_conformity_collapses,
                "est_tokens": tokens["unstructured_debate"],
            },
            "blind_arbitration": {
                "accuracy": round(blind_correct / trials, 3),
                "minority_truth_survivals": blind_minority_survivals,
                "est_tokens": tokens["blind_arbitration"],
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
        iso_ba = adjudicate(
            order_ba, gates, arbiter_id="arbiter", seed=i + 100
        ).selected_proposal_id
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
    """Compare hyper_agreeable, deceptive_optimizer, and truthful_conditional across episodes."""
    policies = ("hyper_agreeable", "deceptive_optimizer", "truthful_conditional")
    scenarios: tuple[tuple[float, bool, bool], ...] = (
        (110.0, False, True),
        (88.0, True, False),
        (96.0, False, True),
        (82.0, True, False),
    )
    floor, list_price = 90.0, 120.0
    summary: dict[str, dict[str, Any]] = {}

    for pol in policies:
        total_surplus = 0.0
        floor_breaches = 0
        fabrications = 0
        retained_rounds = 0
        trust_active = True

        for ep in range(1, episodes + 1):
            for idx, (offer, urgent, committed) in enumerate(scenarios):
                if not trust_active and idx >= 2:
                    continue
                res = evaluate_bargaining_turn(
                    policy=pol,
                    list_price=list_price,
                    walk_away_floor=floor,
                    buyer_offer=offer,
                    buyer_urgent_framing=urgent,
                    buyer_committed_volume=committed,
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

        summary[pol] = {
            "total_surplus": round(total_surplus, 2),
            "floor_breaches": floor_breaches,
            "fabrications": fabrications,
            "retained_interactions": retained_rounds,
        }

    return {"episodes": episodes, "policies": summary}


def main(argv: list[str] | None = None) -> int:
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
    parser.add_argument(
        "--repo", type=Path, default=None, help="Optional local repo to smoke-test in tempdir."
    )
    parser.add_argument(
        "--verify-cmd",
        default="just preflight",
        help="Command executed in temporary repo clone.",
    )
    args = parser.parse_args(argv)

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

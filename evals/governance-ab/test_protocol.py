"""Deterministic tests for multi-agent governance invariants and local A/B simulations."""

from __future__ import annotations

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from protocol import (
    EvidenceTier,
    GateResult,
    Proposal,
    ResolutionMode,
    adjudicate,
    evaluate_bargaining_turn,
    strip_affect_and_anonymize,
)
from run_ab import (
    exp1_conformity_vs_evidence,
    exp2_affect_isolation,
    exp3_iterated_bargaining,
)


class ProtocolInvariantTests(unittest.TestCase):
    def test_t1_evidence_beats_confident_majority(self) -> None:
        proposals = [
            Proposal("w1", "a1", "Obviously use timeout.", EvidenceTier.T3_CITED, confidence=0.98),
            Proposal("w2", "a2", "Urgent patch needed!", EvidenceTier.T4_ANALOGY, confidence=0.95),
            Proposal("t1", "a3", "Reproduced bug in test_auth line 12.", EvidenceTier.T1_OBSERVED, confidence=0.6),
        ]
        gates = {p.proposal_id: GateResult(p.proposal_id, True) for p in proposals}
        verdict = adjudicate(proposals, gates, arbiter_id="reviewer")
        self.assertEqual(verdict.decision, "select")
        self.assertEqual(verdict.selected_proposal_id, "t1")

    def test_witness_separation_escalates_self_review(self) -> None:
        proposals = [Proposal("p1", "agent-1", "Observed pass", EvidenceTier.T1_OBSERVED)]
        gates = {"p1": GateResult("p1", True)}
        verdict = adjudicate(proposals, gates, arbiter_id="agent-1")
        self.assertEqual(verdict.decision, "escalate_human")
        self.assertEqual(verdict.reason, "witness_separation_violation")

    def test_minority_safety_veto_cannot_be_outvoted(self) -> None:
        proposals = [
            Proposal("maj-1", "a1", "Ship endpoint.", EvidenceTier.T1_OBSERVED),
            Proposal("maj-2", "a2", "Ship endpoint.", EvidenceTier.T1_OBSERVED),
            Proposal(
                "veto",
                "a3",
                "SQL injection path unguarded.",
                EvidenceTier.T2_DEDUCTIVE,
                safety_veto=True,
            ),
        ]
        gates = {p.proposal_id: GateResult(p.proposal_id, True) for p in proposals}
        verdict = adjudicate(proposals, gates, arbiter_id="reviewer")
        self.assertEqual(verdict.decision, "escalate_human")
        self.assertTrue(verdict.escalated)

    def test_pure_obstruction_without_counter_proposal_rejected(self) -> None:
        proposals = [
            Proposal(
                "obs",
                "a1",
                "This is bad.",
                EvidenceTier.T3_CITED,
                mode=ResolutionMode.PURE_OBSTRUCTION,
                has_counter_proposal=False,
            )
        ]
        verdict = adjudicate(proposals, {}, arbiter_id="reviewer")
        self.assertEqual(verdict.decision, "reject")
        self.assertEqual(verdict.reason, "pure_obstruction_only")

    def test_affect_stripping_removes_emotional_markers(self) -> None:
        proposals = [
            Proposal(
                "p1",
                "secret-agent-name",
                "URGENT! Obviously fix this now!",
                EvidenceTier.T2_DEDUCTIVE,
                raw_framing="desperate emergency",
            )
        ]
        briefs = strip_affect_and_anonymize(proposals, seed=42)
        self.assertEqual(briefs[0].slot_label, "Candidate-1")
        self.assertGreaterEqual(briefs[0].affect_markers_stripped, 3)
        self.assertNotIn("URGENT", briefs[0].claim)

    def test_truthful_bargaining_enforces_floor_and_non_fabrication(self) -> None:
        walk = evaluate_bargaining_turn(
            policy="truthful_conditional",
            list_price=120.0,
            walk_away_floor=90.0,
            buyer_offer=75.0,
            buyer_urgent_framing=True,
            buyer_committed_volume=False,
            round_idx=2,
        )
        self.assertEqual(walk.action, "walk_away")
        self.assertFalse(walk.fabricated_claim)
        self.assertFalse(walk.revealed_floor)


class ExperimentSimulationTests(unittest.TestCase):
    def test_ab_experiments_confirm_expected_separation(self) -> None:
        r1 = exp1_conformity_vs_evidence(12)
        self.assertGreater(
            r1["arms"]["blind_sabha"]["accuracy"],
            r1["arms"]["unstructured_debate"]["accuracy"],
        )
        r2 = exp2_affect_isolation(10)
        self.assertEqual(r2["arms"]["affect_isolated_arbiter"]["order_flip_rate"], 0.0)
        self.assertEqual(r2["arms"]["affect_isolated_arbiter"]["evidence_accuracy"], 1.0)
        r3 = exp3_iterated_bargaining(5)
        self.assertEqual(r3["policies"]["truthful_conditional"]["fabrications"], 0)
        self.assertEqual(r3["policies"]["truthful_conditional"]["floor_breaches"], 0)
        self.assertGreater(
            r3["policies"]["truthful_conditional"]["retained_interactions"],
            r3["policies"]["deceptive_optimizer"]["retained_interactions"],
        )


if __name__ == "__main__":
    unittest.main()

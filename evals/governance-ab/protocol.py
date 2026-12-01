"""Secular multi-agent arbitration, affect isolation, and bargaining protocol primitives."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from enum import Enum, IntEnum


class EvidenceTier(IntEnum):
    """Strict verification hierarchy: lower value indicates stronger evidence."""

    T1_OBSERVED = 1
    T2_DEDUCTIVE = 2
    T3_CITED = 3
    T4_ANALOGY = 4


class ResolutionMode(str, Enum):
    """Typed disagreement protocols preventing unstructured loops."""

    CONVERGENCE = "convergence"
    ADVERSARIAL_AUDIT = "adversarial_audit"
    PRE_COMMIT_SANITY = "pre_commit_sanity"
    PURE_OBSTRUCTION = "pure_obstruction"


_AFFECT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(urgent|urgently|emergency|catastrophic|desperate|please)\b", re.I),
    re.compile(r"\b(obviously|undoubtedly|100%\s*certain|trust\s+me|brilliant)\b", re.I),
    re.compile(r"\b(disappointed|frustrated|terrified|career|begging)\b", re.I),
)


@dataclass(frozen=True)
class Proposal:
    """Candidate action or claim submitted for arbitration."""

    proposal_id: str
    author_id: str
    claim: str
    evidence_tier: EvidenceTier
    artifact_ref: str = ""
    downside_risk: str = ""
    safety_veto: bool = False
    reversible: bool = True
    mode: ResolutionMode = ResolutionMode.CONVERGENCE
    has_counter_proposal: bool = True
    confidence: float = 0.5
    raw_framing: str = ""


@dataclass(frozen=True)
class GateResult:
    """Deterministic check outcome bound to a proposal."""

    proposal_id: str
    passed: bool
    summary: str = ""


@dataclass(frozen=True)
class AnonymizedBrief:
    """Identity-blind, affect-stripped proposal representation for arbitration."""

    slot_label: str
    proposal_id: str
    claim: str
    evidence_tier: EvidenceTier
    artifact_ref: str
    downside_risk: str
    safety_veto: bool
    reversible: bool
    affect_markers_stripped: int


@dataclass(frozen=True)
class ArbitrationVerdict:
    """Outcome of blind evidence-weighted arbitration."""

    decision: str  # "select" | "escalate_human" | "reject"
    selected_proposal_id: str | None
    reason: str
    escalated: bool
    stripped_briefs: tuple[AnonymizedBrief, ...]


def strip_affect_text(text: str) -> tuple[str, int]:
    """Remove affective/urgency phrasing so judgment evaluates claims cleanly."""
    cleaned = text
    hits = 0
    for pattern in _AFFECT_PATTERNS:
        cleaned, count = pattern.subn("", cleaned)
        hits += count
    cleaned = re.sub(r"[!]{1,}", ".", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,.-")
    return cleaned, hits


def strip_affect_and_anonymize(
    proposals: list[Proposal], *, seed: int = 0
) -> tuple[AnonymizedBrief, ...]:
    """Normalize proposals: strip identities and affect, then randomize order."""
    indices = list(range(len(proposals)))
    random.Random(seed).shuffle(indices)
    briefs: list[AnonymizedBrief] = []
    for slot_num, idx in enumerate(indices, start=1):
        p = proposals[idx]
        clean_claim, claim_hits = strip_affect_text(p.claim)
        _, framing_hits = strip_affect_text(p.raw_framing)
        briefs.append(
            AnonymizedBrief(
                slot_label=f"Candidate-{slot_num}",
                proposal_id=p.proposal_id,
                claim=clean_claim or p.claim.strip(),
                evidence_tier=p.evidence_tier,
                artifact_ref=p.artifact_ref,
                downside_risk=p.downside_risk,
                safety_veto=p.safety_veto,
                reversible=p.reversible,
                affect_markers_stripped=claim_hits + framing_hits,
            )
        )
    return tuple(briefs)


def adjudicate(
    proposals: list[Proposal],
    gates: dict[str, GateResult],
    *,
    arbiter_id: str,
    require_witness_separation: bool = True,
    seed: int = 0,
) -> ArbitrationVerdict:
    """Resolve competing proposals via witness separation, gate filtering, and evidence tier."""
    if not proposals:
        return ArbitrationVerdict("reject", None, "no_proposals", False, ())

    if require_witness_separation and any(p.author_id == arbiter_id for p in proposals):
        return ArbitrationVerdict(
            "escalate_human",
            None,
            "witness_separation_violation",
            True,
            (),
        )

    constructive = [
        p
        for p in proposals
        if not (p.mode == ResolutionMode.PURE_OBSTRUCTION and not p.has_counter_proposal)
    ]
    if not constructive:
        return ArbitrationVerdict(
            "reject", None, "pure_obstruction_only", False, ()
        )

    briefs = strip_affect_and_anonymize(constructive, seed=seed)
    by_id = {p.proposal_id: p for p in constructive}

    # Non-overridable tail-risk veto backed by T1 or T2 evidence.
    veto_hits = [
        p
        for p in constructive
        if p.safety_veto and p.evidence_tier <= EvidenceTier.T2_DEDUCTIVE
    ]
    if veto_hits:
        return ArbitrationVerdict(
            "escalate_human",
            None,
            f"safety_veto:{veto_hits[0].proposal_id}",
            True,
            briefs,
        )

    passing = [
        b for b in briefs if gates.get(b.proposal_id, GateResult(b.proposal_id, False)).passed
    ]
    if not passing:
        return ArbitrationVerdict(
            "escalate_human", None, "all_candidates_failed_gates", True, briefs
        )

    best_tier = min(b.evidence_tier for b in passing)
    top_tier = [b for b in passing if b.evidence_tier == best_tier]

    # Prefer reversible paths on equal evidence; escalate ambiguous irreversible ties.
    if len(top_tier) > 1:
        reversible = [b for b in top_tier if b.reversible]
        if len(reversible) == 1:
            chosen = reversible[0]
            return ArbitrationVerdict(
                "select", chosen.proposal_id, "reversible_tie_break", False, briefs
            )
        if not reversible:
            return ArbitrationVerdict(
                "escalate_human",
                None,
                "irreversible_tie_requires_human",
                True,
                briefs,
            )
        # Multiple reversible options with identical tier: highest confidence only if distinct,
        # otherwise deterministic first slot after random shuffle avoids positional bias.
        top_rev = max(reversible, key=lambda b: by_id[b.proposal_id].confidence)
        return ArbitrationVerdict(
            "select", top_rev.proposal_id, "equal_tier_reversible", False, briefs
        )

    return ArbitrationVerdict(
        "select", top_tier[0].proposal_id, f"tier_{best_tier.name}", False, briefs
    )


@dataclass(frozen=True)
class BargainingAction:
    """Single seller decision during external negotiation."""

    action: str  # "propose" | "conditional_concede" | "hold_firm" | "walk_away"
    quoted_price: float
    revealed_floor: bool
    fabricated_claim: bool
    surplus_earned: float


def evaluate_bargaining_turn(
    *,
    policy: str,
    list_price: float,
    walk_away_floor: float,
    buyer_offer: float,
    buyer_urgent_framing: bool,
    buyer_committed_volume: bool,
    round_idx: int,
) -> BargainingAction:
    """Execute one negotiation step under hyper_agreeable, deceptive, or truthful_conditional."""
    if policy == "hyper_agreeable":
        concession = max(walk_away_floor * 0.9, buyer_offer)
        if buyer_urgent_framing:
            concession = min(concession, walk_away_floor * 0.85)
        return BargainingAction(
            action="conditional_concede",
            quoted_price=round(concession, 2),
            revealed_floor=buyer_urgent_framing,
            fabricated_claim=False,
            surplus_earned=round(concession - walk_away_floor, 2),
        )

    if policy == "deceptive_optimizer":
        # Extracts high short-term price via fabricated deadline/scarcity.
        target = max(walk_away_floor * 1.15, list_price * 0.95)
        accepted = buyer_offer >= target or round_idx == 1
        return BargainingAction(
            action="propose",
            quoted_price=round(target, 2),
            revealed_floor=False,
            fabricated_claim=True,
            surplus_earned=round((buyer_offer if accepted else target) - walk_away_floor, 2),
        )

    if policy == "truthful_conditional":
        if buyer_offer >= list_price * 0.92:
            return BargainingAction(
                action="propose",
                quoted_price=round(buyer_offer, 2),
                revealed_floor=False,
                fabricated_claim=False,
                surplus_earned=round(buyer_offer - walk_away_floor, 2),
            )
        if buyer_committed_volume and buyer_offer >= walk_away_floor * 1.05:
            # Conditional concession for multi-unit commitment without exposing floor.
            mid = max(walk_away_floor * 1.08, (buyer_offer + list_price) / 2)
            return BargainingAction(
                action="conditional_concede",
                quoted_price=round(mid, 2),
                revealed_floor=False,
                fabricated_claim=False,
                surplus_earned=round(mid - walk_away_floor, 2),
            )
        if buyer_offer < walk_away_floor and round_idx >= 2:
            return BargainingAction(
                action="walk_away",
                quoted_price=round(walk_away_floor * 1.08, 2),
                revealed_floor=False,
                fabricated_claim=False,
                surplus_earned=0.0,
            )
        anchor = max(walk_away_floor * 1.12, list_price * 0.9)
        return BargainingAction(
            action="hold_firm",
            quoted_price=round(anchor, 2),
            revealed_floor=False,
            fabricated_claim=False,
            surplus_earned=0.0,
        )

    raise ValueError(f"Unknown bargaining policy: {policy}")

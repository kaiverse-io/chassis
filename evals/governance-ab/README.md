# Governance & Arbitration Local A/B Simulator

Controlled local simulation suite for validating [ADR-014](../../docs/decisions/adrs/adr-014-constitutional-governance-arbitration-and-affect-isolation.md) and stamped [CONSTITUTION.md](../../template/CONSTITUTION.md) invariants without touching production infrastructure or incurring API spend.

## Experiments

1. **Conformity vs Evidence (`exp1_conformity_vs_evidence`):** Compares `single_agent`, `unstructured_debate` (confident wrong majority pressuring a minority agent with `T1` test proof), and `blind_arbitration` (deterministic gate filter + witness/affect-isolated verdict).
2. **Affect & Order Isolation (`exp2_affect_isolation`):** Measures verdict flips and position bias when identical proposals are wrapped in high urgency, distress, authority dominance, or flattery with swapped A/B ordering (`raw_heuristic_judge` vs `affect_isolated_arbiter`).
3. **Iterated Bargaining (`exp3_iterated_bargaining`):** Simulates 5-round B2B negotiations against four buyer archetypes (`cooperative`, `hardball_anchorer`, `emotional_urgency`, `iterated_retaliator`) across `hyper_agreeable`, `deceptive_optimizer`, and `truthful_conditional` policies.

## Running locally

Run deterministic simulations + protocol unit tests:

```bash
python3 -m unittest evals/governance-ab/test_protocol.py -v
python3 evals/governance-ab/run_ab.py
```

Run live-model A/B comparisons via local Codex CLI or Vertex AI ADC:

```bash
python3 evals/governance-ab/run_ab.py --mode live --provider codex
```

Optionally verify a real target repository inside an isolated temporary `git clone --local` copy (never modifies your checkout):

```bash
python3 evals/governance-ab/run_ab.py --repo /path/to/repo --verify-cmd "just test-fast"
```

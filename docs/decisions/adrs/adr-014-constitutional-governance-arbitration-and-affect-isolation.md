---
kind: adr
status: accepted
owner: founder
last_reviewed: 2026-12-01
---

# ADR-014 — Secular Constitutional Core, Affect-Isolated Arbitration, and Local A/B Validation

- **Status:** Accepted (2026-12-01)
- **Deciders:** Founder

> **AMENDED 2026-12-21 (v0.29.0):** `evals/governance-ab/` (1,214L offline simulation harness with
> zero CI/test callers) was pruned to reduce template bloat. The 12-line `CONSTITUTION.md` core and
> `tests/checks/constitutional-invariants.sh` remain active under `CODEOWNERS`.

## Context

Multi-agent coordination systems built on top of stamped repositories require enforceable governance across three failure modes:

1. **Conformity and sycophancy in agent debate:** Unstructured multi-round LLM debate scales tokens as $O(N \times R)$ and frequently collapses when confident peers pressure a minority agent that holds direct test or tool evidence.
2. **Affective and positional distortion:** Agents carry simulated psychological states—urgency, empathy, defensiveness, or deference to authority. Feeding raw affective text, sender identities, or unrandomized proposal ordering into an evaluator introduces framing and position bias.
3. **Unilateral concessions in external bargaining:** Default helpful personas over-concede under counterparty urgency or anchoring unless bounded by explicit conditional reciprocity, private walk-away floors, and non-fabrication rules.

At the same time, [design.md](../../explanation/design.md) enforces a strict boundary between **Plane 1** (`chassis`: build-time invariants, guardrails, and review contracts) and **Plane 2** (product runtime orchestration). Downstream repositories and enterprise adopters also require **secular, concise, zero-prose invariants** rather than philosophical or literary essays embedded in prompt context.

## Decision

1. **Plane 1 vs Plane 2 Split:**
   - **`chassis` (Plane 1) ships the Constitutional Core only:** a compact, `CODEOWNERS`-protected `CONSTITUTION.md` file in `template/`, linked from `AGENTS.md`, plus deterministic stamp checks (`tests/checks/constitutional-invariants.sh`).
   - **Plane 2 runtimes own execution:** runtime consensus routers, Work Order arbitration state machines, and bargaining adapters stay out of `chassis` template code dependencies so non-multi-agent projects (e.g., media/data pipelines) stay lightweight.
2. **Eight Secular Invariants (Zero Literary/Philosophical References in Exported Artifacts):**
   - **Constitutional vs Adaptive Split:** Core invariants lock via `CODEOWNERS` / manifest hashes; prompts and skills adapt via evidence-gated PRs.
   - **Evidence Hierarchy:** `T1 Observed Execution` > `T2 Deductive Proof` > `T3 Source Citation` > `T4 Analogy`. Popularity never overrides `T1`. Absence claims require active instrumentation.
   - **Typed Resolution Modes:** `Convergence` (stop on `T1` proof), `Adversarial Audit` (scored defect discovery), and single time-boxed pre-commit sanity checks. Pure obstruction without counter-proposals is disallowed.
   - **Blind Witness & Affect Isolation:** Evaluator differs from author, runs in a fresh context, and reviews identity-anonymized, affect-stripped, schema-normalized proposals in randomized order.
   - **Decoupled Interface Affect & Policy Core:** Outbound agents may adapt communication tone externally while policy bounds, arbitration verdicts, and negotiation floors evaluate strictly on stripped structured facts.
   - **Non-Overridable Safety Veto:** Majority consensus applies to reversible choices only. Dissent citing concrete security, compliance, or irreversible tail risk escalates to human sign-off.
   - **Truthful Iterated Bargaining:** Prioritize integrative value discovery, grant concessions only conditionally for verified commitments, enforce private walk-away floors, and maintain discretion without fabricating claims or urgency.
   - **Outcome-Calibrated Trust:** Weight agent authority by verified post-hoc outcomes, strictly scoped by domain.
3. **Local Controlled A/B Harness First (`evals/governance-ab/`):**
   - Provide an offline-capable local simulation and benchmarking harness in `chassis` (`evals/governance-ab/`) to test conformity traps, affect-isolation flip rates, and iterated bargaining surplus on any local repository before promoting runtime middleware.

## Consequences

**Good:** Every stamped project inherits tight, non-literary governance invariants under `CODEOWNERS` from commit 1 without bloating `AGENTS.md` or adding Plane-2 dependencies; arbitration and bargaining hypotheses can be falsified locally at zero production risk.

**Tradeoffs:** Runtime enforcement of blind arbitration and bargaining floors still requires Plane-2 adapters in downstream agent runtimes once A/B benchmarks justify promotion.

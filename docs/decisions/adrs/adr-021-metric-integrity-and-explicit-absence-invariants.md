---
kind: decision
status: accepted
date: "2026-12-30"
last_reviewed: "2026-12-30"
deciders: ["kaiverse-io/founders"]
---

# ADR-021: Metric Integrity and Explicit Absence Invariants

## Context

`CONSTITUTION.md` (`#1`–`#8`) protects immutable core rules, evidence hierarchy (`T1`–`T4`), blind review, affect isolation, irreversibility vetoes, truthful bargaining, and outcome-calibrated trust. Two recurring agent failure modes remain unaddressed at the constitutional layer:

1. **Metric gaming (Goodhart drift):** Agents can turn CI green by weakening assertions, lowering coverage/mutation floors, or adding waiver baseline entries instead of fixing the underlying defect.
2. **Silent pass over missing coverage:** When an input store is unreadable, a tool binary is absent, or a check executes zero steps, reporting "clean", "passing", or "unused" produces false assurance.

Per Invariant #1 (**Immutable Core**), additions to `CONSTITUTION.md` require a human-reviewed ADR protected by `CODEOWNERS`.

## Options Considered

- **Option A — Leave `CONSTITUTION.md` at 8 invariants:** Rejected; leaves both anti-gaming and explicit-absence expectations implicit across scattered skill prose.
- **Option B — Add invariants #9 and #10 in secular, language-neutral engineering terms (Selected):** Expresses both rules concretely in `template/CONSTITUTION.md` (symlinked at root) and pins their presence in `tests/checks/constitutional-invariants.sh`.
- **Option C — Embed tradition-specific or philosophical terminology in `CONSTITUTION.md`:** Rejected; violates the secular, abstract engineering rule enforced by `tests/checks/constitutional-invariants.sh`.

## Decision

- Add Invariant #9 (**Metrics Observe, Never Target**) prohibiting weakened assertions, lowered floors, or unapproved waivers solely to satisfy a score or turn a check green.
- Add Invariant #10 (**Explicit Absence Over Silent Pass**) requiring unreadable inputs, skipped checks, or missing tools to be reported as incomplete coverage (unknown or failed), never as clean, passing, or unused.
- Enforce presence of both invariant titles in `tests/checks/constitutional-invariants.sh`.
- `[Why: keeps public core invariants concise, secular, and directly testable while closing two high-frequency agent failure modes.]`
- `[Revisit if: automated gates replace any manual check for waiver growth or skipped-step reporting, or a future ADR consolidates constitutional invariants.]`

## Consequences

- `template/CONSTITUTION.md` remains 14 lines (limit 40) and stays free of literary or scriptural citations.
- Root `CONSTITUTION.md` (symlinked into `template/`) and every newly stamped project inherit both invariants automatically.

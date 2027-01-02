---
kind: decision
status: accepted
date: "2027-01-02"
last_reviewed: "2027-01-02"
deciders: ["kaiverse-io/founders"]
---

# ADR-022: Scenario UAT and Cross-Model Blind Witness PR Evidence

## Context

The PR template asked for a Blind Witness review, but `check_outcomes.py --pr-gate` only required `## Verification & Safety` to be non-empty. An unticked box, a missing review, or a `feat:` PR with no scenario-level result all passed (`#116`, `#118`).

## Options Considered

- **(a)** Keep the checklist advisory.
- **(b)** Have the gate check the PR body for structured evidence.
- **(c)** Call reviewer models from CI and verify their verdicts, which needs provider secrets (`ADR-016` keeps the default zero-secret).

## Decision

Option (b). On every non-skipped PR the gate rejects unticked boxes and requires a `Blind Witness:` line holding `APPROVE <7-40 hex SHA>` or `human-authored`. On `feat:` PRs it also requires a `## Scenario UAT` table with one fully filled 5-column row. Text inside HTML comments or code fences is not evidence, duplicate evidence sections are rejected, and every `Blind Witness:` record must be a valid single line, optionally with a parenthetical reviewer note. The checks live in `pr_gate_evidence.py`.

- `[Why: a dedicated line is unambiguous; matching free text would let a ticked template sentence count as a verdict.]`
- `[Revisit if: a trusted runner can post signed review attestations (option c).]`

## Consequences

- The gate proves that evidence is recorded, not that it is true. It cannot tell who authored a change, which model reviewed it, or whether the SHA is the current head. `CODEOWNERS` review stays the merge authority.
- Open non-draft PRs in projects that run `copier update` must add the new line and, for `feat:`, the table.
- A new PR fails the gate until its review is recorded; editing the body re-runs it (`pull_request: edited`).

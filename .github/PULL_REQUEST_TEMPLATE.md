## Summary

<!-- What changed and why? Closes #... -->

## Customer & Outcome

- **Target Persona:** <!-- Required on feat: PRs: exact Persona from docs/explanation/customers.md (N/A only on non-feat PRs) -->
- **OUTCOMES.md KPI / Guardrail:** <!-- Required on feat: PRs: exact KPI or guardrail from OUTCOMES.md (N/A only on non-feat PRs) -->

## Scenario UAT

<!-- feat: PRs: fill at least 1 real row and delete this comment. Give hard results (command, eval score,
exit code), a visual/artifact link (or why it is non-visual), and what was Not Tested. No `|` inside cells. -->

| Scenario / Persona | Surface | Hard Validation / Eval | Visual / Artifact Proof | Not Tested |
| --- | --- | --- | --- | --- |
|  |  |  |  |  |

## Verification & Safety

<!-- Tick each box once it is true (or not applicable). Unticked boxes fail the PR gate. -->
- [ ] `just verify` / `just preflight` passed locally (and `ci` + `accept` + `adlc-gate` + `product-gate` green on GitHub Actions)
- [ ] Fresh-context Cross-Model Blind Witness sign-off (author model differs from reviewer, e.g. Claude + Codex) recorded below, or change is human-authored
- **Blind Witness:** <!-- `APPROVE <7-40 hex reviewed commit SHA>` plus reviewer model(s), or `human-authored` -->
- [ ] Human approval gates, spend caps, and trust boundaries preserved (`CONSTITUTION.md`)
- [ ] Root self-dogfooding, `docs/`, and ADRs updated where architecture or contracts changed
- [ ] Zero `Co-authored-by` trailers, zero `--no-verify`, zero downstream/internal repo names

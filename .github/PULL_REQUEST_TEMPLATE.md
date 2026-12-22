## Summary

<!-- What changed and why? Closes #... -->

## Customer & Outcome

- **Target Persona:** <!-- Required on feat: PRs: exact Persona from docs/explanation/customers.md (N/A only on non-feat PRs) -->
- **OUTCOMES.md KPI / Guardrail:** <!-- Required on feat: PRs: exact KPI or guardrail from OUTCOMES.md (N/A only on non-feat PRs) -->

## Verification & Safety

- [ ] `just verify` / `just preflight` passed locally (and `ci` + `accept` + `adlc-gate` + `product-gate` green on GitHub Actions)
- [ ] Agent-authored PRs include fresh-context Blind Witness review (`APPROVE`) and reviewed commit SHA
- [ ] Human approval gates, spend caps, and trust boundaries preserved (`CONSTITUTION.md`)
- [ ] Root self-dogfooding, `docs/`, and ADRs updated where architecture or contracts changed
- [ ] Zero `Co-authored-by` trailers, zero `--no-verify`, zero downstream/internal repo names

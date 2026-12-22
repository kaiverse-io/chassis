---
kind: decision
status: accepted
date: "2026-12-22"
last_reviewed: "2026-12-22"
deciders: ["kaiverse-io/founders"]
---

# ADR-018: OTel GenAI `v0.1.0` Parity, OWASP `ASI01`–`ASI10` Probes, and Non-`feat:` PR Hygiene

## Context & Primary-Source Findings

`v0.30.0` closes `#99`, `#100`, and `#103`:

1. **OpenTelemetry GenAI Semantic Conventions (`open-telemetry/semantic-conventions-genai` `v0.1.0`, published `2026-11-21`):**
   - **Merged upstream:** PR `#219` (`gen_ai.conversation.id` must never be synthesized from random UUID/hash) and PR `#220` / `SEP-414` (unprefixed `traceparent`, `tracestate`, `baggage` in MCP `params._meta`).
   - **Closed unmerged:** PR `#262` (`gen_ai.run_guardrail.*` / `gen_ai.security.finding`) was closed with `merged: false`. Guardrail findings therefore use explicit non-OTel namespace `chassis.security.finding` / `chassis.guardrail.*` instead of claiming unmerged `gen_ai.*` names as standard.
   - **Still open:** Issue `#309` (Causal Span Linking for LLM-Triggered Tool Execution).
2. **OWASP Agentic Top 10 (`ASI01`–`ASI10`) & Runtime Eval Fail-Closed Posture:**
   - Replaced the `id: echo` 3-category stub in `promptfoo.owasp-agentic.yaml.jinja` with `file://owasp_provider.py` exercising real `agent_contract` controls across all 10 categories (`--self-test` runs deterministically in `adlc-gate.yaml`).
   - `passk_gate.py` now fails closed on empty `golden/` directories unless `--allow-empty` is passed explicitly (`--require-provenance` still overrides `--allow-empty`).
3. **ETH Zurich `arXiv:2602.11988v3` Skill Ablation & Scale:**
   - Added stdlib-only `scripts/ablate_skills.py` computing pass-rate lift, `tokens_per_pass` delta, and rework-turn delta (`KEEP` / `PRUNE_CANDIDATE` / `REGRESS`).
   - Upgraded `scripts/check_dry.py` from `O(F^2)` pairwise comparison to an exact prefix-filter inverted index (zero false negatives) to keep `just preflight` fast on 25k–50k LOC repos.
   - Added opt-in `include_long_horizon_plans` (`PLANS.md` + `feature_list.json`), longitudinal telemetry in `collect_signals.py`, and vendor-neutral `docs/how-to/host-credential-broker.md` (covering `CVE-2026-136998` proxy hardening).
4. **Non-`feat:` PR Hygiene & CLI `gh` Contract (`#103`):**
   - `scripts/check_outcomes.py --pr-gate` now enforces non-empty `## Summary` and `## Verification & Safety` on all non-bot, non-draft PRs (skipping `dependabot[bot]`, `renovate[bot]`, `release-please[bot]`, and draft PRs) while preserving `OUTCOMES.md` Persona/KPI checks on `feat:` PRs.
   - `scripts/ci-remote` seeds Draft PRs with `.github/PULL_REQUEST_TEMPLATE.md` instead of `--fill`.

## Decision

- `[Why: Zero external runtime dependencies keep stamped libraries lightweight while enforcing verified v0.1.0 conventions, fail-closed eval gates, and consistent PR hygiene across both chassis root and stamped projects.]`
- `[Revisit if: open-telemetry/semantic-conventions-genai finalizes guardrail/finding spans (replacing PR #262) or issue #309 lands causal span linking.]`

## Consequences

- Root `chassis` dogfoods `check_outcomes.py`, `product-gate.yaml`, `PULL_REQUEST_TEMPLATE.md`, `ci-remote`, `check_dry.py`, `ablate_skills.py`, `collect_signals.py`, and `docs/how-to/host-credential-broker.md` via symlinks and concrete workflow mirrors.
- `tests/checks/preflight-scale-and-evals.sh`, `adlc-gate-mcp-poisoning-and-promptfoo.sh`, `runtime-agent-opt-in.sh`, `outcomes-contract.sh`, `harden-runner-trivy-slsa.sh`, and `adlc-dispatch-opt-in.sh` pin every contract in CI.

---
kind: outcomes-contract
status: active
last_reviewed: "2026-12-22"
---

# Chassis — Outcomes

> Source of truth for what success looks like in `chassis` itself. Dogfoods the same `OUTCOMES.md` +
> [docs/explanation/customers.md](docs/explanation/customers.md) contract enforced on every stamped project.

## Working backwards

Solo founders and small teams running multiple AI-assisted Python repositories need a single Copier template that ships hardened CI, security, quality, and agent-governance guardrails from commit 1 without drift or manual reconciliation.

## ICP & personas

- **Target ICP (Day-0 `observed`):** Solo founders and small engineering teams maintaining multiple AI-assisted Python repositories in parallel.
- **Non-ICP:** Zero-code static sites, non-Python monorepos needing bespoke polyglot toolchains in core, and heavy workflows breaking the ~2-minute `just accept` ceiling.

| Persona | Job to be done | Primary surface | Evidence |
| --- | --- | --- | --- |
| **Human Maintainer / Builder** | Run multiple fast-moving repos without hand-reconciling drift or babysitting agent PRs. | `copier copy` / `copier update`, `just accept`, `OUTCOMES.md`, `CODEOWNERS` | `observed` |
| **Interactive Dev Agent** | Write, test, and land changes accurately without burning context. | `AGENTS.md`, skills, `just preflight`, `just ci-remote` | `observed` |
| **Headless / Autonomous Worker Agent** | Execute scoped tasks in CI/cloud sandboxes with deterministic enforcement. | CI workflows, git hooks, `agent_contract/` | `observed` |
| **External OSS Adopter** | Evaluate, stamp, customize, and upgrade safely without template internals. | `README.md`, `docs/`, SemVer tags | `unknown` |
| **Tool-Driving Agent** | Safely drive stamped CLIs via `--json`, `mcp`, `guide`, `doctor`, and `guard`. | `agent_cli/`, `schemas/cli/`, `llms.txt` | `inferred` |

## North Star

- **North Star:** Stamped projects reach a **green first PR** with every guardrail intact, and keep receiving chassis improvements via `copier update` without silent drift.

## KPIs (3–5, HEART)

| KPI | Persona | HEART | Measured by | Baseline | Target | By |
| --- | --- | --- | --- | --- | --- | --- |
| **Harness parity** | Interactive Dev Agent, Headless / Autonomous Worker Agent | Task success | Seeded violations blocked pre-CI and 100% blocked in CI | `unknown` | 0 violations reach `main` | 2027-03-31 |
| **Copier update friction** | Human Maintainer / Builder | Retention | Conflicting files and hand-resolved hunks per release rollout | `unknown` | Median ≤ 1 conflicting file per update | 2027-03-31 |
| **Time-to-First-Green-PR** | Human Maintainer / Builder, External OSS Adopter | Adoption | Wall-clock from `copier copy` to green `just ci` + devcontainer | `unknown` | ≤ 30 min on clean machine | 2027-03-31 |
| **Guardrail and skill ROI** | Human Maintainer / Builder, Interactive Dev Agent | Engagement | Defects caught per gate/skill vs `just accept` seconds and tokens | `unknown` | `just accept` ≤ 150s; every skill active with T1 test | 2027-03-31 |

## Guardrail counter-metrics (1–3, pre-committed)

| Guardrail | Floor / ceiling | Measured by | On breach |
| --- | --- | --- | --- |
| **Acceptance runtime ceiling** | `just accept` ≤ ~2–3 min on `ubuntu-latest` | GitHub Actions `ci` job duration | Move heavy check behind opt-in Copier flag |
| **Zero fixable runtime CVEs** | 0 fixable HIGH/CRITICAL CVEs | Trivy `--ignore-unfixed` in `ci.yml` | Block merge until patched or pinned |
| **Self-dogfooding parity** | 100% core gates active at chassis root | Root `justfile` + `ci.yml` + `adlc-gate.yaml` | Block PR until root parity matches template |

## Discovery & assumption log

| Assumption | Persona | Evidence | Test / Signal | Status / Changed |
| --- | --- | --- | --- | --- |
| Harness configs are trust-gated; CI + git hooks are the unconditional floor | Interactive Dev Agent, Headless / Autonomous Worker Agent | `observed` | Cloud CI runs enforce full gates without interactive trust | Confirmed (v0.26–v0.29) |
| Light `OUTCOMES.md` + `customers.md` contracts prevent feature-only checklists | Human Maintainer / Builder, Interactive Dev Agent | `hypothesis` | Count stamped repos active before first `feat:` PR | Enforced by `check_outcomes.py` |
| Opt-in heavy modules keep `just accept` fast enough to run every PR | Human Maintainer / Builder | `inferred` | `ci/just ci + just accept` completes in ~2m | Active guardrail |

## Sunset and prune triggers

- Any KPI that does not change a decision across two release cycles is removed.
- Any gate or skill with zero caught defects across two release cycles or zero active callers is pruned.
- Any Copier flag with zero downstream adoption across two releases is removed via ADR amendment.

---
kind: explanation
status: proposed
owner: founder
last_reviewed: 2026-12-07
---

# Chassis meta-KPIs

Chassis ships an [OUTCOMES.md](../../template/OUTCOMES.md.jinja) slot to every stamped project;
this is chassis's own. Four KPIs, each targeting specific personas in [customers.md](customers.md),
paired with a counter-metric so no one number can be improved by quietly worsening another.
Baselines are mostly **unmeasured today** — that is stated, not guessed. Measuring them in week 1
is the first action.

## North Star

A stamped project reaches a **green first PR** with every guardrail intact, and keeps receiving
chassis improvements without a human reconciling drift by hand.

## The four KPIs

| KPI | Persona served | Measured by | Baseline | Target | Counter-metric (do not worsen) |
| --- | --- | --- | --- | --- | --- |
| **1. Harness parity** — gate and defect escape across Antigravity, Claude Code, Codex, goose | Interactive Dev Agent, Headless Worker Agent | Fixed set of seeded violations (force-push, `--no-verify`, weakened gate, secret, credential-store read); count how many each harness's stamped config blocks *before* CI. CI-only enforcement is the floor. | Unmeasured end-to-end. Known: Antigravity and Claude Code run `workflow_guard.py` hooks; Codex has `.codex/rules/` prefix denies; goose has `GOOSE_MODE` only (coarser). | Zero violations reach `main` on any harness; per-harness pre-CI block rate reported, not hidden | Config surface: no per-harness rule that CI does not also enforce |
| **2. `copier update` friction** — drift rate across downstream repos | Human Maintainer / Builder | Per downstream update: conflict files, hand-resolved hunks, and diffs reverted. Count per release. | Unmeasured (few downstreams) | Median ≤ 1 conflicting file per update; no silently lowered ratchet | Release cadence: do not slow releases to hide conflicts |
| **3. Time-to-First-Green-PR** — `copier copy` to a working devcontainer and a green `just ci` | Human Maintainer / Builder, External OSS Adopter | Wall-clock from `copier copy` to first green `just ci` on a stamped project, on a clean machine | Unmeasured. `just accept` covers stamp + `just ci` but not the devcontainer build. | One sitting (≤ 30 min, devcontainer build included) | Gate strength: no gate removed to hit the time |
| **4. Guardrail and skill ROI vs. overhead** | Human Maintainer / Builder, Interactive Dev Agent, Headless Worker Agent | Per gate or skill: defects caught (or `lift` from `evals/`) divided by cost — added `just accept` seconds and tokens loaded per session | `just accept` ≈ 2 min ceiling; token cost unmeasured | `just accept` stays ≤ ~2 min; every skill shows `lift > 0` or is pruned | Escaped defects: pruning must not raise KPI 1 |

## Rules

- **The 2-minute ceiling is a guardrail, not a KPI.** If a feature pushes `just accept` over it,
  the feature becomes opt-in (a Copier flag), as `include_iac`, `has_runtime_agent`, and `has_cli` did.
- **Prune on evidence.** A gate that has caught nothing across two release cycles, or a skill
  with `lift <= 0`, is a removal candidate — see
  [skill lifecycle principles](skill-lifecycle-principles.md).
- **No second source of truth.** Measurements live where they are produced (CI logs,
  `evals/`, release notes); this page names them, it does not copy numbers.

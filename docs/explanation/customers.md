---
kind: explanation
status: active
owner: maintainer
last_reviewed: 2026-12-22
---

# Chassis customers, ICP, and discovery log

Chassis treats **the template itself as a product**. Its customers are the repositories stamped from it and the humans and agents operating inside them. Measuring gates without naming *who* they serve hides whether a feature removes real friction or adds tax.

## Ideal Customer Profile (ICP)

- **Primary segment (H0, current):** Solo founders and small engineering teams maintaining multiple AI-assisted Python repositories in parallel, where coding agents ship changes fast enough that guardrails bolted on after commit 1 arrive too late.
- **Horizon 1 (future):** External open-source adopters and multi-team maintainers who clone or adopt the template without prior context on its internal conventions.
- **Non-ICP (deliberately out of scope):** Zero-code static sites, non-Python monorepos needing bespoke polyglot toolchains in the core stamp, and heavy enterprise workflows that break the ~2-minute `just accept` ceiling.

## Personas

| Persona | Horizon | Job to be done | Primary surface | What success looks like |
| --- | --- | --- | --- | --- |
| **1. Human Maintainer / Builder** | H0 (now) | Run multiple fast-moving repos without hand-reconciling drift or babysitting agent PRs. | `copier copy` / `copier update`, `just accept`, `OUTCOMES.md`, PR reviews, `CODEOWNERS` | Low merge/conflict overhead per `copier update`; bugs caught in CI, not production; clear opt-in flags. |
| **2. Interactive Dev Agent** | H0 (now) | Write, test, and land changes accurately in Antigravity, Claude Code, Codex CLI, Cursor, or goose without burning context. | `AGENTS.md`, `OUTCOMES.md`, skills, `just preflight` / `just test-fast` / `just ci-remote` | Unambiguous failure messages, lean context footprint, zero hidden rewriters, fast local checks. |
| **3. Headless / Autonomous Worker Agent** | H0 (now) | Execute scoped engineering tasks inside CI or cloud sandboxes where no human can click interactive trust prompts. | CI workflows, `git` hooks, `just verify`, `evals/`, `agent_contract/` | 100% deterministic CI enforcement (no reliance on interactive harness trust dialogs); machine-readable pass/fail gates. |
| **4. External OSS Adopter** | H1 (future) | Evaluate, stamp, customize, and upgrade a project safely without reading template internals. | `README.md`, Diátaxis `docs/`, release notes, SemVer tags | Working devcontainer and green first PR in one sitting; non-breaking `copier update` upgrades. |
| **5. Tool-Driving Agent** | H0 / H1 | Safely drive stamped CLI tools via `commands --json`, `mcp`, `guide`, `doctor`, and `guard`, halted at `exit 4` on `person`/`spend` boundaries. | `commands --json`, `mcp`, `guide`, `doctor`, `guard`, `schemas/cli/`, `llms.txt` | Machine-readable JSON envelopes and schemas; deterministic exit codes `0..4`; zero unguarded `person`/`spend` invocations. |

## Discovery & Assumption Log

Every claim about customer behavior carries an explicit evidence tag (`observed`, `inferred`, `hypothesis`, `unknown`) so product bets are never confused with verified facts.

| ID | Assumption / Claim | Persona | Evidence | Test / Signal | Status |
| --- | --- | --- | --- | --- | --- |
| A1 | Interactive harness configs (`.agents/hooks.json`, `.claude/`, `.codex/`, `GOOSE_MODE`) are trust-gated and can be bypassed in headless or untrusted sandboxes; CI + git hooks are the unconditional floor. | Interactive Dev Agent, Headless / Autonomous Worker Agent | `observed` | Inspecting harness docs & sandbox runs (see [design.md](design.md#harness-neutrality-whats-guaranteed-vs-whats-harness-specific)) | Confirmed — drives CI-first gate architecture |
| A2 | Stamping a template past a ~2-minute `just accept` runtime slows iteration enough that maintainers stop running acceptance checks or bypass them. | Human Maintainer / Builder | `inferred` | `just accept` wall-clock timing; prompted making heavy checks opt-in (`include_iac`, `has_runtime_agent`, `has_cli`) | Active guardrail in [OUTCOMES.md](../../OUTCOMES.md) |
| A3 | Keeping `OUTCOMES.md` + `customers.md` slots light (< ~120 lines) causes projects to record Day-0 user hypotheses instead of shipping feature-only checklists. | Human Maintainer / Builder, Interactive Dev Agent | `hypothesis` | Count stamped repos that fill `OUTCOMES.md` + assumption log before first feature PR | Unmeasured — track across next 3 stamped projects |
| A4 | `copier update` produces ≤ 1 conflicting file per release when project customizations stay inside dedicated slots (`src/`, `evals/`, `docs/`, `OUTCOMES.md`). | Human Maintainer / Builder | `unknown` | Count actual conflict files and manual hunks per release rollout | Unmeasured — baseline in next release cycle |
| A5 | Headless worker agents need explicit machine-readable runtime contracts (`has_runtime_agent`, `pass^k`, `ifc.py`, `just verify`) rather than prose checklists in `AGENTS.md`. | Headless / Autonomous Worker Agent | `inferred` | Observed silent gate gaps when rules lived only as prose or dev-time coaching prompts | Implemented (`OUTCOMES.md`, `has_runtime_agent`, `ifc.py`, `promptfoo.owasp-agentic.yaml`) and rolled out across stamped runtime repos (`v0.26`–`v0.27`) |
| A6 | External adopters can go from `copier copy` to a built devcontainer and green `just ci` in ≤ 30 minutes without maintainer assistance. | External OSS Adopter | `unknown` | Clean-machine timing test on a non-maintainer environment | Unmeasured — deferred to H1 onboarding pass |
| A7 | Agents driving CLIs need machine-readable manifests, deterministic exit codes, answer schemas, and hook guards more than prose documentation. | Tool-Driving Agent | `inferred` | Observed ad-hoc text scraping and accidental side-effect invocations on CLIs lacking `agent_cli` manifests/guards | Implemented (`has_cli`, `agent_cli/`, `schemas/cli/`, `llms.txt`) and rolled out across stamped CLI repos (`v0.26`–`v0.27`) |

## Evolution Log

| Date | What changed | Evidence that drove it |
| --- | --- | --- |
| 2026-12-02 | Initial `customers.md` baseline: formalized the 3 H0 personas + H1 external adopter, added evidence-tagged assumption log, and mapped [OUTCOMES.md](../../OUTCOMES.md) per persona. | Multi-repo maintenance friction, headless worker emergence, and Day-0 product framing alongside `OUTCOMES.md`. |
| 2026-12-04 | Added **Persona 5: Tool-Driving Agent** (`H0 / H1`) and assumption `A7` (`inferred`) for CLI-driving agents alongside opt-in `has_cli`. | Recurring failure modes when agents drive product CLIs without structured manifests, exit codes `0..4`, schemas, or fail-closed `guard` hooks. |
| 2026-12-07 | Added Antigravity (`.agents/hooks.json` + `workflow_guard.py`) to Persona 2 / `A1`, retired zero-lift prose skills in favor of deterministic anti-slop/taint/IFC/supply-chain gates (`v0.26`–`v0.27`), and completed downstream rollout of `A5` and `A7`. | Controlled ablation runs showing 2.88x token overhead with 0.0 lift on bloated prose skills versus deterministic AST, SAST taint, IFC, and supply-chain checks. |
| 2026-12-22 | Shipped `v0.29.0` consolidating hardening, full root self-dogfooding parity, `ADR-017` secret-free devcontainers, `ub-mode` CRAP/DRY/mutation gates, `ADR-018` OTel GenAI `v0.1.0` telemetry, executable `OWASP ASI01`–`ASI10` probes, fail-closed `pass^k`, `ablate_skills.py`, and non-`feat:` PR hygiene (`#104`–`#109`). | `observed` — CI runs green across all 5 workflows, `0` fixable Trivy CVEs, and `0.796s` 25k-LOC `check_dry.py` benchmark. |

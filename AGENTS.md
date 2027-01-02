---
kind: agent-context
status: active
last_reviewed: 2026-12-22
---

# Chassis — Agent Context

> Copier template (`copier copy gh:kaiverse-io/chassis <dest> --trust`) stamping new projects with AI-native guardrails. Dogfoods its own gates; `CLAUDE.md` symlinks here.

## What this repo ships ([docs/explanation/design.md](docs/explanation/design.md))

- **Guardrails & Ratchets (Buckets A/B):** `AGENTS.md` (<=120 lines, machine-verifiable `Rule-to-enforcer map`), `CONSTITUTION.md`, `OUTCOMES.md` + `customers.md` (`scripts/check_outcomes.py` & `product-gate.yaml`), ruff/mypy/import-linter (4 active day-0 contracts), `scripts/check_anti_slop.py` + `scripts/check_doc_truth.py` + `scripts/check_chassis_parity.py` + `scripts/check_crap.py` + `scripts/check_dry.py` + `scripts/mutate_diff.py` + `scripts/check_formal_models.py` + `scripts/check_mcp_and_skills.py`, vendored SHA-256-pinned opengrep rules, gitleaks, `zizmor` + `osv-scanner` + `harden-runner`, conventional commits, `CODEOWNERS`, Diátaxis docs, `just ci-arch`, `.agents/hooks.json` + `.claude/settings.json` (`workflow_guard.py` + `workflow_guard_rules.py` + `surface_router.py`), secret-free capability-dropped `.devcontainer/` + opt-in `init-firewall.sh` (`ADR-017`), and `runtime-image.yaml` (Trivy + SLSA).
- **On-demand & Eval Slots (Buckets C/D):** Cockpit (`codeburn`, `abtop`, `graphify`, `ctx`), 6 default lean skills (`/adversarial-audit`, `/dev-coach`, `/open-code-review-delegate`, `/research`, `/state-machine-audit`, `/ub-mode`), `just ci-remote`, `adlc-gate.yaml`, and Copier opt-ins (`copier.yml`).
- **Structure:** `template/` (Copier Jinja2 source), `tests/checks/` (`just accept` acceptance suite), `docs/` (Diátaxis + ADRs), `scripts/` (`bootstrap-global-harness.sh` + root symlinks), and root `.devcontainer/` + `.claude/` + `.agents/`.

## Template symlinks vs standalone files

Zero-project-content cockpit/config files at chassis root are symlinks into `template/` so bugfixes apply simultaneously to chassis and every future stamp:
`.devcontainer/post-create.sh`, `.hadolint.yaml`, `.claude/settings.json`, `.claude/skills`, `.claude/hooks/session-start-cockpit.sh`, `.codex`, `CONSTITUTION.md`, `.agents/hooks.json`, `.agents/skills/{adversarial-audit,open-code-review-delegate,research,state-machine-audit,ub-mode}`, `.agents/skills/dev-coach/{SKILL.md,scripts}`, `scripts/{workflow_guard,workflow_guard_rules,surface_router,check_anti_slop,check_doc_truth,check_outcomes,pr_gate_evidence,pr_gate_skips,check_chassis_parity,check_crap,check_dry,check_formal_models,ablate_skills,check_mcp_and_skills,ocr_preview}.py`, `docs/decisions/adrs/adr-000-madr-template.md`, `docs/how-to/host-credential-broker.md`, and `docs/explanation/harness-and-cockpit.md`.
`.devcontainer/{Dockerfile,devcontainer.json,docker-compose.yml}` stay concrete root mirrors matching `template/.devcontainer/` (verified in CI), and `.agents/memory/MEMORY.md` holds chassis's own accumulated memory.

## Rule-to-enforcer map

| Rule | Enforced by |
|---|---|
| Generic only / zero downstream names, local paths, or session IDs | `just:ci-lint`, `script:scripts/check_doc_truth.py` |
| Anti-slop: `<=8%` comments, rationale on suppressions, BiDi scan, `.md` hygiene | `script:scripts/check_anti_slop.py`, `opengrep:agent-no-bare-noqa`, `opengrep:agent-no-bare-type-ignore` |
| Active `OUTCOMES.md` + `docs/explanation/customers.md`, non-`feat:` & `feat:` PR gate | `just:_ci-outcomes`, `script:scripts/check_outcomes.py` |
| Zero structural AST duplication (`DRY < 0.8`) across Python scripts | `just:_ci-dry`, `script:scripts/check_dry.py` |
| Parity floor (`mypy`, `banned-api`, `protected_paths`), CRAP, diff mutation, Quint & Dockerfile SAST | `script:scripts/check_chassis_parity.py`, `script:scripts/check_crap.py`, `script:scripts/check_formal_models.py` |
| Conventional Commits, zero `Co-authored-by`, no direct `main` push, no `--no-verify` | `just:_ci-commits`, `script:scripts/check-no-push-main.sh`, `script:scripts/workflow_guard.py`, `opengrep:agent-no-skip-verify` |
| MCP/skill poisoning scan (`MCP03`/`MCP09`) & delegated `ocr` preview | `script:scripts/check_mcp_and_skills.py`, `just:_ci-skills` |
| Workflow integrity & ruff ruleset parity with `template/pyproject.toml.jinja` | `just:_ci-gate-integrity`, `just:_ci-rule-enforcers` |
| Significant architectural trade-offs recorded in `docs/decisions/adrs/` before code | `just:_ci-docs-arch` |

## Hard rules

- **Generic only / zero consuming-project references:** Never add project-specific rules or name downstream repos anywhere in `chassis`; downstream specifics belong in those repos.
- **Forbidden:** `--no-verify`, bare `# noqa` / `# type: ignore`, hardcoded secrets, project-specific rules/names in `template/`, and `Co-authored-by` commit trailers.

## Workflow & memory

- **Research before implementing an issue:** treat its claims and proposed solution as hypotheses. Re-check them on `HEAD`, compare options including no change, and post the findings on the issue before coding. If the premise fails, stop and report; that is a valid result.
- **Thin & self-dogfooding:** Use `just preflight` (<1s local gate) and `just review-preview` (Alibaba OCR delegation mode); create PRs with `gh pr create --body-file` matching `.github/PULL_REQUEST_TEMPLATE.md` (`## Summary`, `## Customer & Outcome`, `## Scenario UAT`, `## Verification & Safety`). CI validates `just ci`, `adlc-gate.yaml`, `product-gate.yaml`, `devcontainer build`, `runtime-image` Trivy smoke, and `just accept`.
- **Agent memory & friction:** `.agents/memory/` is git-tracked and **public** (one file per insight + `MEMORY.md` index). Log recurring friction to `.agents/memory/papercuts.md` for `/dev-coach`.

<!-- cockpit-section:start (kept in sync with template/AGENTS.md.jinja — see justfile ci-lint) -->
## AI-usage cockpit & coaching

- Detail: [docs/explanation/harness-and-cockpit.md](docs/explanation/harness-and-cockpit.md). Harness sandboxes require human trust; CI + git remain the floor.
- `just metrics` / `just monitor` run inside devcontainers; the session-start hook reports whether `graphify` and `ctx` are present.
- Run `/dev-coach` periodically (or after corrections) to promote `.agents/memory/papercuts.md` lessons into deterministic checks first and `AGENTS.md` last.
<!-- cockpit-section:end -->

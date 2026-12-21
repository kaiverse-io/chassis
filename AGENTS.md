---
kind: agent-context
status: active
last_reviewed: 2026-12-07
---

# Chassis — Agent Context

> Copier template (`copier copy gh:kaiverse-io/chassis <dest> --trust`) stamping new projects with AI-native guardrails. Dogfoods its own gates; `CLAUDE.md` symlinks here.

## What this repo ships ([docs/explanation/design.md](docs/explanation/design.md))

- **Guardrails & Ratchets (Buckets A/B):** `AGENTS.md` (<=120 lines, machine-verifiable `Rule-to-enforcer map`), `CONSTITUTION.md`, `OUTCOMES.md` + `customers.md` ratchets & `feat:` PR product-gate, ruff/mypy/import-linter (4 active day-0 contracts), `scripts/check_anti_slop.py` + `scripts/check_doc_truth.py` + `scripts/mutate_diff.py` + `scripts/check_formal_models.py` + `scripts/check_mcp_and_skills.py`, vendored SHA-256-pinned opengrep taint/hygiene rules, gitleaks, `zizmor` + `osv-scanner` + `harden-runner`, conventional commits, `CODEOWNERS`, Diátaxis docs, `just ci-arch` (`grimp`-checked), `.agents/hooks.json` + `.claude/settings.json` (`workflow_guard.py` + `surface_router.py`), `runtime-image.yaml` (Trivy + SLSA provenance), and per-harness config.
- **On-demand & Eval Slots (Buckets C/D):** Cockpit (`codeburn`, `abtop`, `graphify`, `ctx`), default lean skills (`/adversarial-audit`, `/dev-coach`, `/open-code-review-delegate`, `/research`, `/state-machine-audit`), `just ci-remote`, `evals/dev/` ablation gate, `adlc-gate.yaml`, and Copier opt-ins (`copier.yml`).
- **Structure:** `template/` (Copier Jinja2 source), `tests/checks/` (`just accept` acceptance suite), `docs/` (Diátaxis + ADRs), `evals/` (`governance-ab/` + cockpit evals), `scripts/` (`bootstrap-global-harness.sh`), and root `.devcontainer/` + `.claude/` + `.agents/`.

## Template symlinks vs standalone files

Zero-project-content cockpit/config files at chassis root are symlinks into `template/` so bugfixes apply simultaneously to chassis and every future stamp:
`.devcontainer/post-create.sh`, `.claude/settings.json`, `.claude/skills`, `.claude/hooks/session-start-cockpit.sh`, `.claude/hooks/log-skill-run.sh`, `.codex`, `CONSTITUTION.md`, `.agents/hooks.json`, `.agents/skills/{adversarial-audit,open-code-review-delegate,research,state-machine-audit}`, `.agents/skills/dev-coach/{SKILL.md,scripts}`, `scripts/{workflow_guard,workflow_guard_rules,surface_router,check_anti_slop,check_doc_truth,check_mcp_and_skills}.py`, `docs/decisions/adrs/adr-000-madr-template.md`, and `docs/explanation/harness-and-cockpit.md`.
`.devcontainer/{devcontainer.json,docker-compose.yml}` stay separate concrete instantiations (`..:/workspaces/<project>:cached`), and `.agents/memory/MEMORY.md` holds chassis's own accumulated memory.

## Hard rules

- **Generic only / zero consuming-project references:** Never add project-specific rules or name downstream repos anywhere in `chassis`; downstream specifics belong in those repos.
- **Forbidden:** `--no-verify`, bare `# noqa` / `# type: ignore`, hardcoded secrets, project-specific rules/names in `template/`, and `Co-authored-by` commit trailers.

## Workflow & memory

- **Thin & self-dogfooding:** Use `just preflight` (<1s local gate) and `just review-preview` (Alibaba OCR delegation mode); CI validates `just ci` (`ci-lint` + `ci-secrets`, including full stamped ruff rules/format, `lychee`, `_ci-file-size`, `_ci-skills`, `cockpit-section`, `check_doc_truth.py`, and `adlc-gate.yaml`) and `just accept` (stamps committed `HEAD` via `--vcs-ref=HEAD`; run full acceptance in CI or devcontainers).
- **Agent memory & friction:** `.agents/memory/` is git-tracked and **public** (one file per insight + `MEMORY.md` index). Log recurring friction to `.agents/memory/papercuts.md` for `/dev-coach`.

<!-- cockpit-section:start (kept in sync with template/AGENTS.md.jinja — see justfile ci-lint) -->
## AI-usage cockpit & coaching

- Detail: [docs/explanation/harness-and-cockpit.md](docs/explanation/harness-and-cockpit.md). Harness sandboxes require human trust; CI + git remain the floor.
- `just metrics` / `just monitor` run inside devcontainers; the session-start hook reports whether `graphify` and `ctx` are present.
- Run `/dev-coach` periodically (or after corrections) to promote `.agents/memory/papercuts.md` lessons into deterministic checks first and `AGENTS.md` last.
<!-- cockpit-section:end -->

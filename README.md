# chassis

[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Copier](https://img.shields.io/badge/copier-9.x-blue.svg)](https://copier.readthedocs.io/)
[![Release](https://img.shields.io/github/v/release/kaiverse-io/chassis?display_name=tag)](https://github.com/kaiverse-io/chassis/releases)
[![CI](https://github.com/kaiverse-io/chassis/actions/workflows/ci.yml/badge.svg)](https://github.com/kaiverse-io/chassis/actions/workflows/ci.yml)

**chassis exists so a project's safety and quality floor doesn't depend on which harness or LLM the agent working on it happens to be** — a [Copier](https://copier.readthedocs.io/) template that stamps AI-native Python projects with guardrails from commit 1, not bolted on after an agent has already shipped a few hundred unguarded lines.

Stamp once; every gate is already there. Improve the chassis; `copier update` flows the change into every stamped project as a real diff. Full reasoning: [design doc](docs/explanation/design.md).

That guarantee currently has two tiers, and we'd rather say so than overclaim it. What runs in CI and git — Guardrails, Ratchet — holds no matter which agent, harness, or human touched the repo: it checks the diff, not who wrote it. Governance now has a real adapter per harness — `.agents/hooks.json` (Antigravity), `.claude/settings.json` (Claude Code), `.codex/config.toml` + `.codex/rules/` (Codex CLI), `GOOSE_MODE` (goose), backed by `scripts/workflow_guard.py` — but each is trust-gated or coarser than CI, so it's real, working enforcement, not yet a second unconditional floor. See [Harness neutrality: what's guaranteed vs. what's harness-specific](docs/explanation/design.md#harness-neutrality-whats-guaranteed-vs-whats-harness-specific) for the exact split and where it's headed.

## Quick start

Requires Copier (`pip install copier` or `uvx copier`) and Docker for the devcontainer.

```bash
copier copy gh:kaiverse-io/chassis path/to/new-project --trust
```

`--trust` is required by Copier 9.x for this template's `_tasks` (`git init`, `uv sync`, `pre-commit install`). Only pass it for templates you actually trust.

Default license answer: **Apache-2.0** (MIT and Proprietary remain available).

Open the result in a devcontainer and you have a linted, tested, guardrailed project before writing a line of your own code.

```bash
cd path/to/stamped-project
copier update --trust    # pulls the latest *tag*, not main HEAD
```

## What you get

| Bucket | Behavior | Contents |
|---|---|---|
| **A — Guardrails** | Blocks commit / CI when wrong is always wrong | `AGENTS.md` (`<=120` lines, machine-checked `Rule-to-enforcer map`), `CONSTITUTION.md`, `OUTCOMES.md` + `customers.md` `CODEOWNERS` & `feat:` PR product-gate, `docs/feature-map.md` proof gate (`check_feature_map.py`), ruff + strict mypy, 4 day-0 `.importlinter` contracts (incl. vendor-free `core/`), `scripts/check_anti_slop.py` (AST assertion-theatre/mock gate, `<=8%` comment ceiling, rationale-required suppressions, `.md` sprawl gate), `scripts/mutate_diff.py` (`just ci-mutate-diff`), `scripts/check_formal_models.py`, `scripts/check_mcp_and_skills.py` (MCP03/MCP09 poisoning scan), vendored SHA-256-pinned Opengrep taint + self-weakening + prompts-as-code rules, `gitleaks`, `zizmor` + `osv-scanner` + `step-security/harden-runner`, Conventional Commits & zero `Co-authored-by` gate, root & path `CODEOWNERS` (`codeowners_handle`), Diátaxis docs, `ARCHITECTURE.md` `grimp` coverage (`just ci-arch`), sub-second `just preflight` / `just test-fast` / `just verify` / `just ci-remote`, Layer-1 `runtime-image.yaml` (Trivy `HIGH,CRITICAL` gate + SLSA build provenance), 4-layer devcontainer, per-harness Governance (`.agents/hooks.json`, `.claude/settings.json`, `.codex/config.toml` + rules, `GOOSE_MODE`, `scripts/workflow_guard.py`) |
| **B — Ratcheting** | Present from day one; thresholds only rise | Coverage floor (`coverage_fail_under`, default `0`), complexity & comment-density ceilings, optional `.anti-slop-baseline.txt` brownfield diff-ratchet, active `OUTCOMES.md` + `customers.md` assumption/KPI ratchets |
| **C — On-demand** | Installed, never blocking | [AI-usage cockpit](docs/explanation/ai-usage-cockpit.md): `codeburn`, `abtop`, AI Engineer Coach *(opt-in)*, `graphify`, `ctx`; default lean skills `/adversarial-audit`, `/dev-coach`, `/research`, `/state-machine-audit`; deterministic router `scripts/surface_router.py`; machine-global bootstrap `scripts/bootstrap-global-harness.sh` (`~/.agents/`); plus opt-in features via the Copier flags below |
| **D — Wired-but-waiting** | Slot exists; no-op until input exists | `evals/dev/` skill ablation gate (`just eval-gate`, with provenance checks), diff-aware `adlc-gate.yaml` (MCP/skill scan & Blind-Witness check), plus opt-in `evals/runtime/` `pass^k` & Promptfoo `owasp:agentic` red-team gates (`has_runtime_agent`) |

### Copier options & opt-in flags

All heavy or opinionated capabilities default to **`false`** (`default` stamps keep `just accept` fast):

| Flag / Option | Default | What it enables |
|---|---|---|
| `coverage_fail_under` | `0` | Initial `pytest-cov` floor (`0`–`100`) stamped into `pyproject.toml` and `justfile` ([ADR-005](docs/decisions/adrs/adr-005-coverage-fail-under-stamp.md)) |
| `codeowners_handle` | `github_owner` | GitHub user or `org/team` handle (without `@`) written to `CODEOWNERS` |
| `include_ts` | `false` | TypeScript devcontainer cache & VS Code tooling (scaffolds no TS files) |
| `include_iac` | `false` | Deterministic OpenTofu/Terraform `just ci-infra` gates + IaC OPA/Opengrep rules |
| `install_ai_coach` | `false` | Builds AI Engineer Coach VS Code extension from upstream source at pinned commit |
| `enable_docker_outside_of_docker` | `false` | Forwards host `docker.sock` inside the devcontainer |
| `include_ub_mode` | `false` | Pinned `just crap` / `just dry` / `just mutate` quality gates ([ADR-008](docs/decisions/adrs/adr-008-ub-mode-and-pinned-quality-tools.md); prose skill retired) |
| `include_security_audit` | `false` | Deprecated flag kept for `copier update` compatibility (replaced by default lean `/adversarial-audit`; [ADR-012](docs/decisions/adrs/adr-012-security-audit-skill.md)) |
| `include_docs_drafter` | `false` | `/docs-drafter` verified-facts FAQ and customer-wiki drafting skill |
| `include_likec4` | `false` | LikeC4 Architecture-as-Code slot (`docs/architecture/model.c4` + `just arch-validate`) |
| `enable_release_automation` | `false` | Automated release PRs, `CHANGELOG.md`, and SemVer tags via `release-please` |
| `has_runtime_agent` | `false` | Plane-2 runtime-agent contract (`agent_contract/` caps, circuit breakers, resumable `to_dict`/`from_dict`, CaMeL/FIDES `ifc.py` taint lattice, MCP tool pinning, OTel provenance, `evals/runtime/` `pass^k` + Promptfoo `owasp:agentic` slot) |
| `has_cli` | `false` | Agent-friendly CLI contract (`agent_cli/`, NDJSON, schemas, `mcp`, `guard`, plugin export, `llms.txt`, hardening tests, [ADR-015](docs/decisions/adrs/adr-015-agent-cli-contract.md)) |
| `has_adlc_dispatch` | `false` | Opt-in Ready-for-Agent issue gate + GitHub ADLC dispatch workflow |

The cockpit closes the loop: session history (`ctx`), hook friction logs (`workflow_guard.py`), cost/context (`codeburn` / `abtop`), codebase graph (`graphify`), and `/dev-coach` turning recurring friction into deterministic checks first and `AGENTS.md` rules last — asked-for, never silent.

## Working on chassis itself

Chassis has a standalone devcontainer — clone this repo alone and reopen in container. `post-create.sh`, Claude Code settings/hooks, `.agents/hooks.json`, `dev-coach`, `scripts/{workflow_guard,surface_router,check_anti_slop}.py`, and `harness-and-cockpit.md` are **symlinks into `template/`**, so chassis dogfoods the identical cockpit and guards it ships. `just ci` lints the chassis; `just accept` stamps throwaway projects and runs all `tests/checks/*.sh` plus their `just ci` gates (~2 minutes ceiling — if slower, the chassis is too heavy).

## Versioning

SemVer tags + [`CHANGELOG.md`](CHANGELOG.md). Consumers resolve the **latest tag**, not `main`. Release process: [CONTRIBUTING.md](CONTRIBUTING.md#releasing-a-version).

## Documentation

- [Design](docs/explanation/design.md) — principles, two-plane model, A/B/C/D buckets, thin-chassis discipline
- [Meta-KPIs](docs/explanation/meta-kpis.md) — how chassis measures itself
- [Customers & ICP](docs/explanation/customers.md) — personas, evidence-tagged assumptions, and evolution log
- [AI-usage cockpit](docs/explanation/ai-usage-cockpit.md) — signal capture and the `/dev-coach` feedback loop
- [Harness & cockpit](docs/explanation/harness-and-cockpit.md) — per-harness governance adapters and daily cockpit usage
- [Skill lifecycle principles](docs/explanation/skill-lifecycle-principles.md) — skill promotion, ablation (`evals/dev/`), and pruning
- [Devcontainer persistence](docs/explanation/devcontainer-persistence.md) — Substrate caches and rebuild behavior
- [ADR log](docs/decisions/adrs/)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md).

## License

[Apache License 2.0](LICENSE)

Solo-maintained, used on real projects, evolving in the open. Pre-1.0 — bucket contents will keep growing as gaps show up in practice.

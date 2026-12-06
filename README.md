# chassis

[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Copier](https://img.shields.io/badge/copier-9.x-blue.svg)](https://copier.readthedocs.io/)
[![Release](https://img.shields.io/github/v/release/kaiverse-io/chassis?display_name=tag)](https://github.com/kaiverse-io/chassis/releases)
[![CI](https://github.com/kaiverse-io/chassis/actions/workflows/ci.yml/badge.svg)](https://github.com/kaiverse-io/chassis/actions/workflows/ci.yml)

**chassis exists so a project's safety and quality floor doesn't depend on which harness or LLM the agent working on it happens to be** — a [Copier](https://copier.readthedocs.io/) template that stamps AI-native Python projects with guardrails from commit 1, not bolted on after an agent has already shipped a few hundred unguarded lines.

Stamp once; every gate is already there. Improve the chassis; `copier update` flows the change into every stamped project as a real diff. Full reasoning: [design doc](docs/explanation/design.md).

That guarantee currently has two tiers, and we'd rather say so than overclaim it. What runs in CI and git — Guardrails, Ratchet — holds no matter which agent, harness, or human touched the repo: it checks the diff, not who wrote it. Governance now has a real adapter per harness — `.claude/settings.json` (Claude Code), `.codex/config.toml` + `.codex/rules/` (Codex CLI), `GOOSE_MODE` (goose) — but each is trust-gated or coarser than CI, so it's real, working enforcement, not yet a second unconditional floor. The AI-usage cockpit remains Claude-Code-specific. See [Harness neutrality: what's guaranteed vs. what's harness-specific](docs/explanation/design.md#harness-neutrality-whats-guaranteed-vs-whats-harness-specific) for the exact split and where it's headed.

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
| **A — Guardrails** | Blocks commit / CI when wrong is always wrong | `AGENTS.md`, `CONSTITUTION.md`, `OUTCOMES.md` + `customers.md` CODEOWNERS & `feat:` PR product-gate, ruff + mypy, import-linter slot, opengrep self-weakening + prompts-as-code, gitleaks, conventional commits, root & path `CODEOWNERS` (`codeowners_handle`), Diátaxis docs, `prompts/` convention, `ARCHITECTURE.md` coverage (`just ci-arch`), `just test-fast` / `just verify`, Layer-1 `runtime-image.yaml` build workflow (with VCS revision labels), 4-layer devcontainer, per-harness Governance (`.claude/settings.json`, `.codex/config.toml` + rules, `GOOSE_MODE`) |
| **B — Ratcheting** | Present from day one; thresholds only rise | Coverage floor (`coverage_fail_under`, default `0`), complexity ceiling, active `OUTCOMES.md` + `customers.md` assumption/KPI ratchets |
| **C — On-demand** | Installed, never blocking | [AI-usage cockpit](docs/explanation/ai-usage-cockpit.md): `codeburn`, `abtop`, AI Engineer Coach *(opt-in)*, `graphify`, `ctx`; default lean skills `/adversarial-audit`, `/dev-coach`, `/research`, `/state-machine-audit` *(signal capture is agent-agnostic; loop-closing skills are Claude-Code-native today)*; deterministic router `scripts/surface_router.py`; plus opt-in features via the Copier flags below |
| **D — Wired-but-waiting** | Slot exists; no-op until input exists | `evals/dev/` skill ablation gate (`just eval-gate`, with provenance checks), ADLC agent-change gate, plus opt-in `evals/runtime/` `pass^k` gate (`has_runtime_agent`) |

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
| `has_runtime_agent` | `false` | Plane-2 runtime-agent contract (`agent_contract/`, OTel provenance, `evals/runtime/` `pass^k` gate) |
| `has_cli` | `false` | Agent-friendly CLI contract (`agent_cli/`, NDJSON, schemas, `mcp`, `guard`, `llms.txt`, [ADR-015](docs/decisions/adrs/adr-015-agent-cli-contract.md)) |
| `has_adlc_dispatch` | `false` | Opt-in Ready-for-Agent issue gate + GitHub ADLC dispatch workflow |

The cockpit closes the loop: session history (`ctx`), cost/context (`codeburn` / `abtop`), codebase graph (`graphify`), and `/dev-coach` turning signal into durable `AGENTS.md` rules — asked-for, never silent.

## Working on chassis itself

Chassis has a standalone devcontainer — clone this repo alone and reopen in container. `post-create.sh`, Claude Code settings/hooks, `dev-coach`, and `harness-and-cockpit.md` are **symlinks into `template/`**, so chassis dogfoods the identical cockpit it ships. `just ci` lints the chassis; `just accept` stamps throwaway projects and runs all `tests/checks/*.sh` plus their `just ci` gates (~2 minutes ceiling — if slower, the chassis is too heavy).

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

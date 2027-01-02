---
kind: explanation
status: active
audience: developer
last_reviewed: "2026-12-22"
---

# Architecture, Change Lifecycle & Proof of Value

This document gives the complete defense-ready view of how `chassis` enforces security, quality, and review discipline on **both** `chassis` itself and every stamped project: **what runs, when it runs, why it exists, and the verified `T1` proof behind it.**

## 1. Defense-in-Depth Architecture

```mermaid
flowchart TD
    subgraph Inner["1. Inner Loop (Local / Worker)"]
        W["Agent edits files / runs shell"] --> G["PreToolUse: workflow_guard.py<br/>(blocks destructive cmds, creds, main push)"]
        G --> P["just preflight (&lt;1s)<br/>doc-truth, mcp/skills, anti-slop,<br/>file-size, agents-size, skills, docs-arch, commits"]
        P --> S["Stop Hook: surface_router.py<br/>(routes high-risk diffs to fresh review)"]
    end

    subgraph Review["2. Fresh-Context Review (Delegation Mode)"]
        S --> OCR["/open-code-review-delegate<br/>ocr delegate preview + rule (LLM-free)"]
        OCR --> AA["/adversarial-audit &amp; /state-machine-audit<br/>(T1 disprove-before-report)"]
    end

    subgraph PR["3. Pull Request Cloud Gates"]
        AA --> CI["ci.yml / ci.yaml<br/>ruff (full stamped rules + format), gitleaks,<br/>opengrep, lychee, zizmor, shellcheck, accept"]
        AA --> ADLC["adlc-gate.yaml<br/>MCP03/MCP09, ocr preview + rule summary,<br/>Blind-Witness surface_router audit"]
        AA --> PG["product-gate.yaml (root + stamped)<br/>check_outcomes.py --pr-gate<br/>(non-feat hygiene + feat OUTCOMES/customers)"]
    end

    subgraph Release["4. Main &amp; Supply Chain"]
        CI --> RI["runtime-image.yaml / Trivy smoke<br/>Layer 1 runtime (appuser, 0 fixable CVEs)<br/>+ SLSA build provenance"]
        ADLC --> RI
        PG --> RI
        RI --> RP["release-please.yaml<br/>SemVer tags &amp; CHANGELOG"]
    end
```

## 2. End-to-End Change Lifecycle (What Happens When)

```mermaid
sequenceDiagram
    actor Dev as Human / Agent
    participant Guard as workflow_guard.py
    participant OCR as ocr CLI (v1.14.17)
    participant CI as GitHub Actions CI
    participant ADLC as adlc-gate.yaml
    participant Trivy as Trivy Runtime Smoke

    Dev->>Guard: Edit code / run shell command
    Guard-->>Dev: Allow, ask, or hard-deny (credentials, --no-verify, main push)
    Dev->>Dev: Run just preflight (<1s static + doc + ADR + skill gates)
    Dev->>Guard: Attempt to finish turn (Stop hook)
    Guard-->>Dev: Block once on high-risk diffs; route to /adversarial-audit + /open-code-review-delegate
    Dev->>OCR: ocr delegate preview + rule (LLM-free, JSON)
    OCR-->>Dev: Reviewable files, exclusions & grouped rules
    Dev->>Dev: Fresh-context review; T1-verify every finding before editing
    Dev->>CI: Open PR (never direct push to main)
    par Parallel PR Gates
        CI->>CI: gitleaks, opengrep, ruff, lychee, zizmor, shellcheck, just accept
        ADLC->>OCR: delegate preview + rule -> $GITHUB_STEP_SUMMARY
        ADLC->>ADLC: check_mcp_and_skills.py + surface_router.py audit
        Trivy->>Trivy: Build Layer 1 runtime, verify ocr/gitleaks, scan HIGH/CRITICAL
    end
    CI-->>Dev: Green checks -> human review & merge
```

## 3. What Happens, When, Why & Proof of Value

| Stage | Trigger | Enforcer | Why It Exists | Verified `T1` Proof |
|---|---|---|---|---|
| **Pre-tool guard** | Every shell/file tool call | `scripts/workflow_guard.py` (`.agents/hooks.json`, `.claude/settings.json`) | Blocks credential-store reads, `--no-verify`, destructive `rm`/`git`, and direct `main` pushes before execution | `tests/checks/lean-skills-and-surface-router.sh` (16 shell evasions + cred-read denies) |
| **Fast local preflight** | Before push (`just preflight`) | `check_doc_truth.py`, `check_mcp_and_skills.py`, `check_anti_slop.py`, `_ci-file-size`, `_ci-agents-size`, `_ci-skills`, `_ci-docs-arch`, `_ci-commits` | Fails in `<1s` with `0%` sustained CPU on broken doc paths, unindexed memory, missing ADR/diagram, slop, or bad commits | Root `just preflight` exits `0` (`66 ms` doc-truth scan) |
| **Stop-hook routing** | Agent attempts to finish turn | `surface_router.py` (`HIGH_RISK_SURFACES`) | Forces fresh-context review on `auth_security`, `prompts_agents`, `infra_ci`, `core`, `state_machine` diffs | Dotfile bug `.lstrip("./")` caught on run `50818002497`, fixed & regression-tested |
| **Delegated OCR review** | Local/worker review & PR `adlc-gate.yaml` | `ocr v1.14.17` (`delegate preview` + `rule`), `open-code-review-delegate` skill (`60` lines) | Zero-API-key, harness-neutral file selection & rule grouping; agent performs review with mandatory `T1` verification | `60` lines vs `223` upstream (`-73.1%`); `0` fixable Trivy CVEs on run `50818001930` |
| **Root & stamped CI lint** | Every PR (`ci.yml` / `ci.yaml`) | Exact stamped `ruff` rules + format, `gitleaks`, `opengrep`, `lychee`, `zizmor`, `shellcheck`, `check_dry.py`, `check_outcomes.py` | Prevents root-vs-template drift and enforces deterministic security/quality floor across all harnesses | Caught `29` `E501`/`I001`/`C901` + `3` format diffs in PR `#105`; `check_dry.py` caught `_iter_py_files` duplication on first run (`#101`) |
| **Product & customer gate** | Every PR (`product-gate.yaml`, no `Skipped` noise) | `scripts/check_outcomes.py --pr-gate` | Enforces `## Summary` + `## Verification & Safety` on all non-bot, non-draft PRs, requires ticked boxes plus a recorded Blind Witness (or `human-authored`), and blocks `feat:` PRs on `draft`, `N/A`, undefined Personas/KPIs, or an unfilled `## Scenario UAT` (`ADR-022`) | Root `OUTCOMES.md` + `customers.md` active; negative tests in `tests/checks/outcomes-contract.sh` (`#96`, `#103`) |
| **CRAP / DRY / mutation gates** | `just ci-crap`, `just ci-dry`, `just ci-mutate-diff` | `check_crap.py`, prefix-indexed `check_dry.py`, `mutate_diff.py`, `/ub-mode` (`ADR-008`) | Catches complex untested functions (`CRAP >= 10`), AST copy-paste (`DRY >= 0.8`), and weak assertions at scale with zero binary deps | `tests/checks/ub-mode-crap-dry-gates.sh` + `0.796s` on 25k-LOC synthetic repo in CI run `157568721385` (`#100`, `#101`) |
| **OTel GenAI & OWASP `ASI01`–`ASI10`** | `adlc-gate.yaml` & `just eval-runtime` (`has_runtime_agent`) | `telemetry.py` (`v0.1.0` + `SEP-414`), `owasp_provider.py --self-test`, fail-closed `passk_gate.py`, `ablate_skills.py` (`ADR-018`) | Standardizes span/metric/eval telemetry (non-OTel `chassis.security.finding` since PR `#262` closed unmerged), enforces real runtime probes across all 10 OWASP categories, and gates skill lift | 10/10 probes pass in CI; `tests/checks/adlc-gate-mcp-poisoning-and-promptfoo.sh`, `runtime-agent-opt-in.sh`, `preflight-scale-and-evals.sh` (`#99`, `#100`) |
| **Hardened devcontainer** | Container build & start (`ADR-017`) | Secret-free `devcontainer.json`, `cap_drop: [ALL]`, `no-new-privileges`, opt-in `init-firewall.sh` & `docker-socket-proxy` | Eliminates ambient host credentials, Windows POSIX failures, and `chmod 666 docker.sock` | `tests/checks/devcontainer-installs-pinned.sh` + `devcontainer build` job in CI |
| **Anti-drift parity gate** | `just preflight` & `just ci-lint` | `scripts/check_chassis_parity.py` | Prevents `copier update` from silently keeping downgraded `ruff`/`mypy`/`.importlinter` configs | `tests/checks/chassis-parity-and-wheel.sh` (fails on `warn_unreachable=false`, dropped `ERA`, or missing `exclude_type_checking_imports`) |
| **Acceptance matrix** | Every PR (`just accept`) | `tests/checks/*.sh` against fresh `copier copy --vcs-ref=HEAD` stamps | Proves the template renders cleanly across default, `has_cli`, `has_runtime_agent`, `include_iac`, and combined flags | All `tests/checks/*.sh` pass in cloud CI run `50818001930` |
| **Runtime supply chain** | Every PR & `main` (`runtime-image.yaml` / Trivy smoke) | `Dockerfile.jinja` Layer 1 (`appuser`), `gitleaks-build` (Go `1.27.5`), Trivy `--ignore-unfixed`, SLSA attestation | Ensures headless CI/ADLC sandbox images ship zero fixable `HIGH`/`CRITICAL` CVEs and non-root execution | `gitleaks`: `14` → `0` fixable HIGH CVEs (PR `#104`); `ocr v1.14.17`: `0` fixable CVEs (PR `#106`) |

## 4. Self-Dogfooding Parity (`chassis` Root vs Stamped Projects)

| Control | Stamped Project | `chassis` Root | Notes |
|---|---|---|---|
| `AGENTS.md`, `CLAUDE.md`, `CONSTITUTION.md`, `.codex/` | Stamped | Symlinked to `template/` | Protected by root `CODEOWNERS` |
| 6 lean skills + `.claude/skills` | Stamped | Symlinked to `template/.agents/skills/` | `dev_skill_count == 6 <= 6` (includes `/ub-mode`) |
| `workflow_guard.py`, `workflow_guard_rules.py`, `surface_router.py`, `check_anti_slop.py`, `check_doc_truth.py`, `check_outcomes.py`, `pr_gate_skips.py`, `pr_gate_evidence.py`, `check_chassis_parity.py`, `check_crap.py`, `check_dry.py`, `ablate_skills.py`, `check_mcp_and_skills.py`, `ci-remote`, `check-no-push-main.sh` | Stamped | Symlinked to `template/scripts/` | Single source of truth |
| `OUTCOMES.md` + `customers.md` + `product-gate.yaml` + `PULL_REQUEST_TEMPLATE.md` | Stamped | Active at root & enforced in CI | Non-`feat:` hygiene + no `N/A` on `feat:` |
| `docs/how-to/host-credential-broker.md` | Stamped | Symlinked to `template/docs/how-to/` | Vendor-neutral broker & sandbox guide |
| Full `ruff` rules + `ruff format --check` + `lychee` + `_ci-outcomes` + `_ci-dry` + `_ci-file-size` + `_ci-skills` + `_ci-rule-enforcers` + `_ci-gate-integrity` + `_ci-commits` + `shellcheck` | `just ci` | Root `just ci` & `just preflight` | Exact ruleset parity |
| Secret-free, capability-dropped two-stage `.devcontainer/` | Stamped | Root `.devcontainer/{Dockerfile,devcontainer.json,docker-compose.yml}` | `ADR-017` parity |
| `adlc-gate.yaml` (`check_mcp_and_skills.py`, `ocr delegate preview`/`rule`, `$GITHUB_STEP_SUMMARY`, `surface_router.py`) | Stamped | Root `.github/workflows/adlc-gate.yaml` | 100% LLM-free on CI side |
| ADR & Mermaid architecture enforcement | `check_doc_truth.py` | Root `just _ci-docs-arch` + `check_doc_truth.py` | Fails if diagram or ADR metadata missing |
| `mypy src/`, `import-linter`, `pytest --cov`, `mutate_diff.py` | `just ci` | Executed inside `just accept` | `chassis` has no root `src/` package |
| `ocr v1.14.17` pinned binary | Layer 1 `runtime` + Layer 2 `devcontainer` | Root `.devcontainer/Dockerfile` + CI | SHA-256 verified |

## Related Records

- [Design: planes, buckets, layers & Inverse Trust Pyramid](design.md)
- [Harness configuration & AI-usage cockpit](harness-and-cockpit.md)
- [ADR-016 — Delegated Code Review (OCR) and Root Self-Dogfooding Parity](../decisions/adrs/adr-016-delegated-code-review-and-self-dogfooding.md)
- [ADR-017 — Secret-Free Hardened DevContainer](../decisions/adrs/adr-017-secret-free-hardened-devcontainer.md)
- [ADR-018 — OTel GenAI `v0.1.0` Parity, OWASP `ASI01`–`ASI10` Probes, and Non-`feat:` PR Hygiene](../decisions/adrs/adr-018-otel-genai-v010-owasp-asi-and-governance-parity.md)
- [ADR-022 — Scenario UAT and Cross-Model Blind Witness PR Evidence](../decisions/adrs/adr-022-scenario-uat-and-blind-witness-pr-gate.md)
- [ADR-020 — Research-First Issues and the Release PR Exemption](../decisions/adrs/adr-020-research-first-issues-and-release-pr-gate.md)
- [ADR-006 — Harness-neutral governance adapters](../decisions/adrs/adr-006-harness-neutral-governance-adapters.md)
- [ADR-015 — Opt-in Agent-CLI Contract](../decisions/adrs/adr-015-agent-cli-contract.md)

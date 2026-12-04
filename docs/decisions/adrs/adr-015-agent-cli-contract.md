---
kind: adr
status: accepted
owner: platform
last_reviewed: 2026-12-04
---

# ADR-015 — Opt-in Agent-CLI Contract (`has_cli`)

- **Status:** Accepted (2026-12-04)
- **Deciders:** platform
- **Refs:** #60

## Context

Products whose CLIs are driven by coding or operator agents share a recurring set of failure modes:

1. **Unstructured or mixed output:** Commands mix human prose and JSON on stdout, or use ad-hoc exit codes, forcing agents to scrape text and guess whether an error was a bad flag, a policy refusal, a paid call failure, or a human-only gate.
2. **Unannotated side effects and unsafe MCP exposure:** Without machine-readable command manifests declaring each subcommand's side-effect tier (`read`, `prepare`, `local-heavy`, `spend`, `person`), an MCP wrapper or hook guard can accidentally expose paid or human-sign-off actions.
3. **Silent drift across docs, harnesses, and plugins:** Hand-written CLI reference tables, operator playbooks, `PreToolUse` hooks, and exported harness plugins drift out of sync with the live `argparse` parser.

At the same time, plain library projects stamped from `chassis` carry no CLI and must incur zero extra files, dependencies, or CI overhead.

## Decision

1. **Flag-and-stamp opt-in (`has_cli: bool`, default `false`):**
   - Mirrors `has_runtime_agent` and [ADR-011](adr-011-one-way-doors-and-stamp-slots.md): when `has_cli` is `false`, `copier copy` stamps zero `agent_cli` modules, scripts, tests, `pyproject.toml` sections, `AGENTS.md` lines, or CI checks.
   - When `has_cli` is `true`, `copier copy` stamps a stdlib-only package at `src/<pkg>/agent_cli/`, a reference generator (`scripts/gen_cli_ref.py`), contract tests (`tests/test_agent_cli_contract.py`), `CODEOWNERS` protection, `ARCHITECTURE.md` coverage, and the `[private] _ci-cli-contract` gate in `justfile`.

2. **Chassis-owned core vs product extension slots ([ADR-004](adr-004-no-silent-rewriters.md)):**
   - Every file under `src/<pkg>/agent_cli/` carries `# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.` and uses the Python standard library only.
   - In alignment with [ADR-004](adr-004-no-silent-rewriters.md), `agent_cli` acts strictly as a loud gate and structured contract — never a silent rewriter:
     - `cliout` preserves pure JSON on stdout when `--json` is requested (`0 ok`, `1 failed`, `2 usage`, `3 refused`, `4 needs_person`) and writes diagnostics to stderr.
     - `guard` fails loudly (`exit 3` / `PreToolUse` `deny` JSON) on protected paths and `person`-effect CLI invocations.
     - `mcp` refuses to register any command whose effect is not in `{"read", "prepare"}` (raising `ValueError` on `person`, `spend`, or `local-heavy`).
   - Products customize behavior exclusively through defined extension slots:
     - `exc.envelope_fields()` on exceptions (returns a `Mapping` merged into failure JSON for billing or request metadata).
     - `[tool.<pkg>.agent_cli]` in `pyproject.toml` (`parser_factory`, `protected_paths`, `extra_person_patterns`, `cli_names`, `mcp_descriptions`).
     - `docs/operator-rules.md` for exported plugin rule overrides, and `cli_wiring.register_standard_commands` for standard subcommands.

3. **Sunset / extraction trigger:**
   - Stamping via Copier keeps downstream packages zero-dependency and self-contained while the contract stabilizes.
   - **Extraction trigger:** Extract `agent_cli` from a Copier-stamped module into a standalone versioned Python package if **either** (a) more than one consuming product edits files inside stamped `agent_cli/` directly instead of using slots, **or** (b) `copier update` produces merge conflicts inside `agent_cli/` in two separate release cycles.

## Consequences

**Good:**
- Every CLI-enabled product starts with uniform exit codes, JSON envelopes, effect manifests, fail-closed hook guards, effect-filtered stdio MCP serving, and SHA-256-verified harness plugin export (`claude`, `antigravity`, `cursor`, `codex`) with zero external runtime dependencies.
- Non-CLI repositories pay zero template, CI, or context cost.

**Tradeoffs:**
- Bugfixes to `agent_cli/` propagate to stamped repositories via `copier update` until the extraction trigger fires and promotes it to a normal package dependency.

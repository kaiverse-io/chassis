# Changelog

All notable changes to the chassis are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Versioning: [SemVer](https://semver.org/).

Rationale for a decision lives in its [ADR](docs/decisions/adrs/); this file records *what*
changed, tersely. Anything longer is in git history or an ADR.

---

## [0.32.0](https://github.com/kaiverse-io/chassis/compare/v0.31.0...v0.32.0) (2027-01-02)


### Features

* **gates,harness:** enforce Scenario UAT & blind witness gate, isolate mutant mirrors, and harden overlay sync ([#143](https://github.com/kaiverse-io/chassis/issues/143)) ([906f4cc](https://github.com/kaiverse-io/chassis/commit/906f4ccabad08803db99e483df831310864100fd))
* **harness:** add generic overlay sync and drift check ([#137](https://github.com/kaiverse-io/chassis/issues/137)) ([#138](https://github.com/kaiverse-io/chassis/issues/138)) ([b34dca0](https://github.com/kaiverse-io/chassis/commit/b34dca0b587bceca0a40067eac423d1ba2ef7b28))
* **template:** report true mutation scores and run stamped CI in parallel ([#139](https://github.com/kaiverse-io/chassis/issues/139)) ([2850c50](https://github.com/kaiverse-io/chassis/commit/2850c50a834c4a5299a89d09e0584acde89227a8))

## [0.31.0](https://github.com/kaiverse-io/chassis/compare/v0.30.1...v0.31.0) (2026-12-24)


### Features

* **gates:** require research-first issues and pass release-please PRs ([#122](https://github.com/kaiverse-io/chassis/issues/122)) ([6edc76c](https://github.com/kaiverse-io/chassis/commit/6edc76c315d0098d8dd0e700a456e9468c429150))


### Bug Fixes

* **ci:** allow github-actions[bot] squash trailer on release-please commits ([#117](https://github.com/kaiverse-io/chassis/issues/117)) ([fb6f7bb](https://github.com/kaiverse-io/chassis/commit/fb6f7bb79d3bfc2d63b4743b44c35dca755ab9f8))
* **release:** take chassis's last version from the manifest ([#131](https://github.com/kaiverse-io/chassis/issues/131)) ([d24d8d0](https://github.com/kaiverse-io/chassis/commit/d24d8d0a5e33b7324a1afc691e34c0fec9f5c3c2))
* **scripts:** hide credentials from mutation tests and report CI status ([#124](https://github.com/kaiverse-io/chassis/issues/124)) ([5e76b15](https://github.com/kaiverse-io/chassis/commit/5e76b1587bd59a5530d4762f625ced9b52805727))

## [0.30.1](https://github.com/kaiverse-io/chassis/compare/v0.30.0...v0.30.1) (2026-12-22)


### Bug Fixes

* **ci:** run Alibaba OCR preview on all PRs and patch agent_cli/mutate_diff audit findings ([#114](https://github.com/kaiverse-io/chassis/issues/114)) ([a84fd8e](https://github.com/kaiverse-io/chassis/commit/a84fd8e58edc5ad0515ac04a9f079d95f280a963))

## [0.30.0](https://github.com/kaiverse-io/chassis/compare/v0.29.0...v0.30.0) (2026-12-22)


### Features

* **ci:** enforce CRAP, diff mutation, hadolint, quint, and parity floors ([#111](https://github.com/kaiverse-io/chassis/issues/111)) ([2c10551](https://github.com/kaiverse-io/chassis/commit/2c10551b26b164c1aec5a55e199c89def1a1a445))


### Bug Fixes

* **ci:** close post-merge codex and claude audit findings ([#112](https://github.com/kaiverse-io/chassis/issues/112)) ([c3b3adb](https://github.com/kaiverse-io/chassis/commit/c3b3adb3af07c4c32dc2ec43f117465e53555c46))

## [0.29.0](https://github.com/kaiverse-io/chassis/compare/v0.28.0...v0.29.0) (2026-12-22)


### Features

* **review:** embed open-code-review-delegate (OCR `v1.14.17`) CLI, skill, and `adlc-gate.yaml` delegation preview ([#106](https://github.com/kaiverse-io/chassis/issues/106)) ([e744a0c](https://github.com/kaiverse-io/chassis/commit/e744a0c6bfbfe8b57c9413b36f8a90b9dcf055a6))
* **v0.29:** harden `agent_cli`, enforce `OUTCOMES.md` + `customers.md` contracts, align secret-free capability-dropped devcontainer (`ADR-017`), add anti-drift parity & `ub-mode` CRAP/DRY gates, prune dead bloat, and complete root self-dogfooding ([#108](https://github.com/kaiverse-io/chassis/issues/108)) ([20e3eb5](https://github.com/kaiverse-io/chassis/commit/20e3eb5c4a0bb23d8863f5ccd4842874ec0a4074))
* **v0.30:** upgrade `agent_contract/telemetry.py` to OTel GenAI `v0.1.0` (`SEP-414` MCP trace context, `chassis.security.finding` namespace), replace Promptfoo stub with executable `OWASP ASI01`–`ASI10` `owasp_provider.py`, make `passk_gate.py` fail closed, add prefix-indexed `check_dry.py`, `ablate_skills.py`, opt-in `PLANS.md` / `feature_list.json`, `host-credential-broker.md`, and non-`feat:` PR hygiene gate (`ADR-018`) ([#109](https://github.com/kaiverse-io/chassis/issues/109)) ([5931938](https://github.com/kaiverse-io/chassis/commit/59319385b72bfcaacb912e98660394a2ff26296d))


### Bug Fixes

* **ci:** harden workflows, build `gitleaks 8.30.1` from source (`0` fixable HIGH/CRITICAL Trivy CVEs), enforce `uv` cooldown, and verify public hygiene ([#95](https://github.com/kaiverse-io/chassis/issues/95)) ([#104](https://github.com/kaiverse-io/chassis/issues/104)) ([efb4ca8](https://github.com/kaiverse-io/chassis/commit/efb4ca841ab08b74439ea21322574e200e71121a))
* **gates:** harden deterministic scanners, opengrep rules, and self-dogfooding ([#105](https://github.com/kaiverse-io/chassis/issues/105)) ([09c9186](https://github.com/kaiverse-io/chassis/commit/09c9186c908f4a920fd7c270464fb0cb30a947ac))
* **security:** harden `workflow_guard`, MCP scanner, `agent_contract`, and `passk_gate` ([#107](https://github.com/kaiverse-io/chassis/issues/107)) ([890515a](https://github.com/kaiverse-io/chassis/commit/890515af610e307a2d620054fd92620e71fba36f))


### Documentation

* sync `README.md`, `template/README.md.jinja`, `CONTRIBUTING.md`, `SECURITY.md`, `OUTCOMES.md`, `customers.md`, `design.md`, and `architecture-and-lifecycle.md` with `v0.29.0` (including `#99`, `#100`, `#103`)

## [0.28.0](https://github.com/kaiverse-io/chassis/compare/v0.27.2...v0.28.0) (2026-12-07)


### Features

* add deterministic doc-to-code truthfulness gate (`scripts/check_doc_truth.py`), bring Antigravity skill-run logging (`log-skill-run.sh --antigravity`) and bare-host cockpit bootstrap (`bootstrap-global-harness.sh --with-cockpit`) to parity, generalize ADLC dispatch identifiers (`ADLC_*`), and retire dead/unlocked Copier flags (`install_ai_coach`, `include_ub_mode`, `include_security_audit`)

### Bug Fixes

* consolidate `ai-usage-cockpit.md` into `harness-and-cockpit.md`, fix `.agents/memory/` & ADR status/artifact drift, protect `scripts/check_mcp_and_skills.py` and `scripts/check_doc_truth.py` in `CODEOWNERS`, remove unsupported `gemini` target from `has_cli` tutorial, and trim leading blank line in `LICENSE.jinja`

## [0.27.2](https://github.com/kaiverse-io/chassis/compare/v0.27.1...v0.27.2) (2026-12-07)


### Documentation

* sync `README.md`, `CHANGELOG.md`, `design.md`, `harness-and-cockpit.md`, `copier.yml`, and template docs with `v0.26.0`–`v0.27.1` gates and multi-harness adapters

## [0.27.1](https://github.com/kaiverse-io/chassis/compare/v0.27.0...v0.27.1) (2026-12-07)


### Bug Fixes

* **template:** exercise `test_agent_cli_hardening.py` in `just accept` and re-exec `.venv/bin/python` in `justfile` Python recipes ([#90](https://github.com/kaiverse-io/chassis/pull/90)) ([c119024](https://github.com/kaiverse-io/chassis/commit/c119024))

## [0.27.0](https://github.com/kaiverse-io/chassis/compare/v0.26.0...v0.27.0) (2026-12-07)


### Features

* add anti-slop AST/mutation/formal gates (`check_anti_slop.py` with `.anti-slop-baseline.txt` diff-ratchet, `mutate_diff.py`, `check_formal_models.py`, `_ci-rule-enforcers`, `just preflight`) and harden `workflow_guard.py` credential-exfiltration and multiline shell parsing ([#89](https://github.com/kaiverse-io/chassis/pull/89)) ([475a75c](https://github.com/kaiverse-io/chassis/commit/475a75c895f972318a63a83e85267a0cff76cc30))
* **security:** add CaMeL/FIDES information-flow taint labels (`agent_contract/ifc.py`) and resumable taint checkpoints to `has_runtime_agent` ([#79](https://github.com/kaiverse-io/chassis/issues/79)) ([#88](https://github.com/kaiverse-io/chassis/pull/88)) ([7b4cbba](https://github.com/kaiverse-io/chassis/commit/7b4cbba))
* **security:** add `step-security/harden-runner`, Trivy `HIGH,CRITICAL` image gate, and SLSA build provenance (`actions/attest-build-provenance`) to workflow templates ([#78](https://github.com/kaiverse-io/chassis/issues/78)) ([#87](https://github.com/kaiverse-io/chassis/pull/87)) ([eae46a3](https://github.com/kaiverse-io/chassis/commit/eae46a3))
* **security:** enforce MCP/skill poisoning scan (`check_mcp_and_skills.py`), Promptfoo `owasp:agentic` red-team slot, and diff-aware `adlc-gate` ([#77](https://github.com/kaiverse-io/chassis/issues/77)) ([#86](https://github.com/kaiverse-io/chassis/pull/86)) ([cc6bd81](https://github.com/kaiverse-io/chassis/commit/cc6bd81))
* **security:** vendor curated Opengrep Python/FastAPI taint rules with SHA-256 manifest (`template/.opengrep/rules/vendor/`) ([#76](https://github.com/kaiverse-io/chassis/issues/76)) ([#85](https://github.com/kaiverse-io/chassis/pull/85)) ([e63c105](https://github.com/kaiverse-io/chassis/commit/e63c105))

## [0.26.0](https://github.com/kaiverse-io/chassis/compare/v0.25.0...v0.26.0) (2026-12-06)


### Features

* **harness:** slim `AGENTS.md` (`<=120` lines) and default skills (`adversarial-audit`, `dev-coach`, `research`, `state-machine-audit`), add `surface_router.py`, workspace `.agents/hooks.json` + `workflow_guard.py`, `ci-remote`, and `bootstrap-global-harness.sh` ([#83](https://github.com/kaiverse-io/chassis/pull/83)) ([351cc79](https://github.com/kaiverse-io/chassis/commit/351cc79))


### Bug Fixes

* **ci:** skip non-`feat` `product-gate` runners and add workflow concurrency cancellation ([#82](https://github.com/kaiverse-io/chassis/pull/82)) ([db849ae](https://github.com/kaiverse-io/chassis/commit/db849ae))
* **harness:** fix `.agents/hooks.json` CWD resolution and add OSS local-path hygiene guard ([#84](https://github.com/kaiverse-io/chassis/pull/84)) ([a617297](https://github.com/kaiverse-io/chassis/commit/a617297))

## [0.25.0](https://github.com/kaiverse-io/chassis/compare/v0.24.0...v0.25.0) (2026-12-05)


### Features

* enforce feature map, code-hygiene rules, and holdout verification floor ([#75](https://github.com/kaiverse-io/chassis/issues/75)) ([97589c1](https://github.com/kaiverse-io/chassis/commit/97589c13988d392ffe23a845c142d202608d0fce))
* **security:** add zizmor, osv-scanner, locked sync, cooldowns, and python SAST rules ([#80](https://github.com/kaiverse-io/chassis/issues/80)) ([bd980d6](https://github.com/kaiverse-io/chassis/commit/bd980d620b28b0c14252584d212a2d02adbe447c))

## [0.24.0](https://github.com/kaiverse-io/chassis/compare/v0.23.0...v0.24.0) (2026-12-04)


### Features

* add codeowners_handle, root CODEOWNERS, and workflow job timeouts ([#66](https://github.com/kaiverse-io/chassis/issues/66)) ([660c567](https://github.com/kaiverse-io/chassis/commit/660c567d81d51902931b693ddd51748ba9ffae81))
* add dispatchable CI, concurrency guards, and import-time test thread caps ([#61](https://github.com/kaiverse-io/chassis/issues/61)) ([eb192d4](https://github.com/kaiverse-io/chassis/commit/eb192d41d168d644e22279f89772be909a64025e))
* add has_cli NDJSON streaming, answer schemas, llms.txt, docs, and Tool-Driving Agent persona ([#65](https://github.com/kaiverse-io/chassis/issues/65)) ([38a753f](https://github.com/kaiverse-io/chassis/commit/38a753fecf327dd1c09e91f72c9c1bba06a9c160))
* add opt-in has_cli agent-CLI contract ([#64](https://github.com/kaiverse-io/chassis/issues/64)) ([7650160](https://github.com/kaiverse-io/chassis/commit/7650160b6756693c3883bd9b37642edb27161a04))
* **adlc:** add opt-in GitHub ADLC dispatcher and Ready-gate contract ([#63](https://github.com/kaiverse-io/chassis/issues/63)) ([6b80b5c](https://github.com/kaiverse-io/chassis/commit/6b80b5cd1658eab1a72f4aa208f75884b9650303))
* expand PR template safety checklist and add Copilot pointer files ([#71](https://github.com/kaiverse-io/chassis/issues/71)) ([80cda58](https://github.com/kaiverse-io/chassis/commit/80cda5887ae27beb84157e3ea99578bbbbb718b7))
* release and agent-state provenance envelope ([#68](https://github.com/kaiverse-io/chassis/issues/68)) ([#69](https://github.com/kaiverse-io/chassis/issues/69)) ([2bffe9b](https://github.com/kaiverse-io/chassis/commit/2bffe9b65fbb969c0a8853ac342a7d2d6aa11927))

## [0.23.0](https://github.com/kaiverse-io/chassis/compare/v0.22.0...v0.23.0) (2026-12-03)


### Features

* enforce customers.md CODEOWNERS, feat PR product-gate, and FAQ path claims ([#58](https://github.com/kaiverse-io/chassis/issues/58)) ([0983597](https://github.com/kaiverse-io/chassis/commit/09835970b593b4d396c30661a181766deee1030e))

## [0.22.0](https://github.com/kaiverse-io/chassis/compare/v0.21.0...v0.22.0) (2026-12-03)


### Features

* add opt-in include_likec4, product-discovery skill, and customers.md ratchet ([#56](https://github.com/kaiverse-io/chassis/issues/56)) ([bb10379](https://github.com/kaiverse-io/chassis/commit/bb103799695b21ffe60bd91d24b5efe4e5f21e50))

## [0.21.0](https://github.com/kaiverse-io/chassis/compare/v0.20.0...v0.21.0) (2026-12-02)


### Features

* add active OUTCOMES.md ratchet and Intentional Non-Goals slot ([#53](https://github.com/kaiverse-io/chassis/issues/53)) ([6d97950](https://github.com/kaiverse-io/chassis/commit/6d9795033136b5b64dfbcc3a715fb0c6a3a71ab9))
* chassis customers/ICP model ([#49](https://github.com/kaiverse-io/chassis/issues/49), [#50](https://github.com/kaiverse-io/chassis/issues/50)) and opt-in docs-drafter skill ([#51](https://github.com/kaiverse-io/chassis/issues/51)) ([#52](https://github.com/kaiverse-io/chassis/issues/52)) ([ed67285](https://github.com/kaiverse-io/chassis/commit/ed672857a025bc8e7886d7780fd2e2ae889c9287))
* outcomes contract, state-machine skill, eval split, delivery signals, runtime-agent contract ([#48](https://github.com/kaiverse-io/chassis/issues/48)) ([120ad9a](https://github.com/kaiverse-io/chassis/commit/120ad9a415f114435f1521dc12c0e5697330d676))


### Bug Fixes

* **devcontainer:** set dockerDashComposeVersion=none to avoid broken compose 5.8.1 checksum ([#41](https://github.com/kaiverse-io/chassis/issues/41)) ([1895460](https://github.com/kaiverse-io/chassis/commit/1895460bd2bf753b798550723d933e56c6c674f6))

## [0.20.0](https://github.com/kaiverse-io/chassis/compare/v0.19.0...v0.20.0) (2026-12-01)


### Features

* add secular constitutional core and local governance A/B suite ([#37](https://github.com/kaiverse-io/chassis/issues/37)) ([852cb9b](https://github.com/kaiverse-io/chassis/commit/852cb9b0b1d610b3336b3d267b10dd73d32e124c))
* harden workflows, add opt-in include_iac gate, and protect default branch ([#39](https://github.com/kaiverse-io/chassis/issues/39)) ([0843f52](https://github.com/kaiverse-io/chassis/commit/0843f52c554079edecf62e910239e8abb98cbb60))

## [0.19.0](https://github.com/kaiverse-io/chassis/compare/v0.18.0...v0.19.0) (2026-12-01)


### Features

* fast targeted tests, cgroup/tmp hygiene, and Layer 1 runtime image ([#36](https://github.com/kaiverse-io/chassis/issues/36)) ([babdb9d](https://github.com/kaiverse-io/chassis/commit/babdb9d17e4b2ab442ada1f4e410a173975669d3))


### Bug Fixes

* ignore *.example.json in adlc-gate evals check ([#31](https://github.com/kaiverse-io/chassis/issues/31)) ([4847c9b](https://github.com/kaiverse-io/chassis/commit/4847c9b6a1de85330467870ba2a2188e857e686e))

## [0.18.0](https://github.com/kaiverse-io/chassis/compare/v0.17.0...v0.18.0) (2026-11-30)


### Features

* deterministic dev-coach signals, skill metadata/provenance checks, run-log, and ablation evals ([#29](https://github.com/kaiverse-io/chassis/issues/29)) ([1e33dda](https://github.com/kaiverse-io/chassis/commit/1e33ddad8e1383f030ed80169ad700156864bfc0))

## [0.17.0](https://github.com/kaiverse-io/chassis/compare/v0.16.0...v0.17.0) (2026-11-27)


### Features

* friction log for /dev-coach, and CODEOWNERS review for skills ([3c2461e](https://github.com/kaiverse-io/chassis/commit/3c2461e16b28744949e1cacfdcecffe31083da18)), closes [#22](https://github.com/kaiverse-io/chassis/issues/22) [#23](https://github.com/kaiverse-io/chassis/issues/23)
* friction log for /dev-coach, CODEOWNERS for skills, and remove consuming-project names ([16f3d06](https://github.com/kaiverse-io/chassis/commit/16f3d06c6ac77b9c6fe605050d2fe4fe4e5f5371))


### Bug Fixes

* close remaining review gaps in the skills check and legacy-link cleanup ([b33dd3c](https://github.com/kaiverse-io/chassis/commit/b33dd3cde46d2acfe42bf7142caae9f055d10c71))
* stricter skills check, remove legacy memory link, hook points at the new doc ([2440c6e](https://github.com/kaiverse-io/chassis/commit/2440c6e6570617c8ee3e7a2a0bc604e7dfe1c14b))
* valid skill frontmatter, truthful session hook, no private-memory link, slimmer AGENTS.md ([aaee982](https://github.com/kaiverse-io/chassis/commit/aaee9821709049df73e1fdfdf333b47a459743c1))
* valid skill frontmatter, truthful session hook, no private-memory link, slimmer AGENTS.md ([cb9dedd](https://github.com/kaiverse-io/chassis/commit/cb9dedd746639076ccf7243353f03151bfd3e6a5)), closes [#20](https://github.com/kaiverse-io/chassis/issues/20) [#21](https://github.com/kaiverse-io/chassis/issues/21)

## [0.16.0](https://github.com/kaiverse-io/chassis/compare/v0.15.0...v0.16.0) (2026-11-07)


### Features

* add opt-in /security-audit skill (cloudflare/security-audit-skill, vendored verbatim) ([d8125b7](https://github.com/kaiverse-io/chassis/commit/d8125b7fa6a36ca9486594d5f802ef7b017c67bc))
* add opt-in /security-audit skill (cloudflare/security-audit-skill, vendored verbatim) ([907ad6b](https://github.com/kaiverse-io/chassis/commit/907ad6b83608d538eecab1e21bc4760576952073))

## [0.15.0](https://github.com/kaiverse-io/chassis/compare/v0.14.1...v0.15.0) (2026-11-06)


### Features

* deny one-way-door git commands, add reviewed .mcp.json and [#10](https://github.com/kaiverse-io/chassis/issues/10)'s slots ([46b3261](https://github.com/kaiverse-io/chassis/commit/46b3261016f0d5176f350f752c5d13d6843527d5))
* deny one-way-door git commands, add reviewed .mcp.json and [#10](https://github.com/kaiverse-io/chassis/issues/10)'s slots ([a0f884e](https://github.com/kaiverse-io/chassis/commit/a0f884e15a5ac40a63562b0b6f80c8c2cb35188f))
* make the agent's check the CI check, and make inert checks real ([0e43d9f](https://github.com/kaiverse-io/chassis/commit/0e43d9fe46e989df510b1699e40d1ea94ab8a857))
* make the agent's check the CI check, and make inert checks real ([92063dd](https://github.com/kaiverse-io/chassis/commit/92063dd8cc931834d68d5b59b124f15191a5dce6))

## [0.14.1](https://github.com/kaiverse-io/chassis/compare/v0.14.0...v0.14.1) (2026-11-06)


### Bug Fixes

* make ub-mode opt-in at stamp time (include_ub_mode, default off) ([0598736](https://github.com/kaiverse-io/chassis/commit/0598736d1245700a885482aea8b5f09a31f41fe5))
* make ub-mode opt-in at stamp time (include_ub_mode, default off) ([eb53a4c](https://github.com/kaiverse-io/chassis/commit/eb53a4c04e1dec4e8c6fc7a7c8d07a5601ed5fa2))

## [0.14.0](https://github.com/kaiverse-io/chassis/compare/v0.13.0...v0.14.0) (2026-11-06)


### Features

* add opt-in ub-mode skill with pinned crap/dry/mutate quality gates ([f938d06](https://github.com/kaiverse-io/chassis/commit/f938d06fda37d78f9f745ae6c5f02c53eb43aaaa))
* require a Component Diagram in ARCHITECTURE.md, views named after C4/arc42 ([82d743e](https://github.com/kaiverse-io/chassis/commit/82d743e756e5bf1199bb9d87f1744229a7140b66))
* ub-mode skill + pinned quality gates; required Component Diagram (C4/arc42) ([1ab2f10](https://github.com/kaiverse-io/chassis/commit/1ab2f10580f34a82a9be445fad3bc430fb2060ea))


### Bug Fixes

* stop an empty .importlinter slot failing every fresh stamp's just ci ([e4ae762](https://github.com/kaiverse-io/chassis/commit/e4ae762f363e74b4644a4836c01d2dfa6f860320))

## [0.13.0](https://github.com/kaiverse-io/chassis/compare/v0.12.0...v0.13.0) (2026-08-09)


### Features

* automated releases via release-please ([7c9315d](https://github.com/kaiverse-io/chassis/commit/7c9315da2de8b11f2247910b926dd5a27088e997))
* automated releases via release-please, chassis root + template ([45991b5](https://github.com/kaiverse-io/chassis/commit/45991b5a8db7e1054b97a4a69c892adb6e5ab544))
* real Governance adapters for Codex CLI and goose, not just docs ([bc60fee](https://github.com/kaiverse-io/chassis/commit/bc60feeac2b6dd30f87b93a5897c117930360d32))


### Bug Fixes

* close the gap between chassis's determinism claims and what's enforced ([daffa6c](https://github.com/kaiverse-io/chassis/commit/daffa6cde2abcc6b954a012d4223f2dadd18e78b))
* close the gap between chassis's determinism claims and what's enforced ([06663d7](https://github.com/kaiverse-io/chassis/commit/06663d7ebb6faf30d8a4aeef0c95f604829fdbd2))
* exclude jinja agent docs from opengrep self-weakening ([8d8600f](https://github.com/kaiverse-io/chassis/commit/8d8600f0d9df12645705f0146864c384e69d2d8f))

## [0.12.0] (2026-07-17)

### Added

- `template/CLAUDE.md` (`@AGENTS.md` import) — Claude Code reads `CLAUDE.md`, not
  `AGENTS.md`; without this bridge, every stamped project's Forbidden Patterns and Hard
  Rules never reached a Claude Code session at all.
- `template/LICENSE.jinja` — no LICENSE file was ever stamped despite `pyproject.toml`
  declaring one in metadata.
- `tests/checks/` — a regression suite (one script per defect, taking a stamped tmpdir)
  that `just accept` now runs and reports in full, instead of aborting at the first
  failure.
- `_preserve_symlinks: true` in `copier.yml` — the one symlink in `template/`
  (`.claude/skills -> ../.agents/skills`) was being dereferenced into a duplicated real
  directory on every stamp and `copier update`, silently breaking the "one canonical
  copy, thin adapter" pattern it exists to demonstrate.
- `permissions.deny: ["Bash(*--no-verify*)"]` in `.claude/settings.json.jinja` —
  `Bash(git commit *)` was pre-approving `--no-verify`, the first Forbidden Pattern in
  AGENTS.md, without a prompt.
- `.github/workflows/release-please.yml` (chassis's own root, unconditional) — a merge
  to `main` was not itself a release (Copier resolves the latest tag, not HEAD), and the
  only path to a tag was a manual checklist step in `CONTRIBUTING.md`, easy to forget.
  release-please now stages a `chore(main): release X.Y.Z` PR from Conventional Commits;
  merging it cuts the tag + GitHub Release. See
  [ADR-007](docs/decisions/adrs/adr-007-automated-releases-via-release-please.md).
- `enable_release_automation` Copier question (default `false`) — the same release-please
  automation, opt-in for stamped projects, bumping `pyproject.toml`'s version instead of
  chassis's own package-less root.

### Fixed

- `agent-no-bare-noqa` and `no-inline-prompt-literals` opengrep rules promoted
  `WARNING` → `ERROR` — both runners filter `--severity ERROR`, so these never actually
  fired. `agent-no-lower-coverage-floor` stays `WARNING` deliberately (see its own
  comment) — promoting it would fail the default stamp's intentional `fail_under = 0`.
- `template/.agents/skills/arch-review/SKILL.md` renamed to `SKILL.md.jinja` — it
  contains `{{ python_package_name }}` but shipped unrendered to every stamped project.
- `_tasks`: `git init` → `git init -b main` — CI and CONTRIBUTING both assume `main`;
  on any host without `init.defaultBranch` set, a fresh stamp landed on `master` and CI
  silently never fired.
- `uv` and `just` installs in `post-create.sh` are now pinned to a specific release and
  SHA-256 verified, matching the standard `ctx` already held in the same file — both
  were previously an unpinned `curl | sh`/`curl | bash` against "latest."
- `dev-coach/SKILL.md` step 2 now reads `.agents/memory/` directly instead of filtering
  on `metadata.type: feedback` — chassis's own real memory files all use
  `type: project`, so the filter matched zero files even against chassis's own
  dogfooded memory.
- `AGENTS.md.jinja`'s "Agent-memory convention" pointed agents at
  `~/.claude/projects/<slug>/memory/`, which only exists because a `post-create.sh`
  symlink step recreates it (and degrades to a warning, not an abort, on failure) — now
  points at the canonical `.agents/memory/` directly.
- Dangling `ADR-016` citations in `dev-coach/SKILL.md` and
  `docs/decisions/adrs/adr-002-ai-usage-cockpit.md` — no such ADR exists.
- Stale `github_owner=km2411` in `justfile`'s `accept` recipe and `copier.yml`'s help
  text, and in `LICENSE`'s copyright line — the org renamed to `kaiverse-io`.

### Changed

- `enable_docker_outside_of_docker` now defaults to `false`. It was `true` while its
  own help text called it "opt-in," and grants the container read-write access to the
  host's docker socket (`post-create.sh` `chmod 666`'s it) — equivalent to root on the
  host. True opt-in also fits the template's own claim to support no-host-Docker
  remote/cloud devcontainers better than a default-on socket mount does.
- `include_ts`'s help text now describes what it actually does (gates a pre-commit
  cache volume and one VS Code extension) instead of implying a generated TypeScript
  scaffold that never existed.

## [0.11.0] — 2026-08-02

### Added

- Copier answer `coverage_fail_under` (int, default `0`, validated 0–100): stamps the
  bucket-B pytest-cov floor into **both** `[tool.coverage.report] fail_under` and pytest
  `--cov-fail-under` (kept identical on purpose). The cov target remains
  `python_package_name`. CI already enforces via `just ci-test` → `uv run pytest` — no
  workflow change. After stamp, raise the floor in-repo only; never lower it. On
  `copier update`, keep the answer at the project's current floor so a default `0`
  cannot silently rewrite a raised ratchet. See
  [ADR-005](docs/decisions/adrs/adr-005-coverage-fail-under-stamp.md).
- `just accept` now asserts the default stamp renders `0` in both sites and that a
  non-default `coverage_fail_under=42` stamp renders `42` in both (without running that
  project's tests, so a high floor doesn't false-fail the smoke suite).

## [0.10.0] — 2026-07-31

### Added

- Activated the former arch-drift bucket-D slot: every stamped project now gets a
  hand-maintained `ARCHITECTURE.md` (one `##` section per top-level `src/<package>/`
  component — purpose, dependencies, plain-ASCII diagram, no Mermaid) plus a mechanical
  coverage gate (`just ci-arch`, wired into `just ci` and the CI workflow) that blocks CI
  if a component has no matching section. Semantic accuracy (does the section still match
  the code) is a separate concern, covered by the new `/arch-review` skill
  (`.agents/skills/arch-review/SKILL.md`) — on-demand, not a hard gate, since drift
  detection needs a read of the actual code, not a regex match.
- `AGENTS.md` gained an "Architecture documentation" section instructing agents to add a
  component's `ARCHITECTURE.md` section in the same PR that adds the component.
- Reclassified in the bucket model: coverage moves from D (wired-but-waiting) to A
  (blocking); the accuracy-review skill lives in C (on-demand) alongside `/dev-coach`.

## [0.9.0] — 2026-07-31

### Added

- `enable_docker_outside_of_docker` copier variable (default `true`): the
  docker-outside-of-docker feature + host `docker.sock` mount is now included in every
  stamped project's `devcontainer.json` by default, instead of a comment-only recipe a
  project had to hand-copy in. Turn it off at stamp time for a no-host-Docker
  remote/cloud devcontainer. Chassis's own root `.devcontainer/devcontainer.json` mirrors
  the same default.

## [0.8.6] — 2026-07-16

### Fixed

- v0.8.5's own-root workspace mount never worked: it used
  `..:/workspaces/${localWorkspaceFolderBasename}:cached` in
  `template/.devcontainer/docker-compose.yml.jinja`, but that variable is substituted only in
  `devcontainer.json` — Docker Compose resolves `${...}` from its environment, where it's unset,
  so the workspace silently mounted at bare `/workspaces` while VS Code opened
  `/workspaces/<name>`, failing every stamped project's container open with "workspace doesn't
  exist". Both the compose mount and `devcontainer.json.jinja`'s `workspaceFolder` are now a
  hardcoded literal (`/workspaces/{{ python_package_name }}`), matching how chassis's own
  devcontainer always did it.

## [0.8.5] — 2026-07-15

### Fixed

- `template/.devcontainer/docker-compose.yml.jinja` mounted a shared `../..:/workspaces:cached`
  parent folder, meaning every stamped project's container could see and reach whatever other
  projects happened to be cloned alongside it — the same class of cross-project leak
  [ADR-003](docs/decisions/adrs/adr-003-settings-json-isolation.md) fixes for `settings.json`.
  Stamped projects now mount only their own root
  (`..:/workspaces/${localWorkspaceFolderBasename}:cached`), matching chassis's own devcontainer
  and `devcontainer.json.jinja`'s existing `workspaceFolder`.

## [0.8.4] — 2026-07-15

### Fixed

- `template/.gitignore.jinja` was missing the `.devcontainer/devcontainer-lock.json` rule that
  chassis's own root `.gitignore` has had all along — every stamped project was one `git add -A`
  away from committing a devcontainer-CLI-generated snapshot that goes stale the moment
  `devcontainer.json`'s features change. Found by inspection, not by a failure; verified against
  a fresh stamp.

## [0.8.3] — 2026-07-15

### Added

- A **Principles** section at the top of `docs/explanation/design.md`: ten tenets (determinism
  wraps non-determinism, observe/advise/gate-never-intercept, two planes, own-your-prompts/
  context-window, curated-vs-exhaustive memory, canonical-copy-thin-adapters, compounding not
  one-time, thin by discipline, generic only) stated once with a link to where each is earned,
  instead of only being derivable by reading the full doc plus ADR-004.

## [0.8.2] — 2026-07-15

### Fixed

- CI's `gates` job piped `just.systems/install.sh` through bash and hit a transient 403 on a
  real release run (the v0.8.0 tag build failed while the same commit's `main` build passed
  seconds earlier). `just` is now installed from a pinned GitHub release binary with retries.
- GitHub Actions in `.github/workflows/ci.yml` are now pinned to a commit SHA (with a `# vX`
  comment), not a mutable tag — [OpenSSF Scorecard](https://scorecard.dev/)'s
  Pinned-Dependencies convention.

### Added

- [Renovate](https://github.com/apps/renovate) config (`renovate.json`, free for public repos):
  auto-pins/updates GitHub Action digests, and a custom regex manager keeps every shell-variable
  version pin (gitleaks/codeburn/abtop/graphify/ctx/just) current via a
  `# renovate: datasource=... depName=...` marker comment above each. Documented in
  `CONTRIBUTING.md` "Keeping pinned versions current".

## [0.8.1] — 2026-07-14

### Fixed

- The shadow `settings.json` ([ADR-003](docs/decisions/adrs/adr-003-settings-json-isolation.md))
  is now **generated as `{}` by `devcontainer.json`'s `initializeCommand` and gitignored**,
  instead of committed. It doubles as the live user-level settings Claude Code writes into (model,
  effort, onboarding flags), so tracking it churned the working tree every session and risked
  committing one developer's prefs for everyone — now the same `.env` / `.env.example` split the
  repo already uses. `initializeCommand` creates it host-side before the mount resolves, so the
  bind source is always a real file (also fixing the latent "Docker makes a directory" case on a
  fresh clone).

### Changed

- Pruned a stale agent-memory entry (a copier-answers bug now fixed and guarded by `just accept`)
  and scrubbed consuming-project names from the remaining entries.

## [0.8.0] — 2026-07-14

Open-source readiness: docs describe the current design only, installs are pinned, and the
standing rule against read-path interceptors is now a decision record.

### Added

- [ADR-003](docs/decisions/adrs/adr-003-settings-json-isolation.md) (per-project `settings.json`
  isolation) and [ADR-004](docs/decisions/adrs/adr-004-no-silent-rewriters.md) (no silent
  rewriters in the agent's read path) — promote two decisions from changelog prose to records.
- `install_ai_coach` copier variable (default `false`): the AI Engineer Coach build is now
  opt-in (and pinned to a commit when enabled), so its `git clone` + `npm ci` of upstream source
  no longer runs by default.
- OSS scaffolding: `LICENSE` (Apache-2.0), root `.github/workflows/ci.yml` (`just ci` +
  `just accept` + a real devcontainer image build), `CONTRIBUTING.md`, `SECURITY.md`.

### Changed

- Docs describe the current design only (history moved to git/CHANGELOG/ADRs). Merged
  `chassis-design.md` + `two-plane-model.md` + `layered-model.md` into
  `docs/explanation/design.md`; absorbed `docs/how-to/release-a-chassis-version.md` into
  `CONTRIBUTING.md`; the cockpit is five tools.
- Pinned cockpit install versions (codeburn, abtop, graphify, ctx) — no unattended "latest" in
  other people's containers; `ctx` now installs from a versioned release asset with checksum
  verification instead of a piped install script.
- Scrubbed consuming-project references so the repo names no downstream project.

## [0.7.9] — 2026-07-13

### Fixed

- Removed `lean-ctx` from the cockpit entirely — it sits between the agent and its context by
  design; the category rule is [ADR-004](docs/decisions/adrs/adr-004-no-silent-rewriters.md).
- Carved `~/.claude/settings.json` out of the shared `~/.claude` bind mount so no container-side
  write reaches sibling projects or the host — [ADR-003](docs/decisions/adrs/adr-003-settings-json-isolation.md).

## [0.7.8] — 2026-07-12

### Fixed

- `lean-ctx onboard` wrote an undocumented machine-wide `permissions.deny` for
  Bash/Read/Grep/Glob into the shared `~/.claude/settings.json`; switched to `setup` + `init`
  (a mitigation, superseded by full removal in 0.7.9).

## [0.7.7] — 2026-07-12

### Fixed

- Removed a dangling reference to a chassis-only doc from `docker-compose.yml.jinja` — it never
  stamps into downstream projects.

## [0.7.6] — 2026-07-12

### Fixed

- Dropped the `claude-projects` named volume: on Docker Desktop it lived on the VM disk and was
  recreated empty on compose-identity changes, silently orphaning session history. Sessions now
  fall through to the `~/.claude` bind mount.

## [0.7.5] — 2026-07-11

### Fixed

- Yarn `NO_PUBKEY` build failure traced to the base image's pre-installed Yarn apt source (not
  the node feature); fixed by removing that source in the project Dockerfile. Verified with a
  real `@devcontainers/cli build`, which `just accept` never invokes.

## [0.7.4] — 2026-07-11

### Fixed

- `installYarnUsingApt: false` to route around the broken `dl.yarnpkg.com` key on fresh builds
  enabling docker-outside-of-docker (superseded by 0.7.5 — the real cause was the base image).

## [0.7.3] — 2026-07-11

### Fixed

- `copier update` never worked: `template/` lacked a `{{ _copier_conf.answers_file }}.jinja`, so
  no stamped project got a `.copier-answers.yml`. `just accept` now asserts it exists and passes
  `--vcs-ref=HEAD`.
- `docker-outside-of-docker` recipe defaults to `"moby": false` (the `moby: true` default fails
  behind docker.com-only sandboxes).

## [0.7.2] — 2026-07-11

### Fixed

- Fresh named-volume mounts came up root-owned, breaking uv/pip/pre-commit; `post-create.sh` now
  chowns `~/.cache` (and the scoped `~/.claude/projects` mount) before install steps.
- Documented docker-outside-of-docker as opt-in, with the `chmod 666` socket fix it needs.

---

## [0.7.1] — 2026-07-08

### Fixed

- Node/npm installed unconditionally (the cockpit and Claude Code CLI need npm regardless of
  `include_ts`).
- The agent-memory symlink step degrades to a warning on a permission failure instead of aborting
  `post-create.sh`.

---

## [0.7.0] — 2026-07-08

### Added

- Chassis's own standalone devcontainer at the repo root — clone chassis alone and "Reopen in
  Container." Root `post-create.sh`, Claude settings/hooks, and the dev-coach skill are symlinks
  into `template/`; `devcontainer.json`/`docker-compose.yml` and `.agents/memory/` are
  deliberately independent.
- Cockpit section marked with `<!-- cockpit-section:start/end -->` in both `AGENTS.md` and
  `template/AGENTS.md.jinja`; `ci-lint` fails if they diverge.

---

## [0.6.3] — 2026-07-08

### Added

- `SessionStart` hook: refreshes graphify/ctx and injects a cockpit reminder into the agent's
  context at session start.

---

## [0.6.2] — 2026-07-08

### Added

- Explanation docs for the layered model and two-plane model (merged into `design.md` in 0.8.0).
- Brought `AGENTS.md.jinja`'s cockpit section to parity with the installed tools.

### Changed

- README rewritten to lead with the problem chassis solves and why each bucket exists.

---

## [0.6.1] — 2026-07-08

### Added

- `devcontainer-persistence.md`, `release-a-chassis-version.md` (tag, not commit, is the
  release), and assorted README/cockpit-doc notes.

---

## [0.6.0] — 2026-07-08

### Added

- `claude-projects` named volume for session-transcript durability (reverted in 0.7.6).

### Fixed

- `ci-lint` converted to a shebang recipe (the old `python3 -c` block never ran).
- `just accept` passes `--trust` (copier 9.x refuses `_tasks` without it).

### Note

- Copier resolves the latest semver tag, not branch HEAD — a chassis change needs a tag, not just
  a commit, to reach stamped projects.

---

## [0.5.0] — 2026-07-08

### Added

- `graphify`, `ctx`, and `lean-ctx` added to the bucket-C cockpit (lean-ctx later removed in
  0.7.9; see [ADR-002](docs/decisions/adrs/adr-002-ai-usage-cockpit.md)).
- `/dev-coach` gained optional ctx/lean-ctx signal steps.

---

## [0.4.0] — 2026-06-30

### Added

- Agent-memory durability: `.agents/memory/` is git-tracked and symlinked to
  `~/.claude/projects/<slug>/memory` on every build, so memory survives rebuilds and travels to a
  fresh clone.

---

## [0.3.0] — 2026-06-30

### Added

- OTEL console exporters in `.claude/settings.json`.
- `codeburn` and `abtop` auto-installed (local-first cost/context cockpit; `just metrics` /
  `just monitor`).
- AI Engineer Coach built from source (Claude Code session-log support unconfirmed; made opt-in
  in 0.8.0).
- `dev-coach` skill — anti-pattern detection + AGENTS.md auditor.

---

## [0.2.0] — 2026-06-30

### Added

- `.devcontainer/` template (4-layer model) and the bucket-D slots (`evals/`, `prompts/`,
  prompts-as-code opengrep rule, ADLC gate).

### Changed

- Skills canonical location moved to `.agents/skills/` (`.claude/skills` symlinks to it).
- uv `dev-dependencies` → `[dependency-groups]`; pre-commit/opengrep hooks degrade gracefully
  when the tool isn't on PATH.

### Fixed

- Added a smoke test so a fresh stamp collects at least one test (empty pytest exited 5).

---

## [0.1.0] — 2026-06-29

### Added

- Initial chassis: Copier template with the A/B/C/D bucket structure — bucket-A guardrails,
  bucket-B coverage ratchet, bucket-C codeburn stub, bucket-D wired-but-waiting slots, the
  devcontainer, and the `just accept` acceptance test.

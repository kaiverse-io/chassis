---
kind: decision
status: accepted
date: "2026-12-24"
last_reviewed: "2026-12-24"
deciders: ["kaiverse-io/founders"]
---

# ADR-020: Research-First Issues and the Release PR Exemption

## Context

1. **Issues that ask for research were not enforced.** Issues `#93`–`#102` and `#116` open with a "challenge every claim" preamble. It was copied by hand, and several then list "Required Changes", which steers the reader to one answer. The Ready gate checked only for Acceptance Criteria.
2. **Issue text has no authority over a dispatched agent.** The ingress contract requires the issue body to be delimited as untrusted data, so a research instruction written there can be ignored by design.
3. **release-please PRs failed the PR gate.** With `GITHUB_TOKEN`, their author is `github-actions[bot]`, not `release-please[bot]`, and their generated body has no `## Summary` or `## Verification & Safety` (observed on `#119`).
4. **release-please PRs also left `uv.lock` behind.** It bumped `pyproject.toml` only, so `uv sync --locked` failed until someone updated the lockfile. The stamped workflow passed `release-type`, which makes the action build its settings from inputs and ignore `release-please-config.json` (read in the source of the pinned action). Chassis's own workflow had the same input. After 0.30.2 was merged but never published, it took 0.30.2 from the merged PR title, found no matching tag, and proposed 1.0.0 from the whole history.

## Options Considered

- **Research-first:** (a) keep the manual preamble; (b) check issue structure at dispatch and put the instruction in `AGENTS.md`; (c) add a separate research run that must finish before every implementation run.
- **Release PRs:** (a) edit each body by hand; (b) exempt every `github-actions[bot]` PR; (c) exempt only when author, title and branch all identify release-please.

## Decision

- The Ready gate requires non-empty `Evidence`, `Assumptions to Verify`, and `Options Considered` (two or more options), and warns on `Required Changes` headings. The behavioural rule lives in `AGENTS.md`, which agents trust.
- `[Why: structure is cheap to check deterministically; option (c) doubles runs before there is evidence that it helps.]`
- `[Revisit if: agents still implement disproved premises, which would justify a separate research run.]`
- `check_outcomes.py --pr-gate` (via `pr_gate_skips.py`) skips a release PR only when its author is `github-actions[bot]`, its title is a release title, and its branch starts with `release-please--`.
- `[Why: any workflow can open a PR as github-actions[bot], so exempting the author alone would bypass the gate.]`
- `[Revisit if: release-please moves to a GitHub App identity.]`
- Stamped projects configure release-please through `release-please-config.json`, which also updates the project's version in `uv.lock`. `include-component-in-tag: false` keeps the existing `vX.Y.Z` tags.
- `[Why: release-please 17.6.0, run offline on a real project's files, changed one lockfile line and kept the PR title, branch, and tag settings.]`
- `[Revisit if: release-please updates uv.lock natively.]`

## Consequences

- Projects with `has_adlc_dispatch` must add the three sections to open issues before dispatching them.
- The gate proves that the sections exist, not that they are fair or true. The maintainer still judges that before setting `Ready`.
- Checks on `GITHUB_TOKEN` release PRs may still wait for a maintainer to approve the run.
- `tests/checks/outcomes-contract.sh` and `tests/checks/adlc-dispatch-opt-in.sh` pin both contracts.

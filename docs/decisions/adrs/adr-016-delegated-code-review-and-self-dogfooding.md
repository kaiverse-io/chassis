---
kind: adr
status: accepted
owner: platform
last_reviewed: 2026-12-21
---

# ADR-016 — Delegated Code Review (OCR) and Root Self-Dogfooding Parity

- **Status:** Accepted (2026-12-21)
- **Deciders:** platform
- **Refs:** #102, #93, #95

## Context

Three gaps emerged during `v0.29.0` hardening of `chassis`:

1. **Same-session review bias without extra API keys:** The session that writes a change shares the assumptions that produced it. Automated native LLM PR reviewers require repository API keys and tie projects to a vendor/model, conflicting with chassis's harness-neutrality goal ([ADR-006](adr-006-harness-neutral-governance-adapters.md)).
2. **Self-dogfooding drift between `chassis` root and `template/`:** Stamped projects enforced full `ruff` rules (`line-length = 100`, `C901`, `SIM`, `I`, `S`), `ruff format --check`, `lychee`, `_ci-file-size`, `_ci-skills`, `CONSTITUTION.md`, `.codex/`, and `adlc-gate.yaml`, while `chassis` root only ran default `ruff check` and lacked root `CONSTITUTION.md`, `.codex/`, `adlc-gate.yaml`, `just preflight`, and 4 of the 5 lean skill symlinks.
3. **Unverified binary provenance & silent parser bugs:** Prebuilt binaries can carry fixable Go stdlib/module CVEs, and path normalization helpers in `surface_router.py` silently stripped leading dots from dotfiles (`.devcontainer/Dockerfile` -> `devcontainer/Dockerfile`).

## Decision

1. **Embed `alibaba/open-code-review` (`v1.14.17`, `Apache-2.0`) in delegation mode (`LLM-free` on the OCR side):**
   - Pin `ocr` `v1.14.17` (commit `b3d51d1260798705a67a6e771b5d2c1b35d1bc79`, SHA-256 verified against upstream `sha256sum.txt`) across Layer 1 `runtime` and Layer 2 `devcontainer` images, root `.devcontainer/Dockerfile`, `.github/workflows/ci.yml`, both root and stamped `adlc-gate.yaml`, and `scripts/bootstrap-global-harness.sh --with-cockpit`.
   - Ship the adapted skill at `template/.agents/skills/open-code-review-delegate/` (`50` lines in `SKILL.md`, sibling `UPSTREAM.md`, `LICENSE`, `SHA256SUMS`; zero unpinned `npm install -g` instructions; explicit `T1` / Blind-Witness verification before reporting or editing).
   - Wire `just review-preview` (`ocr delegate preview --from <base> --format json`) in both root and stamped `justfile`, and include `/open-code-review-delegate` in `template/scripts/workflow_guard.py`'s Stop-hook advisory on high-risk diffs.
   - Run deterministic `ocr delegate preview` + `ocr delegate rule` + `$GITHUB_STEP_SUMMARY` inside both root `.github/workflows/adlc-gate.yaml` and `template/.github/workflows/adlc-gate.yaml.jinja` — zero LLM calls, zero repository API keys.

2. **Enforce root self-dogfooding parity at `chassis` itself:**
   - Symlink zero-Jinja governance, harness, and skill assets from `template/` to `chassis` root: `CONSTITUTION.md`, `.codex`, `.claude/skills`, all 5 lean skills (`adversarial-audit`, `dev-coach`, `open-code-review-delegate`, `research`, `state-machine-audit`), and core scripts (`workflow_guard.py`, `surface_router.py`, `check_anti_slop.py`, `check_doc_truth.py`, `check_mcp_and_skills.py`, `ci-remote`, `check-no-push-main.sh`).
   - Run the exact stamped `ruff` ruleset + `ruff format --check`, `lychee`, `ocr --version`, `_ci-file-size`, `_ci-agents-size`, `_ci-skills`, `_ci-docs-arch`, `_ci-commits`, and `shellcheck` at `chassis` root, plus `just preflight` (`<1s` local gate) and root `.github/workflows/adlc-gate.yaml`.
   - Fix `_norm_path` in `template/scripts/surface_router.py` to strip repeated `./` prefixes instead of calling `.lstrip("./")`, preserving leading dots on `.devcontainer/`, `.agents/`, and `.github/`.

## Proof of Value (`T1` Verified Evidence)

| Change / Gate | Observed `T1` Result | Source |
|---|---|---|
| `gitleaks 8.30.1` built on Go `1.27.5` + 3 bumped modules | `14` fixable `HIGH` CVEs reduced to **`0`** | PR `#104`, run `50792244560` |
| Prebuilt `opencodereview-linux-amd64` `v1.14.17` (`go 1.26.10`) in Layer 1 `runtime` | **`0`** fixable `HIGH`/`CRITICAL` Trivy CVEs; executes as `appuser` | PR `#106`, run `50818001930` |
| Exact stamped `ruff` rules + `ruff format --check` at `chassis` root | Previously missed `29` `E501`/`I001`/`C901` + `3` format diffs in PR `#105` until `just accept`; now caught in root `ci-lint` | PR `#105` → PR `#106` |
| `open-code-review-delegate` skill adaptation | Slimmed from `223` upstream lines to **`50`** lines (`-77.6%`); `dev_skill_count == 5 <= MAX_DEV_SKILLS (6)` | `tests/checks/open-code-review-delegate.sh` |
| Live `ADLC Agent-Change Gate` on `chassis` PR | Caught `_norm_path` `.lstrip("./")` bug stripping leading dot from `.devcontainer/Dockerfile` | Run `50818002497` |

## Consequences

**Good:**
- Every PR touching agent/governance/template paths produces a deterministic, zero-secret OCR file/rule checklist in `$GITHUB_STEP_SUMMARY`, and every ADLC worker running in the Layer 1 `runtime` container has `ocr` + `/open-code-review-delegate` preinstalled.
- Root `just ci` and `just preflight` catch lint, formatting, doc-truth, ADR, diagram, line-cap, and skill defects locally before `just accept` runs.

**Tradeoffs & Revisit Conditions:**
- Prebuilt `ocr` binaries may gain Go stdlib CVEs in future releases. `[Revisit if: runtime-image-trivy-smoke reports any fixable HIGH/CRITICAL CVE in /usr/local/bin/ocr — switch to a Go source build stage matching gitleaks-build.]`
- Semantic OCR reviews remain agent-executed (delegation mode) rather than an autonomous LLM bot posting GitHub PR comments. `[Revisit if: teams request an opt-in native ocr review workflow gated by a repo variable and LLM API key secret.]`

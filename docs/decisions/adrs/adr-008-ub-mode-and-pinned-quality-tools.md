---
kind: adr
status: accepted
owner: founder
last_reviewed: 2026-12-21
---

# ADR-008 — Enforced `ub-mode` discipline with zero-dependency CRAP, DRY, and mutation gates

- **Status:** Accepted (Amended 2026-12-21; originally 2026-11-06, superseded 2026-12-07)
- **Deciders:** founder

> **AMENDED 2026-12-21 (v0.29.0, #101):** Re-introduced as a lean, conflict-free default skill
> (`/ub-mode`, pinned to `unclebob/ub-mode` @ `3da62bf3fcfd2034de41f30d920d2739e566171f`, MIT)
> backed by **deterministic, stdlib-only enforced gates** (`scripts/check_crap.py`,
> `scripts/check_dry.py`, `scripts/mutate_diff.py`) rather than runtime `git clone` installs.

## Context

`ruff` `C901` checks complexity alone and `--cov-fail-under` checks global coverage alone; a
function with complexity `9` and `0%` coverage passes both. Likewise, `ruff` `SIM` does not catch
multi-line duplicated Python AST subtrees (`>= 0.8` Jaccard similarity). Upstream
`unclebob/{crapper,dryer,mutator}` publish no GitHub releases (`tags: []`) and depend on
`tree-sitter-language-pack>=0.7` (`2.2.0` ships 426 compiled grammars as ~3 MB platform wheels).

## Decision

1. **Stdlib-only Python gates (zero new binary/transitive dependencies):**
   - `scripts/check_crap.py`: exact Savoia/Evans formula `CRAP = CC^2 * (1 - cov)^3 + CC` reading
     `pytest --cov` JSON (`coverage.json`), enforcing `< 10.0` (with optional `.crap-baseline.txt`
     ratchet).
   - `scripts/check_dry.py`: normalized Python AST subtree Jaccard similarity `< 0.8` (with
     optional `.dry-baseline.txt` ratchet).
   - `scripts/mutate_diff.py`: single diff-scoped AST mutation gate (`just ci-mutate-diff`).
2. **Conflict-free lean `/ub-mode` skill (`<= 100` lines):** Keeps TDD Red-Before-Green and
   deterministic gate commands, strips push-to-`main` and unprompted-delete conflicts (`AGENTS.md`
   always wins), and records exact 40-char commit SHA + tarball SHA-256 + MIT `LICENSE`.
3. **Self-dogfooding:** Root `chassis` symlinks `.agents/skills/ub-mode`, `scripts/check_crap.py`,
   and `scripts/check_dry.py`, and runs `_ci-dry` in `preflight` and `ci-lint`.

`[Why: closes the Complexity x Coverage and AST-duplication gaps with zero supply-chain weight or un-released runtime clones.]`
`[Revisit if: stamped projects need multi-language CRAP/DRY analysis (e.g., TypeScript/Go/Rust) where tree-sitter-language-pack justifies its image footprint.]`

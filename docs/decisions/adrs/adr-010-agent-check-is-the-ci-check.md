---
kind: adr
status: accepted
owner: founder
last_reviewed: 2026-12-07
---

# ADR-010 — The agent's check is the CI check, and a missing check fails

- **Status:** Accepted (2026-11-06); amended 2026-12-03, 2026-12-07, 2027-01-02
- **Deciders:** founder

> **AMENDED 2026-12-07:** `_ci-file-size` now enforces the `500`-line ceiling across `src/`,
> `tests/`, `scripts/`, and `evals/`; `osv-scanner` and `zizmor` run directly in CI (`v0.25.0`);
> inner-loop static + anti-slop + doc-truth checks run in `<1s` via `just preflight`; and
> `just ci-remote` dispatches full `just ci` on cloud runners.

## Context

chassis#10 (and #8) set the bar: the template makes the agent's check identical to CI's, and a
check that is missing or inert fails. A review of a fresh v0.14.0 stamp found the opposite in
several places:

- pre-commit ran ruff 0.6.9 from a mirror repo while CI ran the uv-locked ruff, and ran mypy
  non-strict with `--ignore-missing-imports` while CI ran strict `mypy src/` — a commit could
  pass the hook and fail CI;
- shellcheck ran only as a hook, so CI, and any session without hooks installed, never ran it;
- `ci-docs` was an `echo` — a CI step that checked nothing — while every stamped `AGENTS.md`
  carried a broken relative link (to a chassis-only doc, with a stale anchor);
- nothing stopped the workflow from running fewer steps than `just ci`, nothing protected the
  gate files, and nothing bounded file size;
- the stamped CI installed `just` by piping an unpinned install script to bash, which chassis's
  own CI already refuses.

## Decision

- pre-commit's ruff, ruff-format and mypy hooks call the project's own `uv run` tools; the
  import-linter hook and `ci-lint` share one recipe (`_lint-imports`). shellcheck runs in
  `ci-lint` at the same pinned version the hook used (`uvx --from shellcheck-py==0.10.0.1`).
- `ci-docs` runs [lychee](https://github.com/lycheeverse/lychee) `--offline` — the standard
  Markdown link checker, local files only so it cannot flake on the network — pinned in CI and
  `post-create.sh`. The broken `AGENTS.md` link now points at chassis's own document.
- `_ci-gate-integrity` fails when `.github/workflows/ci.yaml`'s `just` steps differ from `ci`'s
  dependency list. `_ci-file-size` fails on a hand-written `src/` or `tests/` Python file over
  `max_file_lines` (500). Both run inside `ci-lint`.
- CODEOWNERS covers the gate files: `justfile`, workflows, pre-commit, opengrep, import-linter,
  `pyproject.toml`, and the harness settings.
- `just verify` is stamped as `verify: ci` — what an agent runs before calling a task done; a
  project extends it with its own end-to-end checks. AGENTS.md says to run `just ci` after each
  logical change and `just verify` before declaring done.
- The stamped CI installs `just` from a pinned release asset.

**Not done here, on purpose:** hadolint and osv-scanner still run only as hooks (moving them
needs pinned binaries in CI and post-create, and osv's results change with each new advisory —
a separate decision). The eval slot stays wired-but-waiting: with no model call in a fresh
project, a sample eval would be a check that tests nothing, which is what this ADR removes.

## Consequences

**Good:** what passes locally passes in CI, and the reverse; a step dropped from the workflow,
a giant file, or a broken doc link fails the build.

**Bad:** `just ci` now needs lychee locally (installed by `post-create.sh`; a session outside the
devcontainer must install it). Existing projects pick all of this up on `copier update` and may
find broken links or files over 500 lines on their first run.

## Amendment (2026-12-03) — Inner loop vs. handoff, bounded test threads, and dispatchable CI

ADR-010's invariant stands: `just ci` and `.github/workflows/ci.yaml` stay identical, and `just
verify` remains the pre-handoff gate. Practice surfaced three refinements that keep the loop fast
and safe without weakening that invariant:

- **Inner loop vs. handoff in `AGENTS.md`:** Running the entire `just ci` suite after every small
  edit wastes compute during iteration. `template/AGENTS.md.jinja` now distinguishes the **inner
  loop** (`just test-fast <paths>` + `uv run ruff check <paths>` on changed files) from the
  **pre-handoff gate** (`just verify` green on `HEAD`, or an explicit handoff note when an
  environment cannot run it — noting that a green CI run for `HEAD` covers `just ci`, not
  `verify`'s project-specific extensions).
- **Bounded test threads in `tests/conftest.py`:** `template/tests/conftest.py` sets
  `OMP_NUM_THREADS`, `MKL_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, and `NUMEXPR_NUM_THREADS` to `"1"`
  via `os.environ.setdefault` at module import time (before test modules are imported) so parallel
  test workers do not oversubscribe cores, while preserving explicit caller presets.
  `cgroup_cpu_count()` also honors `PYTEST_XDIST_AUTO_NUM_WORKERS` ahead of
  `PYTEST_XDIST_WORKER_COUNT` for compatibility with `pytest-xdist`'s standard variable.
- **Dispatchable CI with safe concurrency:** Both `template/.github/workflows/ci.yaml.jinja` and
  chassis's own `.github/workflows/ci.yml` add `workflow_dispatch:` and use an isolated concurrency
  group (`ci-${{ github.event.pull_request.number && format('pr-{0}', github.event.pull_request.number) || github.ref }}`)
  that cancels superseded PR or feature-branch runs without letting a fork PR from `main` or a
  manual dispatch cancel `refs/heads/main` (or `refs/tags/*` in chassis) or a PR's required check.

**Kept outside `chassis`, on purpose:** Host-local thermal or resource blocks (for example,
forbidding heavy local suites on a constrained developer machine in favor of remote runners) belong
in personal/machine harness hooks, never in the stamped template — autonomous cloud sandboxes and
devcontainers must always be able to self-verify via `just verify`.

## Amendment (2027-01-02) — Parallel CI jobs, one secret scan

The stamped `ci.yaml` now runs static checks (`checks`, which includes the OCR preview on pull
requests) and tests (`tests`, which runs `just ci-crap` straight after `just ci-test`) as parallel
jobs. The diff mutation gate is its own pull-request job, `mutation`, after `tests` only, so a lint
failure does not hide mutation results. A job named `CI` needs all three, runs with `if: always()`,
and is a single shell step: `checks` and `tests` must succeed, and `mutation` must succeed, or be
skipped on an event other than a pull request. The required check name is unchanged.

- `ci:` lists the static recipes before `ci-test` and `ci-crap`, in the order the jobs declare them,
  so `_ci-gate-integrity` still compares the two lists exactly.
- `gitleaks` runs once. The workflow step scans and sets `GITLEAKS_SCANNED=1` on the lint step;
  `ci-lint` scans itself when that is unset, so local `just ci` is unchanged.
  `_ci-gate-integrity` fails if the variable is set, unless a step with only a name and the exact
  `gitleaks detect --source . --verbose --redact` command exists (no `if:`, no `|| true`).
- The diff mutation gate starts no new mutant after 900 s and decides over all selected mutants,
  so a capped run fails closed: exit 0 only if the kills already reach the floor, exit 1 if they
  could not reach it even with every untried mutant killed, otherwise exit 2 (undecided). A large
  change with a slow suite can therefore be blocked without a surviving mutant below the floor.
- `[Why: a slow or hung test step hid static feedback, and one timeout covered everything.]`
- `[Revisit if: test time dominates enough to need shards, or tests need tools that only the
  checks job installs.]`
- Cost: up to four runners instead of one; `checks`, `tests` and `mutation` each repeat
  checkout and `uv sync`.


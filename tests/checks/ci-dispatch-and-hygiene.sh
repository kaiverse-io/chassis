#!/usr/bin/env bash
# Verifies dispatchable CI + safe concurrency rendering, absence of consuming-project
# sandbox config leaks, import-time BLAS/OpenMP thread caps, and PYTEST_XDIST_AUTO_NUM_WORKERS
# precedence in tests/conftest.py.
set -euo pipefail
tmpdir="$1"

ci_yaml="$tmpdir/.github/workflows/ci.yaml"
test -f "$ci_yaml" || {
  echo "FAIL: missing $ci_yaml"
  exit 1
}

# 1. Verify .github/workflows/ci.yaml has workflow_dispatch, concurrency group/guard,
#    and zero unrendered Jinja tags or broken ci-$ expressions (no PyYAML required).
python3 - "$ci_yaml" <<'PY'
import pathlib, re, sys

text = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")

if not re.search(r"^[ \t]+workflow_dispatch:[ \t]*$", text, re.MULTILINE):
    print("FAIL: .github/workflows/ci.yaml missing workflow_dispatch: trigger")
    sys.exit(1)

if not re.search(r"^concurrency:[ \t]*$", text, re.MULTILINE):
    print("FAIL: .github/workflows/ci.yaml missing concurrency: block")
    sys.exit(1)

if "group: ci-${{ github.event.pull_request.number && format('pr-{0}', github.event.pull_request.number) || github.ref }}" not in text:
    print("FAIL: .github/workflows/ci.yaml missing expected PR/ref-isolated concurrency group")
    sys.exit(1)

if "cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}" not in text:
    print("FAIL: .github/workflows/ci.yaml missing cancel-in-progress guard for refs/heads/main")
    sys.exit(1)

for label, pattern in [
    ("unrendered '{%'", r"\{%"),
    ("unrendered 'raw'/'endraw'", r"\b(?:raw|endraw)\b"),
    ("bare 'ci-$'", r"ci-\$(?!\{\{)"),
]:
    if re.search(pattern, text):
        print(f"FAIL: .github/workflows/ci.yaml contains {label}")
        sys.exit(1)
PY

# 2. Verify docs/explanation/harness-and-cockpit.md has no downstream sandbox.yaml leak
#    and documents the shared runtime layer (`runtime` stage) + `just verify`.
python3 - "$tmpdir" <<'PY'
import pathlib, sys

doc = pathlib.Path(sys.argv[1]) / "docs" / "explanation" / "harness-and-cockpit.md"
if not doc.is_file():
    print(f"FAIL: missing {doc}")
    sys.exit(1)

text = doc.read_text(encoding="utf-8")
if "sandbox.yaml" in text.lower():
    print("FAIL: docs/explanation/harness-and-cockpit.md still references sandbox.yaml")
    sys.exit(1)

for needle in ("Layer 1 (`runtime`)", "just verify"):
    if needle not in text:
        print(f"FAIL: docs/explanation/harness-and-cockpit.md missing {needle!r}")
        sys.exit(1)
PY

# 3. Verify tests/conftest.py import-time thread caps, preset preservation, and xdist worker precedence.
python3 - "$tmpdir" <<'PY'
import json, os, pathlib, subprocess, sys

tmpdir = pathlib.Path(sys.argv[1])
venv_py = tmpdir / ".venv" / "bin" / "python"
python_bin = str(venv_py) if venv_py.is_file() else sys.executable

thread_vars = (
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)
xdist_vars = (
    "PYTEST_XDIST_AUTO_NUM_WORKERS",
    "PYTEST_XDIST_WORKER_COUNT",
)


def run_probe(code: str, overrides: dict[str, str]) -> str:
    env = dict(os.environ)
    for key in (*thread_vars, *xdist_vars):
        env.pop(key, None)
    env["PYTHONPATH"] = str(tmpdir)
    env.update(overrides)
    proc = subprocess.run(
        [python_bin, "-c", code],
        cwd=tmpdir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        print(f"FAIL: probe exited {proc.returncode}: {proc.stderr.strip()}")
        sys.exit(1)
    return proc.stdout.strip()


# 3a. All four thread vars default to "1" at import time when unset.
probe_threads = (
    "import json, os, tests.conftest; "
    "print(json.dumps({k: os.environ.get(k) for k in "
    "('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMEXPR_NUM_THREADS')}))"
)
defaults = json.loads(run_probe(probe_threads, {}))
expected_defaults = {k: "1" for k in thread_vars}
if defaults != expected_defaults:
    print(f"FAIL: expected import-time thread defaults {expected_defaults}, got {defaults}")
    sys.exit(1)

# 3b. Explicit preset (OMP_NUM_THREADS=4) is preserved while unset vars still default to "1".
preset = json.loads(run_probe(probe_threads, {"OMP_NUM_THREADS": "4"}))
expected_preset = {**expected_defaults, "OMP_NUM_THREADS": "4"}
if preset != expected_preset:
    print(f"FAIL: expected preset thread env {expected_preset}, got {preset}")
    sys.exit(1)

# 3c. PYTEST_XDIST_AUTO_NUM_WORKERS takes precedence over PYTEST_XDIST_WORKER_COUNT.
probe_cpu = "from tests.conftest import cgroup_cpu_count; print(cgroup_cpu_count())"
out_precedence = run_probe(
    probe_cpu,
    {"PYTEST_XDIST_AUTO_NUM_WORKERS": "2", "PYTEST_XDIST_WORKER_COUNT": "5"},
)
if out_precedence != "2":
    print(f"FAIL: expected PYTEST_XDIST_AUTO_NUM_WORKERS=2 to win over 5, got {out_precedence!r}")
    sys.exit(1)

# 3d. Fallback to PYTEST_XDIST_WORKER_COUNT still works when PYTEST_XDIST_AUTO_NUM_WORKERS is unset.
out_fallback = run_probe(probe_cpu, {"PYTEST_XDIST_WORKER_COUNT": "3"})
if out_fallback != "3":
    print(f"FAIL: expected fallback to PYTEST_XDIST_WORKER_COUNT=3, got {out_fallback!r}")
    sys.exit(1)
PY

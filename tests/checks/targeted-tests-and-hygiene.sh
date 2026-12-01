#!/usr/bin/env bash
# Verifies #33 (targeted tests pass without whole-package coverage gate), #34 (temp retention,
# just clean, cgroup-aware worker helper), and #35 (Layer 1 runtime + Layer 2 devcontainer).
set -euo pipefail
tmpdir="$1"

# 1. Targeted single-file pytest must exit 0 even when partial coverage < fail_under
(cd "$tmpdir" && uv run pytest tests/test_smoke.py -q) || {
  echo "FAIL: targeted uv run pytest tests/test_smoke.py failed"
  exit 1
}

# 2. just test-fast and just clean must work
(cd "$tmpdir" && just test-fast tests/test_smoke.py -q) || {
  echo "FAIL: just test-fast failed"
  exit 1
}
(cd "$tmpdir" && just clean) || {
  echo "FAIL: just clean failed"
  exit 1
}

# 3. just ci-test must still enforce --cov-fail-under
grep -q -- "--cov-fail-under=" "$tmpdir/justfile" || {
  echo "FAIL: just ci-test does not pass --cov-fail-under"
  exit 1
}

# 4. pyproject.toml sets tmp_path_retention_policy = "failed" and count = 1
grep -q 'tmp_path_retention_policy = "failed"' "$tmpdir/pyproject.toml" || {
  echo "FAIL: tmp_path_retention_policy missing from pyproject.toml"
  exit 1
}
grep -q 'tmp_path_retention_count = 1' "$tmpdir/pyproject.toml" || {
  echo "FAIL: tmp_path_retention_count missing from pyproject.toml"
  exit 1
}

# 5. cgroup_cpu_count honors PYTEST_XDIST_WORKER_COUNT
out=$(cd "$tmpdir" && PYTEST_XDIST_WORKER_COUNT=3 uv run python -c "from tests.conftest import cgroup_cpu_count; print(cgroup_cpu_count())")
[ "$out" = "3" ] || {
  echo "FAIL: cgroup_cpu_count did not honor PYTEST_XDIST_WORKER_COUNT=3 (got '$out')"
  exit 1
}

# 6. Dockerfile has Layer 1 runtime + Layer 2 devcontainer stages
grep -q "AS runtime" "$tmpdir/.devcontainer/Dockerfile" || {
  echo "FAIL: Dockerfile missing AS runtime stage"
  exit 1
}
grep -q "AS devcontainer" "$tmpdir/.devcontainer/Dockerfile" || {
  echo "FAIL: Dockerfile missing AS devcontainer stage"
  exit 1
}

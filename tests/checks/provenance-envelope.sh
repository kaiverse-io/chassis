#!/usr/bin/env bash
# chassis#68: release provenance envelope in runtime-image.yaml.
set -euo pipefail
tmpdir="$1"

resolve_yaml_python() {
  local cand
  for cand in \
    "$tmpdir/.venv/bin/python" \
    "$(dirname "$(realpath "$(command -v copier 2>/dev/null || echo /nonexistent)" 2>/dev/null || echo /nonexistent)")/python" \
    "$(head -n1 "$(command -v copier 2>/dev/null || echo /nonexistent)" 2>/dev/null | sed 's/^#!//' | awk '{print $1}')" \
    "python3"; do
    if [ -n "$cand" ] && [ -x "$cand" ] && "$cand" -c "import yaml" 2>/dev/null; then
      printf '%s\n' "$cand"
      return 0
    fi
  done
  if command -v uv >/dev/null 2>&1; then
    printf '%s\n' "uv run --with pyyaml python3"
    return 0
  fi
  echo "FAIL: no Python interpreter with PyYAML available" >&2
  return 1
}

wf="$tmpdir/.github/workflows/runtime-image.yaml"
test -f "$wf" || { echo "FAIL: runtime-image.yaml not stamped"; exit 1; }
grep -q 'BUILD_GIT_SHA=' "$wf" || { echo "FAIL: runtime-image.yaml missing BUILD_GIT_SHA build-arg"; exit 1; }
grep -q 'org.opencontainers.image.revision=' "$wf" || { echo "FAIL: runtime-image.yaml missing OCI revision label"; exit 1; }

yaml_py="$(resolve_yaml_python)"
# shellcheck disable=SC2086
$yaml_py - "$wf" <<'PY'
import pathlib, sys, yaml
data = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
assert isinstance(data, dict) and "jobs" in data and "publish" in data["jobs"], data
PY

echo "ok: runtime-image.yaml provenance envelope verified"

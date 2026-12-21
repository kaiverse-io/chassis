#!/usr/bin/env bash
# agent-no-bare-noqa and no-inline-prompt-literals used to be WARNING while both
# opengrep runners filter --severity ERROR, so they never fired. Proves the promoted
# rules actually catch violations, using a throwaway fixture built in mktemp -d —
# never commit a violating fixture, or chassis's own ci-secrets/opengrep self-trips.
set -euo pipefail
tmpdir="$1"

command -v opengrep >/dev/null 2>&1 || {
  echo "SKIP: opengrep not installed — cannot verify rule enforcement"
  exit 0
}

rules_dir="$tmpdir/.opengrep/rules"
test -d "$rules_dir" || {
  echo "FAIL: no .opengrep/rules/ in stamped output"
  exit 1
}

fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT

cat > "$fixture/bad_noqa.py" <<'PY'
import os  # noqa
PY

cat > "$fixture/bad_mypy_ignore.py" <<'PY'
# mypy: ignore-errors
x = 1
PY

cat > "$fixture/bad_skip_verify.sh" <<'SH'
#!/usr/bin/env bash
HUSKY=0 git -c core.hooksPath=/dev/null commit -m "wip"
SH

python3 - "$fixture/bad_prompt.py" <<'PY'
import sys
long_body = "x" * 220
content = 'prompt = """' + long_body + '"""\n'
open(sys.argv[1], "w").write(content)
PY

python3 - "$fixture/bad_single_line_prompt.py" <<'PY'
import sys
long_body = "y" * 220
open(sys.argv[1], "w").write('system_prompt = "' + long_body + '"\n')
PY

ids=$(opengrep scan --config "$rules_dir" "$fixture" --severity ERROR --json 2>/dev/null \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print("\n".join(sorted({r.get("check_id","") for r in d.get("results", [])})))' \
  || true)

for expected_id in agent-no-bare-noqa agent-no-bare-type-ignore agent-no-skip-verify no-inline-prompt-literals; do
  grep -q "$expected_id" <<<"$ids" || {
    echo "FAIL: opengrep missed expected rule ID '$expected_id' (found: $ids)"
    exit 1
  }
done

if [ -f "$rules_dir/runtime-agent-safety.yaml" ]; then
  rt_fix=$(mktemp -d)
  trap 'rm -rf "$fixture" "$rt_fix"' EXIT
  cat > "$rt_fix/bad_subproc.py" <<'PY'
import subprocess

subprocess.run(["echo", "hi"])
PY
  rt_out=$(opengrep scan --config "$rules_dir/runtime-agent-safety.yaml" "$rt_fix" --severity ERROR --json 2>/dev/null \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d.get("results", [])))' \
    || echo 0)
  [ "$rt_out" -ge 1 ] || {
    echo "FAIL: runtime-agent-safety.yaml missed subprocess.run without env="
    exit 1
  }
fi

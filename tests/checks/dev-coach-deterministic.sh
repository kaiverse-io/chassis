#!/usr/bin/env bash
# Deterministic dev-coach collector and skill run-log hook must work on a stamped repo
# without logging prompt text (ADR-013, skill-lifecycle-principles).
set -euo pipefail
tmpdir="$1"

# 1. Collector script runs and emits valid JSON with expected keys
out=$(cd "$tmpdir" && python3 .agents/skills/dev-coach/scripts/collect_signals.py)
python3 - "$out" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
for key in ("memory", "git_rework", "skills"):
    assert key in data, f"missing {key}"
assert data["skills"]["run_log_present"] is False
names = {s["name"] for s in data["skills"]["skills"]}
assert {"dev-coach", "adversarial-audit", "research", "state-machine-audit"}.issubset(names), names
PY

# 2. Run-log hook records skill name on /dev-coach without storing prompt text
(cd "$tmpdir" && printf '{"prompt":"/dev-coach check secret-token-123"}\n' | bash .claude/hooks/log-skill-run.sh)
log="$tmpdir/.agents/memory/skill-runs.jsonl"
test -f "$log" || { echo "FAIL: log-skill-run.sh did not create skill-runs.jsonl"; exit 1; }
grep -q '"skill": "dev-coach"' "$log" || { echo "FAIL: skill name not logged"; exit 1; }
if grep -q "secret-token-123" "$log"; then
  echo "FAIL: log-skill-run.sh leaked prompt text into skill-runs.jsonl"
  exit 1
fi

# 3. Collector now sees run_log_present=true and recorded_runs=1 for dev-coach
out2=$(cd "$tmpdir" && python3 .agents/skills/dev-coach/scripts/collect_signals.py)
python3 - "$out2" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
assert data["skills"]["run_log_present"] is True
dc = next(s for s in data["skills"]["skills"] if s["name"] == "dev-coach")
assert dc["recorded_runs"] == 1, dc
PY

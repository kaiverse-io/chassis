#!/usr/bin/env bash
# Deterministic dev-coach collector and skill run-log hook must work on a disposable copy
# of a stamped repo without mutating shared $tmpdir or logging prompt text (Claude + Antigravity).
set -euo pipefail
tmpdir="$1"

work="$(mktemp -d)"
fake_home="$(mktemp -d)"
trap 'rm -rf "$work" "$fake_home"' EXIT
export HOME="$fake_home"
cp -a "$tmpdir/." "$work/"

# 1. Collector script runs and emits valid JSON with expected keys on clean copy.
out=$(cd "$work" && python3 .agents/skills/dev-coach/scripts/collect_signals.py)
python3 - "$out" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
for key in ("memory", "git_rework", "skills"):
    assert key in data, f"missing {key}"
assert data["skills"]["run_log_present"] is False, data["skills"]
names = {s["name"] for s in data["skills"]["skills"]}
assert {"dev-coach", "adversarial-audit", "research", "state-machine-audit"}.issubset(names), names
PY

# 2. Claude UserPromptSubmit run-log hook records skill name on /dev-coach without storing prompt text.
(cd "$work" && printf '{"prompt":"/dev-coach check secret-token-123"}\n' | bash .claude/hooks/log-skill-run.sh)
log="$work/.agents/memory/skill-runs.jsonl"
test -f "$log" || { echo "FAIL: log-skill-run.sh did not create skill-runs.jsonl"; exit 1; }
grep -q '"skill": "dev-coach"' "$log" || { echo "FAIL: skill name not logged"; exit 1; }
if grep -q "secret-token-123" "$log"; then
  echo "FAIL: log-skill-run.sh leaked Claude prompt text into skill-runs.jsonl"
  exit 1
fi

# 3. Antigravity mode (`--antigravity` with `lastUserInput`) also records skill name without leaking prompt text.
(cd "$work" && printf '{"lastUserInput":"/dev-coach audit secret-antigravity-456"}\n' | bash .claude/hooks/log-skill-run.sh --antigravity)
if grep -q "secret-antigravity-456" "$log"; then
  echo "FAIL: log-skill-run.sh --antigravity leaked lastUserInput text into skill-runs.jsonl"
  exit 1
fi

# 4. Collector sees run_log_present=true and recorded_runs=2 for dev-coach, while shared $tmpdir stayed clean.
out2=$(cd "$work" && python3 .agents/skills/dev-coach/scripts/collect_signals.py)
python3 - "$out2" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
assert data["skills"]["run_log_present"] is True
dc = next(s for s in data["skills"]["skills"] if s["name"] == "dev-coach")
assert dc["recorded_runs"] == 2, dc
PY

test ! -e "$tmpdir/.agents/memory/skill-runs.jsonl" || {
  echo "FAIL: shared \$tmpdir was polluted with .agents/memory/skill-runs.jsonl"
  exit 1
}

echo "ok: dev-coach collector and Claude + Antigravity skill run-log hook verified without mutating shared stamp"

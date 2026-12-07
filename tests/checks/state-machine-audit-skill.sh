#!/usr/bin/env bash
# chassis#44: the state-machine-audit skill is stamped, separates workflow FSMs from runtime FSMs,
# and ships hypothesis in dev dependencies while keeping runtime [project] dependencies empty.
set -euo pipefail
tmpdir="$1"
f="$tmpdir/.agents/skills/state-machine-audit/SKILL.md"
test -f "$f" || { echo "FAIL: state-machine-audit skill not stamped"; exit 1; }
for needle in "Build-time workflow FSM" "Runtime app FSM" "RuleBasedStateMachine" "Quint" "TLA+" "deterministic regression"; do
  grep -q "$needle" "$f" || { echo "FAIL: skill missing '$needle'"; exit 1; }
done
test "$(wc -l < "$f")" -le 120 || { echo "FAIL: SKILL.md over 120 lines — keep it concise"; exit 1; }
grep -qE '^dependencies = \[\]$' "$tmpdir/pyproject.toml" || {
  echo "FAIL: default runtime [project] dependencies must remain empty"
  exit 1
}
grep -qi 'hypothesis' "$tmpdir/pyproject.toml" || {
  echo "FAIL: hypothesis missing from [dependency-groups] dev in pyproject.toml"
  exit 1
}
test -L "$tmpdir/.claude/skills" || [ -e "$tmpdir/.claude/skills/state-machine-audit/SKILL.md" ] || { echo "FAIL: skill not reachable from .claude/skills"; exit 1; }
echo "ok: state-machine-audit skill and Hypothesis dev profile stamped"

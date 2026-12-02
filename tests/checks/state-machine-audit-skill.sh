#!/usr/bin/env bash
# chassis#44: the state-machine-audit skill is stamped, separates workflow FSMs from runtime FSMs,
# and does not add heavy default dependencies (hypothesis is opt-in via `uv add --dev`).
set -euo pipefail
tmpdir="$1"
f="$tmpdir/.agents/skills/state-machine-audit/SKILL.md"
test -f "$f" || { echo "FAIL: state-machine-audit skill not stamped"; exit 1; }
for needle in "Build-time workflow FSM" "Runtime app FSM" "RuleBasedStateMachine" "Quint" "TLA+" "deterministic regression"; do
  grep -q "$needle" "$f" || { echo "FAIL: skill missing '$needle'"; exit 1; }
done
test "$(wc -l < "$f")" -le 120 || { echo "FAIL: SKILL.md over 120 lines — keep it concise"; exit 1; }
if grep -qi 'hypothesis' "$tmpdir/pyproject.toml"; then
  echo "FAIL: hypothesis must stay opt-in, not a default dev dependency"; exit 1
fi
test -L "$tmpdir/.claude/skills" || [ -e "$tmpdir/.claude/skills/state-machine-audit/SKILL.md" ] || { echo "FAIL: skill not reachable from .claude/skills"; exit 1; }
echo "ok: state-machine-audit skill stamped"

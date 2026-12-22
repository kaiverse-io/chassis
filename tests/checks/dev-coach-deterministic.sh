#!/usr/bin/env bash
# Deterministic dev-coach collector runs on a disposable copy of a stamped repo
# without mutating shared $tmpdir (log-skill-run.sh pruned in v0.29.0 / #98).
set -euo pipefail
tmpdir="$1"

work="$(mktemp -d)"
fake_home="$(mktemp -d)"
trap 'rm -rf "$work" "$fake_home"' EXIT
export HOME="$fake_home"
cp -a "$tmpdir/." "$work/"

out=$(cd "$work" && python3 .agents/skills/dev-coach/scripts/collect_signals.py)
python3 - "$out" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
for key in ("memory", "git_rework", "skills"):
    assert key in data, f"missing {key}"
names = {s["name"] for s in data["skills"]["skills"]}
assert {"dev-coach", "adversarial-audit", "research", "state-machine-audit"}.issubset(names), names
PY

test ! -e "$tmpdir/.claude/hooks/log-skill-run.sh" || {
  echo "FAIL: pruned log-skill-run.sh still stamped"
  exit 1
}
echo "ok: dev-coach collector verified and pruned log-skill-run.sh absent"

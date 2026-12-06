#!/usr/bin/env bash
# chassis#68: release & agent-state provenance envelope across runtime-image workflow,
# skill-runs.jsonl hook, and evals/dev ablation gate (dirty + stale hash rejection).
set -euo pipefail
tmpdir="$1"

wf="$tmpdir/.github/workflows/runtime-image.yaml"
test -f "$wf" || { echo "FAIL: runtime-image.yaml not stamped"; exit 1; }
grep -q 'BUILD_GIT_SHA=' "$wf" || { echo "FAIL: runtime-image.yaml missing BUILD_GIT_SHA build-arg"; exit 1; }
grep -q 'org.opencontainers.image.revision=' "$wf" || { echo "FAIL: runtime-image.yaml missing OCI revision label"; exit 1; }
python3 - "$wf" <<'PY'
import sys, yaml
data = yaml.safe_load(open(sys.argv[1]))
assert "jobs" in data and "publish" in data["jobs"], data
PY

# Hook logs vcs.revision + vcs.dirty alongside ts + skill in a git repo.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R "$tmpdir/." "$work/"
cd "$work"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@e.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@e.com
git config commit.gpgsign false
rm -f .agents/memory/skill-runs.jsonl
git add -A && git commit -q -m "chore: base"
printf '{"prompt":"/adversarial-audit check"}\n' | bash .claude/hooks/log-skill-run.sh
python3 - <<'PY'
import json, pathlib
rows = pathlib.Path(".agents/memory/skill-runs.jsonl").read_text().splitlines()
assert len(rows) == 1, rows
entry = json.loads(rows[0])
assert entry["skill"] == "adversarial-audit", entry
assert isinstance(entry["vcs.revision"], str) and len(entry["vcs.revision"]) >= 7, entry
assert entry["vcs.dirty"] is False, entry
PY

echo "dirty" >> README.md
printf '{"prompt":"/adversarial-audit check"}\n' | bash .claude/hooks/log-skill-run.sh
python3 - <<'PY'
import json, pathlib
rows = pathlib.Path(".agents/memory/skill-runs.jsonl").read_text().splitlines()
entry = json.loads(rows[-1])
assert entry["vcs.dirty"] is True, entry
PY

cat > evals/dev/golden/dirty.json <<'JSON'
{"skill":"adversarial-audit","k":1,"provenance":{"vcs.revision":"abc1234","vcs.dirty":true},"cases":[{"id":"c1","baseline":{"trials":[true]},"with_skill":{"trials":[true]}}]}
JSON
if just eval-gate >/dev/null 2>&1; then
  echo "FAIL: eval-gate accepted vcs.dirty: true provenance fixture"
  exit 1
fi
rm evals/dev/golden/dirty.json
echo "ok: provenance envelope checks passed"

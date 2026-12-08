#!/usr/bin/env bash
# chassis#46: collect_signals.py reports delivery signals (PR batch size, 14-day rework proxy,
# review rounds/edit tax, cost per merged PR), zero fake HTML-comment papercuts on a fresh stamp,
# and per-skill prune signals, degrading to a stated reason when an instrument is missing.
set -euo pipefail
tmpdir="$1"
work="$(mktemp -d)"
bin="$(mktemp -d)"
fake_home="$(mktemp -d)"
trap 'rm -rf "$work" "$bin" "$fake_home"' EXIT
export HOME="$fake_home"

cp -a "$tmpdir/." "$work/"
cd "$work"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@e.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@e.com
git config commit.gpgsign false
git add -A && git commit -q -m "chore: baseline" || true
printf 'a\nb\nc\n' > one.txt && git add one.txt && git commit -q -m "feat: add one"
printf 'a\nb\nc\nd\n' > one.txt && git add one.txt && git commit -q -m "fix: touch one again"
# A scoped path containing "@" must not be truncated by the log parser (touch it twice: rework).
mkdir -p 'pkg/@scope' && printf 'x\n' > 'pkg/@scope/i.ts' && git add -A && git commit -q -m "feat: scoped file"
printf 'y\n' >> 'pkg/@scope/i.ts' && git add -A && git commit -q -m "fix: scoped file again"

# A PATH holding only python3 and git (symlinks), so gh and codeburn are truly absent.
ln -s "$(command -v python3)" "$bin/python3"
ln -s "$(command -v git)" "$bin/git"
out=$(PATH="$bin" "$bin/python3" .agents/skills/dev-coach/scripts/collect_signals.py)
python3 - "$out" <<'PY'
import json, sys
payload = json.loads(sys.argv[1])
assert payload["memory"]["papercuts"] == [], f"fresh stamp should have 0 papercuts, got {payload['memory']['papercuts']}"
d = payload["delivery"]
git = d["git"]
assert git["available"] and git["merged_commits"] >= 2, git
assert git["batch_size"]["count"] >= 2 and "p90_lines" in git["batch_size"], git
assert git["rework_proxy"]["lines_in_files_retouched_within_14d"] >= 2, git["rework_proxy"]
assert d["review"]["available"] is False and d["review"]["reason"], d["review"]
cost = d["cost"]
assert cost["cost_per_merged_pr"] is None and cost["reason"], cost
assert "machine_wide_cost" in cost, cost
PY
python3 - "$out" <<'PY'
import json, sys
skills = json.loads(sys.argv[1])["skills"]["skills"]
assert all("ablation" in s and "prune_signals" in s for s in skills)
assert all(s["ablation"] is None for s in skills), "no fixture => unmeasured, not 'no value'"
PY

# A fixture with lift <= 0 for a real skill surfaces as a prune signal (and only then).
cat > evals/dev/golden/adversarial-audit.json <<'JSON'
{"skill":"adversarial-audit","k":1,"cases":[{"id":"c1","baseline":{"trials":[true]},"with_skill":{"trials":[true]}}]}
JSON
out=$(python3 .agents/skills/dev-coach/scripts/collect_signals.py)
python3 - "$out" <<'PY'
import json, sys
s = {x["name"]: x for x in json.loads(sys.argv[1])["skills"]["skills"]}
assert s["adversarial-audit"]["ablation"]["lift"] == 0, s["adversarial-audit"]
assert "lift_le_zero" in s["adversarial-audit"]["prune_signals"], s["adversarial-audit"]
assert s["dev-coach"]["prune_signals"] == [], s["dev-coach"]
PY
echo "ok: delivery signals, empty initial papercuts, and prune signals reported"

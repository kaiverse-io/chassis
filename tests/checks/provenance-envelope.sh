#!/usr/bin/env bash
# chassis#68: release & agent-state provenance envelope across runtime-image workflow,
# skill-runs.jsonl hook, and evals/dev ablation gate (dirty + stale skill_sha256 rejection).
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

# Hook logs vcs.revision + vcs.dirty alongside ts + skill in a git repo.
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp -a "$tmpdir/." "$work/"
cd "$work"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@e.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@e.com
git config commit.gpgsign false
rm -f .agents/memory/skill-runs.jsonl
git add -A && git commit -q -m "chore: base" || true
printf '{"prompt":"/adversarial-audit check"}\n' | bash .claude/hooks/log-skill-run.sh
python3 - <<'PY'
import json, pathlib
rows = pathlib.Path(".agents/memory/skill-runs.jsonl").read_text(encoding="utf-8").splitlines()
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
rows = pathlib.Path(".agents/memory/skill-runs.jsonl").read_text(encoding="utf-8").splitlines()
entry = json.loads(rows[-1])
assert entry["vcs.dirty"] is True, entry
PY

# 1. Dirty provenance (`vcs.dirty: true`) must fail `just eval-gate`.
cat > evals/dev/golden/dirty.json <<'JSON'
{"skill":"adversarial-audit","k":1,"provenance":{"vcs.revision":"abc1234","vcs.dirty":true},"cases":[{"id":"c1","baseline":{"trials":[true]},"with_skill":{"trials":[true]}}]}
JSON
if just eval-gate >/dev/null 2>&1; then
  echo "FAIL: eval-gate accepted vcs.dirty: true provenance fixture"
  exit 1
fi
rm -f evals/dev/golden/dirty.json

# 2. Stale `skill_sha256` provenance must fail `just eval-gate`, pass with `--allow-stale`, and pass when fresh.
head_sha="$(git rev-parse --short HEAD)"
cat > evals/dev/golden/stale_hash.json <<JSON
{"skill":"adversarial-audit","k":1,"provenance":{"vcs.revision":"$head_sha","vcs.dirty":false,"skill_sha256":"0000000000000000000000000000000000000000000000000000000000000000"},"cases":[{"id":"c1","baseline":{"trials":[true]},"with_skill":{"trials":[true]}}]}
JSON
if just eval-gate >/dev/null 2>&1; then
  echo "FAIL: eval-gate accepted stale skill_sha256 provenance fixture"
  exit 1
fi
python3 evals/dev/ablate_skill.py --gate --allow-stale >/dev/null || {
  echo "FAIL: ablate_skill.py --gate --allow-stale rejected stale hash override"
  exit 1
}

real_sha="$(python3 -c 'import hashlib, pathlib; print(hashlib.sha256(pathlib.Path(".agents/skills/adversarial-audit/SKILL.md").read_bytes()).hexdigest())')"
cat > evals/dev/golden/fresh_hash.json <<JSON
{"skill":"adversarial-audit","k":1,"provenance":{"vcs.revision":"$head_sha","vcs.dirty":false,"skill_sha256":"$real_sha"},"cases":[{"id":"c1","baseline":{"trials":[true]},"with_skill":{"trials":[true]}}]}
JSON
rm -f evals/dev/golden/stale_hash.json
just eval-gate >/dev/null || {
  echo "FAIL: eval-gate rejected fresh skill_sha256 provenance fixture"
  exit 1
}

echo "ok: provenance envelope (dirty + stale skill_sha256 rejection) checks passed"

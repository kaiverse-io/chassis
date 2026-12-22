#!/usr/bin/env bash
# End-to-end verification of embedded Alibaba Open Code Review delegation mode (#102):
# - Stamped open-code-review-delegate/{SKILL.md,UPSTREAM.md,SHA256SUMS} exist and pass _ci-skills
# - SKILL.md <= 100 lines and contains zero unpinned `npm install -g` instructions
# - Root chassis symlinks expose open-code-review-delegate via .agents/skills and .claude/skills
# - When `ocr` is on PATH (CI / devcontainer / bootstrapped host), verify preview, rule, and
#   `just review-preview` JSON output against a synthetic commit in a temp stamped repo.
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="$1"
skill_dir="$tmpdir/.agents/skills/open-code-review-delegate"

for req in SKILL.md UPSTREAM.md LICENSE SHA256SUMS; do
  test -f "$skill_dir/$req" || { echo "FAIL: missing $skill_dir/$req"; exit 1; }
done

lines=$(wc -l < "$skill_dir/SKILL.md")
[ "$lines" -le 100 ] || { echo "FAIL: open-code-review-delegate SKILL.md has $lines lines (limit 100)"; exit 1; }

if grep -q 'npm install -g' "$skill_dir/SKILL.md"; then
  echo "FAIL: open-code-review-delegate SKILL.md must not instruct unpinned npm install -g"
  exit 1
fi

test -e "$tmpdir/.claude/skills/open-code-review-delegate/SKILL.md" || {
  echo "FAIL: open-code-review-delegate not reachable via stamped .claude/skills"
  exit 1
}
test -L "$repo_root/.agents/skills/open-code-review-delegate" || {
  echo "FAIL: chassis root missing .agents/skills/open-code-review-delegate symlink"
  exit 1
}
test -e "$repo_root/.claude/skills/open-code-review-delegate/SKILL.md" || {
  echo "FAIL: chassis root .claude/skills/open-code-review-delegate/SKILL.md not reachable"
  exit 1
}
if ! { test -L "$repo_root/CONSTITUTION.md" && test -f "$repo_root/CONSTITUTION.md"; }; then
  echo "FAIL: chassis root CONSTITUTION.md symlink missing or broken"
  exit 1
fi
if ! { test -L "$repo_root/.codex" && test -f "$repo_root/.codex/config.toml" && test -f "$repo_root/.codex/rules/default.rules"; }; then
  echo "FAIL: chassis root .codex symlink missing or incomplete"
  exit 1
fi
if ! { test -f "$repo_root/.github/workflows/adlc-gate.yaml" && grep -qF '"ocr", "delegate", "preview"' "$repo_root/.github/workflows/adlc-gate.yaml" && grep -qF '"ocr", "delegate", "rule"' "$repo_root/.github/workflows/adlc-gate.yaml"; }; then
  echo "FAIL: chassis root .github/workflows/adlc-gate.yaml missing ocr delegate preview/rule"
  exit 1
fi
if ! { test -f "$repo_root/.github/workflows/ci.yml" && grep -qF '"ocr", "delegate", "preview"' "$repo_root/.github/workflows/ci.yml" && grep -qF '"ocr", "delegate", "rule"' "$repo_root/.github/workflows/ci.yml"; }; then
  echo "FAIL: chassis root .github/workflows/ci.yml missing ocr delegate preview/rule"
  exit 1
fi
if ! { test -f "$tmpdir/.github/workflows/ci.yaml" && grep -qF '"ocr", "delegate", "preview"' "$tmpdir/.github/workflows/ci.yaml" && grep -qF '"ocr", "delegate", "rule"' "$tmpdir/.github/workflows/ci.yaml"; }; then
  echo "FAIL: stamped .github/workflows/ci.yaml missing ocr delegate preview/rule"
  exit 1
fi
(cd "$repo_root" && just _ci-skills >/dev/null && just _ci-file-size >/dev/null) || {
  echo "FAIL: chassis root _ci-skills or _ci-file-size failed"
  exit 1
}

python3 "$tmpdir/scripts/check_mcp_and_skills.py" "$tmpdir" >/dev/null || {
  echo "FAIL: check_mcp_and_skills.py failed on stamped repo with open-code-review-delegate"
  exit 1
}
(cd "$tmpdir" && just _ci-skills >/dev/null) || {
  echo "FAIL: _ci-skills failed with open-code-review-delegate"
  exit 1
}

if command -v ocr >/dev/null 2>&1; then
  work="$(mktemp -d)"
  trap 'rm -rf "$work"' EXIT
  cp -a "$tmpdir/." "$work/"
  cd "$work"
  export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@e.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@e.com
  git config commit.gpgsign false
  if ! git rev-parse --verify HEAD >/dev/null 2>&1; then
    git add -A && git commit -q -m "chore: baseline"
  fi
  pkg=$(sed -n 's/^python_package_name: //p' .copier-answers.yml)
  target_py="src/$pkg/ocr_smoke.py"
  mkdir -p "$(dirname "$target_py")"
  printf 'def add(a: int, b: int) -> int:\n    return a + b\n' > "$target_py"
  git add "$target_py"
  git commit -q -m "feat: add ocr smoke target"

  prev_json="$(ocr delegate preview --from HEAD~1 --format json)"
  rule_json="$(ocr delegate rule --from HEAD~1 --format json "$target_py")"
  just_json="$(just review-preview HEAD~1)"

  python3 - "$target_py" "$prev_json" "$rule_json" "$just_json" <<'PY'
import json
import sys

target, prev_raw, rule_raw, just_raw = sys.argv[1:5]
prev = json.loads(prev_raw)
rule = json.loads(rule_raw)
jprev = json.loads(just_raw)

assert prev.get("schema_version") == "1", prev
assert prev.get("reviewable_count", 0) >= 1, prev
assert any(f.get("path") == target for f in prev.get("reviewable_files", [])), prev

assert rule.get("schema_version") == "1", rule
groups = rule.get("groups", [])
assert len(groups) >= 1 and any(g.get("rule", "").strip() for g in groups), rule

assert jprev.get("schema_version") == "1", jprev
assert jprev.get("reviewable_count", 0) >= 1, jprev
PY
  echo "ok: open-code-review-delegate skill, root symlinks, and live ocr delegate preview/rule verified"
else
  echo "ok: open-code-review-delegate skill and root symlinks verified (ocr not on PATH; live CLI check skipped)"
fi

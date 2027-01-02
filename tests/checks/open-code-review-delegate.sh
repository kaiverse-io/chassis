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
[ "$lines" -le 95 ] || { echo "FAIL: open-code-review-delegate SKILL.md has $lines lines (limit 95)"; exit 1; }
for pattern in '^## Cross-Model Blind Witness' 'APPROVE <sha>' 'REQUEST_CHANGES <sha>' '## Unknowns'; do
  grep -qF -- "${pattern#^}" "$skill_dir/SKILL.md" || { echo "FAIL: SKILL.md missing '$pattern'"; exit 1; }
done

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
for wf in "$repo_root/.github/workflows/adlc-gate.yaml" "$repo_root/.github/workflows/ci.yml" \
  "$tmpdir/.github/workflows/adlc-gate.yaml" "$tmpdir/.github/workflows/ci.yaml"; do
  grep -qF 'run: python3 scripts/ocr_preview.py' "$wf" || { echo "FAIL: $wf does not run ocr_preview.py"; exit 1; }
done
test -f "$repo_root/scripts/ocr_preview.py" || { echo "FAIL: chassis root scripts/ocr_preview.py missing or broken"; exit 1; }
grep -qF 'scripts/ocr_preview.py' "$tmpdir/CODEOWNERS" || { echo "FAIL: CODEOWNERS does not protect ocr_preview.py"; exit 1; }

# ── Rule lookup in batches: every file once, no duplicated group, a failing batch fails ──
stub="$(mktemp -d)"
trap 'rm -rf "$stub"' EXIT
cat > "$stub/ocr" <<'PY'
#!/usr/bin/env python3
import json, os, pathlib, sys

args = sys.argv[1:]
if args[1] == "preview":
    files = [{"path": f"f{n}.py"} for n in range(120)]
    print(json.dumps({"total_files": 120, "reviewable_count": 120, "reviewable_files": files}))
    raise SystemExit(0)
files = args[args.index("json") + 1 :]
log = pathlib.Path(os.environ["STUB_LOG"])
with log.open("a") as fh:
    fh.write(json.dumps(files) + "\n")
call = len(log.read_text().splitlines())
if str(call) == os.environ.get("STUB_FAIL_CALL"):
    raise SystemExit("stub failure")
groups = [
    {"pattern": "**/*.py", "source": "builtin", "rule": "python", "files": files[1:]},
    {"pattern": "**/*", "source": "builtin", "rule": "default", "files": files[:1]},
]
if call % 2 == 0:
    groups.reverse()
for n, group in enumerate(groups, 1):
    group["group_id"] = n
print(json.dumps({"groups": groups}))
PY
chmod +x "$stub/ocr"
run_preview() { # <failing call number or empty>
  rm -f "$stub/log" "$stub/summary.md"
  STUB_LOG="$stub/log" STUB_FAIL_CALL="$1" GITHUB_STEP_SUMMARY="$stub/summary.md" \
    PATH="$stub:$PATH" python3 "$tmpdir/scripts/ocr_preview.py"
}
out=$(run_preview "") || { echo "FAIL: ocr_preview.py failed with 120 files"; exit 1; }
grep -qF 'rule_groups=2' <<<"$out" || { echo "FAIL: batches did not merge into 2 groups: $out"; exit 1; }
python3 - "$stub/log" "$stub/summary.md" <<'PY'
import json, pathlib, re, sys

calls = [json.loads(ln) for ln in pathlib.Path(sys.argv[1]).read_text().splitlines()]
assert [len(c) for c in calls] == [50, 50, 20], f"FAIL: batch sizes {[len(c) for c in calls]}"
seen = [f for c in calls for f in c]
assert len(seen) == len(set(seen)) == 120, "FAIL: not every file was sent exactly once"
rows = re.findall(r"^\| (\d+) \| `([^`]+)` \| (\d+) \|$", pathlib.Path(sys.argv[2]).read_text(), re.M)
assert rows == [("1", "**/*.py", "117"), ("2", "**/*", "3")], f"FAIL: merged rows {rows}"
PY
if run_preview 2 >/dev/null 2>&1; then
  echo "FAIL: ocr_preview.py passed although one batch failed"; exit 1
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
  trap 'rm -rf "$work" "$stub"' EXIT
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

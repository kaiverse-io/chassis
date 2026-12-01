#!/usr/bin/env bash
# Default-branch push protection must ship in every stamped repo (defense-in-depth for
# GitHub Free private repos where server-side branch protection returns HTTP 403).
set -euo pipefail
tmpdir="$1"

script="$tmpdir/scripts/check-no-push-main.sh"
test -x "$script" || {
  echo "FAIL: $script missing or not executable"
  exit 1
}

# Verify script blocks refs/heads/main and refs/heads/master, allows feature branches & override
for ref in refs/heads/main refs/heads/master; do
  if printf 'refs/heads/main 0000 %s 0000\n' "$ref" | bash "$script" >/dev/null 2>&1; then
    echo "FAIL: check-no-push-main.sh allowed direct push to $ref"
    exit 1
  fi
done

printf 'refs/heads/feat/x 0000 refs/heads/feat/x 0000\n' | bash "$script" || {
  echo "FAIL: check-no-push-main.sh blocked feature branch push"
  exit 1
}

ALLOW_DIRECT_MAIN_PUSH=1 bash "$script" <<<$'refs/heads/main 0000 refs/heads/main 0000\n' || {
  echo "FAIL: ALLOW_DIRECT_MAIN_PUSH=1 override did not succeed"
  exit 1
}

# Verify pre-commit wires pre-push and .git/hooks/pre-push exists on fresh stamp
grep -qE '^default_install_hook_types:.*pre-push' "$tmpdir/.pre-commit-config.yaml" || {
  echo "FAIL: .pre-commit-config.yaml missing pre-push in default_install_hook_types"
  exit 1
}
grep -q 'no-push-main' "$tmpdir/.pre-commit-config.yaml" || {
  echo "FAIL: .pre-commit-config.yaml missing no-push-main hook"
  exit 1
}
test -x "$tmpdir/.git/hooks/pre-push" || {
  echo "FAIL: .git/hooks/pre-push was not installed by copier _tasks"
  exit 1
}

# Verify Claude and Codex deny direct pushes to main/master
python3 - "$tmpdir/.claude/settings.json" <<'PY'
import json, sys
deny = json.load(open(sys.argv[1]))["permissions"]["deny"]
need = [
    "Bash(git push * main*)",
    "Bash(git push * master*)",
    "Bash(git push origin main*)",
    "Bash(git push origin master*)",
    "Bash(*ALLOW_DIRECT_MAIN_PUSH*)",
]
missing = [d for d in need if d not in deny]
if missing:
    print(f"FAIL: .claude/settings.json missing main-push deny rules: {missing}")
    sys.exit(1)
PY

rules="$tmpdir/.codex/rules/default.rules"
for target in main master; do
  grep -q "pattern = \[\"git\", \"push\", \"origin\", \"$target\"\]" "$rules" || {
    echo "FAIL: .codex/rules/default.rules missing git push origin $target rule"
    exit 1
  }
done

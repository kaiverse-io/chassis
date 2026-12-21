#!/usr/bin/env bash
# Verifies chassis#72 (_ci-feature-map), #73 (code-hygiene opengrep rules + check-first /dev-coach),
# and #74 (statechart skill + CODEOWNERS holdout protection for tests/boundary/ & evals/dev/golden/).
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="${1:-}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ -z "$tmpdir" ]; then
  tmpdir="$work/default"
  copier copy "$repo_root" "$tmpdir" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
    --data "project_name=DefaultProject" --data "python_package_name=default_project" \
    --data "description=Default stamp check" --data "author_name=Test" \
    --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
    --data "license=Proprietary" --overwrite >/dev/null
fi

# ── #72: check_feature_map.py & _ci-feature-map ──────────────────────────────
fm_script="$tmpdir/scripts/check_feature_map.py"
test -f "$fm_script" || { echo "FAIL: scripts/check_feature_map.py not stamped"; exit 1; }
lines=$(wc -l < "$fm_script")
[ "$lines" -le 250 ] || { echo "FAIL: check_feature_map.py has $lines lines (limit 250)"; exit 1; }
grep -q '_ci-feature-map' "$tmpdir/justfile" || { echo "FAIL: justfile missing _ci-feature-map"; exit 1; }
(cd "$tmpdir" && just --show ci-docs | grep -q '_ci-feature-map') || {
  echo "FAIL: ci-docs does not invoke _ci-feature-map"
  exit 1
}

fm="$work/fm"
cp -a "$tmpdir/." "$fm/"
(cd "$fm" && just _ci-feature-map >/dev/null) || {
  echo "FAIL: _ci-feature-map failed on fresh default stamp"
  exit 1
}

# Missing feature-map.md must fail
mv "$fm/docs/feature-map.md" "$fm/docs/feature-map.md.bak"
if (cd "$fm" && just _ci-feature-map >/dev/null 2>&1); then
  echo "FAIL: _ci-feature-map passed with missing docs/feature-map.md"
  exit 1
fi

# Empty table (0 data rows) must fail
printf '# Feature map\n\n| Feature | Entry point | Code | Tests |\n|---|---|---|---|\n' > "$fm/docs/feature-map.md"
if (cd "$fm" && just _ci-feature-map >/dev/null 2>&1); then
  echo "FAIL: _ci-feature-map passed with 0 table data rows"
  exit 1
fi

pkg=$(sed -n 's/^python_package_name: //p' "$tmpdir/.copier-answers.yml")
test -n "$pkg" || { echo "FAIL: could not read python_package_name from .copier-answers.yml"; exit 1; }

# Broken path citation must fail
sed "s/__PKG__/$pkg/g" <<'MD' > "$fm/docs/feature-map.md"
# Feature map

| Feature | Entry point | Code | Tests |
|---|---|---|---|
| broken | `GET /x` | `src/__PKG__/missing.py` | `tests/test_smoke.py` |
MD
if (cd "$fm" && just _ci-feature-map >/dev/null 2>&1); then
  echo "FAIL: _ci-feature-map accepted nonexistent path src/$pkg/missing.py"
  exit 1
fi

# Hardened negative checks (#93): bare foo::bar, nonexistent just recipe, CLI leaf only in prose.
sed "s/__PKG__/$pkg/g" <<'MD' > "$fm/docs/feature-map.md"
# Feature map

| Feature | Entry point | Code | Tests |
|---|---|---|---|
| bare | `OUTCOMES.md` | `src/__PKG__/__init__.py` | `foo::bar` |
MD
if (cd "$fm" && just _ci-feature-map >/dev/null 2>&1); then
  echo "FAIL: _ci-feature-map accepted bare foo::bar test ref"
  exit 1
fi

sed "s/__PKG__/$pkg/g" <<'MD' > "$fm/docs/feature-map.md"
# Feature map

| Feature | Entry point | Code | Tests |
|---|---|---|---|
| bad-recipe | `OUTCOMES.md` | `src/__PKG__/__init__.py` | `just nonexistent_recipe_999` |
MD
if (cd "$fm" && just _ci-feature-map >/dev/null 2>&1); then
  echo "FAIL: _ci-feature-map accepted unknown just recipe"
  exit 1
fi

# Valid paths + globs + root filenames must pass
sed "s/__PKG__/$pkg/g" <<'MD' > "$fm/docs/feature-map.md"
# Feature map

| Feature | Entry point | Code | Tests |
|---|---|---|---|
| smoke | `OUTCOMES.md` | `src/__PKG__/__init__.py` | `tests/test_*.py` |
| template-hint | `docs/...` | `src/<package>/future.py` | `tests/test_smoke.py` |
MD
(cd "$fm" && just _ci-feature-map >/dev/null) || {
  echo "FAIL: _ci-feature-map rejected valid paths and glob placeholders"
  exit 1
}

# has_cli=true: fresh stamp passes; once cli.py exists, missing subcommands fail until mapped
cli_dir="$work/cli"
copier copy "$repo_root" "$cli_dir" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
  --data "project_name=CliProject" --data "python_package_name=cli_project" \
  --data "description=CLI feature map check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "has_cli=true" --overwrite >/dev/null

(cd "$cli_dir" && just --show _ci-feature-map | grep -q -- '--require-cli') || {
  echo "FAIL: has_cli=true _ci-feature-map missing --require-cli"
  exit 1
}
(cd "$cli_dir" && just _ci-feature-map >/dev/null) || {
  echo "FAIL: _ci-feature-map failed on fresh has_cli=true stamp"
  exit 1
}

cat > "$cli_dir/src/cli_project/cli.py" <<'PY'
"""Sample CLI for feature-map verification."""
import argparse


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cli-project")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="Show status")
    jobs = sub.add_parser("jobs", help="Manage jobs")
    jobs_sub = jobs.add_subparsers(dest="jobs_cmd", required=True)
    jobs_sub.add_parser("run", help="Run job")
    return ap
PY

if (cd "$cli_dir" && just _ci-feature-map >/dev/null 2>&1); then
  echo "FAIL: _ci-feature-map passed when CLI subcommands were missing from docs/feature-map.md"
  exit 1
fi
if (cd "$cli_dir" && python3 scripts/check_feature_map.py --cli-module cli_project.cli:build_parser >/dev/null 2>&1); then
  echo "FAIL: --cli-module passed when CLI subcommands were missing from docs/feature-map.md"
  exit 1
fi

cat > "$cli_dir/docs/feature-map.md" <<'MD'
# Feature map

| Feature | Entry point | Code | Tests |
|---|---|---|---|
| status | cli-project status (prose only) | `src/cli_project/cli.py` | `tests/test_smoke.py` |
| run jobs | `cli-project jobs run` | `src/cli_project/cli.py` | `tests/test_smoke.py` |
MD
if (cd "$cli_dir" && just _ci-feature-map >/dev/null 2>&1); then
  echo "FAIL: _ci-feature-map accepted CLI leaf mentioned only in prose without backticks"
  exit 1
fi

cat > "$cli_dir/docs/feature-map.md" <<'MD'
# Feature map

| Feature | Entry point | Code | Tests |
|---|---|---|---|
| status | `cli-project status` | `src/cli_project/cli.py` | `tests/test_smoke.py` |
| run jobs | `cli-project jobs run` | `src/cli_project/cli.py` | `tests/test_smoke.py` |
MD
(cd "$cli_dir" && just _ci-feature-map >/dev/null) || {
  echo "FAIL: _ci-feature-map rejected documented CLI subcommands"
  exit 1
}
(cd "$cli_dir" && python3 scripts/check_feature_map.py --cli-module cli_project.cli:build_parser >/dev/null) || {
  echo "FAIL: --cli-module rejected documented CLI subcommands"
  exit 1
}

# ── #73: code-hygiene.yaml & check-first /dev-coach ──────────────────────────
hygiene="$tmpdir/.opengrep/rules/code-hygiene.yaml"
test -f "$hygiene" || { echo "FAIL: code-hygiene.yaml not stamped"; exit 1; }
for rule_id in no-blocking-sleep-in-async no-bare-except no-hack-or-workaround-comments; do
  grep -q "id: $rule_id" "$hygiene" || { echo "FAIL: code-hygiene.yaml missing $rule_id"; exit 1; }
done
grep -q 'src/\*\*' "$hygiene" || { echo "FAIL: comment rule not scoped to src/**"; exit 1; }

if command -v opengrep >/dev/null 2>&1; then
  og_bad="$work/og_bad"
  mkdir -p "$og_bad/src"
  cat > "$og_bad/src/bad.py" <<'PY'
import time


async def wait_bad() -> None:
    time.sleep(1)


def swallow() -> None:
    try:
        x = 1
    except:
        x = 0
    _ = x


def shortcut() -> int:
    # HACK: temporary bypass
    return 1
PY
  bad_count=$(cd "$og_bad" && opengrep scan --config "$hygiene" . --severity ERROR --json 2>/dev/null \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d.get("results", [])))' || echo 0)
  [ "$bad_count" -ge 3 ] || {
    echo "FAIL: code-hygiene.yaml found $bad_count ERROR findings on 3-violation fixture (expected >= 3)"
    exit 1
  }

  og_ok="$work/og_ok"
  mkdir -p "$og_ok/src" "$og_ok/tests"
  cat > "$og_ok/src/ok.py" <<'PY'
import asyncio


async def wait_ok() -> None:
    await asyncio.sleep(1)


def handle_ok() -> int:
    try:
        return 1
    except ValueError:
        return 0
PY
  cat > "$og_ok/tests/test_ok.py" <<'PY'
# HACK: test fixture outside src/ must not be flagged
def test_ok() -> None:
    assert True
PY
  ok_count=$(cd "$og_ok" && opengrep scan --config "$hygiene" . --severity ERROR --json 2>/dev/null \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d.get("results", [])))' || echo 99)
  [ "$ok_count" -eq 0 ] || {
    echo "FAIL: code-hygiene.yaml produced $ok_count false positives on clean fixture"
    exit 1
  }
fi

for dc in "$tmpdir/.agents/skills/dev-coach/SKILL.md" "$repo_root/.agents/skills/dev-coach/SKILL.md"; do
  grep -q 'check-first hierarchy' "$dc" || { echo "FAIL: $dc missing check-first hierarchy"; exit 1; }
  grep -q '\.opengrep/rules/' "$dc" || { echo "FAIL: $dc missing .opengrep/rules/"; exit 1; }
  grep -q '\.importlinter' "$dc" || { echo "FAIL: $dc missing .importlinter"; exit 1; }
  grep -q '\.agents/memory/papercuts\.md' "$dc" || { echo "FAIL: $dc missing papercuts.md"; exit 1; }
done

# ── #74: merged statechart guidance in state-machine-audit + CODEOWNERS holdouts ──
sc="$tmpdir/.agents/skills/state-machine-audit/SKILL.md"
test -f "$sc" || { echo "FAIL: state-machine-audit SKILL.md not stamped"; exit 1; }
test -e "$tmpdir/.claude/skills/state-machine-audit/SKILL.md" || {
  echo "FAIL: state-machine-audit skill not reachable via .claude/skills"
  exit 1
}
for needle in 'stateDiagram-v2' 'invariant'; do
  grep -qi "$needle" "$sc" || { echo "FAIL: state-machine-audit SKILL.md missing '$needle'"; exit 1; }
done
(cd "$tmpdir" && just _ci-skills >/dev/null) || {
  echo "FAIL: _ci-skills failed with updated state-machine-audit and dev-coach"
  exit 1
}

grep -qE '^tests/boundary/[[:space:]]+@kaiverse-io$' "$tmpdir/CODEOWNERS" || {
  echo "FAIL: default CODEOWNERS missing tests/boundary/"
  exit 1
}
grep -qE '^evals/dev/golden/[[:space:]]+@kaiverse-io$' "$tmpdir/CODEOWNERS" || {
  echo "FAIL: default CODEOWNERS missing evals/dev/golden/"
  exit 1
}

co_override="$work/co_override"
copier copy "$repo_root" "$co_override" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
  --data "project_name=CoProject" --data "python_package_name=co_project" \
  --data "description=Codeowners holdout check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "codeowners_handle=kaiverse-io/founders" --data "license=Proprietary" --overwrite >/dev/null
grep -qE '^tests/boundary/[[:space:]]+@kaiverse-io/founders$' "$co_override/CODEOWNERS" || {
  echo "FAIL: overridden CODEOWNERS missing tests/boundary/ @kaiverse-io/founders"
  exit 1
}
grep -qE '^evals/dev/golden/[[:space:]]+@kaiverse-io/founders$' "$co_override/CODEOWNERS" || {
  echo "FAIL: overridden CODEOWNERS missing evals/dev/golden/ @kaiverse-io/founders"
  exit 1
}
grep -qi 'CODEOWNERS' "$tmpdir/tests/boundary/README.md" || {
  echo "FAIL: tests/boundary/README.md missing CODEOWNERS holdout guidance"
  exit 1
}

# ── shellcheck on tests/checks/ ─────────────────────────────────────────────
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck -S error "$repo_root"/tests/checks/*.sh
  shellcheck "$repo_root/tests/checks/verification-floor.sh"
elif command -v uvx >/dev/null 2>&1; then
  uvx --from shellcheck-py==0.10.0.1 shellcheck -S error "$repo_root"/tests/checks/*.sh
  uvx --from shellcheck-py==0.10.0.1 shellcheck "$repo_root/tests/checks/verification-floor.sh"
fi

echo "ok: verification floor (#72, #73, #74) verified"

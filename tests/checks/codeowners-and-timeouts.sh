#!/usr/bin/env bash
# Verifies codeowners_handle defaults to github_owner, overrides cleanly when set,
# stamped CODEOWNERS protects check_mcp_and_skills.py and check_doc_truth.py,
# root CODEOWNERS protects chassis governance files, and every job in root + template
# workflows sets an explicit timeout-minutes (with workflow counts enforced fail-closed).
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="${1:-}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

resolve_yaml_python() {
  local cand
  for cand in \
    "${tmpdir}/.venv/bin/python" \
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

if [ -z "$tmpdir" ]; then
  tmpdir="$work/default"
  copier copy "$repo_root" "$tmpdir" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
    --data "project_name=DefaultProject" --data "python_package_name=default_project" \
    --data "description=Default stamp check" --data "author_name=Test" \
    --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
    --data "license=Proprietary" --overwrite >/dev/null
fi

# 1. Default stamp falls back codeowners_handle -> github_owner and protects check_mcp_and_skills.py & check_doc_truth.py.
grep -q 'codeowners_handle: kaiverse-io' "$tmpdir/.copier-answers.yml" || {
  echo "FAIL: .copier-answers.yml missing codeowners_handle: kaiverse-io"
  exit 1
}
grep -qE '^\*[[:space:]]+@kaiverse-io$' "$tmpdir/CODEOWNERS" || {
  echo "FAIL: default CODEOWNERS does not fall back to @kaiverse-io"
  exit 1
}
for gate_script in 'scripts/check_mcp_and_skills\.py' 'scripts/check_doc_truth\.py' 'scripts/check_outcomes\.py'; do
  grep -qE "^${gate_script}[[:space:]]+@kaiverse-io$" "$tmpdir/CODEOWNERS" || {
    echo "FAIL: default CODEOWNERS missing '${gate_script} @kaiverse-io'"
    exit 1
  }
done

# 2. Explicit codeowners_handle overrides github_owner in CODEOWNERS, and all 6 opt-in workflows have timeout-minutes.
override="$work/override"
copier copy "$repo_root" "$override" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
  --data "project_name=OverrideProject" --data "python_package_name=override_project" \
  --data "description=Codeowners override check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "codeowners_handle=kaiverse-io/founders" --data "license=Proprietary" \
  --data "has_adlc_dispatch=true" --data "enable_release_automation=true" \
  --data "has_runtime_agent=true" --data "has_cli=true" --data "include_iac=true" \
  --overwrite >/dev/null

grep -qE '^\*[[:space:]]+@kaiverse-io/founders$' "$override/CODEOWNERS" || {
  echo "FAIL: CODEOWNERS did not use codeowners_handle=kaiverse-io/founders"
  exit 1
}
if grep -qE '[[:space:]]+@kaiverse-io$' "$override/CODEOWNERS"; then
  echo "FAIL: CODEOWNERS leaked bare org handle @kaiverse-io when codeowners_handle was overridden"
  exit 1
fi
for gate_script in 'scripts/check_mcp_and_skills\.py' 'scripts/check_doc_truth\.py' 'scripts/check_outcomes\.py'; do
  grep -qE "^${gate_script}[[:space:]]+@kaiverse-io/founders$" "$override/CODEOWNERS" || {
    echo "FAIL: overridden CODEOWNERS missing '${gate_script} @kaiverse-io/founders'"
    exit 1
  }
done

# 3. Root CODEOWNERS exists and protects required governance paths with @kaiverse-io/founders.
root_co="$repo_root/CODEOWNERS"
test -f "$root_co" || {
  echo "FAIL: missing root $root_co"
  exit 1
}
for pattern in '\*' 'copier\.yml' 'template/' '\.github/workflows/' 'docs/decisions/' 'SECURITY\.md' 'justfile' 'AGENTS\.md' 'OUTCOMES\.md' 'docs/explanation/customers\.md' '\.agents/skills/' '\.agents/hooks\.json' 'scripts/' 'tests/checks/'; do
  grep -qE "^${pattern}[[:space:]]+@kaiverse-io/founders$" "$root_co" || {
    echo "FAIL: root CODEOWNERS missing '${pattern} @kaiverse-io/founders'"
    exit 1
  }
done

# 4. Every job in root workflows (>=2) and rendered template workflows (>=4 default, >=6 opt-in) has timeout-minutes (fail-closed PyYAML).
yaml_py="$(resolve_yaml_python)"
# shellcheck disable=SC2086
$yaml_py - "$repo_root/.github/workflows:2" "$tmpdir/.github/workflows:4" "$override/.github/workflows:6" <<'PY'
import pathlib
import sys

import yaml

for spec in sys.argv[1:]:
    wf_dir_str, min_str = spec.rsplit(":", 1)
    min_count = int(min_str)
    wf_dir = pathlib.Path(wf_dir_str)
    files = sorted(wf_dir.glob("*.y*ml"))
    if len(files) < min_count:
        print(
            f"FAIL: expected >= {min_count} workflows in {wf_dir}, found {len(files)} ({[f.name for f in files]})",
            file=sys.stderr,
        )
        sys.exit(1)
    for wf in files:
        data = yaml.safe_load(wf.read_text(encoding="utf-8"))
        assert isinstance(data, dict) and isinstance(data.get("jobs"), dict), f"{wf}: invalid workflow mapping"
        for job_id, job in data["jobs"].items():
            t = job.get("timeout-minutes")
            if not isinstance(t, int) or t <= 0:
                print(f"FAIL: {wf} job {job_id!r} missing valid timeout-minutes (got {t!r})", file=sys.stderr)
                sys.exit(1)

print("ok: codeowners_handle, gate script CODEOWNERS, root CODEOWNERS, and workflow timeout-minutes verified")
PY

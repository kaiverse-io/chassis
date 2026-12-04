#!/usr/bin/env bash
# Verifies codeowners_handle defaults to github_owner, overrides cleanly when set,
# root CODEOWNERS protects chassis governance files, and every job in root + template
# workflows sets an explicit timeout-minutes.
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

# 1. Default stamp falls back codeowners_handle -> github_owner.
grep -q 'codeowners_handle: kaiverse-io' "$tmpdir/.copier-answers.yml" || {
  echo "FAIL: .copier-answers.yml missing codeowners_handle: kaiverse-io"
  exit 1
}
grep -qE '^\*[[:space:]]+@kaiverse-io$' "$tmpdir/CODEOWNERS" || {
  echo "FAIL: default CODEOWNERS does not fall back to @kaiverse-io"
  exit 1
}

# 2. Explicit codeowners_handle overrides github_owner in CODEOWNERS, and all 6 workflows have timeout-minutes.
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

# 3. Root CODEOWNERS exists and protects required governance paths with @kaiverse-io/founders.
root_co="$repo_root/CODEOWNERS"
test -f "$root_co" || {
  echo "FAIL: missing root $root_co"
  exit 1
}
for pattern in '\*' 'copier\.yml' 'template/' '\.github/workflows/' 'docs/decisions/' 'SECURITY\.md' 'justfile' 'AGENTS\.md' 'CONSTITUTION\.md' 'OUTCOMES\.md' 'docs/explanation/customers\.md' '\.agents/skills/'; do
  grep -qE "^${pattern}[[:space:]]+@kaiverse-io/founders$" "$root_co" || {
    echo "FAIL: root CODEOWNERS missing '${pattern} @kaiverse-io/founders'"
    exit 1
  }
done

# 4. Every job in root workflows and rendered template workflows has timeout-minutes.
COPIER_PY="$(head -n1 "$(command -v copier)" | sed 's/^#!//')"
if [ ! -x "$COPIER_PY" ]; then
  COPIER_PY="python3"
fi

"$COPIER_PY" - "$repo_root/.github/workflows" "$tmpdir/.github/workflows" "$override/.github/workflows" <<'PY'
import pathlib, re, sys

try:
    import yaml  # type: ignore[import-untyped]
except ImportError:
    yaml = None

for wf_dir in sys.argv[1:]:
    files = sorted(pathlib.Path(wf_dir).glob("*.y*ml"))
    if not files:
        print(f"FAIL: no workflows found in {wf_dir}", file=sys.stderr)
        sys.exit(1)
    for wf in files:
        text = wf.read_text(encoding="utf-8")
        if yaml is not None:
            data = yaml.safe_load(text)
            assert isinstance(data, dict) and isinstance(data.get("jobs"), dict), f"{wf}: invalid workflow"
            for job_id, job in data["jobs"].items():
                t = job.get("timeout-minutes")
                if not isinstance(t, int) or t <= 0:
                    print(f"FAIL: {wf} job {job_id!r} missing valid timeout-minutes (got {t!r})", file=sys.stderr)
                    sys.exit(1)
        else:
            if not re.search(r"^[ \t]+timeout-minutes:[ \t]*\d+[ \t]*$", text, re.MULTILINE):
                print(f"FAIL: {wf} missing timeout-minutes", file=sys.stderr)
                sys.exit(1)
print("ok: codeowners_handle, root CODEOWNERS, and workflow timeout-minutes verified")
PY

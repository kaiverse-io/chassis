#!/usr/bin/env bash
# chassis#55: include_likec4 is opt-in (defaults to false). Default stamp carries no LikeC4 files
# or recipes; include_likec4=true stamps docs/architecture/model.c4 and `just arch-validate`.
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="$1"

test ! -e "$tmpdir/docs/architecture" || {
  echo "FAIL: default stamp contains docs/architecture (include_likec4 should default to false)"
  exit 1
}
grep -q 'include_likec4: false' "$tmpdir/.copier-answers.yml" || {
  echo "FAIL: include_likec4 answer not recorded as false"
  exit 1
}
grep -qE 'arch-validate|arch-build' "$tmpdir/justfile" && {
  echo "FAIL: default stamp justfile mentions arch-validate/arch-build"
  exit 1
}

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
copier copy "$repo_root" "$work/s" --vcs-ref=HEAD --defaults --skip-tasks --trust \
  --data "project_name=LikeC4Project" --data "python_package_name=likec4_project" \
  --data "description=LikeC4 opt-in check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "include_likec4=true" \
  --overwrite --quiet >/dev/null 2>&1 || {
  echo "FAIL: stamping with include_likec4=true failed"
  exit 1
}

cd "$work/s"
test -f docs/architecture/model.c4 || { echo "FAIL: model.c4 not stamped"; exit 1; }
grep -q 'docs/architecture/' AGENTS.md || { echo "FAIL: AGENTS.md does not mention docs/architecture/"; exit 1; }
just --show arch-validate >/dev/null || { echo "FAIL: no arch-validate recipe"; exit 1; }
just --show arch-build >/dev/null || { echo "FAIL: no arch-build recipe"; exit 1; }
if command -v npx >/dev/null 2>&1; then
  npx --yes likec4 validate docs/architecture >/dev/null 2>&1 || {
    echo "FAIL: stamped docs/architecture/model.c4 failed likec4 validate"
    exit 1
  }
fi
just _ci-agents-size >/dev/null && just _ci-gate-integrity >/dev/null || {
  echo "FAIL: _ci-agents-size or _ci-gate-integrity failed with include_likec4=true"
  exit 1
}
echo "ok: LikeC4 opt-in slot check passed"

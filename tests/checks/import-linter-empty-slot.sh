#!/usr/bin/env bash
# Verifies day-0 `.importlinter` enforcement and empty-slot guard in `just _lint-imports`:
# 1. `template/justfile.jinja` and stamped `justfile` `ci-lint` actually invoke `_lint-imports`.
# 2. Fresh stamps ship all 4 active day-0 contracts (`4 kept, 0 broken`).
# 3. Stripping contracts down to 0 (`[importlinter:contract:` count == 0) skips cleanly (rc=0).
# 4. A violated contract fails `just _lint-imports` (rc!=0).
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="$1"

grep -q '@just _lint-imports' "$repo_root/template/justfile.jinja" || {
  echo "FAIL: template/justfile.jinja ci-lint does not invoke @just _lint-imports"
  exit 1
}

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp -a "$tmpdir/." "$work/"
cd "$work"

just --show ci-lint | grep '_lint-imports' >/dev/null || {
  echo "FAIL: stamped justfile ci-lint does not invoke _lint-imports"
  exit 1
}

# 1. Fresh stamp ships all 4 active day-0 contracts and passes `just _lint-imports`.
for contract in acyclic-siblings private-modules layered-architecture pure-core-no-vendor-sdks; do
  grep -q "^\[importlinter:contract:${contract}\]$" .importlinter || {
    echo "FAIL: stamped .importlinter missing day-0 contract '${contract}'"
    exit 1
  }
done

day0_out="$(just _lint-imports 2>&1)" || {
  echo "FAIL: day-0 .importlinter contracts failed on fresh stamp:"
  echo "$day0_out"
  exit 1
}
grep -q 'Contracts: 4 kept, 0 broken' <<<"$day0_out" || {
  echo "FAIL: expected '4 kept, 0 broken' from day-0 lint-imports, got:"
  echo "$day0_out"
  exit 1
}

# 2. Stripping contracts to 0 in a scratch copy skips cleanly without import-linter>=2.16 exit-1 error.
pkg="$(sed -n 's/^python_package_name: //p' .copier-answers.yml)"
test -n "$pkg" || { echo "FAIL: missing python_package_name in .copier-answers.yml"; exit 1; }
cp .importlinter .importlinter.day0
printf '[importlinter]\nroot_packages =\n    %s\n' "$pkg" > .importlinter
empty_out="$(just _lint-imports 2>&1)" || {
  echo "FAIL: empty .importlinter (0 contracts) failed _lint-imports:"
  echo "$empty_out"
  exit 1
}
grep -q 'no contracts in .importlinter yet' <<<"$empty_out" || {
  echo "FAIL: empty .importlinter did not hit graceful skip message: $empty_out"
  exit 1
}

# 3. Restore day-0 contracts and verify a violated forbidden contract fails `_lint-imports`.
mv .importlinter.day0 .importlinter
mkdir -p "src/$pkg/core" "src/$pkg/web"
touch "src/$pkg/core/__init__.py" "src/$pkg/web/__init__.py"
echo "import $pkg.web" > "src/$pkg/core/uses_web.py"
cat >> .importlinter <<CONTRACT

[importlinter:contract:core-independent-of-web]
name = core must not import web
type = forbidden
source_modules =
    $pkg.core
forbidden_modules =
    $pkg.web
CONTRACT

if just _lint-imports >/dev/null 2>&1; then
  echo "FAIL: a violated import contract passed — lint-imports did not enforce"
  exit 1
fi

echo "ok: day-0 import-linter contracts (4 kept), empty-slot guard, and violation detection verified"

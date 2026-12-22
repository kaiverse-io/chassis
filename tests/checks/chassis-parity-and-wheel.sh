#!/usr/bin/env bash
# Verifies anti-drift _ci-chassis-parity catches downgraded ruff/mypy/.importlinter (#98).
set -euo pipefail
tmpdir="$1"

test -f "$tmpdir/scripts/check_chassis_parity.py" || {
  echo "FAIL: scripts/check_chassis_parity.py not stamped"
  exit 1
}
grep -q '^scripts/check_chassis_parity.py ' "$tmpdir/CODEOWNERS" || {
  echo "FAIL: scripts/check_chassis_parity.py not in CODEOWNERS"
  exit 1
}
(cd "$tmpdir" && python3 scripts/check_chassis_parity.py >/dev/null) || {
  echo "FAIL: clean stamp failed check_chassis_parity.py"
  exit 1
}

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

bad_mypy="$work/bad_mypy"
cp -a "$tmpdir/." "$bad_mypy/"
sed 's/^warn_unreachable = true$/warn_unreachable = false/' "$bad_mypy/pyproject.toml" > "$bad_mypy/p.tmp" && mv "$bad_mypy/p.tmp" "$bad_mypy/pyproject.toml"
if (cd "$bad_mypy" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed warn_unreachable = false"
  exit 1
fi

bad_ruff="$work/bad_ruff"
cp -a "$tmpdir/." "$bad_ruff/"
sed '/"ERA",/d' "$bad_ruff/pyproject.toml" > "$bad_ruff/p.tmp" && mv "$bad_ruff/p.tmp" "$bad_ruff/pyproject.toml"
if (cd "$bad_ruff" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed dropped ERA ruff rule"
  exit 1
fi

bad_il="$work/bad_il"
cp -a "$tmpdir/." "$bad_il/"
sed '/exclude_type_checking_imports/d' "$bad_il/.importlinter" > "$bad_il/il.tmp" && mv "$bad_il/il.tmp" "$bad_il/.importlinter"
if (cd "$bad_il" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed missing exclude_type_checking_imports"
  exit 1
fi

grep -q '^ci-wheel:' "$tmpdir/justfile" || {
  echo "FAIL: template justfile missing ci-wheel recipe"
  exit 1
}
grep -q '"scan", "source", "--lockfile=uv.lock"' "$tmpdir/.pre-commit-config.yaml" || {
  echo "FAIL: .pre-commit-config.yaml osv-scanner missing worktree-safe --lockfile=uv.lock"
  exit 1
}
echo "ok: chassis parity gate, ci-wheel slot, and worktree-safe osv-scanner verified"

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

bad_mypy_code="$work/bad_mypy_code"
cp -a "$tmpdir/." "$bad_mypy_code/"
sed '/"exhaustive-match"/d' "$bad_mypy_code/pyproject.toml" > "$bad_mypy_code/p.tmp" && mv "$bad_mypy_code/p.tmp" "$bad_mypy_code/pyproject.toml"
if (cd "$bad_mypy_code" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed dropped mypy enable_error_code"
  exit 1
fi

bad_banned="$work/bad_banned"
cp -a "$tmpdir/." "$bad_banned/"
sed '/"requests"\.msg/d' "$bad_banned/pyproject.toml" > "$bad_banned/p.tmp" && mv "$bad_banned/p.tmp" "$bad_banned/pyproject.toml"
if (cd "$bad_banned" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed dropped banned-api key"
  exit 1
fi

bad_rel="$work/bad_rel"
cp -a "$tmpdir/." "$bad_rel/"
sed 's/^ban-relative-imports = "parents"$/ban-relative-imports = "all"/' "$bad_rel/pyproject.toml" > "$bad_rel/p.tmp" && mv "$bad_rel/p.tmp" "$bad_rel/pyproject.toml"
(cd "$bad_rel" && python3 scripts/check_chassis_parity.py >/dev/null) || {
  echo "FAIL: check_chassis_parity.py rejected stronger ban-relative-imports = all"
  exit 1
}
sed 's/^ban-relative-imports = "all"$/ban-relative-imports = "none"/' "$bad_rel/pyproject.toml" > "$bad_rel/p.tmp" && mv "$bad_rel/p.tmp" "$bad_rel/pyproject.toml"
if (cd "$bad_rel" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed weakened ban-relative-imports"
  exit 1
fi

bad_tid="$work/bad_tid"
cp -a "$tmpdir/." "$bad_tid/"
sed 's/^ignore = \[/ignore = ["TID251", /' "$bad_tid/pyproject.toml" > "$bad_tid/p.tmp" && mv "$bad_tid/p.tmp" "$bad_tid/pyproject.toml"
if (cd "$bad_tid" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed TID251 in ruff lint.ignore"
  exit 1
fi

bad_cli="$work/bad_cli"
repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
copier copy "$repo_root" "$bad_cli" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
  --data "project_name=CliParity" --data "python_package_name=cli_parity" \
  --data "description=CLI parity check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "has_cli=true" --data "has_runtime_agent=true" \
  --overwrite >/dev/null
(cd "$bad_cli" && python3 scripts/check_chassis_parity.py >/dev/null) || {
  echo "FAIL: clean has_cli+has_runtime_agent stamp failed check_chassis_parity.py"
  exit 1
}
sed 's/, "prompts", "src\/cli_parity\/agent_contract"//' "$bad_cli/pyproject.toml" > "$bad_cli/p.tmp" && mv "$bad_cli/p.tmp" "$bad_cli/pyproject.toml"
if (cd "$bad_cli" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed missing prompts/agent_contract in protected_paths"
  exit 1
fi

no_cli_tbl="$work/no_cli_tbl"
cp -a "$bad_cli/." "$no_cli_tbl/"
python3 - "$no_cli_tbl/pyproject.toml" <<'PY'
import pathlib, re, sys
p = pathlib.Path(sys.argv[1])
p.write_text(re.sub(r"\[tool\.cli_parity\.agent_cli\].*?(?=\n\[|\Z)", "", p.read_text(), flags=re.DOTALL))
PY
if (cd "$no_cli_tbl" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed deleted [tool.<pkg>.agent_cli] when has_cli=true"
  exit 1
fi

rm -f "$no_cli_tbl/.copier-answers.yml"
mkdir -p "$no_cli_tbl/src/cli_parity/agent_cli"
if (cd "$no_cli_tbl" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py bypassed agent_cli check when .copier-answers.yml was deleted"
  exit 1
fi

bad_tid2="$work/bad_tid2"
cp -a "$tmpdir/." "$bad_tid2/"
sed 's/^ignore = \[/ignore = ["TID2", /' "$bad_tid2/pyproject.toml" > "$bad_tid2/p.tmp" && mv "$bad_tid2/p.tmp" "$bad_tid2/pyproject.toml"
if (cd "$bad_tid2" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed TID2 in ruff lint.ignore"
  exit 1
fi

bad_pfi="$work/bad_pfi"
cp -a "$tmpdir/." "$bad_pfi/"
python3 - "$bad_pfi/pyproject.toml" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
p.write_text(p.read_text().replace("[tool.ruff.lint.per-file-ignores]\n", '[tool.ruff.lint.per-file-ignores]\n"src/**" = ["TID251"]\n'))
PY
if (cd "$bad_pfi" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed broad src/** TID251 per-file-ignore"
  exit 1
fi

bad_mut_floor="$work/bad_mut_floor"
cp -a "$tmpdir/." "$bad_mut_floor/"
sed 's/^min_diff_mutation_score = 0.75$/min_diff_mutation_score = 0.0/' "$bad_mut_floor/pyproject.toml" > "$bad_mut_floor/p.tmp" && mv "$bad_mut_floor/p.tmp" "$bad_mut_floor/pyproject.toml"
if (cd "$bad_mut_floor" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed min_diff_mutation_score = 0.0"
  exit 1
fi

bad_strict="$work/bad_strict"
cp -a "$tmpdir/." "$bad_strict/"
sed 's/^strict = true$/strict = true\ndisallow_untyped_defs = false/' "$bad_strict/pyproject.toml" > "$bad_strict/p.tmp" && mv "$bad_strict/p.tmp" "$bad_strict/pyproject.toml"
if (cd "$bad_strict" && python3 scripts/check_chassis_parity.py >/dev/null 2>&1); then
  echo "FAIL: check_chassis_parity.py allowed disallow_untyped_defs = false"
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

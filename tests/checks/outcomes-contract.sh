#!/usr/bin/env bash
# chassis#43: every stamp carries OUTCOMES.md + docs/explanation/customers.md with required slots,
# AGENTS.md and `verify` name OUTCOMES.md as source of truth, and `_ci-outcomes` enforces the
# two-stage draft -> active ratchet (including valid evidence tags) on both files.
set -euo pipefail

tmpdir="$1"

resolve_yaml_python() {
  local cand
  for cand in \
    "$tmpdir/.venv/bin/python" \
    "$(dirname "$(realpath "$(command -v copier 2>/dev/null || echo /nonexistent)" 2>/dev/null || echo /nonexistent)")/python" \
    "python3"; do
    if [ -x "$cand" ] && "$cand" -c "import yaml" 2>/dev/null; then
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

f="$tmpdir/OUTCOMES.md"
test -f "$f" || { echo "FAIL: OUTCOMES.md not stamped"; exit 1; }
for heading in "Working backwards" "ICP & personas" "North Star" "KPIs" "Guardrail counter-metrics" "Discovery & assumption log" "Sunset and prune triggers"; do
  grep -q "^## $heading" "$f" || { echo "FAIL: OUTCOMES.md missing '## $heading'"; exit 1; }
done
grep -q '| KPI | Persona |' "$f" || { echo "FAIL: OUTCOMES.md KPI table missing Persona column"; exit 1; }
grep -q 'docs/explanation/customers.md' "$f" || { echo "FAIL: OUTCOMES.md does not link to docs/explanation/customers.md"; exit 1; }
test -f "$tmpdir/docs/explanation/customers.md" || { echo "FAIL: docs/explanation/customers.md not stamped"; exit 1; }
for heading in "Ideal Customer Profile (ICP)" "Personas" "Discovery & Assumption Log" "Evolution Log"; do
  grep -q "^## $heading" "$tmpdir/docs/explanation/customers.md" || { echo "FAIL: customers.md missing '## $heading'"; exit 1; }
done
test ! -e "$tmpdir/.agents/skills/product-discovery" || {
  echo "FAIL: retired product-discovery skill should not be stamped"
  exit 1
}
grep -q 'OUTCOMES.md' "$tmpdir/AGENTS.md" || { echo "FAIL: AGENTS.md does not reference OUTCOMES.md"; exit 1; }
grep -q 'OUTCOMES.md' "$tmpdir/justfile" || { echo "FAIL: justfile verify recipe does not reference OUTCOMES.md"; exit 1; }
grep -q '^OUTCOMES.md ' "$tmpdir/CODEOWNERS" || { echo "FAIL: OUTCOMES.md is not under CODEOWNERS"; exit 1; }
grep -q '^docs/explanation/customers.md ' "$tmpdir/CODEOWNERS" || { echo "FAIL: customers.md is not under CODEOWNERS"; exit 1; }
test -f "$tmpdir/.github/PULL_REQUEST_TEMPLATE.md" || { echo "FAIL: PULL_REQUEST_TEMPLATE.md not stamped"; exit 1; }
grep -q 'Customer & Outcome' "$tmpdir/.github/PULL_REQUEST_TEMPLATE.md" || { echo "FAIL: PR template missing Customer & Outcome"; exit 1; }
test -f "$tmpdir/.github/workflows/product-gate.yaml" || { echo "FAIL: product-gate.yaml not stamped"; exit 1; }

yaml_py="$(resolve_yaml_python)"
# shellcheck disable=SC2086
$yaml_py - "$tmpdir/.github/workflows/product-gate.yaml" <<'PY'
import pathlib, sys, yaml
data = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
assert isinstance(data, dict) and "jobs" in data and "product-gate" in data["jobs"], data
PY

# Still just ci: the slot is documentation until a project wires real checks.
(cd "$tmpdir" && just --show verify | grep -qE '^verify: ci$') || { echo "FAIL: verify no longer runs ci"; exit 1; }
(cd "$tmpdir" && just _ci-outcomes >/dev/null) || { echo "FAIL: _ci-outcomes failed on draft stamp"; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# 1. OUTCOMES.md two-stage ratchet: fails when active with placeholders, passes when active and filled.
active_dir="$work/outcomes_active"
cp -a "$tmpdir/." "$active_dir/"
sed 's/^status: draft$/status: active/' "$active_dir/OUTCOMES.md" > "$active_dir/OUTCOMES.md.tmp"
mv "$active_dir/OUTCOMES.md.tmp" "$active_dir/OUTCOMES.md"
if (cd "$active_dir" && just _ci-outcomes >/dev/null 2>&1); then
  echo "FAIL: _ci-outcomes accepted active OUTCOMES.md with template placeholders"
  exit 1
fi
python3 - "$active_dir/OUTCOMES.md" <<'PY'
import pathlib, re, sys
p = pathlib.Path(sys.argv[1])
p.write_text(re.sub(r"<!--.*?-->", "filled", p.read_text(encoding="utf-8"), flags=re.DOTALL), encoding="utf-8")
PY
(cd "$active_dir" && just _ci-outcomes >/dev/null) || { echo "FAIL: _ci-outcomes rejected filled active OUTCOMES.md"; exit 1; }

# 2. customers.md two-stage ratchet: active with placeholders or invalid evidence tag must fail.
cust_dir="$work/customers_active"
cp -a "$tmpdir/." "$cust_dir/"
sed 's/^status: draft$/status: active/' "$cust_dir/docs/explanation/customers.md" > "$cust_dir/c.tmp"
mv "$cust_dir/c.tmp" "$cust_dir/docs/explanation/customers.md"
if (cd "$cust_dir" && just _ci-outcomes >/dev/null 2>&1); then
  echo "FAIL: _ci-outcomes accepted active customers.md with template placeholders"
  exit 1
fi
python3 - "$cust_dir/docs/explanation/customers.md" <<'PY'
import pathlib, re, sys
p = pathlib.Path(sys.argv[1])
text = re.sub(r"<!--.*?-->", "filled", p.read_text(encoding="utf-8"), flags=re.DOTALL)
text = text.replace("| `hypothesis` |", "| `bogus_tag` |")
p.write_text(text, encoding="utf-8")
PY
if (cd "$cust_dir" && just _ci-outcomes >/dev/null 2>&1); then
  echo "FAIL: _ci-outcomes accepted invalid evidence tag in customers.md"
  exit 1
fi
python3 - "$cust_dir/docs/explanation/customers.md" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
p.write_text(p.read_text(encoding="utf-8").replace("| `bogus_tag` |", "| `observed` |"), encoding="utf-8")
PY
(cd "$cust_dir" && just _ci-outcomes >/dev/null) || {
  echo "FAIL: _ci-outcomes rejected valid active customers.md"
  exit 1
}

echo "ok: OUTCOMES.md and customers.md two-stage contracts stamped and verified"

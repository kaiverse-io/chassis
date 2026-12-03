#!/usr/bin/env bash
# chassis#43: every stamp carries an OUTCOMES.md with the required slots, and AGENTS.md and the
# `verify` recipe name it as the source of truth for "ran it like a user".
set -euo pipefail
tmpdir="$1"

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
grep -q 'OUTCOMES.md' "$tmpdir/AGENTS.md" || { echo "FAIL: AGENTS.md does not reference OUTCOMES.md"; exit 1; }
grep -q 'OUTCOMES.md' "$tmpdir/justfile" || { echo "FAIL: justfile verify recipe does not reference OUTCOMES.md"; exit 1; }
grep -q '^OUTCOMES.md ' "$tmpdir/CODEOWNERS" || { echo "FAIL: OUTCOMES.md is not under CODEOWNERS"; exit 1; }
grep -q '^docs/explanation/customers.md ' "$tmpdir/CODEOWNERS" || { echo "FAIL: customers.md is not under CODEOWNERS"; exit 1; }
test -f "$tmpdir/.github/PULL_REQUEST_TEMPLATE.md" || { echo "FAIL: PULL_REQUEST_TEMPLATE.md not stamped"; exit 1; }
grep -q 'Customer & Outcome' "$tmpdir/.github/PULL_REQUEST_TEMPLATE.md" || { echo "FAIL: PR template missing Customer & Outcome"; exit 1; }
test -f "$tmpdir/.github/workflows/product-gate.yaml" || { echo "FAIL: product-gate.yaml not stamped"; exit 1; }
python3 - "$tmpdir/.github/workflows/product-gate.yaml" <<'PY'
import sys, yaml
data = yaml.safe_load(open(sys.argv[1]))
assert "jobs" in data and "product-gate" in data["jobs"], data
PY
# Still just ci: the slot is documentation until a project wires real checks.
(cd "$tmpdir" && just --show verify | grep -qE '^verify: ci$') || { echo "FAIL: verify no longer runs ci"; exit 1; }
# _ci-outcomes passes on draft default, fails when active with placeholders, passes when active and filled.
(cd "$tmpdir" && just _ci-outcomes >/dev/null) || { echo "FAIL: _ci-outcomes failed on draft stamp"; exit 1; }
active_dir=$(mktemp -d)
trap 'rm -rf "$active_dir"' EXIT
cp -R "$tmpdir/." "$active_dir/"
sed 's/^status: draft$/status: active/' "$active_dir/OUTCOMES.md" > "$active_dir/OUTCOMES.md.tmp"
mv "$active_dir/OUTCOMES.md.tmp" "$active_dir/OUTCOMES.md"
if (cd "$active_dir" && just _ci-outcomes >/dev/null 2>&1); then
  echo "FAIL: _ci-outcomes accepted active OUTCOMES.md with template placeholders"
  exit 1
fi
python3 - "$active_dir/OUTCOMES.md" <<'PY'
import pathlib, re, sys
p = pathlib.Path(sys.argv[1])
text = p.read_text()
text = re.sub(r"<!--.*?-->", "filled", text, flags=re.DOTALL)
p.write_text(text)
PY
(cd "$active_dir" && just _ci-outcomes >/dev/null) || { echo "FAIL: _ci-outcomes rejected filled active OUTCOMES.md"; exit 1; }
echo "ok: OUTCOMES.md contract stamped and referenced"

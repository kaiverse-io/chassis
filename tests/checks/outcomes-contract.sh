#!/usr/bin/env bash
# chassis#43: every stamp carries an OUTCOMES.md with the required slots, and AGENTS.md and the
# `verify` recipe name it as the source of truth for "ran it like a user".
set -euo pipefail
tmpdir="$1"

f="$tmpdir/OUTCOMES.md"
test -f "$f" || { echo "FAIL: OUTCOMES.md not stamped"; exit 1; }
for heading in "Working backwards" "North Star" "KPIs" "Guardrail counter-metrics" "Sunset and prune triggers"; do
  grep -q "^## $heading" "$f" || { echo "FAIL: OUTCOMES.md missing '## $heading'"; exit 1; }
done
grep -q 'OUTCOMES.md' "$tmpdir/AGENTS.md" || { echo "FAIL: AGENTS.md does not reference OUTCOMES.md"; exit 1; }
grep -q 'OUTCOMES.md' "$tmpdir/justfile" || { echo "FAIL: justfile verify recipe does not reference OUTCOMES.md"; exit 1; }
grep -q '^OUTCOMES.md ' "$tmpdir/CODEOWNERS" || { echo "FAIL: OUTCOMES.md is not under CODEOWNERS"; exit 1; }
# Still just ci: the slot is documentation until a project wires real checks.
(cd "$tmpdir" && just --show verify | grep -qE '^verify: ci$') || { echo "FAIL: verify no longer runs ci"; exit 1; }
echo "ok: OUTCOMES.md contract stamped and referenced"

#!/usr/bin/env bash
# chassis#45: dev-agent evals are separate from runtime evals, ship pass^k + cost per passing
# trial, and the ablation gate is a no-op on a fresh stamp but blocks a regressing skill.
# Runs on a disposable scratch copy so shared $tmpdir is never mutated.
set -euo pipefail
tmpdir="$1"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp -a "$tmpdir/." "$work/"
cd "$work"

for f in evals/metrics.py evals/dev/ablate_skill.py evals/dev/golden/skill-ablation.example.json tests/test_evals.py; do
  test -f "$f" || { echo "FAIL: $f not stamped"; exit 1; }
done
test ! -e evals/ablate_skill.py || { echo "FAIL: old evals/ablate_skill.py still stamped"; exit 1; }
just --show eval-gate >/dev/null || { echo "FAIL: no eval-gate recipe"; exit 1; }
just eval-gate 2>&1 | grep -q 'no-op' || { echo "FAIL: fresh stamp eval-gate is not a documented no-op"; exit 1; }
grep -q 'evals/dev/ablate_skill.py --gate' .github/workflows/adlc-gate.yaml || { echo "FAIL: adlc-gate does not run the ablation gate"; exit 1; }
grep -q 'no eval runner is wired' .github/workflows/adlc-gate.yaml && { echo "FAIL: adlc-gate still has the stale 'no runner' error"; exit 1; }
cat > evals/dev/golden/regress.json <<'JSON'
{"skill":"bad","k":2,"cases":[{"id":"c1","baseline":{"trials":[true,true]},"with_skill":{"trials":[true,false]}}]}
JSON
if just eval-gate >/dev/null 2>&1; then echo "FAIL: eval-gate passed a regressing skill"; exit 1; fi
echo "ok: dev-agent eval gate wired"

#!/usr/bin/env bash
# include_iac defaults to false (copier.yml) — a default stamp must not carry
# IaC lint/policy files or ci-infra gates. The true case is tested inline in just accept.
set -euo pipefail
tmpdir="$1"

for path in \
  ".tflint.hcl" \
  ".opengrep/rules/iac-safety.yaml" \
  ".opengrep/rules/.yaml" \
  "infra/policy/base.rego" \
  "infra/policy/base_test.rego"; do
  test -e "$tmpdir/$path" && {
    echo "FAIL: $path exists in the default stamp — include_iac should default to false"
    exit 1
  }
done

grep -q 'ci-infra' "$tmpdir/justfile" && {
  echo "FAIL: ci-infra present in default stamp justfile — include_iac should default to false"
  exit 1
}

exit 0

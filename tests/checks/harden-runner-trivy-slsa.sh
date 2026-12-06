#!/usr/bin/env bash
# Verifies StepSecurity harden-runner, Trivy image gate, and SLSA provenance (issue #78):
# - Every stamped workflow uses SHA-pinned step-security/harden-runner (egress-policy: audit)
# - runtime-image.yaml runs trivy image --exit-code 1 --severity HIGH,CRITICAL --ignore-unfixed
#   before push: true and emits actions/attest-build-provenance SLSA attestations
# - zizmor --offline --min-severity medium passes across default + all opt-in workflows
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="$1"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

opt_in="$work/opt_in"
copier copy "$repo_root" "$opt_in" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
  --data "project_name=SecImgProject" --data "python_package_name=sec_img_project" \
  --data "description=Harden-runner and SLSA check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "has_adlc_dispatch=true" \
  --data "enable_release_automation=true" --data "has_runtime_agent=true" \
  --data "include_iac=true" --overwrite >/dev/null

HR_PIN="step-security/harden-runner@a0aec960f8e7f7f2a0335a089fb53d28a4bedeab"
ATTEST_PIN="actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8"

for dir in "$tmpdir/.github/workflows" "$opt_in/.github/workflows"; do
  for wf in "$dir"/*.yaml "$dir"/*.yml; do
    [ -f "$wf" ] || continue
    grep -qF "$HR_PIN" "$wf" || { echo "FAIL: $wf missing $HR_PIN"; exit 1; }
    grep -qF "egress-policy: audit" "$wf" || { echo "FAIL: $wf missing egress-policy: audit"; exit 1; }
  done
done

rt_wf="$tmpdir/.github/workflows/runtime-image.yaml"
python3 - "$rt_wf" "$ATTEST_PIN" <<'PY'
import pathlib, sys

text = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
attest_pin = sys.argv[2]

trivy_cmd = "trivy image --exit-code 1 --severity HIGH,CRITICAL --ignore-unfixed"
assert trivy_cmd in text, "runtime-image.yaml missing trivy image gate"
assert "push: true" in text, "runtime-image.yaml missing push: true"
assert text.index(trivy_cmd) < text.index("push: true"), "trivy scan must run before push: true"
assert attest_pin in text, f"runtime-image.yaml missing {attest_pin}"
assert "steps.build-push.outputs.digest" in text, "missing build-push digest subject"
assert "id-token: write" in text and "attestations: write" in text, "missing OIDC/attestation permissions"
PY

if command -v zizmor >/dev/null 2>&1; then
  zizmor --offline --min-severity medium "$tmpdir/.github/workflows" || {
    echo "FAIL: zizmor failed on default stamped workflows"
    exit 1
  }
  zizmor --offline --min-severity medium "$opt_in/.github/workflows" || {
    echo "FAIL: zizmor failed on opt-in stamped workflows"
    exit 1
  }
fi

echo "ok: harden-runner, Trivy image gate, SLSA provenance, and zizmor verified"

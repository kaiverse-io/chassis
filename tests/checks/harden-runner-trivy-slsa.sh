#!/usr/bin/env bash
# Verifies StepSecurity harden-runner, zero-TOCTOU Trivy image gate, SLSA provenance,
# gitleaks --redact, product-gate blank-template rejection, and ADLC redirect/HMAC hardening:
# - Every root + stamped workflow job uses SHA-pinned step-security/harden-runner (egress-policy: audit)
# - runtime-image.yaml builds once (load: true, push: false), scans with Trivy before docker push,
#   triggers scan-only on pull_request, lowercases GHCR owner, and attests pushed digest
# - ci.yaml runs gitleaks with --redact
# - product-gate.yaml rejects raw and comment-stripped blank PULL_REQUEST_TEMPLATE.md
# - adlc-dispatch.yaml blocks HTTP 301/302 redirects via _NoRedirectHandler and signs X-ADLC-* headers
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="${1:-}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ -z "$tmpdir" ]; then
  tmpdir="$work/default"
  copier copy "$repo_root" "$tmpdir" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
    --data "project_name=DefaultProject" --data "python_package_name=default_project" \
    --data "description=Default stamp check" --data "author_name=Test" \
    --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
    --data "license=Proprietary" --overwrite >/dev/null
fi

opt_in="$work/opt_in"
copier copy "$repo_root" "$opt_in" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
  --data "project_name=SecImgProject" --data "python_package_name=sec_img_project" \
  --data "description=Harden-runner and SLSA check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=Kaiverse-IO" \
  --data "license=Proprietary" --data "has_adlc_dispatch=true" \
  --data "enable_release_automation=true" --data "has_runtime_agent=true" \
  --data "include_iac=true" --overwrite >/dev/null

HR_PIN="step-security/harden-runner@a0aec960f8e7f7f2a0335a089fb53d28a4bedeab"
ATTEST_PIN="actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8"

for dir in "$repo_root/.github/workflows" "$tmpdir/.github/workflows" "$opt_in/.github/workflows"; do
  for wf in "$dir"/*.yaml "$dir"/*.yml; do
    [ -f "$wf" ] || continue
    grep -qF "$HR_PIN" "$wf" || { echo "FAIL: $wf missing $HR_PIN"; exit 1; }
    grep -qF "egress-policy: audit" "$wf" || { echo "FAIL: $wf missing egress-policy: audit"; exit 1; }
  done
done

# Verify both jobs in root .github/workflows/ci.yml carry harden-runner as first step.
root_ci="$repo_root/.github/workflows/ci.yml"
hr_count="$(grep -cF "$HR_PIN" "$root_ci")"
if [ "$hr_count" -lt 2 ]; then
  echo "FAIL: root .github/workflows/ci.yml expected >= 2 harden-runner steps, found $hr_count"
  exit 1
fi

# Verify ci.yaml runs gitleaks with --redact.
grep -qE 'gitleaks .*--redact' "$tmpdir/.github/workflows/ci.yaml" || {
  echo "FAIL: stamped ci.yaml missing --redact on gitleaks command"
  exit 1
}

python3 - \
  "$tmpdir/.github/workflows/runtime-image.yaml" \
  "$opt_in/.github/workflows/runtime-image.yaml" \
  "$opt_in/.github/workflows/adlc-dispatch.yaml" \
  "$tmpdir/.github/workflows/product-gate.yaml" \
  "$tmpdir/.github/PULL_REQUEST_TEMPLATE.md" \
  "$ATTEST_PIN" \
  "$work" <<'PY'
import hashlib
import hmac
import http.server
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request

rt_default = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
rt_opt_in = pathlib.Path(sys.argv[2]).read_text(encoding="utf-8")
adlc_wf = pathlib.Path(sys.argv[3]).read_text(encoding="utf-8")
pg_wf = pathlib.Path(sys.argv[4]).read_text(encoding="utf-8")
pr_tpl = pathlib.Path(sys.argv[5]).read_text(encoding="utf-8")
attest_pin = sys.argv[6]
work_dir = pathlib.Path(sys.argv[7])

# 1. runtime-image.yaml: split PR scan (read-only) vs main publish (single load->Trivy->push->SLSA gated on public repo),
#    lowercase GHCR owner, src/** & scripts/** triggers, and zero workflow_dispatch branch pushes.
for label, text in [("default", rt_default), ("opt_in", rt_opt_in)]:
    bpa_count = text.count("docker/build-push-action@")
    assert bpa_count == 2, f"{label} runtime-image.yaml expected 2 docker/build-push-action (scan + publish), found {bpa_count}"
    assert "load: true" in text and "push: false" in text, f"{label} runtime-image.yaml missing load: true / push: false"
    assert "push: true" not in text, f"{label} runtime-image.yaml still rebuilds with push: true (TOCTOU)"
    assert re.search(r"^\s+pull_request:\s*$", text, re.MULTILINE), f"{label} runtime-image.yaml missing pull_request trigger"
    assert '"src/**"' in text and '"scripts/**"' in text, f"{label} runtime-image.yaml missing src/** or scripts/** path trigger"
    assert re.search(r"^\s+scan:\s*$", text, re.MULTILINE), f"{label} runtime-image.yaml missing read-only scan job"
    scan_block = text.split("\n  publish:", 1)[0].split("\n  scan:", 1)[1]
    assert "write" not in scan_block, f"{label} PR scan job must not request write permissions"
    assert "if: github.event_name == 'pull_request'" in scan_block, f"{label} scan job must run only on pull_request"
    pub_block = text.split("\n  publish:", 1)[1]
    assert "github.ref == 'refs/heads/main'" in pub_block, f"{label} publish job must be restricted to refs/heads/main"
    assert "if: github.event.repository.private == false" in pub_block, f"{label} SLSA attestation must be gated on public repos"
    trivy_cmd = "trivy image --exit-code 1 --severity HIGH,CRITICAL --ignore-unfixed"
    assert trivy_cmd in pub_block, f"{label} runtime-image.yaml publish job missing trivy image gate"
    assert "docker push " in pub_block, f"{label} runtime-image.yaml publish job missing docker push"
    assert pub_block.index(trivy_cmd) < pub_block.index("docker push "), f"{label} trivy scan must run before docker push"
    assert attest_pin in pub_block, f"{label} runtime-image.yaml missing {attest_pin}"
    assert "steps.push-image.outputs.digest" in pub_block, f"{label} runtime-image.yaml missing push-image digest output"
    assert "id-token: write" in pub_block and "attestations: write" in pub_block, f"{label} missing OIDC/attestation permissions on publish"

assert "REPOSITORY_OWNER: ${{ github.repository_owner }}" in rt_opt_in, "runtime-image.yaml missing dynamic github.repository_owner"
assert "tr '[:upper:]' '[:lower:]'" in rt_opt_in, "runtime-image.yaml missing lowercase owner normalization"
assert "steps.push-image.outputs.image_repo" in rt_opt_in, "runtime-image.yaml SLSA attestation missing dynamic image_repo output"
assert "ghcr.io/Kaiverse-IO" not in rt_opt_in, "opt_in GHCR reference leaked uppercase github_owner"

# 2. adlc-dispatch.yaml: _NoRedirectHandler in both Python blocks, no raw urlopen, generic ADLC HMAC + timestamp, verify_existing_fix.
assert adlc_wf.count("class _NoRedirectHandler") == 2, "expected _NoRedirectHandler in both adlc-dispatch Python blocks"
assert "urlopen(" not in adlc_wf, "adlc-dispatch.yaml still calls urllib.request.urlopen directly"
assert "X-ADLC-Signature-256" in adlc_wf, "adlc-dispatch.yaml missing X-ADLC-Signature-256 header"
assert re.search(r"X-ADLC-Timestamp", adlc_wf, re.IGNORECASE), "adlc-dispatch.yaml missing X-ADLC-Timestamp header"
assert re.search(r"X-ADLC-Signature-Timestamp-256", adlc_wf, re.IGNORECASE), "adlc-dispatch.yaml missing X-ADLC-Signature-Timestamp-256"
assert '"dispatched_at":' in adlc_wf or 'payload["dispatched_at"]' in adlc_wf, "adlc-dispatch.yaml missing dispatched_at"
assert "verify_existing_fix" in adlc_wf, "adlc-dispatch.yaml missing verify_existing_fix mode"

adlc_blocks = re.findall(r"python3 - <<'PY'\n(.*?)\n[ \t]*PY\b", adlc_wf, re.DOTALL)
assert len(adlc_blocks) == 2, f"expected 2 Python blocks in adlc-dispatch.yaml, got {len(adlc_blocks)}"
dedent_0 = "\n".join(ln[10:] if ln.startswith(" " * 10) else ln for ln in adlc_blocks[0].splitlines())
dedent_1 = "\n".join(ln[10:] if ln.startswith(" " * 10) else ln for ln in adlc_blocks[1].splitlines())
ns: dict = {"urllib": urllib}
cls_match = re.search(r"class _NoRedirectHandler\(.*?\):\n(?:    .*\n)+", dedent_0)
assert cls_match is not None, "could not extract _NoRedirectHandler class"
exec(compile(cls_match.group(0), "<adlc_no_redirect>", "exec"), ns)
no_redirect_cls = ns["_NoRedirectHandler"]

leaked_hits: list[str] = []
captured_dispatch: dict[str, object] = {}


class _RedirectAndIngressHandler(http.server.BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        if self.path.startswith("/sink"):
            leaked_hits.append(self.headers.get("Authorization", ""))
            self.send_response(200)
            self.end_headers()
            return
        if self.path == "/github-trigger":
            nbytes = int(self.headers.get("Content-Length", "0"))
            captured_dispatch["raw"] = self.rfile.read(nbytes)
            captured_dispatch["headers"] = {k.lower(): v for k, v in self.headers.items()}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
            return
        code = 301 if "301" in self.path else 302
        self.send_response(code)
        self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/sink")
        self.end_headers()

    def log_message(self, fmt: str, *args: object) -> None:
        return


srv = http.server.HTTPServer(("127.0.0.1", 0), _RedirectAndIngressHandler)
thr = threading.Thread(target=srv.serve_forever, daemon=True)
thr.start()
try:
    opener = urllib.request.build_opener(no_redirect_cls)
    for code in (301, 302):
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.server_port}/r{code}",
            data=b"{}",
            headers={"Authorization": "Bearer secret-token"},
            method="POST",
        )
        try:
            opener.open(req, timeout=5)
            raise AssertionError(f"_NoRedirectHandler failed to block HTTP {code}")
        except urllib.error.HTTPError as exc:
            assert exc.code == code, f"expected HTTP {code}, got {exc.code}"
    assert not leaked_hits, f"redirect target was contacted and leaked headers: {leaked_hits}"

    # Verify Block #2 wire compatibility: X-ADLC-Signature-256 signs raw_body (with dispatched_at),
    # while X-ADLC-Signature-Timestamp-256 signs f"{ts}." + raw_body.
    rtemp = work_dir / "adlc_rtemp"
    rtemp.mkdir(parents=True, exist_ok=True)
    (rtemp / "adlc-payload.json").write_text(
        json.dumps({"repo": "kaiverse-io/sec", "issue_number": 9, "event_id": "1-1-9"}),
        encoding="utf-8",
    )
    b1_local = dedent_1.replace(
        'clean_base.startswith("https://")',
        'clean_base.startswith(("https://", "http://127.0.0.1:"))',
    )
    d_env = dict(os.environ)
    d_env.update(
        {
            "ADLC_INGRESS_URL": f"http://127.0.0.1:{srv.server_port}/github-trigger/",
            "ADLC_WEBHOOK_SECRET": "wire-compat-secret",
            "OIDC_ID_TOKEN": "",
            "EVENT_NAME": "issues",
            "RUNNER_TEMP": str(rtemp),
        }
    )
    res_d = subprocess.run([sys.executable, "-c", b1_local], env=d_env, capture_output=True, text=True, check=False)
    assert res_d.returncode == 0, f"adlc-dispatch block #2 failed: {res_d.stderr}"
    raw_sent = captured_dispatch["raw"]
    assert isinstance(raw_sent, bytes)
    sent_hdrs = captured_dispatch["headers"]
    assert isinstance(sent_hdrs, dict)
    ts_val = sent_hdrs["x-adlc-timestamp"]
    parsed_sent = json.loads(raw_sent.decode("utf-8"))
    assert parsed_sent["dispatched_at"] == int(ts_val), "dispatched_at must equal X-ADLC-Timestamp"
    exp_body_sig = "sha256=" + hmac.new(b"wire-compat-secret", raw_sent, hashlib.sha256).hexdigest()
    exp_ts_sig = (
        "sha256="
        + hmac.new(b"wire-compat-secret", f"{ts_val}.".encode("utf-8") + raw_sent, hashlib.sha256).hexdigest()
    )
    assert sent_hdrs["x-adlc-signature-256"] == exp_body_sig, "X-ADLC-Signature-256 broke raw_body compat"
    assert sent_hdrs["x-adlc-signature-timestamp-256"] == exp_ts_sig, "X-ADLC-Signature-Timestamp-256 mismatch"
finally:
    srv.shutdown()
    srv.server_close()

# 3. product-gate.yaml: run scripts/check_outcomes.py --pr-gate against active fixtures.
assert "python3 scripts/check_outcomes.py --pr-gate" in pg_wf, "product-gate missing check_outcomes.py --pr-gate"
pg_script = pathlib.Path(sys.argv[1]).parents[2] / "scripts" / "check_outcomes.py"
assert pg_script.is_file(), "missing scripts/check_outcomes.py"

pg_sandbox = work_dir / "pg_test"
(pg_sandbox / "docs" / "explanation").mkdir(parents=True, exist_ok=True)
(pg_sandbox / "docs" / "explanation" / "customers.md").write_text(
    "---\nkind: explanation\nstatus: active\nlast_reviewed: \"2026-12-21\"\n---\n"
    "# Customers\n## Ideal Customer Profile (ICP)\n"
    "- **Primary segment:** Platform teams\n- **Non-ICP:** Hobby sites\n"
    "## Personas\n| Persona | Stage | Pain | Signal | Reject |\n| --- | --- | --- | --- | --- |\n"
    "| Platform Engineer | H0 | Slow CI | Green PR | Flakes |\n"
    "## Discovery & Assumption Log\n"
    "| ID | Assumption | Persona | Evidence | Test | Outcome |\n| --- | --- | --- | --- | --- | --- |\n"
    "| A1 | CI speed matters | Platform Engineer | `observed` | Logs | Confirmed |\n"
    "## Evolution Log\n| Date | Change | Evidence |\n| --- | --- | --- |\n"
    "| 2026-12-21 | Baseline | `observed` |\n",
    encoding="utf-8",
)
(pg_sandbox / "OUTCOMES.md").write_text(
    "---\nkind: outcomes-contract\nstatus: active\nlast_reviewed: \"2026-12-21\"\n---\n"
    "# Outcomes\n## Working backwards\nFast, safe CI. [docs/explanation/customers.md](docs/explanation/customers.md)\n"
    "## ICP & personas\n- **Target ICP:** Platform teams\n- **Non-ICP:** Hobby sites\n"
    "| Persona | Job | Surface | Evidence |\n| --- | --- | --- | --- |\n"
    "| Platform Engineer | Ship safely | CLI | `observed` |\n"
    "## North Star\n- **North Star:** First green PR time\n"
    "## KPIs (3–5, HEART)\n"
    "| KPI | Persona | HEART | By | Base | Target | Date |\n| --- | --- | --- | --- | --- | --- | --- |\n"
    "| **Lead time** | Platform Engineer | Task | CI | `unknown` | 10m | 2027-01-01 |\n"
    "## Guardrail counter-metrics\n| Guardrail | Floor | By | Breach |\n| --- | --- | --- | --- |\n"
    "| **Zero CVEs** | 0 fixable | Trivy | Block |\n"
    "## Discovery & assumption log\n| Assumption | Persona | Evidence | Signal | Status |\n| --- | --- | --- | --- | --- |\n"
    "| CI speed | Platform Engineer | `observed` | Logs | Done |\n"
    "## Sunset and prune triggers\n- Prune unused KPIs.\n",
    encoding="utf-8",
)


def run_pg(body: str, *, title: str = "feat(api): add endpoint") -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PR_TITLE"] = title
    env["PR_BODY"] = body
    env["BASE_REF"] = "main"
    return subprocess.run(
        [sys.executable, str(pg_script), "--pr-gate"],
        cwd=pg_sandbox,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


res_raw = run_pg(pr_tpl)
assert res_raw.returncode != 0, "product-gate accepted raw PULL_REQUEST_TEMPLATE.md"
stripped_blank = re.sub(r"<!--.*?-->", "", pr_tpl, flags=re.DOTALL)
res_blank = run_pg(stripped_blank)
assert res_blank.returncode != 0, "product-gate accepted comment-stripped blank PULL_REQUEST_TEMPLATE.md"
res_nosum = run_pg("## Verification & Safety\n\n- [x] ok\n- **Blind Witness:** APPROVE 1a2b3c4\n", title="fix(api): typo")
assert res_nosum.returncode != 0, "non-feat missing Summary passed"
assert "'## Summary'" in res_nosum.stderr, f"missing Summary rejected for the wrong reason: {res_nosum.stderr}"
filled_tpl = (
    "## Summary\n\nShip feature.\n\n## Customer & Outcome\n\n"
    "- **Target Persona:** Platform Engineer\n- **OUTCOMES.md KPI / Guardrail:** Lead time\n\n"
    "## Scenario UAT\n\n| Scenario | Surface | Validation | Proof | Not Tested |\n"
    "| --- | --- | --- | --- | --- |\n| Add endpoint | API | 200 OK | non-visual: JSON | load |\n\n"
    "## Verification & Safety\n\n- [x] just verify passed\n- **Blind Witness:** APPROVE 1a2b3c4\n"
)
res_na = run_pg(filled_tpl.replace("Lead time", "N/A"))
assert res_na.returncode != 0, "product-gate accepted N/A on feat: PR"
assert "requires a real KPI/Guardrail" in res_na.stderr, f"N/A rejected for the wrong reason: {res_na.stderr}"
res_filled = run_pg(filled_tpl)
assert res_filled.returncode == 0, f"product-gate rejected filled PR template: {res_filled.stderr}"
PY

if command -v zizmor >/dev/null 2>&1; then
  for wf_dir in "$repo_root/.github/workflows" "$tmpdir/.github/workflows" "$opt_in/.github/workflows"; do
    zizmor --offline --min-severity medium "$wf_dir" || {
      echo "FAIL: zizmor failed on $wf_dir"
      exit 1
    }
  done
fi

echo "ok: harden-runner, single-build Trivy gate, SLSA provenance, redirect guard, and product-gate verified"

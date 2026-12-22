#!/usr/bin/env bash
# Verifies supply-chain hardening and Python SAST floor in stamped output:
# - ci.yaml uses fetch-depth: 0, persist-credentials: false, uv sync --locked, SHA-256 checksums,
#   zizmor, and osv-scanner
# - renovate.json pins GitHub Actions digests and enforces a 7-day cooldown (0 days for own org)
# - .opengrep/rules/python-security.yaml enforces ERROR-level rules scoped to src/**
# - zizmor --offline --min-severity medium passes on stamped workflows (when installed)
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

ci_yaml="$tmpdir/.github/workflows/ci.yaml"
test -f "$ci_yaml" || { echo "FAIL: missing $ci_yaml"; exit 1; }

for needle in "fetch-depth: 0" "persist-credentials: false" "uv sync --locked" "sha256sum -c -" "zizmor" "osv-scanner" "hadolint" "quint"; do
  grep -qF "$needle" "$ci_yaml" || {
    echo "FAIL: $ci_yaml missing $needle"
    exit 1
  }
done

for wf in adlc-gate.yaml product-gate.yaml runtime-image.yaml; do
  wf_path="$tmpdir/.github/workflows/$wf"
  test -f "$wf_path" || { echo "FAIL: missing $wf_path"; exit 1; }
  grep -qF "persist-credentials: false" "$wf_path" || {
    echo "FAIL: $wf_path missing persist-credentials: false"
    exit 1
  }
done

renovate="$tmpdir/renovate.json"
test -f "$renovate" || { echo "FAIL: missing $renovate"; exit 1; }
python3 - "$renovate" <<'PY'
import json, pathlib, sys

data = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
if data.get("minimumReleaseAge") != "7 days":
    print(f"FAIL: renovate.json minimumReleaseAge={data.get('minimumReleaseAge')!r}, expected '7 days'")
    sys.exit(1)

rules = data.get("packageRules") or []
has_pin = any(
    r.get("pinDigests") is True and "github-actions" in (r.get("matchManagers") or [])
    for r in rules
)
if not has_pin:
    print("FAIL: renovate.json missing github-actions pinDigests: true rule")
    sys.exit(1)

has_zero_cooldown = any(
    r.get("minimumReleaseAge") == "0 days"
    and any("kaiverse-io" in p for p in (r.get("matchPackageNames") or []))
    for r in rules
)
if not has_zero_cooldown:
    print("FAIL: renovate.json missing 0 days cooldown override for github_owner")
    sys.exit(1)
PY

sec_rules="$tmpdir/.opengrep/rules/python-security.yaml"
test -f "$sec_rules" || { echo "FAIL: missing $sec_rules"; exit 1; }
for rule_id in \
  python-no-subprocess-shell-true \
  python-no-yaml-unsafe-load \
  python-no-eval-or-exec \
  python-no-pickle-loads \
  python-no-ssl-verify-false \
  python-no-unsafe-xml-parsing \
  python-no-unsafe-tarfile-extractall \
  python-no-tempfile-mktemp; do
  grep -q "id: $rule_id" "$sec_rules" || {
    echo "FAIL: $sec_rules missing $rule_id"
    exit 1
  }
done
grep -q 'src/\*\*' "$sec_rules" || {
  echo "FAIL: $sec_rules rules not scoped to src/**"
  exit 1
}

if command -v opengrep >/dev/null 2>&1; then
  og_bad="$work/og_bad"
  mkdir -p "$og_bad/src"
  cat > "$og_bad/src/bad.py" <<'PY'
import pickle
import requests
import subprocess
import tarfile
import tempfile
import xml.etree.ElementTree
import yaml


def unsafe(cmd: list[str], data: bytes, url: str, archive: str, xml_str: str) -> None:
    subprocess.run(cmd, shell=True, check=False)
    yaml.load(data, Loader=yaml.Loader)
    eval("1 + 1")
    pickle.loads(data)
    requests.get(url, verify=False, timeout=5)
    xml.etree.ElementTree.fromstring(xml_str)
    with tarfile.open(archive) as tf:
        tf.extractall(".")
        tf.extractall(".", filter="fully_trusted")
        tf.extract("member")
    tempfile.mktemp()
PY
  bad_count=$(cd "$og_bad" && opengrep scan --config "$sec_rules" . --severity ERROR --json 2>/dev/null \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d.get("results", [])))' || echo 0)
  [ "$bad_count" -ge 10 ] || {
    echo "FAIL: python-security.yaml found $bad_count ERROR findings on 10-violation fixture (expected >= 10)"
    exit 1
  }

  og_ok="$work/og_ok"
  mkdir -p "$og_ok/src" "$og_ok/tests"
  cat > "$og_ok/src/ok.py" <<'PY'
import ast
import json
import requests
import subprocess
import tarfile
import tempfile
import xml.etree.ElementTree
import yaml
import zipfile


class Model:
    def eval(self) -> None:
        pass


def safe(cmd: list[str], data: str, url: str, archive: str) -> None:
    subprocess.run(cmd, shell=False, check=False)
    yaml.safe_load(data)
    yaml.load(data, Loader=yaml.SafeLoader)
    ast.literal_eval(data)
    Model().eval()
    json.loads(data)
    requests.get(url, verify=True, timeout=5)
    xml.etree.ElementTree.Element("root")
    with tarfile.open(archive) as tf:
        tf.extractall(".", filter="data")
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(".")
    tempfile.NamedTemporaryFile()
PY
  cat > "$og_ok/tests/test_ok.py" <<'PY'
import pickle


def test_outside_src() -> None:
    assert callable(pickle.loads)
PY
  ok_count=$(cd "$og_ok" && opengrep scan --config "$sec_rules" . --severity ERROR --json 2>/dev/null \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d.get("results", [])))' || echo 99)
  [ "$ok_count" -eq 0 ] || {
    echo "FAIL: python-security.yaml produced $ok_count false positives on clean fixture"
    exit 1
  }
fi

if command -v zizmor >/dev/null 2>&1; then
  zizmor --offline --min-severity medium "$tmpdir/.github/workflows" || {
    echo "FAIL: zizmor found medium+ issues in default stamped workflows"
    exit 1
  }
  opt_in="$work/opt_in"
  copier copy "$repo_root" "$opt_in" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
    --data "project_name=OptInProject" --data "python_package_name=opt_in_project" \
    --data "description=Opt-in workflow audit" --data "author_name=Test" \
    --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
    --data "license=Proprietary" --data "has_adlc_dispatch=true" \
    --data "enable_release_automation=true" --data "has_runtime_agent=true" \
    --data "include_iac=true" --overwrite >/dev/null
  zizmor --offline --min-severity medium "$opt_in/.github/workflows" || {
    echo "FAIL: zizmor found medium+ issues in opt-in stamped workflows"
    exit 1
  }
fi

echo "ok: supply-chain and SAST floor verified"

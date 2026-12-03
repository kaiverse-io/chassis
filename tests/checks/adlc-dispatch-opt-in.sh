#!/usr/bin/env bash
# chassis#54: has_adlc_dispatch is opt-in (defaults to false). Default stamp carries no
# adlc-dispatch workflow or Ready-gate doc; has_adlc_dispatch=true stamps both cleanly.
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ -n "${1:-}" ]; then
  tmpdir="$1"
else
  tmpdir="$work/default"
  copier copy "$repo_root" "$tmpdir" --vcs-ref=HEAD --defaults --trust \
    --data "project_name=DefaultProject" --data "python_package_name=default_project" \
    --data "description=Default stamp check" --data "author_name=Test" \
    --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
    --data "license=Proprietary" --overwrite --quiet >/dev/null
fi

# ── Default stamp (has_adlc_dispatch=false): zero extra files or refs ─────────
for path in \
  ".github/workflows/adlc-dispatch.yaml" \
  "docs/how-to/adlc-ready-gate.md" \
  "docs/how-to/.md"; do
  test ! -e "$tmpdir/$path" || {
    echo "FAIL: $path exists in the default stamp — has_adlc_dispatch should default to false"
    exit 1
  }
done

if [ -e "$tmpdir/.github/workflows/.yaml" ] && grep -q 'adlc-dispatch' "$tmpdir/.github/workflows/.yaml"; then
  echo "FAIL: adlc-dispatch leaked into .github/workflows/.yaml in the default stamp"
  exit 1
fi

grep -q 'has_adlc_dispatch: false' "$tmpdir/.copier-answers.yml" || {
  echo "FAIL: .copier-answers.yml missing has_adlc_dispatch: false"
  exit 1
}

grep -q 'adlc-ready-gate' "$tmpdir/AGENTS.md" && {
  echo "FAIL: default stamp AGENTS.md mentions adlc-ready-gate"
  exit 1
}

# ── Opt-in stamp (has_adlc_dispatch=true): present, valid YAML, contract intact
on="$work/enabled"
copier copy "$repo_root" "$on" --vcs-ref=HEAD --defaults --trust \
  --data "project_name=DispatchProject" --data "python_package_name=dispatch_project" \
  --data "description=ADLC dispatch opt-in check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "has_adlc_dispatch=true" \
  --overwrite --quiet >/dev/null

wf="$on/.github/workflows/adlc-dispatch.yaml"
doc="$on/docs/how-to/adlc-ready-gate.md"

test -f "$wf" || { echo "FAIL: has_adlc_dispatch=true did not stamp $wf"; exit 1; }
test -f "$doc" || { echo "FAIL: has_adlc_dispatch=true did not stamp $doc"; exit 1; }
grep -q 'has_adlc_dispatch: true' "$on/.copier-answers.yml" || {
  echo "FAIL: .copier-answers.yml missing has_adlc_dispatch: true"
  exit 1
}
grep -q 'adlc-ready-gate.md' "$on/AGENTS.md" || {
  echo "FAIL: has_adlc_dispatch=true AGENTS.md does not mention adlc-ready-gate.md"
  exit 1
}

python3 - "$wf" "$doc" "$on" <<'PY'
import ast
import pathlib
import re
import sys

wf_path = pathlib.Path(sys.argv[1])
doc_path = pathlib.Path(sys.argv[2])
stamp_root = pathlib.Path(sys.argv[3])

wf_text = wf_path.read_text(encoding="utf-8")
doc_text = doc_path.read_text(encoding="utf-8")

# 1. Check no unrendered Jinja markers remain.
for label, pattern in [
    ("unrendered '{%'", r"\{%"),
    ("unrendered 'raw'/'endraw' tag", r"\{%-?\s*(?:raw|endraw)\b"),
    ("unrendered '{{' outside '${{'", r"(?<!\$)\{\{"),
]:
    if re.search(pattern, wf_text):
        print(f"FAIL: adlc-dispatch.yaml contains {label}", file=sys.stderr)
        sys.exit(1)

# 2. Parse workflow YAML cleanly when PyYAML is available.
try:
    import yaml  # type: ignore[import-untyped]
except ImportError:
    yaml = None

if yaml is not None:
    parsed = yaml.safe_load(wf_text)
    if not isinstance(parsed, dict):
        print("FAIL: adlc-dispatch.yaml did not parse as a YAML mapping", file=sys.stderr)
        sys.exit(1)
    on_block = parsed.get("on") or parsed.get(True)
    if not isinstance(on_block, dict) or "issues" not in on_block or "workflow_dispatch" not in on_block:
        print(f"FAIL: adlc-dispatch.yaml missing expected 'issues'/'workflow_dispatch' triggers: {on_block!r}", file=sys.stderr)
        sys.exit(1)
    issue_types = (on_block.get("issues") or {}).get("types") or []
    if issue_types != ["labeled", "assigned"]:
        print(f"FAIL: adlc-dispatch.yaml issues.types={issue_types!r}, expected ['labeled', 'assigned']", file=sys.stderr)
        sys.exit(1)
    wd_inputs = (on_block.get("workflow_dispatch") or {}).get("inputs") or {}
    if "issue_number" not in wd_inputs:
        print("FAIL: adlc-dispatch.yaml workflow_dispatch missing issue_number input", file=sys.stderr)
        sys.exit(1)

# 3. Verify embedded Python heredoc blocks parse cleanly as valid Python AST.
blocks = re.findall(r"python3 - <<'PY'\n(.*?)\n[ \t]*PY\b", wf_text, re.DOTALL)
if len(blocks) != 2:
    print(f"FAIL: expected 2 python3 heredoc blocks in adlc-dispatch.yaml, found {len(blocks)}", file=sys.stderr)
    sys.exit(1)
for idx, raw_block in enumerate(blocks, start=1):
    lines = raw_block.splitlines()
    non_empty = [ln for ln in lines if ln.strip()]
    indent = min(len(ln) - len(ln.lstrip(" ")) for ln in non_empty)
    dedented = "\n".join(ln[indent:] if len(ln) >= indent else ln for ln in lines)
    try:
        ast.parse(dedented)
    except SyntaxError as exc:
        print(f"FAIL: Python block #{idx} in adlc-dispatch.yaml has SyntaxError: {exc}", file=sys.stderr)
        sys.exit(1)

# 4. Verify required security, fail-closed actor check, & workforce payload contract in rendered workflow.
required_wf = [
    "adlc:auto",
    "OWNER/MEMBER",
    "collaborators/",
    "outside collaborators are denied",
    "personal repo dispatch is restricted to OWNER",
    "dependencies/blocked_by",
    "Acceptance Criteria",
    "closedByPullRequestsReferences",
    "ADLC_PROJECT_NUMBER",
    '"source": "adlc-dispatch"',
    '"repo": repo_full',
    '"title": issue.get("title"',
    '"body": raw_body',
    '"assignees": assignees',
    '"author_association": author_association',
    '"project_status": "Ready"',
    '"project_id": project_id',
    '"project_item_id": project_item_id',
    '"blocked_by_open": 0',
    '"open_linked_prs": 0',
    '"event_id": event_id',
    "WORKFORCE_INGRESS_URL",
    "/github-trigger",
    "WORKFORCE_WIF_PROVIDER",
    "google-github-actions/auth@7c6bc770dae815cd3e89ee6cdf493a5fab2cc093",
    "X-Workforce-Signature-256",
    "WORKFORCE_WEBHOOK_SECRET",
    "X-GitHub-Event",
    "X-GitHub-Delivery",
]
for needle in required_wf:
    if needle not in wf_text:
        print(f"FAIL: adlc-dispatch.yaml missing {needle!r}", file=sys.stderr)
        sys.exit(1)

if "::notice::Org membership endpoint returned" in wf_text:
    print("FAIL: adlc-dispatch.yaml still contains non-failing notice fallback for org membership", file=sys.stderr)
    sys.exit(1)

# 5. Verify Ready-gate doc content and local relative links.
for needle in [
    "/github-trigger",
    '"source": "adlc-dispatch"',
    '"author_association"',
    '"project_id"',
    '"project_item_id"',
    '"assignees"',
    '"body"',
    "WORKFORCE_INGRESS_URL",
    "WORKFORCE_WIF_PROVIDER",
    "WORKFORCE_WEBHOOK_SECRET",
    "ADLC_PROJECT_NUMBER",
    "OWNER",
    "MEMBER",
    "blocked_by",
    "Acceptance Criteria",
]:
    if needle not in doc_text:
        print(f"FAIL: docs/how-to/adlc-ready-gate.md missing {needle!r}", file=sys.stderr)
        sys.exit(1)

for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", doc_text):
    if target.startswith(("http://", "https://", "#")):
        continue
    resolved = (doc_path.parent / target).resolve()
    if not resolved.exists() or not str(resolved).startswith(str(stamp_root.resolve())):
        print(f"FAIL: broken relative link {target!r} in docs/how-to/adlc-ready-gate.md", file=sys.stderr)
        sys.exit(1)
PY

(cd "$on" && just _ci-agents-size && just _ci-gate-integrity) || {
  echo "FAIL: _ci-agents-size or _ci-gate-integrity failed with has_adlc_dispatch=true"
  exit 1
}

if command -v lychee >/dev/null 2>&1; then
  (cd "$on" && just ci-docs >/dev/null) || {
    echo "FAIL: just ci-docs failed with has_adlc_dispatch=true"
    exit 1
  }
fi

echo "ok: ADLC dispatch workflow and Ready-gate contract opt-in check passed"

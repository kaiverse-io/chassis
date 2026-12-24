#!/usr/bin/env bash
# chassis#54: has_adlc_dispatch is opt-in (defaults to false). Default stamp carries no
# adlc-dispatch workflow or Ready-gate doc; has_adlc_dispatch=true stamps both cleanly
# using generic ADLC_* / X-ADLC-* / adlc-bot[bot] / adlc-ingress identifiers (zero downstream leaks).
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

resolve_yaml_python() {
  local cand
  for cand in \
    "${1:+$1/.venv/bin/python}" \
    "$(dirname "$(realpath "$(command -v copier 2>/dev/null || echo /nonexistent)" 2>/dev/null || echo /nonexistent)")/python" \
    "$(head -n1 "$(command -v copier 2>/dev/null || echo /nonexistent)" 2>/dev/null | sed 's/^#!//' | awk '{print $1}')" \
    "python3"; do
    if [ -n "$cand" ] && [ -x "$cand" ] && "$cand" -c "import yaml" 2>/dev/null; then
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

if [ -n "${1:-}" ]; then
  tmpdir="$1"
else
  tmpdir="$work/default"
  copier copy "$repo_root" "$tmpdir" --vcs-ref=HEAD --defaults --skip-tasks --trust \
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
copier copy "$repo_root" "$on" --vcs-ref=HEAD --defaults --skip-tasks --trust \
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

yaml_py="$(resolve_yaml_python "${tmpdir}/.venv/bin/python")"
# shellcheck disable=SC2086
$yaml_py - "$wf" "$doc" "$on" <<'PY'
import ast
import pathlib
import re
import sys
import textwrap

import yaml

wf_path = pathlib.Path(sys.argv[1])
doc_path = pathlib.Path(sys.argv[2])
stamp_root = pathlib.Path(sys.argv[3])

wf_text = wf_path.read_text(encoding="utf-8")
doc_text = doc_path.read_text(encoding="utf-8")

# 0. Zero downstream-project token leaks in either file.
forbidden = "work" + "force"
for label, content in (("adlc-dispatch.yaml", wf_text), ("docs/how-to/adlc-ready-gate.md", doc_text)):
    if forbidden in content.lower():
        print(f"FAIL: {label} contains forbidden downstream token {forbidden!r}", file=sys.stderr)
        sys.exit(1)

# 1. Check no unrendered Jinja markers remain.
for label, pattern in [
    ("unrendered '{%'", r"\{%"),
    ("unrendered 'raw'/'endraw' tag", r"\{%-?\s*(?:raw|endraw)\b"),
    ("unrendered '{{' outside '${{'", r"(?<!\$)\{\{"),
]:
    if re.search(pattern, wf_text):
        print(f"FAIL: adlc-dispatch.yaml contains {label}", file=sys.stderr)
        sys.exit(1)

# 2. Parse workflow YAML fail-closed with PyYAML.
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

# 4. Verify required security, fail-closed actor check, & generic ADLC payload contract in rendered workflow.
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
    "authorAssociation",
    "ADLC_ALLOW_EXTERNAL_ISSUE_AUTHOR",
    "pageInfo { hasNextPage }",
    '"actor_association": actor_association',
    '"issue_author_association": issue_author_association',
    '"issue_updated_at":',
    "cancel-in-progress: true",
    're.sub(r"<!--.*?-->"',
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
    "ADLC_INGRESS_URL",
    "/github-trigger",
    "ADLC_WIF_PROVIDER",
    "ADLC_WIF_SERVICE_ACCOUNT",
    "google-github-actions/auth@7c6bc770dae815cd3e89ee6cdf493a5fab2cc093",
    "X-ADLC-Signature-256",
    "ADLC_WEBHOOK_SECRET",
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

# 4b. Execute the shipped research-first bar against complete and deficient issue bodies.
bar = re.search(r"^ *# Research-first bar:.*?(?=^ *issue_type = )", wf_text, re.DOTALL | re.MULTILINE)
if not bar:
    print("FAIL: adlc-dispatch.yaml missing research-first bar", file=sys.stderr)
    sys.exit(1)
bar_code = compile(textwrap.dedent(bar.group(0)), "research-first-bar", "exec")


def bar_accepts(body: str) -> bool:
    def fail(msg: str) -> None:
        raise ValueError(msg)

    try:
        exec(bar_code, {"re": re, "body": body, "issue_number": 1, "fail": fail})
    except ValueError:
        return False
    return True


good = (
    "### Evidence\n\nRun 12 failed at step 3.\n\n### Assumptions to Verify\n\n- The cache is stale.\n\n"
    "### Options Considered\n\n1. Rebuild the cache\n2. No change\n\n### Acceptance Criteria\n\n- [ ] Run passes\n"
)
cases = {
    "complete body": (good, True),
    "options as sub-headings": (good.replace("1. Rebuild", "#### Rebuild").replace("2. No change", "#### No change"), True),
    "one sub-heading option": (good.replace("1. Rebuild the cache\n2. No change", "#### Rebuild the cache"), False),
    "missing Evidence": (good.replace("### Evidence", "### Notes"), False),
    "blank form field": (good.replace("- The cache is stale.", "_No response_"), False),
    "single option": (good.replace("2. No change\n", ""), False),
    "empty section": (good.replace("Run 12 failed at step 3.", ""), False),
}
for label, (issue_body, expected) in cases.items():
    if bar_accepts(issue_body) is not expected:
        print(f"FAIL: research-first bar on {label}: expected accepted={expected}", file=sys.stderr)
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
    "ADLC_INGRESS_URL",
    "ADLC_WIF_PROVIDER",
    "ADLC_WIF_SERVICE_ACCOUNT",
    "ADLC_WEBHOOK_SECRET",
    "X-ADLC-Signature-256",
    "adlc-bot[bot]",
    "adlc-ingress",
    "ADLC_PROJECT_NUMBER",
    "ADLC_ALLOW_EXTERNAL_ISSUE_AUTHOR",
    "authorAssociation",
    "OWNER",
    "MEMBER",
    "blocked_by",
    "Acceptance Criteria",
    "Scope & Acceptance Criteria",
    "Assumptions to Verify",
    "Options Considered",
    "gh issue create",
    "gh pr create",
]:
    if needle not in doc_text:
        print(f"FAIL: docs/how-to/adlc-ready-gate.md missing {needle!r}", file=sys.stderr)
        sys.exit(1)

for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", doc_text):
    if target.startswith(("http://", "https://", "#")):
        continue
    path_only = target.partition("#")[0]
    resolved = (doc_path.parent / path_only).resolve()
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

echo "ok: generic ADLC dispatch workflow and Ready-gate contract opt-in check passed"

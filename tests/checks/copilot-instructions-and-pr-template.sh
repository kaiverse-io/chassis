#!/usr/bin/env bash
# Verifies PR template Verification & Safety checklist and Copilot pointer files (root + default + opt-in):
# - Default stamp (`has_cli=false`, `include_docs_drafter=false`) omits dead `cli-commands.md` / `llms.txt` / `/docs-drafter` refs
# - Opt-in stamp (`has_cli=true`, `include_docs_drafter=true`) includes `cli-commands.md`, `llms.txt`, and `/docs-drafter`
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="$1"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

pr_tmpl="$tmpdir/.github/PULL_REQUEST_TEMPLATE.md"
test -f "$pr_tmpl" || { echo "FAIL: PULL_REQUEST_TEMPLATE.md not stamped"; exit 1; }
for pattern in '^## Summary' '^## Customer & Outcome$' 'Target Persona' 'OUTCOMES\.md KPI / Guardrail' '^## Scenario UAT$' 'Hard Validation / Eval' 'Not Tested' '^## Verification & Safety$' '^- \*\*Blind Witness:\*\*' 'human-authored' 'just verify' 'Blind Witness' 'Co-authored-by' 'Human approval'; do
  grep -qE "$pattern" "$pr_tmpl" || { echo "FAIL: PULL_REQUEST_TEMPLATE.md missing pattern '$pattern'"; exit 1; }
done
if grep -qE '/docs-drafter|llms\.txt' "$pr_tmpl"; then
  echo "FAIL: default PULL_REQUEST_TEMPLATE.md leaked /docs-drafter or llms.txt when has_cli=false & include_docs_drafter=false"
  exit 1
fi

for f in "$pr_tmpl" "$repo_root/.github/PULL_REQUEST_TEMPLATE.md"; do
  order=$(grep -E '^## (Customer & Outcome|Scenario UAT|Verification & Safety)$' "$f" | tr '\n' ' ')
  [ "$order" = "## Customer & Outcome ## Scenario UAT ## Verification & Safety " ] || { echo "FAIL: section order in $f: $order"; exit 1; }
done

stamped_copilot="$tmpdir/.github/copilot-instructions.md"
test -f "$stamped_copilot" || { echo "FAIL: .github/copilot-instructions.md not stamped"; exit 1; }
for ref in 'AGENTS\.md' 'CONSTITUTION\.md' 'OUTCOMES\.md' 'ARCHITECTURE\.md' 'just verify' 'Co-authored-by' '200\+ char'; do
  grep -qE "$ref" "$stamped_copilot" || { echo "FAIL: stamped copilot-instructions.md missing '$ref'"; exit 1; }
done
if grep -qE 'cli-commands\.md|llms\.txt' "$stamped_copilot"; then
  echo "FAIL: default copilot-instructions.md leaked cli-commands.md or llms.txt when has_cli=false"
  exit 1
fi
stamped_lines=$(wc -l < "$stamped_copilot" | tr -d ' ')
[ "$stamped_lines" -le 20 ] || { echo "FAIL: stamped copilot-instructions.md has $stamped_lines lines (expected concise pointer <= 20)"; exit 1; }

# Opt-in stamp (`has_cli=true`, `include_docs_drafter=true`) renders CLI + docs-drafter pointers cleanly.
opt="$work/opt"
copier copy "$repo_root" "$opt" --vcs-ref=HEAD --defaults --skip-tasks --trust \
  --data "project_name=OptCopilot" --data "python_package_name=opt_copilot" \
  --data "description=Conditional copilot & PR template check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "has_cli=true" --data "include_docs_drafter=true" \
  --overwrite --quiet >/dev/null

for pattern in '/docs-drafter' 'llms\.txt'; do
  grep -qE "$pattern" "$opt/.github/PULL_REQUEST_TEMPLATE.md" || {
    echo "FAIL: opt-in PULL_REQUEST_TEMPLATE.md missing '$pattern' when has_cli=true & include_docs_drafter=true"
    exit 1
  }
done
for ref in 'docs/reference/cli-commands\.md' 'llms\.txt'; do
  grep -qE "$ref" "$opt/.github/copilot-instructions.md" || {
    echo "FAIL: opt-in copilot-instructions.md missing '$ref' when has_cli=true"
    exit 1
  }
done
opt_lines=$(wc -l < "$opt/.github/copilot-instructions.md" | tr -d ' ')
[ "$opt_lines" -le 20 ] || { echo "FAIL: opt-in copilot-instructions.md has $opt_lines lines (expected <= 20)"; exit 1; }

root_copilot="$repo_root/.github/copilot-instructions.md"
test -f "$root_copilot" || { echo "FAIL: root .github/copilot-instructions.md missing"; exit 1; }
for ref in 'AGENTS\.md' 'copier\.yml' 'template/' 'SECURITY\.md' 'tests/checks/'; do
  grep -qE "$ref" "$root_copilot" || { echo "FAIL: root copilot-instructions.md missing '$ref'"; exit 1; }
done
root_lines=$(wc -l < "$root_copilot" | tr -d ' ')
[ "$root_lines" -le 20 ] || { echo "FAIL: root copilot-instructions.md has $root_lines lines (expected concise pointer <= 20)"; exit 1; }

echo "ok: conditional PR template Verification & Safety and copilot-instructions pointers verified"

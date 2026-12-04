#!/usr/bin/env bash
# Verifies PR template Verification & Safety checklist and Copilot pointer files (root + stamped).
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="$1"

pr_tmpl="$tmpdir/.github/PULL_REQUEST_TEMPLATE.md"
test -f "$pr_tmpl" || { echo "FAIL: PULL_REQUEST_TEMPLATE.md not stamped"; exit 1; }
for pattern in '^## Summary' '^## Customer & Outcome$' 'Target Persona' 'OUTCOMES\.md KPI / Guardrail' '^## Verification & Safety$' 'just verify' 'Blind Witness' 'Co-authored-by' 'Human approval' '/docs-drafter' 'llms\.txt'; do
  grep -qE "$pattern" "$pr_tmpl" || { echo "FAIL: PULL_REQUEST_TEMPLATE.md missing pattern '$pattern'"; exit 1; }
done

stamped_copilot="$tmpdir/.github/copilot-instructions.md"
test -f "$stamped_copilot" || { echo "FAIL: .github/copilot-instructions.md not stamped"; exit 1; }
for ref in 'AGENTS\.md' 'CONSTITUTION\.md' 'OUTCOMES\.md' 'ARCHITECTURE\.md' 'docs/reference/cli-commands\.md' 'llms\.txt' 'just verify' 'Co-authored-by' '200\+ char'; do
  grep -qE "$ref" "$stamped_copilot" || { echo "FAIL: stamped copilot-instructions.md missing '$ref'"; exit 1; }
done
stamped_lines=$(wc -l < "$stamped_copilot" | tr -d ' ')
[ "$stamped_lines" -le 20 ] || { echo "FAIL: stamped copilot-instructions.md has $stamped_lines lines (expected concise pointer <= 20)"; exit 1; }

root_copilot="$repo_root/.github/copilot-instructions.md"
test -f "$root_copilot" || { echo "FAIL: root .github/copilot-instructions.md missing"; exit 1; }
for ref in 'AGENTS\.md' 'copier\.yml' 'template/' 'SECURITY\.md' 'tests/checks/'; do
  grep -qE "$ref" "$root_copilot" || { echo "FAIL: root copilot-instructions.md missing '$ref'"; exit 1; }
done
root_lines=$(wc -l < "$root_copilot" | tr -d ' ')
[ "$root_lines" -le 20 ] || { echo "FAIL: root copilot-instructions.md has $root_lines lines (expected concise pointer <= 20)"; exit 1; }

echo "ok: PR template Verification & Safety and copilot-instructions pointers verified"

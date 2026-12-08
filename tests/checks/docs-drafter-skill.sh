#!/usr/bin/env bash
# docs-drafter (chassis#51) is opt-in: include_docs_drafter defaults to false, so the default
# stamp carries none of it. With include_docs_drafter=true it stamps .agents/skills/docs-drafter
# cleanly, wires product-gate.yaml reminder, and remains reachable via .claude/skills.
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="$1"

# ── Default stamp: absent ────────────────────────────────────────────────────
test -e "$tmpdir/.agents/skills/docs-drafter" && {
  echo "FAIL: docs-drafter skill in the default stamp — include_docs_drafter should default to false"
  exit 1
}

# ── include_docs_drafter=true: present and valid ─────────────────────────────
on="$(mktemp -d)"
trap 'rm -rf "$on"' EXIT
copier copy "$repo_root" "$on" --vcs-ref=HEAD --defaults --skip-tasks --trust \
  --data "project_name=DocsProject" --data "python_package_name=docs_project" \
  --data "description=docs-drafter opt-in check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "include_docs_drafter=true" \
  --overwrite --quiet >/dev/null 2>&1 || {
  echo "FAIL: stamping with include_docs_drafter=true failed"
  exit 1
}

skill="$on/.agents/skills/docs-drafter/SKILL.md"
test -f "$skill" || { echo "FAIL: include_docs_drafter=true did not stamp $skill"; exit 1; }
grep -q '^name: docs-drafter$' "$skill" || { echo "FAIL: docs-drafter SKILL.md missing 'name: docs-drafter'"; exit 1; }
grep -q 'OUTCOMES.md' "$skill" || { echo "FAIL: docs-drafter SKILL.md does not reference OUTCOMES.md"; exit 1; }
grep -q 'customers.md' "$skill" || { echo "FAIL: docs-drafter SKILL.md does not reference customers.md"; exit 1; }
grep -q 'feature-map.md' "$skill" || { echo "FAIL: docs-drafter SKILL.md does not reference docs/feature-map.md"; exit 1; }
test -f "$on/.claude/skills/docs-drafter/SKILL.md" || { echo "FAIL: docs-drafter not reachable via .claude/skills"; exit 1; }
grep -q '/docs-drafter' "$on/.github/workflows/product-gate.yaml" || {
  echo "FAIL: product-gate.yaml missing /docs-drafter diff reminder when include_docs_drafter=true"
  exit 1
}
(cd "$on" && just _ci-skills) || { echo "FAIL: just _ci-skills fails with include_docs_drafter=true"; exit 1; }
grep -q '_ci-faq-claims' "$on/justfile" || { echo "FAIL: _ci-faq-claims missing when include_docs_drafter=true"; exit 1; }
(cd "$on" && just _ci-faq-claims 2>&1 | grep -q 'not yet drafted') || { echo "FAIL: _ci-faq-claims missing-faq notice failed"; exit 1; }

mkdir -p "$on/docs/reference"
printf '# FAQ\nSee `src/nonexistent_module.py`.\n' > "$on/docs/reference/faq.md"
if (cd "$on" && just _ci-faq-claims >/dev/null 2>&1); then
  echo "FAIL: _ci-faq-claims accepted a nonexistent path reference in faq.md"
  exit 1
fi
printf '# FAQ\nSee `docs/feature-map.md`.\n' > "$on/docs/reference/faq.md"
(cd "$on" && just _ci-faq-claims >/dev/null) || { echo "FAIL: _ci-faq-claims rejected valid faq.md path reference"; exit 1; }
echo "ok: docs-drafter skill opt-in check passed"

#!/usr/bin/env bash
# Empirical skill slimming + deterministic surface router check:
# - Default skills: adversarial-audit, dev-coach, research, state-machine-audit (each <= 100 lines)
# - Retired bloat/overlapping skills are absent from stamped repos
# - scripts/surface_router.py routes risky surfaces and ignores docs-only diffs
set -euo pipefail
tmpdir="$1"

for s in adversarial-audit dev-coach research state-machine-audit; do
  f="$tmpdir/.agents/skills/$s/SKILL.md"
  test -f "$f" || { echo "FAIL: default lean skill $s missing at $f"; exit 1; }
  test -e "$tmpdir/.claude/skills/$s/SKILL.md" || { echo "FAIL: $s not reachable via .claude/skills"; exit 1; }
  lines=$(wc -l < "$f")
  test "$lines" -le 100 || { echo "FAIL: $s SKILL.md has $lines lines (limit 100)"; exit 1; }
done

for retired in arch-review example product-discovery statechart ub-mode security-audit; do
  test ! -e "$tmpdir/.agents/skills/$retired" || { echo "FAIL: retired skill $retired still stamped"; exit 1; }
done

router="$tmpdir/scripts/surface_router.py"
test -f "$router" || { echo "FAIL: scripts/surface_router.py not stamped"; exit 1; }

python3 - "$router" <<'PY'
import json, subprocess, sys

router = sys.argv[1]

def run(mode: str, lines: list[str]) -> dict:
    p = subprocess.run(
        [sys.executable, router, mode],
        input="\n".join(lines),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(p.stdout)

docs_only = run("--changed-files", ["README.md", "docs/explanation/foo.md"])
assert docs_only["decision"] == "none" and docs_only["skills"] == [], docs_only

sec = run("--changed-files", ["src/app/auth/session.py"])
assert "adversarial-audit" in sec["skills"], sec

gate = run("--command", ["gh issue close 42 --comment done"])
assert gate["decision"] == "ask" and gate["surfaces"] == ["irreversible_gh"], gate
PY
echo "ok: lean default skills and surface_router.py verified"

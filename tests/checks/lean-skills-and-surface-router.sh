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
import importlib.util
import sys

spec = importlib.util.spec_from_file_location("surface_router", sys.argv[1])
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
sys.modules["surface_router"] = mod
spec.loader.exec_module(mod)

docs_paths = ["README.md", "docs/explanation/foo.md"]
assert mod.is_doc_or_chore_only(docs_paths) is True
assert mod.classify_paths(docs_paths) == {"docs_only": docs_paths}

sec = mod.classify_paths(["src/app/auth/session.py"])
assert "auth_security" in sec, sec

gate = mod.evaluate_pre_tool_use(
    "run_command",
    {"CommandLine": "gh issue close 42 --comment done"},
    mode="EXEC",
    has_t1_record=False,
)
assert gate["decision"] == "deny", gate

stop_block = mod.evaluate_stop_hook(
    ["src/app/auth/session.py"],
    continuation_active=False,
    ran_targeted_test=False,
    ran_surface_audit=False,
)
assert stop_block["decision"] == "continue", stop_block

stop_cont = mod.evaluate_stop_hook(
    ["src/app/auth/session.py"],
    continuation_active=True,
    ran_targeted_test=False,
    ran_surface_audit=False,
)
assert stop_cont["decision"] == "allow", stop_cont
PY
grep -q '~/.agents/AGENTS.md' "$tmpdir/docs/explanation/harness-and-cockpit.md" || {
  echo "FAIL: docs/explanation/harness-and-cockpit.md missing ~/.agents/AGENTS.md global unification guidance"
  exit 1
}
echo "ok: lean default skills and surface_router.py verified"

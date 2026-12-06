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
assert mod.classify_paths(["employees/foo.md"]) == {"docs_only": ["employees/foo.md"]}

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

# Wave 1 additions: workspace .agents/hooks.json, scripts/workflow_guard.py (Antigravity + Claude),
# portable scripts/ci-remote, and collect_signals.py anti-bloat signals.
test -f "$tmpdir/.agents/hooks.json" || { echo "FAIL: .agents/hooks.json not stamped"; exit 1; }
test -f "$tmpdir/scripts/ci-remote" || { echo "FAIL: scripts/ci-remote not stamped"; exit 1; }
bash -n "$tmpdir/scripts/ci-remote" || { echo "FAIL: scripts/ci-remote failed bash -n"; exit 1; }

guard="$tmpdir/scripts/workflow_guard.py"
test -f "$guard" || { echo "FAIL: scripts/workflow_guard.py not stamped"; exit 1; }

python3 - "$tmpdir/.agents/hooks.json" "$guard" <<'PY'
import json, pathlib, subprocess, sys, tempfile

hooks = json.loads(pathlib.Path(sys.argv[1]).read_text())
assert "workflow-guard" in hooks and set(hooks["workflow-guard"]) >= {"PreToolUse", "PostToolUse", "Stop"}, hooks

repo_root = pathlib.Path(sys.argv[1]).resolve().parent.parent
pre_cmd = hooks["workflow-guard"]["PreToolUse"][0]["hooks"][0]["command"]
post_cmd = hooks["workflow-guard"]["PostToolUse"][0]["hooks"][0]["command"]
stop_cmd = hooks["workflow-guard"]["Stop"][0]["hooks"][0]["command"]

def run_hook_cmd(cmd: str, cwd: pathlib.Path, payload: dict) -> dict:
    p = subprocess.run(cmd, shell=True, cwd=cwd, input=json.dumps(payload), text=True, capture_output=True, check=True)
    return json.loads(p.stdout)

# Verify .agents/hooks.json resolves scripts/workflow_guard.py from both .agents/ and repo root,
# and fails open when the script is absent.
agents_cwd = repo_root / ".agents"
assert run_hook_cmd(pre_cmd, agents_cwd, {"toolCall": {"args": {"CommandLine": "gh issue close 1"}}})["decision"] == "ask"
assert run_hook_cmd(pre_cmd, agents_cwd, {"toolCall": {"args": {"CommandLine": "git status"}}})["decision"] == "allow"
assert run_hook_cmd(post_cmd, agents_cwd, {}) == {}
assert run_hook_cmd(stop_cmd, agents_cwd, {"continuationActive": True, "cwd": str(repo_root)}) == {}

assert run_hook_cmd(pre_cmd, repo_root, {"toolCall": {"args": {"CommandLine": "gh issue close 1"}}})["decision"] == "ask"

with tempfile.TemporaryDirectory() as empty_td:
    empty_dir = pathlib.Path(empty_td)
    assert run_hook_cmd(pre_cmd, empty_dir, {"toolCall": {"args": {"CommandLine": "git status"}}}) == {"decision": "allow"}
    assert run_hook_cmd(post_cmd, empty_dir, {}) == {}
    assert run_hook_cmd(stop_cmd, empty_dir, {}) == {}

guard = sys.argv[2]
def call_guard(mode: str, payload: dict) -> dict:
    p = subprocess.run([sys.executable, guard, "--harness", mode], input=json.dumps(payload), text=True, capture_output=True, check=True)
    return json.loads(p.stdout)

assert call_guard("antigravity-pre-tool", {"toolCall": {"args": {"CommandLine": "gh issue close 1"}}})["decision"] == "ask"
assert call_guard("antigravity-pre-tool", {"toolCall": {"args": {"CommandLine": "git status"}}})["decision"] == "allow"
c_ask = call_guard("claude-pre-tool", {"tool_input": {"command": "gh pr merge 2"}})
assert c_ask["hookSpecificOutput"]["permissionDecision"] == "ask", c_ask
assert call_guard("antigravity-stop", {"continuationActive": True, "cwd": "/tmp"}) == {}
assert call_guard("claude-stop", {"stop_hook_active": True, "cwd": "/tmp"}) == {}

with tempfile.TemporaryDirectory() as td:
    subprocess.run(["git", "init", "-q", td], check=True)
    pathlib.Path(td, "README.md").write_text("# docs only\n")
    assert call_guard("antigravity-stop", {"continuationActive": False, "terminationReason": "NO_TOOL_CALL", "cwd": td, "conversationId": "ci-docs"}) == {}
PY

out=$(cd "$tmpdir" && python3 .agents/skills/dev-coach/scripts/collect_signals.py)
python3 - "$out" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
assert "workflow_friction" in data, data
skills = data["skills"]
assert skills["dev_skill_count"] == 4 and skills["over_budget"] is False, skills
bad_signals = {"bloated_skill", "stale_review_90d", "zero_lift_token_tax"}
assert all(not (bad_signals & set(s["prune_signals"])) for s in skills["skills"]), skills["skills"]
PY

echo "ok: lean default skills, workflow_guard, ci-remote, and anti-bloat signals verified"

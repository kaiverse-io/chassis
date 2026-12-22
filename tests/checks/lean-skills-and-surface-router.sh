#!/usr/bin/env bash
# Empirical skill slimming + deterministic surface router & workflow_guard check:
# - Default skills: adversarial-audit, dev-coach, open-code-review-delegate, research, state-machine-audit (each <= 100 lines)
# - Retired bloat/overlapping skills are absent from stamped repos
# - scripts/surface_router.py routes risky surfaces and ignores docs-only diffs
# - scripts/workflow_guard.py runs under isolated HOME (zero real ~/.local/state pollution),
#   logs blocked credential-store reads, detects .agents/PAUSE from .agents/ subdir, and
#   handles Stop hook payloads that only supply workspacePaths.
set -euo pipefail
tmpdir="$1"

fake_home="$(mktemp -d)"
trap 'rm -rf "$fake_home"' EXIT
export HOME="$fake_home"

for s in adversarial-audit dev-coach open-code-review-delegate research state-machine-audit ub-mode; do
  f="$tmpdir/.agents/skills/$s/SKILL.md"
  test -f "$f" || { echo "FAIL: default lean skill $s missing at $f"; exit 1; }
  test -e "$tmpdir/.claude/skills/$s/SKILL.md" || { echo "FAIL: $s not reachable via .claude/skills"; exit 1; }
  lines=$(wc -l < "$f")
  test "$lines" -le 100 || { echo "FAIL: $s SKILL.md has $lines lines (limit 100)"; exit 1; }
done

for retired in arch-review example product-discovery statechart security-audit; do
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

assert mod._norm_path("./.devcontainer/Dockerfile") == ".devcontainer/Dockerfile"
assert mod._norm_path(".agents/hooks.json") == ".agents/hooks.json"
dot_cls = mod.classify_paths([".devcontainer/Dockerfile", ".agents/hooks.json"])
assert dot_cls["infra_ci"] == [".devcontainer/Dockerfile"], dot_cls
assert dot_cls["prompts_agents"] == [".agents/hooks.json"], dot_cls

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

test -f "$tmpdir/.agents/hooks.json" || { echo "FAIL: .agents/hooks.json not stamped"; exit 1; }
test -f "$tmpdir/scripts/ci-remote" || { echo "FAIL: scripts/ci-remote not stamped"; exit 1; }
bash -n "$tmpdir/scripts/ci-remote" || { echo "FAIL: scripts/ci-remote failed bash -n"; exit 1; }

guard="$tmpdir/scripts/workflow_guard.py"
test -f "$guard" || { echo "FAIL: scripts/workflow_guard.py not stamped"; exit 1; }

python3 - "$tmpdir/.agents/hooks.json" "$guard" "$fake_home" <<'PY'
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import uuid

hooks = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
assert "workflow-guard" in hooks and set(hooks["workflow-guard"]) >= {"SessionStart", "PreToolUse", "PostToolUse", "Stop"}, hooks

repo_root = pathlib.Path(sys.argv[1]).resolve().parent.parent
fake_home = pathlib.Path(sys.argv[3]).resolve()
hook_env = {**os.environ, "HOME": str(fake_home)}

start_cmd = hooks["workflow-guard"]["SessionStart"][0]["command"]
pre_cmd = hooks["workflow-guard"]["PreToolUse"][0]["hooks"][0]["command"]
post_cmd = hooks["workflow-guard"]["PostToolUse"][0]["hooks"][0]["command"]
stop_cmd = hooks["workflow-guard"]["Stop"][0]["command"]


def run_hook_cmd(cmd: str, cwd: pathlib.Path, payload: dict) -> dict:
    p = subprocess.run(
        cmd,
        shell=True,
        cwd=cwd,
        env=hook_env,
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(p.stdout)


# Verify .agents/hooks.json resolves scripts/workflow_guard.py from both .agents/ and repo root,
# and fails open when the script is absent.
agents_cwd = repo_root / ".agents"
assert "injectSteps" in run_hook_cmd(start_cmd, agents_cwd, {})
assert run_hook_cmd(pre_cmd, agents_cwd, {"toolCall": {"args": {"CommandLine": "gh issue close 1"}}})["decision"] == "ask"
assert run_hook_cmd(pre_cmd, agents_cwd, {"toolCall": {"args": {"CommandLine": "git status"}}})["decision"] == "allow"
assert run_hook_cmd(post_cmd, agents_cwd, {}) == {}
assert run_hook_cmd(stop_cmd, agents_cwd, {"continuationActive": True, "cwd": str(repo_root)}) == {"decision": "allow"}

assert run_hook_cmd(pre_cmd, repo_root, {"toolCall": {"args": {"CommandLine": "gh issue close 1"}}})["decision"] == "ask"

with tempfile.TemporaryDirectory() as empty_td:
    empty_dir = pathlib.Path(empty_td)
    assert run_hook_cmd(pre_cmd, empty_dir, {"toolCall": {"args": {"CommandLine": "git status"}}}) == {"decision": "allow"}
    assert run_hook_cmd(post_cmd, empty_dir, {}) == {}
    assert run_hook_cmd(stop_cmd, empty_dir, {}) == {"decision": "allow"}

guard = sys.argv[2]


def call_guard(mode: str, payload: dict) -> dict:
    p = subprocess.run(
        [sys.executable, guard, "--harness", mode],
        env=hook_env,
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(p.stdout)


assert call_guard("antigravity-pre-tool", {"toolCall": {"args": {"CommandLine": "gh issue close 1"}}})["decision"] == "ask"
assert call_guard("antigravity-pre-tool", {"toolCall": {"args": {"CommandLine": "git status"}}})["decision"] == "allow"
c_ask = call_guard("claude-pre-tool", {"tool_input": {"command": "gh pr merge 2"}})
assert c_ask["hookSpecificOutput"]["permissionDecision"] == "ask", c_ask

# Malformed JSON on PreToolUse must fail closed (never allow).
bad_ag = subprocess.run([sys.executable, guard, "--harness", "antigravity-pre-tool"], env=hook_env, input="{bad", text=True, capture_output=True, check=True)
assert json.loads(bad_ag.stdout)["decision"] == "deny"
bad_cl = subprocess.run([sys.executable, guard, "--harness", "claude-pre-tool"], env=hook_env, input="{bad", text=True, capture_output=True, check=True)
assert json.loads(bad_cl.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

# Credential-exfiltration & secret-file reads must hard-deny AND log friction to $HOME/.local/state/workflow-guard/friction.jsonl.
for cred_cmd in ("gh auth token", "gcloud auth print-access-token", "security dump-keychain", "cat ~/.ssh/id_ed25519", "cat .env"):
    assert call_guard("antigravity-pre-tool", {"toolCall": {"name": "run_command", "args": {"CommandLine": cred_cmd}}})["decision"] == "deny", cred_cmd
    assert call_guard("claude-pre-tool", {"tool_name": "Bash", "tool_input": {"command": cred_cmd}})["hookSpecificOutput"]["permissionDecision"] == "deny", cred_cmd
assert call_guard("antigravity-pre-tool", {"toolCall": {"name": "read_file", "args": {"Path": "~/.ssh/id_ed25519"}}})["decision"] == "deny"
assert call_guard("antigravity-pre-tool", {"toolCall": {"name": "read_file", "args": {"Path": "~/.ssh/id_ed25519.pub"}}})["decision"] == "allow"
assert call_guard("antigravity-pre-tool", {"toolCall": {"name": "read_file", "args": {"Path": ".env.example"}}})["decision"] == "allow"
assert call_guard("claude-pre-tool", {"tool_name": "Read", "tool_input": {"file_path": "~/.config/gcloud/credentials.db"}})["hookSpecificOutput"]["permissionDecision"] == "deny"

friction_file = fake_home / ".local" / "state" / "workflow-guard" / "friction.jsonl"
before_lines = len(friction_file.read_text(encoding="utf-8").splitlines()) if friction_file.is_file() else 0
aws_cl = call_guard("claude-pre-tool", {"tool_name": "Read", "tool_input": {"file_path": "~/.aws/credentials"}})
assert aws_cl["hookSpecificOutput"]["permissionDecision"] == "deny", aws_cl
aws_ag = call_guard("antigravity-pre-tool", {"toolCall": {"name": "read_file", "args": {"Path": "~/.aws/credentials"}}})
assert aws_ag["decision"] == "deny", aws_ag
after_rows = [json.loads(ln) for ln in friction_file.read_text(encoding="utf-8").splitlines()] if friction_file.is_file() else []
assert len(after_rows) > before_lines and any(".aws/credentials" in r.get("target", "") for r in after_rows), (
    f"Blocked Read(~/.aws/credentials) was not logged to friction.jsonl (before={before_lines}, after={len(after_rows)})"
)

# All 16 shell evasions (multiline, wrappers, git flags, refspecs, path normalized rm) must block.
evasions = [
    "echo ok\ngit push --force origin feat",
    "git -C . push --no-verify",
    "git -c core.hooksPath=/dev/null commit -m x",
    "env FOO=1 git commit --no-verify -m x",
    "command git push --force origin feat",
    "/usr/bin/git reset --hard HEAD~1",
    "sh -c 'git clean -fd'",
    "bash -lc 'gh pr merge 1'",
    "git push origin main --force",
    "git push origin +HEAD:main",
    "git push origin HEAD:refs/heads/main",
    "git push origin main",
    "rm --recursive --force /etc",
    "rm -r -f /etc",
    "rm -rf /tmp/../etc",
    "/bin/rm -rf /etc",
    "echo $(echo $(cat .env))",
    "cat <(cat .env)",
    "HUSKY=0 git commit -m x",
    "PRE_COMMIT_ALLOW_NO_CONFIG=1 pre-commit run",
    "SKIP=gitleaks pre-commit run",
]
for ev in evasions:
    res = call_guard("antigravity-pre-tool", {"toolCall": {"args": {"CommandLine": ev}}})
    assert res["decision"] in {"deny", "ask"}, f"evasion allowed: {ev!r} -> {res}"

# Self-modification of hook / auto-exec configs must ask for approval.
for cfg_path in (".claude/settings.json", ".agents/hooks.json", ".vscode/tasks.json", ".git/hooks/pre-commit"):
    sm = call_guard("antigravity-pre-tool", {"toolCall": {"name": "edit_file", "args": {"Path": cfg_path}}})
    assert sm["decision"] == "ask", f"self-mod allowed: {cfg_path!r} -> {sm}"

# Friction log rows emitted by PreToolUse blocks must include non-empty cwd and rule_id.
blocked_rows = [
    json.loads(ln)
    for ln in friction_file.read_text(encoding="utf-8").splitlines()
    if json.loads(ln).get("phase") == "pre_tool_blocked"
]
assert blocked_rows and all(r.get("cwd") and r.get("rule_id") for r in blocked_rows), blocked_rows

# Symlink escapes pointing to credential files must hard-deny.
with tempfile.TemporaryDirectory() as sym_td:
    ssh_dir = pathlib.Path(sym_td, ".ssh")
    ssh_dir.mkdir()
    real_key = ssh_dir / "id_ed25519"
    real_key.write_text("fake\n", encoding="utf-8")
    link_key = pathlib.Path(sym_td, "innocent.txt")
    link_key.symlink_to(real_key)
    sym_res = call_guard(
        "antigravity-pre-tool",
        {"cwd": sym_td, "toolCall": {"name": "read_file", "args": {"Path": "innocent.txt"}}},
    )
    assert sym_res["decision"] == "deny", f"symlink cred escape allowed: {sym_res}"

    real_env = pathlib.Path(sym_td, ".env")
    real_env.write_text("K=V\n", encoding="utf-8")
    link_env = pathlib.Path(sym_td, "notes.txt")
    link_env.symlink_to(real_env)
    sym_env = call_guard(
        "antigravity-pre-tool",
        {"cwd": sym_td, "toolCall": {"name": "run_command", "args": {"CommandLine": "cat notes.txt"}}},
    )
    assert sym_env["decision"] == "deny", f"symlink .env escape allowed: {sym_env}"

# Bare `git push` on main branch must ask for confirmation.
with tempfile.TemporaryDirectory() as main_td:
    subprocess.run(["git", "init", "-q", "-b", "main", main_td], check=True)
    bp = call_guard(
        "antigravity-pre-tool",
        {"cwd": main_td, "toolCall": {"name": "run_command", "args": {"CommandLine": "git push"}}},
    )
    assert bp["decision"] == "ask", f"bare git push on main allowed: {bp}"

assert call_guard("antigravity-stop", {"continuationActive": True, "cwd": "/tmp"}) == {"decision": "allow"}
assert call_guard("claude-stop", {"stop_hook_active": True, "cwd": "/tmp"}) == {}

with tempfile.TemporaryDirectory() as td:
    subprocess.run(["git", "init", "-q", td], check=True)
    subprocess.run(["git", "-C", td, "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", td, "config", "user.name", "t"], check=True)
    subprocess.run(["git", "-C", td, "config", "commit.gpgsign", "false"], check=True)

    # .agents/PAUSE kill-switch must be detected even when cwd is the `.agents/` subdirectory.
    pause_dir = pathlib.Path(td, ".agents")
    pause_dir.mkdir(parents=True, exist_ok=True)
    pause_file = pause_dir / "PAUSE"
    pause_file.write_text("paused\n", encoding="utf-8")
    pause_res = call_guard(
        "antigravity-pre-tool",
        {"cwd": str(pause_dir), "toolCall": {"name": "run_command", "args": {"CommandLine": "git status"}}},
    )
    assert pause_res.get("decision") == "ask" and "PAUSE" in pause_res.get("reason", ""), (
        f".agents/PAUSE kill-switch missed from .agents/ subdir: {pause_res}"
    )
    pause_file.unlink()

    pathlib.Path(td, "README.md").write_text("# docs only\n", encoding="utf-8")
    assert call_guard("antigravity-stop", {"continuationActive": False, "terminationReason": "NO_TOOL_CALL", "cwd": td, "conversationId": "ci-docs"}) == {"decision": "allow"}
    src_f = pathlib.Path(td, "src", "auth.py")
    src_f.parent.mkdir(parents=True, exist_ok=True)
    src_f.write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", td, "add", "-A"], check=True)
    subprocess.run(["git", "-C", td, "commit", "-q", "-m", "chore: base"], check=True)

    cid = f"conv-diff-{uuid.uuid4()}"
    src_f.write_text("class JobState(Enum):\n    READY = 'ready'\n", encoding="utf-8")
    r1 = call_guard("antigravity-stop", {"continuationActive": False, "cwd": td, "conversationId": cid})
    assert r1.get("decision") == "continue" and "state-machine-audit" in r1.get("reason", ""), r1
    assert call_guard("antigravity-stop", {"continuationActive": False, "cwd": td, "conversationId": cid}) == {"decision": "allow"}

    src_f.write_text("class JobState(Enum):\n    READY = 'ready'\n    DONE = 'done'\n", encoding="utf-8")
    r2 = call_guard("antigravity-stop", {"continuationActive": False, "cwd": td, "conversationId": cid})
    assert r2.get("decision") == "continue", f"2nd edit to same file should re-trigger stop check: {r2}"

    # Stop hook payload supplying only `workspacePaths` (without `cwd`) must still detect uncommitted risky diff.
    cid_wp = f"conv-wp-{uuid.uuid4()}"
    r_wp = call_guard(
        "antigravity-stop",
        {"continuationActive": False, "workspacePaths": [td], "conversationId": cid_wp},
    )
    assert r_wp.get("decision") == "continue" and "state-machine-audit" in r_wp.get("reason", ""), (
        f"Stop hook ignored workspacePaths-only payload: {r_wp}"
    )
PY

out=$(cd "$tmpdir" && HOME="$fake_home" python3 .agents/skills/dev-coach/scripts/collect_signals.py)
python3 - "$out" <<'PY'
import json, sys
data = json.loads(sys.argv[1])
assert "workflow_friction" in data, data
skills = data["skills"]
assert skills["dev_skill_count"] == 6 and skills["over_budget"] is False, skills
bad_signals = {"bloated_skill", "stale_review_90d", "zero_lift_token_tax"}
assert all(not (bad_signals & set(s["prune_signals"])) for s in skills["skills"]), skills["skills"]
PY

echo "ok: lean default skills, isolated-HOME workflow_guard, PAUSE/workspacePaths/cred logging, and anti-bloat signals verified"

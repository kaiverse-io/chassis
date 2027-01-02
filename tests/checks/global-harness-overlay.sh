#!/usr/bin/env bash
# End-to-end isolated verification of scripts/bootstrap-global-harness.sh (#137):
# - --check fails on an uninitialized HOME
# - Base sync installs all 6 default lean skills (including ub-mode), wires links,
#   writes $HOME-relative SHA-256 digests in ~/.agents/.sync-manifest.json, and passes --check
# - --overlay layers AGENTS.overlay.md, skills/, bin/, and hooks/ (expanding __HOME__),
#   preserves unrelated keys in ~/.claude/settings.json and ~/.gemini/config/hooks.json,
#   is idempotent across repeated runs, wires ~/.cursor/skills when ~/.cursor exists,
#   passes --check, and detects local file mutation on --check.
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
bootstrap="${repo_root}/scripts/bootstrap-global-harness.sh"

FAKE_HOME="$(mktemp -d)"
FAKE_OVERLAY="$(mktemp -d)"
SCRATCH="$(mktemp -d)"
FIRST_DIRS=("${FAKE_HOME}" "${FAKE_OVERLAY}")
cleanup() {
  rm -rf "${FIRST_DIRS[@]}" "${SCRATCH}"
}
trap cleanup EXIT

# 1. --check must fail on an uninitialized HOME.
if HOME="${FAKE_HOME}" bash "${bootstrap}" --check >/dev/null 2>&1; then
  echo "FAIL: --check unexpectedly passed on uninitialized HOME" >&2
  exit 1
fi

# 2. Base sync installs all 6 lean skills and passes --check.
HOME="${FAKE_HOME}" bash "${bootstrap}" >/dev/null

for skill in adversarial-audit open-code-review-delegate research state-machine-audit dev-coach ub-mode; do
  test -f "${FAKE_HOME}/.agents/skills/${skill}/SKILL.md" || {
    echo "FAIL: base sync missing skill ${skill}" >&2
    exit 1
  }
  for hdir in "${FAKE_HOME}/.gemini/config/skills" "${FAKE_HOME}/.claude/skills" "${FAKE_HOME}/.codex/skills"; do
    test -L "${hdir}/${skill}" || {
      echo "FAIL: missing symlink ${hdir}/${skill}" >&2
      exit 1
    }
  done
done

test -L "${FAKE_HOME}/.codex/AGENTS.md" || { echo "FAIL: missing .codex/AGENTS.md link" >&2; exit 1; }
test -L "${FAKE_HOME}/.gemini/config/GEMINI.md" || { echo "FAIL: missing .gemini/config/GEMINI.md link" >&2; exit 1; }
grep -qxF '@~/.agents/AGENTS.md' "${FAKE_HOME}/.claude/CLAUDE.md" || {
  echo "FAIL: .claude/CLAUDE.md missing @~/.agents/AGENTS.md include" >&2
  exit 1
}

# Manifest must use $HOME-relative keys only (never raw FAKE_HOME path).
python3 - "${FAKE_HOME}" <<'PY'
import json, pathlib, sys
fh = pathlib.Path(sys.argv[1]).resolve()
manifest = json.loads((fh / ".agents" / ".sync-manifest.json").read_text(encoding="utf-8"))
assert manifest["schema_version"] == 1
assert "ub-mode" in manifest["managed_skills"]
for key in manifest["files"]:
    assert not key.startswith("/"), f"absolute key in manifest: {key}"
    assert str(fh) not in key, f"raw HOME path leaked into manifest key: {key}"
PY

HOME="${FAKE_HOME}" bash "${bootstrap}" --check >/dev/null

# 3. Pre-populate existing harness settings + Cursor directory, and build a synthetic overlay.
mkdir -p "${FAKE_HOME}/.cursor" "${FAKE_HOME}/.claude" "${FAKE_HOME}/.gemini/config"
cat > "${FAKE_HOME}/.claude/settings.json" <<'JSON'
{
  "theme": "dark",
  "permissions": {
    "allow": ["Read"]
  }
}
JSON
chmod 0600 "${FAKE_HOME}/.claude/settings.json"

cat > "${FAKE_HOME}/.gemini/config/hooks.json" <<'JSON'
{
  "existing-group": {
    "SessionStart": []
  }
}
JSON

mkdir -p "${FAKE_OVERLAY}/skills/demo-overlay-skill" "${FAKE_OVERLAY}/bin" "${FAKE_OVERLAY}/hooks"
cat > "${FAKE_OVERLAY}/AGENTS.overlay.md" <<'MD'
## Overlay Policy

- Synthetic overlay rule for automated test verification.
MD

cat > "${FAKE_OVERLAY}/skills/demo-overlay-skill/SKILL.md" <<'MD'
---
name: demo-overlay-skill
description: Synthetic overlay skill for global harness sync testing.
---

# Demo Overlay Skill
MD

cat > "${FAKE_OVERLAY}/bin/demo-helper" <<'SH'
#!/usr/bin/env bash
echo "demo-helper ok"
SH
chmod +x "${FAKE_OVERLAY}/bin/demo-helper"

cat > "${FAKE_OVERLAY}/hooks/antigravity-hooks.json" <<'JSON'
{
  "demo-guard": {
    "PreToolUse": [
      {
        "matcher": "run_command",
        "hooks": [
          {
            "type": "command",
            "command": "__HOME__/.local/bin/demo-helper --harness antigravity",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
JSON

cat > "${FAKE_OVERLAY}/hooks/claude-hooks.json" <<'JSON'
{
  "PreToolUse": [
    {
      "matcher": "Bash",
      "hooks": [
        {
          "type": "command",
          "command": "__HOME__/.local/bin/demo-helper --harness claude"
        }
      ]
    }
  ]
}
JSON

# 4. Run --overlay twice to verify idempotency and non-destructive merge.
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" >/dev/null
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" >/dev/null

test -x "${FAKE_HOME}/.local/bin/demo-helper" || {
  echo "FAIL: overlay bin/demo-helper not executable" >&2
  exit 1
}
test -L "${FAKE_HOME}/.cursor/skills/demo-overlay-skill" || {
  echo "FAIL: .cursor/skills/demo-overlay-skill symlink missing" >&2
  exit 1
}
test -L "${FAKE_HOME}/.cursor/skills/ub-mode" || {
  echo "FAIL: .cursor/skills/ub-mode symlink missing" >&2
  exit 1
}
grep -q 'Synthetic overlay rule' "${FAKE_HOME}/.agents/AGENTS.md" || {
  echo "FAIL: AGENTS.overlay.md content not rendered into .agents/AGENTS.md" >&2
  exit 1
}

python3 - "${FAKE_HOME}" <<'PY'
import json, pathlib, stat, sys
fh = pathlib.Path(sys.argv[1]).resolve()
cl_path = fh / ".claude" / "settings.json"
cl = json.loads(cl_path.read_text(encoding="utf-8"))
assert cl["theme"] == "dark", "unrelated claude settings key clobbered"
assert cl["permissions"] == {"allow": ["Read"]}, "unrelated permissions clobbered"
pre = cl["hooks"]["PreToolUse"]
assert len(pre) == 1, f"expected idempotent 1 PreToolUse rule, got {len(pre)}"
assert pre[0]["hooks"][0]["command"] == f"{fh}/.local/bin/demo-helper --harness claude"
assert stat.S_IMODE(cl_path.stat().st_mode) == 0o600, "claude settings.json mode changed"

ag = json.loads((fh / ".gemini" / "config" / "hooks.json").read_text(encoding="utf-8"))
assert "existing-group" in ag, "unrelated antigravity hook group clobbered"
assert ag["demo-guard"]["PreToolUse"][0]["hooks"][0]["command"] == (
    f"{fh}/.local/bin/demo-helper --harness antigravity"
)
PY

# 5. --check with overlay passes when clean.
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" --check >/dev/null

# 6. Local mutation must be detected by --check.
printf '# mutated\n' >> "${FAKE_HOME}/.local/bin/demo-helper"
if err_out="$(HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" --check 2>&1)"; then
  echo "FAIL: --check failed to detect local mutation in .local/bin/demo-helper" >&2
  exit 1
fi
printf '%s\n' "${err_out}" | grep -q '.local/bin/demo-helper' || {
  echo "FAIL: --check drift output did not name .local/bin/demo-helper: ${err_out}" >&2
  exit 1
}

# 7. An unusable overlay skill name is rejected before anything is deleted or synced.
touch "${FAKE_HOME}/.agents/skills/keep-me"
for bad_name in $'\n' 'two words' $'tail\n'; do
  mkdir -p "${FAKE_OVERLAY}/skills/${bad_name}"
  printf '# bad\n' > "${FAKE_OVERLAY}/skills/${bad_name}/SKILL.md"
  for mode_flag in "" --check; do
    rc=0
    err_out="$(HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" ${mode_flag} 2>&1)" || rc=$?
    if [ "${rc}" -ne 2 ] || ! printf '%s\n' "${err_out}" | grep -q 'Invalid overlay skill directory name'; then
      echo "FAIL: bad skill name not rejected (exit ${rc}): ${err_out}" >&2
      exit 1
    fi
  done
  test -f "${FAKE_HOME}/.agents/skills/keep-me" && test -f "${FAKE_HOME}/.agents/skills/ub-mode/SKILL.md" || {
    echo "FAIL: rejected skill name still touched the managed skills directory" >&2
    exit 1
  }
  rm -rf "${FAKE_OVERLAY}/skills/${bad_name}"
done

# 8. Merging into a shared matcher keeps the other commands, and --check accepts the result.
python3 - "${FAKE_HOME}" <<'PY'
import json, pathlib, sys
path = pathlib.Path(sys.argv[1]) / ".claude" / "settings.json"
cl = json.loads(path.read_text(encoding="utf-8"))
hooks = cl["hooks"]["PreToolUse"][0]["hooks"]
hooks[0]["timeout"] = 99
hooks.append({"type": "command", "command": "unrelated-b"})
path.write_text(json.dumps(cl), encoding="utf-8")
PY
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" >/dev/null
python3 - "${FAKE_HOME}" <<'PY'
import json, pathlib, sys
cl = json.loads((pathlib.Path(sys.argv[1]) / ".claude" / "settings.json").read_text(encoding="utf-8"))
[rule] = cl["hooks"]["PreToolUse"]
commands = [h["command"] for h in rule["hooks"]]
assert len(commands) == 2 and commands[1] == "unrelated-b", f"shared matcher lost a command: {commands}"
assert "timeout" not in rule["hooks"][0], "managed command was not updated from the overlay"
PY
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" --check >/dev/null

# 9. Removed overlay sources stay reported, across a re-sync, until the installation is removed.
expect_drift() {
  local want="$1" out
  if out="$(HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" --check 2>&1)"; then
    echo "FAIL: --check passed, expected drift: ${want}" >&2
    exit 1
  fi
  printf '%s\n' "${out}" | grep -qF -- "${want}" || {
    echo "FAIL: drift output lacks '${want}': ${out}" >&2
    exit 1
  }
}
rm "${FAKE_OVERLAY}/bin/demo-helper"
expect_drift 'stale managed file: .local/bin/demo-helper'
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" >/dev/null
expect_drift 'stale managed file: .local/bin/demo-helper'
rm "${FAKE_HOME}/.local/bin/demo-helper"
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" >/dev/null
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" --check >/dev/null

rm "${FAKE_OVERLAY}/hooks/claude-hooks.json" "${FAKE_OVERLAY}/hooks/antigravity-hooks.json"
for _ in before-resync after-resync; do
  expect_drift 'stale claude hook for event'
  expect_drift "stale antigravity hook group 'demo-guard'"
  HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" >/dev/null
done
python3 - "${FAKE_HOME}" <<'PY'
import json, pathlib, sys
fh = pathlib.Path(sys.argv[1])
for rel in (".claude/settings.json", ".gemini/config/hooks.json"):
    path = fh / rel
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("demo-guard", None)
    for rule in data.get("hooks", {}).get("PreToolUse", []):
        rule["hooks"] = [h for h in rule["hooks"] if "demo-helper" not in h["command"]]
    path.write_text(json.dumps(data), encoding="utf-8")
PY
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" >/dev/null
HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" --check >/dev/null

new_sandbox() {
  FAKE_HOME="${SCRATCH}/$1/home"
  FAKE_OVERLAY="${SCRATCH}/$1/overlay"
  mkdir -p "${FAKE_HOME}/.claude" "${FAKE_OVERLAY}/hooks"
}
sync_overlay() {
  HOME="${FAKE_HOME}" bash "${bootstrap}" --overlay "${FAKE_OVERLAY}" "$@" >/dev/null
}
overlay_hooks() {
  printf '{"PreToolUse": [{"matcher": "%s", "hooks": [%s]}]}\n' "$1" "$2" \
    > "${FAKE_OVERLAY}/hooks/claude-hooks.json"
}
# Asserts on the installed handlers, one "matcher|command|args|if|prompt|timeout" line each.
expect_handlers() {
  local got
  got="$(python3 - "${FAKE_HOME}/.claude/settings.json" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    rules = json.load(fh)["hooks"]["PreToolUse"]
keys = ("command", "args", "if", "prompt", "timeout")
lines = (
    "|".join([rule["matcher"], *(str(hook.get(k, "")) for k in keys)])
    for rule in rules
    for hook in rule["hooks"]
)
print("\n".join(sorted(lines)))
PY
)"
  [ "${got}" = "$1" ] || {
    printf 'FAIL: installed handlers differ\nwant:\n%s\ngot:\n%s\n' "$1" "${got}" >&2
    exit 1
  }
}

# 10. A handler is command + args + if, or the whole hook when it has no command.
new_sandbox identity
cat > "${FAKE_HOME}/.claude/settings.json" <<'JSON'
{"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
  {"type": "command", "command": "node", "args": ["user.js"]}
]}]}}
JSON
node_guard='{"type": "command", "command": "node", "args": ["guard.js"]}'
git_guard='{"type": "command", "command": "g", "if": "Bash(git *)"}'
rm_guard='{"type": "command", "command": "g", "if": "Bash(rm *)"}'
prompt_hook='{"type": "prompt", "prompt": "check"}'
overlay_hooks Bash "${prompt_hook}"
sync_overlay
overlay_hooks Bash "${prompt_hook}, ${node_guard}, ${git_guard}, ${rm_guard}"
sync_overlay
sync_overlay --check
git_timed="${git_guard%\}}, \"timeout\": 5}"
rm_timed="${rm_guard%\}}, \"timeout\": 5}"
overlay_hooks Bash "${prompt_hook}, ${node_guard}, ${git_timed}, ${rm_timed}"
sync_overlay
sync_overlay --check
expect_handlers "Bash|g||Bash(git *)||5
Bash|g||Bash(rm *)||5
Bash|node|['guard.js']|||
Bash|node|['user.js']|||
Bash||||check|"
overlay_hooks Bash "${node_guard}, ${git_timed}"
for _ in before-resync after-resync; do
  expect_drift '{"command": "g", "if": "Bash(rm *)"}'
  expect_drift '{"prompt": "check", "type": "prompt"}'
  sync_overlay
done

# 11. A manifest that recorded only command strings reports a copy that has since moved.
new_sandbox legacy
legacy_hook='{"type": "command", "command": "legacy-guard"}'
overlay_hooks Bash "${legacy_hook}"
sync_overlay
python3 - "${FAKE_HOME}/.agents/.sync-manifest.json" <<'PY'
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
manifest = json.loads(path.read_text(encoding="utf-8"))
del manifest["claude_hooks"]
path.write_text(json.dumps(manifest), encoding="utf-8")
PY
sync_overlay --check
overlay_hooks Edit "${legacy_hook}"
expect_drift "matcher 'Bash'"
sync_overlay
expect_drift "matcher 'Bash'"
expect_handlers "Bash|legacy-guard||||
Edit|legacy-guard||||"

# 12. Without --overlay, --check asks for it and calls nothing stale.
if out="$(HOME="${FAKE_HOME}" bash "${bootstrap}" --check 2>&1)"; then
  echo "FAIL: --check passed without the overlay" >&2
  exit 1
fi
if ! printf '%s\n' "${out}" | grep -q 'pass --overlay' || printf '%s\n' "${out}" | grep -q 'stale'; then
  echo "FAIL: wrong output without --overlay: ${out}" >&2
  exit 1
fi

# 13. Dot names in the overlay are neither installed nor expected.
new_sandbox hidden
mkdir -p "${FAKE_OVERLAY}/bin" "${FAKE_OVERLAY}/skills/.hidden skill"
touch "${FAKE_OVERLAY}/bin/.DS_Store" "${FAKE_OVERLAY}/skills/.hidden skill/SKILL.md"
sync_overlay
sync_overlay --check

# 14. An event that is not a list is rejected and the settings are left as they were.
new_sandbox malformed
overlay_hooks Bash "${legacy_hook}"
printf '{"hooks": {"PreToolUse": {"matcher": "x"}}}\n' > "${FAKE_HOME}/.claude/settings.json"
cp "${FAKE_HOME}/.claude/settings.json" "${SCRATCH}/before.json"
if sync_overlay 2>/dev/null; then
  echo "FAIL: sync accepted a non-list hooks event" >&2
  exit 1
fi
cmp -s "${SCRATCH}/before.json" "${FAKE_HOME}/.claude/settings.json" || {
  echo "FAIL: rejected settings.json was rewritten" >&2
  exit 1
}

echo "PASS: global-harness-overlay.sh verified base sync, overlay merge, idempotency, and drift check."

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
cleanup() {
  rm -rf "${FAKE_HOME}" "${FAKE_OVERLAY}"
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

echo "PASS: global-harness-overlay.sh verified base sync, overlay merge, idempotency, and drift check."

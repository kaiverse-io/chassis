#!/usr/bin/env bash
# Sync canonical machine-global posture & lean chassis skills across Antigravity, Claude Code, and Codex.
set -euo pipefail

CHASSIS_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AGENTS_HOME="${HOME}/.agents"
SKILLS_HOME="${AGENTS_HOME}/skills"

mkdir -p "${AGENTS_HOME}" "${SKILLS_HOME}" "${HOME}/.gemini/config/skills" "${HOME}/.claude/skills" "${HOME}/.codex/skills"

if [ ! -f "${AGENTS_HOME}/AGENTS.md" ]; then
  cat > "${AGENTS_HOME}/AGENTS.md" <<'EOF'
# Global Agent Context

Apply this lightweight default across repositories; repository `AGENTS.md` overrides conflicts.

## Standing Operating Posture

- **Verified facts only:** Never state file paths, symbols, behavior, or test passes without directly observing them in tool output after the final edit; separate verified facts from inferences and include `## Unknowns` when uncertainty remains.
- **Primary-source research:** Cite primary docs, specs, locked versions, or papers; state `[Why: ...]` and `[Revisit if: ...]` on non-trivial choices.
- **Adversarial self-review & minimal blast radius:** Check trust boundaries, silent error swallowing, concurrency races, and temp cleanup; keep diffs tight and run targeted fast checks (or `just ci-remote` when available).
- **Global skills:** `/adversarial-audit` and `/research` in `~/.agents/skills/`.
EOF
fi

for skill in adversarial-audit research; do
  src="${CHASSIS_ROOT}/template/.agents/skills/${skill}"
  dst="${SKILLS_HOME}/${skill}"
  rm -rf "${dst}"
  cp -R "${src}" "${dst}"
  for target_dir in "${HOME}/.gemini/config/skills" "${HOME}/.claude/skills" "${HOME}/.codex/skills"; do
    ln -sfn "${dst}" "${target_dir}/${skill}"
  done
done

ln -sfn "${AGENTS_HOME}/AGENTS.md" "${HOME}/.codex/AGENTS.md"
ln -sfn "${AGENTS_HOME}/AGENTS.md" "${HOME}/.gemini/config/GEMINI.md"

claude_md="${HOME}/.claude/CLAUDE.md"
if [ -f "${claude_md}" ]; then
  if ! grep -qxF '@~/.agents/AGENTS.md' "${claude_md}"; then
    tmp="$(mktemp)"
    printf '@~/.agents/AGENTS.md\n\n' > "${tmp}"
    cat "${claude_md}" >> "${tmp}"
    mv "${tmp}" "${claude_md}"
  fi
else
  printf '@~/.agents/AGENTS.md\n' > "${claude_md}"
fi

echo "Global harness synced -> ${AGENTS_HOME}/AGENTS.md and ${SKILLS_HOME}/{adversarial-audit,research}"

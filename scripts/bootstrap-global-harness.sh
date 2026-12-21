#!/usr/bin/env bash
# Sync canonical machine-global posture, lean chassis skills, and optional cockpit CLIs
# across Antigravity, Claude Code, and Codex on Darwin or Linux without sudo or Docker.
set -euo pipefail

WITH_COCKPIT=0
for arg in "$@"; do
  case "$arg" in
    --with-cockpit) WITH_COCKPIT=1 ;;
    -h|--help)
      echo "Usage: $(basename "$0") [--with-cockpit]"
      echo "  Syncs ~/.agents/AGENTS.md and the 5 lean chassis skills across Antigravity, Claude Code, and Codex."
      echo "  --with-cockpit  Also idempotently install pinned graphify, ctx, abtop, codeburn, and ocr into ~/.local/bin."
      exit 0
      ;;
    *)
      echo "Unknown option: $arg (use --help)" >&2
      exit 2
      ;;
  esac
done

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
- **Global skills:** `/adversarial-audit`, `/open-code-review-delegate`, `/research`, `/state-machine-audit`, and `/dev-coach` in `~/.agents/skills/`.
EOF
fi

SKILLS=(adversarial-audit open-code-review-delegate research state-machine-audit dev-coach)
for skill in "${SKILLS[@]}"; do
  src="${CHASSIS_ROOT}/template/.agents/skills/${skill}"
  dst="${SKILLS_HOME}/${skill}"
  rm -rf "${dst}"
  cp -R "${src}" "${dst}"
  find "${dst}" \( -name '__pycache__' -o -name '*.py[cod]' \) -exec rm -rf {} +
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

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

if [ "${WITH_COCKPIT}" -eq 1 ]; then
  mkdir -p "${HOME}/.local/bin"
  export PATH="${HOME}/.local/bin:${PATH}"

  # renovate: datasource=pypi depName=graphifyy
  GRAPHIFY_VERSION="0.9.14"
  if ! command -v graphify >/dev/null 2>&1; then
    if command -v uv >/dev/null 2>&1; then
      echo "→ Installing graphify v${GRAPHIFY_VERSION} …"
      uv tool install "graphifyy==${GRAPHIFY_VERSION}" --quiet 2>/dev/null \
        && graphify install >/dev/null 2>&1 \
        || echo "[warn] graphify install failed — install manually: uv tool install graphifyy==${GRAPHIFY_VERSION} && graphify install"
    else
      echo "[warn] uv not found; skipping graphify v${GRAPHIFY_VERSION}"
    fi
  fi

  # renovate: datasource=github-releases depName=ctxrs/ctx extractVersion=^v(?<version>.*)$
  CTX_VERSION="0.24.0"
  if ! command -v ctx >/dev/null 2>&1; then
    echo "→ Installing ctx v${CTX_VERSION} …"
    case "$(uname -s)-$(uname -m)" in
      Linux-x86_64)              CTX_ASSET="ctx-linux-x64" ;;
      Linux-aarch64|Linux-arm64) CTX_ASSET="ctx-linux-aarch64" ;;
      Darwin-arm64)              CTX_ASSET="ctx-macos-arm64" ;;
      Darwin-x86_64)             CTX_ASSET="ctx-macos-x64" ;;
      *)                         CTX_ASSET="" ;;
    esac
    if [ -n "${CTX_ASSET}" ]; then
      CTX_TMP="$(mktemp -d)"
      CTX_BASE="https://github.com/ctxrs/ctx/releases/download/v${CTX_VERSION}"
      CTX_OK=""
      if curl --proto '=https' --tlsv1.2 -fsSL "${CTX_BASE}/${CTX_ASSET}" -o "${CTX_TMP}/ctx" \
         && curl --proto '=https' --tlsv1.2 -fsSL "${CTX_BASE}/SHA256SUMS" -o "${CTX_TMP}/SHA256SUMS"; then
        CTX_WANT="$(grep " ${CTX_ASSET}\$" "${CTX_TMP}/SHA256SUMS" | awk '{print $1}')"
        CTX_GOT="$(sha256_file "${CTX_TMP}/ctx")"
        [ -n "${CTX_WANT}" ] && [ "${CTX_WANT}" = "${CTX_GOT}" ] && CTX_OK=1
      fi
      if [ -n "${CTX_OK}" ]; then
        chmod +x "${CTX_TMP}/ctx" && mv "${CTX_TMP}/ctx" "${HOME}/.local/bin/ctx"
      else
        echo "[warn] ctx download/checksum failed — install manually from https://github.com/ctxrs/ctx/releases"
      fi
      rm -rf "${CTX_TMP}"
    else
      echo "[warn] no prebuilt ctx asset for $(uname -s)-$(uname -m)"
    fi
  fi
  if command -v ctx >/dev/null 2>&1; then
    ctx setup >/dev/null 2>&1 || true
  fi

  # renovate: datasource=github-releases depName=graykode/abtop extractVersion=^v(?<version>.*)$
  ABTOP_VERSION="0.5.3"
  if ! command -v abtop >/dev/null 2>&1; then
    echo "→ Installing abtop v${ABTOP_VERSION} …"
    case "$(uname -s)-$(uname -m)" in
      Linux-x86_64)              AB_ASSET="abtop-x86_64-unknown-linux-gnu.tar.xz" ;;
      Linux-aarch64|Linux-arm64) AB_ASSET="abtop-aarch64-unknown-linux-gnu.tar.xz" ;;
      Darwin-arm64)              AB_ASSET="abtop-aarch64-apple-darwin.tar.xz" ;;
      Darwin-x86_64)             AB_ASSET="abtop-x86_64-apple-darwin.tar.xz" ;;
      *)                         AB_ASSET="" ;;
    esac
    if [ -n "${AB_ASSET}" ]; then
      AB_TMP="$(mktemp -d)"
      AB_BASE="https://github.com/graykode/abtop/releases/download/v${ABTOP_VERSION}"
      if curl --proto '=https' --tlsv1.2 -fsSL "${AB_BASE}/${AB_ASSET}" -o "${AB_TMP}/abtop.tar.xz" \
         && curl --proto '=https' --tlsv1.2 -fsSL "${AB_BASE}/${AB_ASSET}.sha256" -o "${AB_TMP}/abtop.sha256" \
         && [ "$(awk '{print $1}' "${AB_TMP}/abtop.sha256")" = "$(sha256_file "${AB_TMP}/abtop.tar.xz")" ]; then
        tar -xJf "${AB_TMP}/abtop.tar.xz" -C "${AB_TMP}" \
          && find "${AB_TMP}" -type f -name abtop -exec mv {} "${HOME}/.local/bin/abtop" \; \
          && chmod +x "${HOME}/.local/bin/abtop"
      else
        echo "[warn] abtop download/checksum failed — install manually from https://github.com/graykode/abtop/releases"
      fi
      rm -rf "${AB_TMP}"
    else
      echo "[warn] no prebuilt abtop asset for $(uname -s)-$(uname -m)"
    fi
  fi

  # renovate: datasource=npm depName=codeburn
  CODEBURN_VERSION="0.9.15"
  if ! command -v codeburn >/dev/null 2>&1; then
    if command -v npm >/dev/null 2>&1; then
      echo "→ Installing codeburn v${CODEBURN_VERSION} …"
      npm install -g --prefix "${HOME}/.local" "codeburn@${CODEBURN_VERSION}" --silent 2>/dev/null \
        || echo "[warn] codeburn install failed — install manually: npm install -g --prefix \"\$HOME/.local\" codeburn@${CODEBURN_VERSION}"
    else
      echo "[warn] npm not found; skipping codeburn v${CODEBURN_VERSION}"
    fi
  fi

  # manual-pin (update SHA256 below together with OCR_VERSION)
  OCR_VERSION="1.14.17"
  if ! command -v ocr >/dev/null 2>&1; then
    echo "→ Installing ocr v${OCR_VERSION} …"
    case "$(uname -s)-$(uname -m)" in
      Linux-x86_64)              OCR_ASSET="opencodereview-linux-amd64";  OCR_SHA="6004b50f365deda63ed80fd58989c1e903b8fd707b663673892d4c201754d23a" ;;
      Linux-aarch64|Linux-arm64) OCR_ASSET="opencodereview-linux-arm64";  OCR_SHA="bd8a0d82c20abfb1ef25ae76a79405dbcd597f04c33180902bce5dc70c5670b4" ;;
      Darwin-arm64)              OCR_ASSET="opencodereview-darwin-arm64"; OCR_SHA="8bbb00436f6be9e8899d2b1588c2855217f28e71592fbdb917a1fc9e9ae32125" ;;
      Darwin-x86_64)             OCR_ASSET="opencodereview-darwin-amd64"; OCR_SHA="ec227a1a2c2d2d78ef622f9066d95c45ab3e0057a3c70c211e6a34dec15740f2" ;;
      *)                         OCR_ASSET=""; OCR_SHA="" ;;
    esac
    if [ -n "${OCR_ASSET}" ]; then
      OCR_TMP="$(mktemp -d)"
      OCR_URL="https://github.com/alibaba/open-code-review/releases/download/v${OCR_VERSION}/${OCR_ASSET}"
      if curl --proto '=https' --tlsv1.2 -fsSL "${OCR_URL}" -o "${OCR_TMP}/ocr" \
         && [ "${OCR_SHA}" = "$(sha256_file "${OCR_TMP}/ocr")" ]; then
        chmod +x "${OCR_TMP}/ocr" && mv "${OCR_TMP}/ocr" "${HOME}/.local/bin/ocr"
      else
        echo "[warn] ocr download/checksum failed — install manually from https://github.com/alibaba/open-code-review/releases"
      fi
      rm -rf "${OCR_TMP}"
    else
      echo "[warn] no prebuilt ocr asset for $(uname -s)-$(uname -m)"
    fi
  fi
fi

echo "Global harness synced -> ${AGENTS_HOME}/AGENTS.md and ${SKILLS_HOME}/{adversarial-audit,open-code-review-delegate,research,state-machine-audit,dev-coach}"

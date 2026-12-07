#!/usr/bin/env bash
# Every tool installed by .devcontainer/post-create.sh must be version-pinned, must verify
# SHA-256 checksums on downloaded binaries/tarballs, and must never pipe curl straight to sh/bash.
set -euo pipefail
tmpdir="$1"

post_create="$tmpdir/.devcontainer/post-create.sh"
test -f "$post_create" || {
  echo "FAIL: no .devcontainer/post-create.sh in stamped output"
  exit 1
}

if grep -qE '\|[[:space:]]*(ba)?sh\b' "$post_create"; then
  echo "FAIL: post-create.sh still pipes curl/output into sh or bash"
  exit 1
fi

for var in UV_VERSION JUST_VERSION PRE_COMMIT_VERSION GITLEAKS_VERSION OPENGREP_VERSION LYCHEE_VERSION CLAUDE_CODE_VERSION CODEBURN_VERSION ABTOP_VERSION GRAPHIFY_VERSION CTX_VERSION; do
  grep -qE "^[[:space:]]*${var}=\"[^\"]+\"" "$post_create" || {
    echo "FAIL: post-create.sh missing version pin ${var}"
    exit 1
  }
done

sha_checks=$(grep -c 'sha256sum' "$post_create" || true)
[ "$sha_checks" -ge 7 ] || {
  echo "FAIL: post-create.sh has only $sha_checks sha256sum checks (expected >= 7 across uv, just, gitleaks, opengrep, lychee, abtop, ctx)"
  exit 1
}

dockerfile="$tmpdir/.devcontainer/Dockerfile"
grep -q '^USER appuser$' "$dockerfile" || {
  echo "FAIL: .devcontainer/Dockerfile runtime stage does not switch to non-root USER appuser"
  exit 1
}
df_sha=$(grep -c 'sha256sum' "$dockerfile" || true)
[ "$df_sha" -ge 4 ] || {
  echo "FAIL: .devcontainer/Dockerfile has only $df_sha sha256sum checks (expected >= 4)"
  exit 1
}

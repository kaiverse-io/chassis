#!/usr/bin/env bash
# enable_release_automation defaults to false (copier.yml) — a stamp with no answer
# for it must not carry the release-please workflow/config/manifest at all, nor leak
# a hidden .github/workflows/.yaml dotfile. The "true" case is checked separately in
# justfile's accept recipe via a second stamp with --data enable_release_automation=true.
set -euo pipefail
tmpdir="$1"

test ! -e "$1/.github/workflows/.yaml" || {
  echo "FAIL: .github/workflows/.yaml dotfile leaked in the default stamp"
  exit 1
}

for path in \
  ".github/workflows/release-please.yaml" \
  "release-please-config.json" \
  ".release-please-manifest.json"; do
  if test -e "$tmpdir/$path"; then
    echo "FAIL: $path exists in the default stamp — enable_release_automation should default to false"
    exit 1
  fi
done
exit 0

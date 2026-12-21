#!/usr/bin/env bash
# Verifies hardened, pinned two-stage Dockerfile, slim secret-free post-create.sh,
# and opt-in init-firewall.sh invariants (#97).
set -euo pipefail
tmpdir="$1"
repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

post_create="$tmpdir/.devcontainer/post-create.sh"
test -f "$post_create" || { echo "FAIL: missing .devcontainer/post-create.sh"; exit 1; }
for bad in '\|[[:space:]]*(ba)?sh\b' 'chmod 666' '\bsudo\b'; do
  if grep -qE "$bad" "$post_create"; then
    echo "FAIL: post-create.sh contains forbidden pattern: $bad"
    exit 1
  fi
done

dc_json="$tmpdir/.devcontainer/devcontainer.json"
for bad_mount in '\.ssh' '\.config/gh' '\.claude' 'claude-user-settings\.json' 'docker\.sock' 'initializeCommand'; do
  if grep -qE "$bad_mount" "$dc_json"; then
    echo "FAIL: default devcontainer.json leaked forbidden entry: $bad_mount"
    exit 1
  fi
done

compose="$tmpdir/.devcontainer/docker-compose.yml"
grep -q 'cap_drop:' "$compose" && grep -q 'no-new-privileges:true' "$compose" || {
  echo "FAIL: default docker-compose.yml missing cap_drop/no-new-privileges hardening"
  exit 1
}

dockerfile="$tmpdir/.devcontainer/Dockerfile"
grep -q '^USER appuser$' "$dockerfile" || {
  echo "FAIL: Dockerfile runtime stage does not switch to non-root USER appuser"
  exit 1
}
df_sha=$(grep -c 'sha256sum' "$dockerfile" || true)
[ "$df_sha" -ge 5 ] || {
  echo "FAIL: Dockerfile has only $df_sha sha256sum checks (expected >= 5)"
  exit 1
}

fw_dir="$(mktemp -d)"
trap 'rm -rf "$fw_dir"' EXIT
copier copy "$repo_root" "$fw_dir" --vcs-ref=HEAD --defaults --skip-tasks --trust \
  --data "project_name=FwProject" --data "python_package_name=fw_project" \
  --data "description=Firewall check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Apache-2.0" --data "enable_agent_firewall=true" --overwrite --quiet >/dev/null
test -f "$fw_dir/.devcontainer/init-firewall.sh" || {
  echo "FAIL: enable_agent_firewall=true did not stamp init-firewall.sh"
  exit 1
}
grep -q 'NET_ADMIN' "$fw_dir/.devcontainer/docker-compose.yml" || {
  echo "FAIL: enable_agent_firewall=true missing NET_ADMIN in docker-compose.yml"
  exit 1
}
grep -q 'init-firewall.sh' "$fw_dir/.devcontainer/devcontainer.json" || {
  echo "FAIL: enable_agent_firewall=true missing postStartCommand for init-firewall.sh"
  exit 1
}
echo "ok: Dockerfile SHA-256 pins, slim secret-free devcontainer, and opt-in firewall verified"

---
kind: explanation
status: active
last_reviewed: 2026-12-21
---

# Devcontainer Isolation, Persistence & Egress Hardening

Both `template/.devcontainer/` and chassis's own `.devcontainer/` follow a **secret-free,
harness-neutral, cross-platform** design aligned with Dev Containers (`containers.dev`),
Codespaces, DevPod, and [ADR-017](../decisions/adrs/adr-017-secret-free-hardened-devcontainer.md).

## What is mounted (and what is not)

- **Mounted:** only the repository workspace and named cache volumes (`uv-cache`, `precommit-cache`).
- **Not mounted by default:** `~/.ssh`, `~/.config/gh`, `~/.gitconfig`, `~/.claude`,
  `~/.claude.json`, `.devcontainer/claude-user-settings.json`, and raw `/var/run/docker.sock`.
  - `[Why: eliminates ambient host credentials and host-root socket exposure while working identically on macOS, Linux, Windows, Codespaces, and DevPod.]`
  - `[Revisit if: a workflow requires a specific host mount — opt in locally via gitignored .devcontainer/devcontainer.local.json.]`

## Forwarding credentials safely

- **Git / GitHub:** rely on native Dev Containers / Codespaces / DevPod SSH-agent forwarding
  (`SSH_AUTH_SOCK`) and Git credential helpers (`GITHUB_TOKEN`).
- **LLM / cloud APIs:** inject scoped, short-lived tokens via `remoteEnv`, Codespaces Secrets, or a
  host loopback reverse proxy enforcing `CVE-2026-136998` mitigations (hardcoded TLS upstream
  origins, disabled `3xx` redirects, per-session nonce).
- **Local developer overrides:** place personal bind mounts or harness settings in gitignored
  `.devcontainer/devcontainer.local.json` (never commit host paths or tokens).

## Capability floor & opt-in egress firewall

- **Default (`enable_agent_firewall=false`):** `docker-compose.yml` sets `cap_drop: [ALL]` and
  `security_opt: [no-new-privileges:true]` (Dev Containers ignores `runArgs` under
  `dockerComposeFile`). `/etc/sudoers.d/vscode` is removed, and `post-create.sh` runs with zero
  `sudo`.
- **Opt-in (`enable_agent_firewall=true`):** installs `/usr/local/bin/init-firewall.sh` root-owned
  `0755` with a single-command sudoers rule (`/usr/local/bin/init-firewall.sh` only) and minimal
  `cap_add: [NET_ADMIN, NET_RAW, SETUID, SETGID, AUDIT_WRITE]` (`no-new-privileges` cannot be set
  because `sudo` needs setuid to run the firewall script). On startup, `init-firewall.sh` drops
  IPv6, preserves Docker DNS (`127.0.0.11`), allowlists GitHub meta CIDRs, PyPI, configured LLM
  APIs, and `EXTRA_ALLOWED_DOMAINS`, sets default `DROP`, and self-tests that `example.com` is
  blocked while `api.github.com/zen` succeeds.
- **Rootless Podman & restricted Codespaces:** in-container `iptables` requires `NET_ADMIN`, which
  `slirp4netns`/`pasta` and restricted enterprise Codespaces deny; enforce egress allowlists at the
  host/OCI-hook or proxy layer there instead.

## Filtered Docker socket access

When `enable_docker_outside_of_docker=true`, the devcontainer omits raw `/var/run/docker.sock` and
`chmod 666`, using a static Docker CLI (`docker:28.1.1-cli`) pointing at a read-only
`ghcr.io/tecnativa/docker-socket-proxy:v0.6.0` sidecar (`POST=0`, `EXEC=0`, `BUILD=0`, `SWARM=0`,
`AUTH=0`, `SECRETS=0`; `CONTAINERS/IMAGES/INFO/NETWORKS/VOLUMES=1`).

## Slim `post-create.sh` & host-side cockpit tools

`uv`, `just`, `gitleaks` (built from source on Go `1.27.5`), `opengrep`, `lychee`, `ocr`, and
`pre-commit==4.7.0` are baked into the two-stage `Dockerfile`. `post-create.sh` performs only legacy
memory-link cleanup, `uv sync`, and `pre-commit install`. Optional cockpit tools (`codeburn`,
`abtop`, `graphify`, `ctx`) are host-side via `scripts/bootstrap-global-harness.sh --with-cockpit`.

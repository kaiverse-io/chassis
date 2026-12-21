---
kind: adr
status: accepted
owner: platform
last_reviewed: 2026-12-21
---

# ADR-017 — Secret-free, capability-dropped devcontainers with opt-in egress firewall

- **Status:** Accepted
- **Deciders:** founder
- **Date:** 2026-12-21
- **Supersedes:** [ADR-003](adr-003-settings-json-isolation.md)

## Context

Unconditional bind mounts of `${localEnv:HOME}/.ssh`, `~/.config/gh`, `~/.claude`, and
`~/.claude.json` break on remote/cloud workspaces (Codespaces, DevPod, Coder), couple every
developer to one harness, and expose long-lived host credentials inside containers executing
untrusted code. POSIX-only `initializeCommand` also breaks Windows hosts, `chmod 666
/var/run/docker.sock` grants host-root equivalence, and `post-create.sh` duplicated binaries already
baked into `Dockerfile.jinja`.

## Decision

1. **Secret-free, harness-neutral, cross-platform base:** Remove all host credential and harness
   bind mounts and POSIX `initializeCommand` from `devcontainer.json` (both template and chassis
   root). Developers who want local mounts use gitignored `.devcontainer/devcontainer.local.json`.
   Rely on native SSH-agent forwarding, Git credential helpers / `GITHUB_TOKEN`, or a host reverse
   proxy enforcing `CVE-2026-136998` mitigations (hardcoded TLS origins, disabled `3xx` redirects,
   per-session nonce).
2. **Privilege floor in `docker-compose.yml`:** Set `cap_drop: [ALL]` and
   `security_opt: [no-new-privileges:true]` by default (Dev Containers spec ignores `runArgs` when
   `dockerComposeFile` is used). Bake `pre-commit==4.7.0` and pre-create/chown `~/.cache` in Stage
   2 `devcontainer`; remove `/etc/sudoers.d/vscode`.
3. **Opt-in `enable_agent_firewall`:** Ship `init-firewall.sh` (Anthropic reference `iptables` +
   `ipset` default-deny egress, Docker DNS `127.0.0.11` preserved, IPv6 dropped, startup self-test
   against `example.com` and `api.github.com/zen`) installed root-owned `0755` with a single-command
   sudoers rule (`/usr/local/bin/init-firewall.sh` only) and `cap_add: [NET_ADMIN, NET_RAW, SETUID,
   SETGID, AUDIT_WRITE]`. Document that rootless Podman (`slirp4netns`/`pasta`) and restricted
   Codespaces require host/proxy egress enforcement instead.
4. **Filtered `docker-socket-proxy`:** When `enable_docker_outside_of_docker=true`, drop
   `docker-outside-of-docker:1` and raw `chmod 666 /var/run/docker.sock`; use a static Docker CLI
   binary (`docker:28.1.1-cli`) plus read-only `ghcr.io/tecnativa/docker-socket-proxy:v0.6.0`
   (`POST=0`, `EXEC=0`, `BUILD=0`, `SWARM=0`, `AUTH=0`, `SECRETS=0`).
5. **Slim `post-create.sh`:** Remove duplicate binary downloads and forced Node/cockpit installs;
   keep only legacy memory-link cleanup, `uv sync`, and `pre-commit install`.

`[Why: removes ambient host credentials and host-root socket exposure while working identically on macOS, Linux, Windows, Codespaces, and DevPod.]`
`[Revisit if: rootless Podman or Codespaces adds native per-container egress allowlist policies that remove the need for init-firewall.sh.]`

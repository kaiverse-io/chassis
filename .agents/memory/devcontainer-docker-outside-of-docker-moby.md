---
name: devcontainer-docker-outside-of-docker-moby
description: "docker-outside-of-docker defaults to moby packages from packages.microsoft.com and broken compose checksums; set moby: false and dockerDashComposeVersion: none"
metadata:
  type: project
---

`ghcr.io/devcontainers/features/docker-outside-of-docker:1` defaults to `"moby": true`, pulling
`moby-cli` from `packages.microsoft.com` (which fails with `exit code: 100` on sandboxes that only
allowlist `docker.com`; inspect hidden BuildKit errors with `--progress=plain`). Upstream's default
compose installer also hit checksum breakage (`v0.21.0`).

**How to apply:** When `enable_docker_outside_of_docker` (opt-in, default `false` in `copier.yml`)
is enabled, `template/.devcontainer/devcontainer.json.jinja` configures
`{ "moby": false, "dockerDashComposeVersion": "none" }` (`download.docker.com` `docker-ce-cli`),
and `post-create.sh` runs `sudo chmod 666 /var/run/docker.sock` when `/var/run/docker.sock` is
mounted.

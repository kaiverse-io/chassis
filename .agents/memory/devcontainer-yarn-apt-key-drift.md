---
name: devcontainer-yarn-apt-key-drift
description: "mcr.microsoft.com/devcontainers/python base image bakes in an expired Yarn apt source; remove /etc/apt/sources.list.d/yarn.list in Dockerfile before devcontainer features run"
metadata:
  type: project
---

`mcr.microsoft.com/devcontainers/python:1-*-bookworm` pre-installs `/etc/apt/sources.list.d/yarn.list`
pointed at `/usr/share/keyrings/yarn-archive-keyring.gpg` (expired `2026-01-23`, predating Yarn's
`2026-01-28` key rotation). Setting `installYarnUsingApt: false` on `node:1` does **not** prevent
failure because whichever devcontainer feature layer runs `apt-get update` first hits
`NO_PUBKEY 62D54FD4003F6525` on `dl.yarnpkg.com`.

**Fix:** `RUN rm -f /etc/apt/sources.list.d/yarn.list` directly in `.devcontainer/Dockerfile` (both
chassis root and `template/.devcontainer/Dockerfile.jinja` Layer 2) before devcontainer features are
appended, paired with `devcontainer build` in `.github/workflows/ci.yml` (`just accept` alone does
not build Docker images).
